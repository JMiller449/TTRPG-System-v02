"""Build item-specific Actions without copying private cast values into the catalog."""
import ast
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
import re
from uuid import uuid4

from backend.features.formula_runtime import service as formulas
from backend.features.sheet_admin.actions import service as actions
from backend.features.sheet_admin.actions.schema import ActionDefinitionPayload
from backend.features.sheet_runtime import service as runtime
from backend.state.models.action import (
    Action, AdjustActionPointsStep, CalculateValueStep, DecrementValueStep,
    GainProficiencyUseStep, ResolveDamageStep, SendMessageStep, SendRollStep,
)
from backend.state.models.formula import Formula, FormulaAliases
from backend.state.models.sigil import SigilNode
from backend.state.models.state import State
from .casting import stores_power

PREFIX = "sigil_result_"


def group_for(nodes: list[SigilNode], key: str) -> list[SigilNode]:
    group = [n for n in nodes if n.group_id == key]
    if not group or group[0].id != key:
        raise ValueError("Choose a sigil array.")
    return group


def blueprint(state: State, group: list[SigilNode], *, releasing: bool = False) -> tuple[ActionDefinitionPayload, dict[str, str]]:
    """Declare read-only inputs and removable, reorderable original effects.

    The normal builder understands calculated values and messages. Reserved
    step IDs are bound to actual prepared steps only during sigil release.
    """
    inputs, effects, labels = [], [], {}
    for index, node in enumerate(group):
        cast = node.charge.prepared if releasing and node.charge else None
        if cast:
            action = Action.from_dict(dict(id=node.action_id, name=node.charge.spell_name,
                                           steps=deepcopy(cast["steps"]), roll_mode_kind=cast["kind"]))
        else:
            action = state.actions.get(node.action_id)
        if not action or action.id.startswith(PREFIX):
            raise ValueError("Choose an available spell for every sigil.")
        slot = index + 1
        for step in action.steps:
            path = getattr(step, "path", [])
            if (isinstance(step, (AdjustActionPointsStep, GainProficiencyUseStep, CalculateValueStep))
                    or path == ["reactions"] or (path == ["mana"] and isinstance(step, DecrementValueStep))):
                continue
            key = f"circle_{index}_{step.step_id}"
            description = f"{slot}. {action.name} / {step.step_id}"
            effects.append(dict(type="send_message", step_id="keep_" + key, message=dict(text=description)))
            sources = []
            if isinstance(step, SendRollStep):
                for i, roll in enumerate(step.rolls):
                    powered = (f"{step.step_id}:{i}" in cast["power"] if cast else
                               stores_power(action, runtime._resolve_formula_value(state, roll.value)[0]))
                    if powered:
                        sources.append((f"{key}:{i}", roll.label))
            elif isinstance(step, ResolveDamageStep) or path == ["health"]:
                sources.append((key, step.type))
            for source, title in sources:
                variable = f"sigil_{slot}_{len(inputs) + 1}"
                labels[variable] = f"{description} · {title}"
                inputs.append(dict(type="calculate_value", step_id="input_" + source,
                                   variable_id=variable, value=dict(text="0")))
    return ActionDefinitionPayload.model_validate(dict(
        id="draft", name=group[0].name, steps=inputs + effects)), labels


