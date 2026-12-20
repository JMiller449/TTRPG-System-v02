"""Prepare a spell with the imbuer's values, leaving Roll20 dice unrolled."""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from math import floor
from decimal import Decimal
import re
from backend.features.formula_runtime.service import evaluate_numeric_expression, _DICE_PATTERN

from backend.features.sheet_runtime import service as runtime
from backend.features.session.models import SessionRole
from backend.state.models.action import (
    ActionStep, NumericValueSource, Action, AdjustActionPointsStep, CalculateValueStep, CalculatedValueReference,
    DecrementValueStep, GainProficiencyUseStep, IncrementValueStep, ResolveDamageStep,
    SendMessageStep, SendRollStep, SetValueStep,
)
from backend.state.models.formula import Formula, FormulaAliases
from backend.state.models.sigil import SigilCharge, SigilNode
from backend.state.models.state import State


def spell_catalog(state: State) -> dict[str, str]:
    result = {}
    for action in state.actions.values():
        if action.id.startswith("sigil_result_"):
            continue
        sources = []
        for step in action.steps:
            if isinstance(step, SendRollStep):
                sources.extend(roll.value for roll in step.rolls)
            else:
                sources.extend(getattr(step, key, None) for key in ("value", "amount", "message"))
        try:
            if any("spell" in runtime._resolve_formula_value(state, value)[0].tags
                   for value in sources if value and not isinstance(value, CalculatedValueReference)):
                result[action.id] = action.name
        except ValueError:
            continue
    return result


def known_spells(state: State, instance_id: str) -> dict[str, str]:
    catalog = spell_catalog(state)
    return {b.entry_id: catalog[b.entry_id] for b in state.instanced_sheets[instance_id].actions.values()
            if b.entry_id in catalog}


def stores_power(action: Action, formula: Formula) -> bool:
    return ("damage" in formula.tags or "healing" in formula.tags or
            (action.roll_mode_kind != "check" and "check" not in formula.tags
             and ("spell" in formula.tags or action.roll_mode_kind == "damage")))