def fingerprint(state: State, group: list[SigilNode], draft: ActionDefinitionPayload) -> str:
    """Detect changes to source and referenced definitions between proposal and review."""
    if any(n.action_id not in state.actions for n in group):
        raise ValueError("A source spell is missing. Reject this proposal and review the design.")
    data = [asdict(state.actions[n.action_id]) for n in group]
    data.append(draft.model_dump(mode="json"))
    references = {}
    for step in [*draft.steps, *(s for n in group for s in state.actions[n.action_id].steps)]:
        effects = []
        if condition_id := getattr(step, "condition_id", None):
            if condition_id not in state.condition_presets:
                raise ValueError("A referenced condition is missing.")
            condition = state.condition_presets[condition_id]
            references["condition:" + condition_id] = asdict(condition)
            effects.extend(condition.effect_ids)
        if effect_id := getattr(step, "augmentation_id", None):
            effects.append(effect_id)
        for effect_id in effects:
            if effect_id not in state.standalone_effects:
                raise ValueError("A referenced effect is missing.")
            references["effect:" + effect_id] = asdict(state.standalone_effects[effect_id])
        sources = [getattr(step, k, None) for k in ("message", "value", "amount", "min_value", "max_value")]
        sources.extend(r.value for r in getattr(step, "rolls", []))
        for source in sources:
            fid = getattr(source, "formula_id", None)
            if fid:
                if fid not in state.formulas:
                    raise ValueError("A referenced formula is missing.")
                references["formula:" + fid] = asdict(state.formulas[fid])
    return sha256(json.dumps([data, references], sort_keys=True).encode()).hexdigest()


def changed(previous: State, state: State, action: Action) -> bool:
    """Action edits can change a centralized formula without changing its ID."""
    if previous.actions.get(action.id) != action:
        return True
    for step in action.steps:
        sources = [getattr(step, k, None) for k in ("message", "value")]
        sources.extend(r.value for r in getattr(step, "rolls", []))
        for source in sources:
            fid = getattr(source, "formula_id", None)
            if fid and previous.formulas.get(fid) != state.formulas.get(fid):
                return True
    return False


def _check_expression(text: str, aliases: list) -> None:
    # Check the runtime's arithmetic syntax without evaluating any dice or
    # guessing values for inputs (which could introduce division by zero).
    expression = text.strip()
    for alias in aliases:
        expression = re.sub(r"@" + re.escape(alias.name) + r"\b", "1", expression)
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError) as exc:
        raise ValueError("Use arithmetic on the stored spell outputs.") from exc
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Load,
               *formulas._ALLOWED_BINARY_OPERATORS, *formulas._ALLOWED_UNARY_OPERATORS)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            continue
        if isinstance(node, ast.Name) and node.id in formulas._ALLOWED_FUNCTIONS:
            continue
        if isinstance(node, ast.Call) and not isinstance(node.func, ast.Name):
            raise ValueError("Use only supported formula functions.")
        if not isinstance(node, allowed):
            raise ValueError("Use arithmetic on the stored spell outputs.")


def validate(state: State, group: list[SigilNode], draft: ActionDefinitionPayload,
             *, releasing: bool = False) -> None:
    """Validate both inline proposals and centralized Action Builder changes."""
    expected, labels = blueprint(state, group, releasing=releasing)
    original = {s.step_id: s for s in expected.steps}
    if draft.attributes or draft.proficiencies or not draft.name.strip():
        raise ValueError("Give the result a name and leave attributes and proficiency on the spells.")
    actions._validate_action_payload(draft, state)
    seen: set[str] = set()
    has_effect = False
    for i, step in enumerate(draft.steps):
        key = step.step_id
        if i < len(labels) and key != expected.steps[i].step_id:
            raise ValueError("Keep the stored spell inputs first and in order.")
        if key.startswith(("input_", "keep_")):
            source = original.get(key)
            if (not source or step.type != source.type or
                    getattr(step, "variable_id", None) != getattr(source, "variable_id", None)):
                raise ValueError("Invalid stored spell step.")
            value = actions._action_step_formula_values(step)[0]
            fid = getattr(value, "formula_id", None)
            actual = state.formulas[fid].formula if fid else value
            expected_text = actions._action_step_formula_values(source)[0].text
            if actual.aliases or (not releasing and actual.text != expected_text):
                raise ValueError("Stored inputs and retained spell effects are read-only.")
            if key.startswith("input_"):
                if i >= len(labels):
                    raise ValueError("A stored input is out of order.")
                seen.add(step.variable_id)
            else:
                has_effect = True
            continue
        if key.startswith("circle_") or step.type not in {
            "send_roll", "send_message", "calculate_value", "apply_condition_preset", "apply_augmentation"
        }:
            raise ValueError("Use stored effects, calculations, roll cards, messages or existing conditions and effects.")
        for source in actions._action_step_formula_values(step):
            fid = getattr(source, "formula_id", None)
            formula = state.formulas[fid].formula if fid else source
            aliases = formula.aliases or []
            if any(len(a.path) != 2 or a.path[0] != "action_values" or a.path[1] not in seen
                   for a in aliases):
                raise ValueError("Use only earlier calculations and stored spell inputs.")
            if step.type == "send_message":
                if re.search(r"\[\[|\]\]|[\r\n]|^\s*[!/]", formula.text):
                    raise ValueError("Use a roll card for mechanical results and plain text for narration.")
            elif not any(re.search(r"@" + re.escape(a.name) + r"\b", formula.text) for a in aliases):
                raise ValueError("Calculate the result from a stored spell output.")
            elif re.search(r"\d*[dD]\d+|[\[\]\r\n]", formula.text):
                raise ValueError("Reuse the stored roll instead of adding dice.")
            else:
                _check_expression(formula.text, aliases)
        if step.type == "calculate_value":
            if step.variable_id.startswith(("circle_", "sigil_")):
                raise ValueError("Choose a distinct name for this calculation.")
            seen.add(step.variable_id)
        else:
            has_effect = True
    if len(draft.steps) < len(labels) or not has_effect:
        raise ValueError("Keep the stored inputs and at least one effect.")


def create(state: State, group: list[SigilNode], draft: ActionDefinitionPayload) -> tuple[Action, list]:
    validate(state, group, draft)
    # Copy the template's Action-owned definitions before centralizing them
    # under the new ID. Deliberately shared catalog formulas stay linked.
    def copy_owned(value: object) -> object:
        if isinstance(value, list):
            return [copy_owned(v) for v in value]
        if isinstance(value, dict):
            fid = value.get("formula_id")
            if value.get("type") == "formula_reference" and fid.startswith("formula_action_"):
                return asdict(state.formulas[fid].formula)
            return {k: copy_owned(v) for k, v in value.items()}
        return value

    payload = ActionDefinitionPayload.model_validate(copy_owned(draft.model_dump(mode="json")))
    return actions.build_action_creation_mutations(payload.model_copy(update={"id": PREFIX + uuid4().hex}), state)


def bind(state: State, group: list[SigilNode], definition: Action, prepared: Action,
         power: dict[str, float], modes: dict[str, str]) -> tuple[Action, dict, dict]:
    """Replace reserved slots with private calculations for this activation only."""
    validate(state, group, ActionDefinitionPayload.model_validate(asdict(definition)), releasing=True)
    original = {s.step_id: s for s in prepared.steps}
    result = deepcopy(definition)
    steps = [s for s in prepared.steps if isinstance(s, CalculateValueStep)]
    remaining = power.copy()
    for entry in result.steps:
        key = entry.step_id
        if key.startswith("input_"):
            source = key.removeprefix("input_")
            if source not in remaining:
                raise ValueError("The stored spell output has changed. Review this interaction.")
            if source in original:
                step = original[source]
                attr = "amount" if hasattr(step, "amount") else "value"
            else:
                parent, index = source.rsplit(":", 1)
                step = original[parent].rolls[int(index)]
                attr = "value"
            value = getattr(step, attr)
            factor = remaining.pop(source)
            frozen = Formula(value.aliases, f"floor(({value.text}) * {factor})")
            steps.append(CalculateValueStep(key, entry.variable_id, frozen))
            alias = FormulaAliases(entry.variable_id, ["action_values", entry.variable_id])
            setattr(step, attr, Formula([alias], "@" + entry.variable_id))
        elif key.startswith("keep_"):
            source = key.removeprefix("keep_")
            if source not in original:
                raise ValueError("A required stored effect is missing.")
            steps.append(original[source])
        else:
            steps.append(entry)
    result.steps = steps
    result.__post_init__()
    return result, remaining, modes