def prepare(state: State, node: SigilNode, instance_id: str, spell_id: str,
            role: SessionRole) -> SigilCharge:
    if spell_id not in known_spells(state, instance_id):
        raise ValueError("Select a known Action with a spell-tagged formula.")
    action = state.actions[spell_id]
    actor = runtime.resolve_runtime_actor(instance_id, state)
    binding = runtime._resolve_action(actor.active_sheet, action.id, sheet_id=instance_id,
                                      actor_role=role, state=state)
    if binding.source_item_grant and binding.source_item_grant.consume_quantity:
        raise ValueError("A consumable item grant cannot supply an inscription.")
    values: dict[str, Formula] = {}
    root = runtime.RuntimeFormulaContext(actor.sheet, actor.instance, action, binding.source_item,
                                         binding.source_item_bridge_key, state,
                                         values, include_gm_only=role == "dm")
    costs = []
    power = []
    steps = []
    modes = {}
    constants: dict[str, float | int] = {}
    grants = []

    def freeze(text: str) -> Formula:
        aliases = [FormulaAliases("stored_" + key, ["action_values", key])
                   for key in values if "@stored_" + key in text]
        return Formula(aliases, text)

    def expression(source: NumericValueSource, step: ActionStep) -> Formula:
        if isinstance(source, CalculatedValueReference):
            return freeze("@stored_" + source.variable_id)
        formula, fid = runtime._resolve_formula_value(state, source)
        context = runtime._formula_execution_context(formula, action_id=action.id,
            step_id=step.step_id, formula_id=fid, source_item_relationship_id=binding.source_item_bridge_key,
            semantic_tags=("damage", step.damage_type) if isinstance(step, ResolveDamageStep) else ())
        root.validate_formula(state, formula)
        effects = runtime._matching_formula_effects(state, actor, context)
        runtime._validate_matching_formula_effects(state=state, formula_root=root, modifiers=effects)
        return freeze(runtime.compose_roll20_expression(root, formula, execution_context=context, modifiers=effects))

    def fixed(value: Formula) -> float | int | None:
        text = re.sub(r"@stored_(\w+)", lambda m: "(" + str(constants[m[1]]) + ")"
                      if m[1] in constants else m[0], value.text)
        if "@" in text or _DICE_PATTERN.search(text):
            return None
        return evaluate_numeric_expression(text)

    for original in action.steps:
        step = deepcopy(original)
        key = step.step_id
        if getattr(step, "target", "caster") != "caster":
            raise ValueError("Cross-character spell targets are unsupported.")
        if isinstance(step, AdjustActionPointsStep):
            continue
        if isinstance(step, GainProficiencyUseStep):
            amount = fixed(expression(step.amount, step))
            if amount is None:
                raise ValueError("Proficiency use amounts must be known at imbuement.")
            grants.append([step.proficiency_id, runtime._positive_int_amount(amount, label="Proficiency uses")])
            continue
        if isinstance(step, CalculateValueStep):
            step.value = expression(step.value, step)
            number = fixed(step.value)
            if number is not None:
                constants[step.variable_id] = number
            values[step.variable_id] = Formula([], "@stored_" + step.variable_id)
            steps.append(step)
            continue
        if isinstance(step, (SendRollStep, SendMessageStep)):
            sources = [step.message] if isinstance(step, SendMessageStep) else [r.value for r in step.rolls]
            for index, source in enumerate(sources):
                formula, fid = runtime._resolve_formula_value(state, source)
                context = runtime._formula_execution_context(formula, action_id=action.id,
                    step_id=key, formula_id=fid, source_item_relationship_id=binding.source_item_bridge_key)
                effects = runtime._matching_formula_effects(state, actor, context)
                root.validate_formula(state, formula)
                runtime._validate_matching_formula_effects(state=state, formula_root=root, modifiers=effects)
                if action.roll_mode_kind == "check":
                    modes[key] = runtime.resolve_roll_mode("normal", execution_context=context, modifiers=effects)
                if isinstance(step, SendRollStep):
                    text = runtime.compose_roll20_expression(root, formula, execution_context=context, modifiers=effects)
                    step.rolls[index].value = freeze(text)
                else:
                    text = runtime.compose_roll20_message(root, formula, execution_context=context, modifiers=effects)
                    step.message = freeze(text)
                if stores_power(action, formula):
                    power.append(f"{key}:{index}" if isinstance(step, SendRollStep) else key)
        elif isinstance(step, (SetValueStep, IncrementValueStep, DecrementValueStep, ResolveDamageStep)):
            path = getattr(step, "path", [])
            if path == ["reactions"]:
                continue
            for attr in ("value", "amount", "min_value", "max_value"):
                value = getattr(step, attr, None)
                if value is None:
                    continue
                frozen = expression(value, step)
                if path == ["mana"] and isinstance(step, DecrementValueStep) and attr == "amount":
                    number = fixed(frozen)
                    if number is None:
                        raise ValueError("Mana cost must be known before rolling spell dice.")
                    costs.append(number)
                setattr(step, attr, frozen)
            if path == ["mana"] and isinstance(step, DecrementValueStep):
                continue
            if isinstance(step, ResolveDamageStep) or path == ["health"]:
                power.append(key)
        steps.append(step)
    if not any(not isinstance(s, CalculateValueStep) for s in steps):
        raise ValueError("The spell has no effect to store.")
    if not costs:
        cost = root.action["attributes"].get("action_mana_cost")
        if cost is None:
            raise ValueError("Specify a casting cost or Base Mana Cost on the spell Action.")
        costs.append(cost)
    scaled = sum(Decimal(str(cost)) for cost in costs) * Decimal(str(node.multiplier))
    if not scaled.is_finite() or min(costs) < 0:
        raise ValueError("Spell mana cost must be finite and nonnegative.")
    prepared = dict(grants=grants, steps=[asdict(s) for s in steps], power=power, modes=modes, kind=action.roll_mode_kind)
    paid = max(1, floor(scaled))
    signature = sha256(json.dumps([node.invitation, spell_id, paid, prepared, asdict(action)],
                                  sort_keys=True).encode()).hexdigest()
    return SigilCharge(spell_id, instance_id, signature, paid, action.name, prepared)


def combine(nodes: list[SigilNode]) -> tuple[Action, dict[str, float], dict[str, str]]:
    """One transient Action. Prefix step IDs so two copies can use the same spell."""
    steps = []
    power = {}
    modes = {}
    kinds = set()
    for index, node in enumerate(nodes):
        if not node.charge or node.action_id != node.charge.action_id or not node.charge.prepared:
            raise ValueError("Every sigil in the array must be imbued before activation.")
        cast = node.charge.prepared
        kinds.add(cast["kind"])
        for step in deepcopy(cast["steps"]):
            old = step["step_id"]
            key = step["step_id"] = f"circle_{index}_{old}"
            if old in cast["power"]:
                power[key] = node.multiplier
            for i in range(len(step.get("rolls", []))):
                if f"{old}:{i}" in cast["power"]:
                    power[f"{key}:{i}"] = node.multiplier
            if old in cast["modes"]:
                modes[key] = cast["modes"][old]
            prefix = f"circle_{index}_"
            if "variable_id" in step:
                step["variable_id"] = prefix + step["variable_id"]
            for source in [*step.values(), *(r["value"] for r in step.get("rolls", []))]:
                if isinstance(source, dict):
                    for alias in source.get("aliases") or []:
                        if alias["path"][0] == "action_values":
                            alias["path"][1] = prefix + alias["path"][1]
            steps.append(step)
    action = Action.from_dict(dict(id=nodes[0].action_id, name=nodes[0].name,
                                   steps=steps, roll_mode_kind=kinds.pop() if len(kinds) == 1 else "none"))
    return action, power, modes
