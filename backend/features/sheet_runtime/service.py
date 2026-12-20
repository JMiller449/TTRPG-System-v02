from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from math import floor
from math import isfinite
from typing import Any, Literal
from uuid import uuid4

from backend.core.transport import PatchOp
from backend.features.augmentations import service as augmentation_service
from backend.features.action_history.service import record_action_history_entry
from backend.features.chat import service as chat_service
from backend.features.chat.schema import Roll20ChatMessage
from backend.features.formula_runtime.service import (
    EvaluationTimeEffect,
    FormulaExecutionContext,
    compose_roll20_expression,
    compose_roll20_message,
    evaluate_numeric_formula,
    evaluate_resource_maxima,
    normalize_numeric_result,
    resolve_roll_mode,
)
from backend.features.proficiency_growth.service import growth_points_after_uses
from backend.features.session.models import SessionRole
from backend.features.sigils.schema import ActivateSigil
from backend.features.sheet_runtime.schema import (
    ActionExecuted,
    ApplyInstancedSheetDamage,
    AdjustInstancedSheetReactions,
    PerformAction,
    ResetInstancedSheetDamageTracker,
    ResetInstancedSheetReactions,
    SetInstancedSheetItemEquipped,
)
from backend.features.state_sync.service import state_sync_service
from backend.state.models.action import (
    Action,
    AdjustActionPointsStep,
    ApplyAugmentationStep,
    ApplyConditionPresetStep,
    CalculateValueStep,
    CalculatedValueReference,
    DecrementValueStep,
    FormulaReference,
    FormulaValueSource,
    GainProficiencyUseStep,
    IncrementValueStep,
    NumericValueSource,
    ResolveDamageStep,
    SendRollStep,
    SendMessageStep,
    SetValueStep,
)
from backend.state.models.action_history import ActionHistoryEntry, ActionHistoryText
from backend.state.models.condition import ConditionSource
from backend.state.models.damage import (
    DamageType,
    damage_type_category,
    damage_type_resistance_key,
)
from backend.state.models.formula import Formula
from backend.state.models.attribute import (
    WEAPON_GOVERNING_STAT_ATTRIBUTE_ID,
    AttributeBridge,
)
from backend.state.models.item import Item, ItemActionGrant, ItemBridge
from backend.state.models.proficiency import ProficiencyBridge
from backend.state.models.sheet import InstancedSheet, Sheet
from backend.state.models.state import State
from backend.state.store import StateSingleton


_D100_CHECK_PATTERN = re.compile(r"(?<![A-Za-z0-9_])1d100(?![A-Za-z0-9_])", re.IGNORECASE)
_ROLL20_COMMAND_PATTERN = re.compile(
    r"(?P<prefix>.*?/(?:roll|r)\s+)(?P<expression>.+)$",
    re.IGNORECASE,
)
_ROLL20_COMMAND_WITH_OPTIONAL_LABEL_PATTERN = re.compile(
    r"^(?P<label>.*?)(?P<command>/(?:roll|r)\s+)(?P<expression>.+)$",
    re.IGNORECASE,
)
_ROLL20_LABEL_UNSAFE_PATTERN = re.compile(r"[\r\n]+")
_WHITESPACE_PATTERN = re.compile(r"\s+")
_ROLL20_GM_WHISPER_PATTERN = re.compile(r"^/w\s+gm(?:\s|$)", re.IGNORECASE)
_ROLL20_GM_ROLL_PATTERN = re.compile(r"^/gmroll(?:\s|$)", re.IGNORECASE)
_ROLL_MODE_OUTPUT = {
    "advantage": ("2d100kh1", "Advantage"),
    "disadvantage": ("2d100kl1", "Disadvantage"),
}


def _roll20_template_text(value: str) -> str:
    safe_value = value.replace("{{", "(").replace("}}", ")")
    return _WHITESPACE_PATTERN.sub(" ", safe_value).strip()


def _roll20_roll_expression(expression: str, roll_mode: str) -> tuple[str, bool]:
    transformed, applied = _apply_roll_mode_to_message(f"/r {expression}", roll_mode)
    match = _ROLL20_COMMAND_PATTERN.fullmatch(transformed)
    return (match.group("expression") if match is not None else expression, applied)


def _compose_roll20_template_roll(
    step: SendRollStep,
    *,
    actor_name: str,
    expressions: list[str],
    roll_mode_label: str | None,
) -> str:
    title = _roll20_template_text(step.title)
    if roll_mode_label is not None:
        title = f"{roll_mode_label}: {title}"
    actor = _roll20_template_text(actor_name)
    labels = [_roll20_template_text(roll.label) for roll in step.rolls]
    if step.presentation == "simple":
        message = (
            f"&{{template:simple}} {{{{rname={title}}}}} "
            f"{{{{r1=[[{expressions[0]}]]}}}} {{{{normal=1}}}} "
            f"{{{{charname={actor}}}}}"
        )
    elif step.presentation == "damage":
        fields = [
            "&{template:dmg}",
            f"{{{{rname={title}}}}}",
            "{{damage=1}}",
            "{{dmg1flag=1}}",
            f"{{{{dmg1=[[{expressions[0]}]]}}}}",
            f"{{{{dmg1type={labels[0]}}}}}",
        ]
        if len(expressions) == 2:
            fields.extend(
                (
                    "{{dmg2flag=1}}",
                    f"{{{{dmg2=[[{expressions[1]}]]}}}}",
                    f"{{{{dmg2type={labels[1]}}}}}",
                )
            )
        fields.append(f"{{{{charname={actor}}}}}")
        message = " ".join(fields)
    else:
        fields = [f"&{{template:default}} {{{{name={title} â€” {actor}}}}}"]
        fields.extend(
            f"{{{{{label}=[[{expression}]]}}}}"
            for label, expression in zip(labels, expressions, strict=True)
        )
        message = " ".join(fields)
    return message


def _state() -> State:
    return StateSingleton.getState()


def _apply_roll_mode_to_message(message: str, roll_mode: str) -> tuple[str, bool]:
    if roll_mode == "normal":
        return message, False
    if roll_mode == "critical":
        match = _ROLL20_COMMAND_PATTERN.fullmatch(message)
        if match is None:
            return message, False
        return (
            f'[Critical] {match.group("prefix")}'
            f'(2 * ({match.group("expression")}))',
            True,
        )

    replacement, label = _ROLL_MODE_OUTPUT[roll_mode]
    transformed, replacement_count = _D100_CHECK_PATTERN.subn(replacement, message)
    if replacement_count == 0:
        return message, False
    return f"[{label}] {transformed}", True


def _roll20_inline_roll_label(raw_label: str) -> str | None:
    label = raw_label.strip()
    if label.endswith(":"):
        label = label[:-1].strip()
    label = label.replace("[", "").replace("]", "")
    label = _ROLL20_LABEL_UNSAFE_PATTERN.sub(" ", label)
    label = _WHITESPACE_PATTERN.sub(" ", label).strip()
    return label or None


def _format_roll20_inline_roll_message(message: str) -> str:
    match = _ROLL20_COMMAND_WITH_OPTIONAL_LABEL_PATTERN.fullmatch(message)
    if match is None:
        return message
    label = _roll20_inline_roll_label(match.group("label"))
    expression = match.group("expression").strip()
    if label is None:
        return f"[[{expression}]]"
    return f"{label}: [[{expression}]]"


def _apply_roll20_message_visibility(
    message: str,
    visibility: Literal["public", "gm"],
) -> str:
    if visibility == "public":
        return message
    if visibility != "gm":
        raise ValueError("Roll20 message visibility must be 'public' or 'gm'.")
    if _is_roll20_gm_message(message):
        return message
    return f"/w gm {message}"


def _is_roll20_gm_message(message: str) -> bool:
    return (
        _ROLL20_GM_WHISPER_PATTERN.match(message) is not None
        or _ROLL20_GM_ROLL_PATTERN.match(message) is not None
    )


def get_sheet(sheet_id: str, state: State | None = None) -> Sheet:
    current_state = _state() if state is None else state
    sheet = current_state.sheets.get(sheet_id)
    if sheet is None:
        raise ValueError(f"Sheet '{sheet_id}' does not exist.")
    return sheet


@dataclass(frozen=True)
class RuntimeActor:
    actor_id: str
    sheet_id: str
    sheet: Sheet
    instance: InstancedSheet | None = None

    @property
    def mutation_root(self) -> str:
        if self.instance is None:
            return "sheets"
        return "instanced_sheets"

    @property
    def active_sheet(self) -> Sheet | InstancedSheet:
        if self.instance is None:
            return self.sheet
        return self.instance


@dataclass(frozen=True)
class ResolvedAction:
    action: Action
    source_item_bridge_key: str | None = None
    source_item_grant: ItemActionGrant | None = None
    source_item: Item | None = None


class RuntimeFormulaContext:
    def __init__(
        self,
        sheet: Sheet,
        instance: InstancedSheet | None,
        action: Action,
        source_item: Item | None,
        source_item_relationship_id: str | None,
        state: State,
        action_values: dict[str, float | int] | None = None,
        *,
        include_gm_only: bool,
    ) -> None:
        self._sheet = sheet
        self._instance = instance
        self._action = action
        self._source_item = source_item
        self._active_sheet = instance if instance is not None else sheet
        self._include_gm_only = include_gm_only
        self.source_item_relationship_id = source_item_relationship_id
        # Rooted `sheet.*` action aliases mean the acting sheet. Reuse this
        # context's instance-first fallback so existing authored formulas pick up
        # spawned-character advancement without rewriting their stored paths.
        self.sheet = self
        self.template = sheet
        self.instance = instance
        self.attributes = _numeric_attribute_values(
            state,
            self._active_sheet,
            subject_type="sheet",
            include_gm_only=include_gm_only,
        )
        self.action = {
            "attributes": _numeric_attribute_values(
                state,
                action,
                subject_type="action",
                include_gm_only=include_gm_only,
            ),
            "resolved": _resolved_action_values(state, self._active_sheet, action),
        }
        self.source_item = (
            None
            if source_item is None
            else {
                "attributes": _numeric_attribute_values(
                    state,
                    source_item,
                    subject_type="item",
                    include_gm_only=include_gm_only,
                ),
                "resolved": _resolved_source_item_values(
                    state,
                    self._active_sheet,
                    source_item,
                ),
            }
        )
        self.action_values = action_values if action_values is not None else {}

    def validate_formula(self, state: State, formula: Formula) -> None:
        _validate_runtime_attribute_aliases(
            state,
            formula,
            sheet=self._active_sheet,
            active_sheet=self._active_sheet,
            action=self._action,
            source_item=self._source_item,
            include_gm_only=self._include_gm_only,
        )

    def __getattr__(self, name: str) -> Any:
        if self._instance is not None and hasattr(self._instance, name):
            instance_value = getattr(self._instance, name)
            if instance_value is not None:
                return instance_value
        return getattr(self._sheet, name)


def _valid_numeric_attribute_value(bridge: AttributeBridge) -> float | int | None:
    value = bridge.evaluated_value
    if bridge.evaluation_error is not None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value


def _numeric_attribute_values(
    state: State,
    subject: Sheet | InstancedSheet | Action | Item,
    *,
    subject_type: Literal["sheet", "action", "item"],
    include_gm_only: bool,
) -> dict[str, float | int]:
    values: dict[str, float | int] = {}
    for attribute_id, bridge in subject.attributes.items():
        definition = state.attributes.get(attribute_id)
        if (
            definition is None
            or definition.value_type != "number"
            or subject_type not in definition.subject_types
            or (not include_gm_only and definition.visibility != "public")
        ):
            continue
        value = _valid_numeric_attribute_value(bridge)
        if value is not None:
            values[attribute_id] = value
    return values


def _attribute_reference_value(subject: Action | Item, attribute_id: str) -> str | None:
    bridge = subject.attributes.get(attribute_id)
    if (
        bridge is None
        or bridge.attribute_id != attribute_id
        or bridge.evaluation_error is not None
    ):
        return None
    value = bridge.evaluated_value
    return value if isinstance(value, str) and value else None


def _sheet_proficiency_modifier(
    sheet: Sheet | InstancedSheet,
    proficiency_id: str,
) -> float | None:
    cap = sheet.proficiency_cap if isinstance(sheet, InstancedSheet) else 1.0
    for bridge_key, bridge in sheet.proficiencies.items():
        if (
            bridge_key == proficiency_id
            or bridge.prof_id == proficiency_id
            or bridge.relationship_id == proficiency_id
        ):
            return bridge.progress_at_cap(cap)
    return None


def _resolved_action_values(
    state: State,
    sheet: Sheet | InstancedSheet,
    action: Action,
) -> dict[str, object]:
    proficiencies: dict[str, dict[str, float]] = {}
    for binding in action.proficiencies:
        if binding.proficiency_id not in state.proficiencies:
            continue
        modifier = _sheet_proficiency_modifier(sheet, binding.proficiency_id)
        proficiencies[binding.proficiency_id] = {
            "modifier": modifier if modifier is not None else 0.0
        }
    return {"proficiencies": proficiencies}


def _resolved_source_item_values(
    state: State,
    sheet: Sheet | InstancedSheet,
    item: Item,
) -> dict[str, float | int]:
    values: dict[str, float | int] = {}
    governing_stat = _attribute_reference_value(item, WEAPON_GOVERNING_STAT_ATTRIBUTE_ID)
    if governing_stat is not None:
        stat_value = getattr(sheet.stats, governing_stat, None)
        if isinstance(stat_value, int | float) and not isinstance(stat_value, bool):
            values["governing_stat"] = stat_value
    return values


def _validate_runtime_attribute_aliases(
    state: State,
    formula: Formula,
    *,
    sheet: Sheet | InstancedSheet,
    active_sheet: Sheet | InstancedSheet,
    action: Action,
    source_item: Item | None,
    include_gm_only: bool,
) -> None:
    for alias in formula.aliases or []:
        path = alias.path
        if path[:2] == ["sheet", "attributes"] or (
            path and path[0] == "attributes"
        ):
            attribute_id = (
                path[2]
                if path[:2] == ["sheet", "attributes"] and len(path) == 3
                else path[1]
                if len(path) == 2 and path[0] == "attributes"
                else None
            )
            if attribute_id is None:
                raise ValueError(
                    f"Sheet Attribute alias '{alias.name}' must reference "
                    "sheet.attributes.<attribute_id>."
                )
            _validate_runtime_numeric_attribute(
                state,
                active_sheet,
                attribute_id,
                subject_type="sheet",
                alias_name=alias.name,
                include_gm_only=include_gm_only,
            )
            continue
        if len(path) >= 2 and path[:2] == ["action", "attributes"]:
            if len(path) != 3:
                raise ValueError(
                    f"Action Attribute alias '{alias.name}' must reference "
                    "action.attributes.<attribute_id>."
                )
            _validate_runtime_numeric_attribute(
                state,
                action,
                path[2],
                subject_type="action",
                alias_name=alias.name,
                include_gm_only=include_gm_only,
            )
            continue
        if path[:2] == ["action", "resolved"]:
            if not (
                len(path) == 5
                and path[:3] == ["action", "resolved", "proficiencies"]
                and path[4] == "modifier"
            ):
                raise ValueError(f"Action alias '{alias.name}' is not supported.")
            proficiency_id = path[3]
            resolved = _resolved_action_values(state, sheet, action)
            proficiency_values = resolved.get("proficiencies", {})
            if (
                not isinstance(proficiency_values, dict)
                or proficiency_id not in proficiency_values
            ):
                raise ValueError(
                    f"Action alias '{alias.name}' requires attached proficiency "
                    f"'{proficiency_id}' and a matching character proficiency."
                )
            continue
        if path and path[0] == "source_item":
            if source_item is None:
                raise ValueError(
                    f"Source-item alias '{alias.name}' requires an explicit eligible "
                    "source item relationship."
                )
            if len(path) >= 2 and path[:2] == ["source_item", "attributes"]:
                if len(path) != 3:
                    raise ValueError(
                        f"Source-item Attribute alias '{alias.name}' must reference "
                        "source_item.attributes.<attribute_id>."
                    )
                _validate_runtime_numeric_attribute(
                    state,
                    source_item,
                    path[2],
                    subject_type="item",
                    alias_name=alias.name,
                    include_gm_only=include_gm_only,
                )
            elif path[:2] == ["source_item", "resolved"]:
                supported_paths = (["source_item", "resolved", "governing_stat"],)
                if path not in supported_paths:
                    raise ValueError(
                        f"Source-item alias '{alias.name}' is not supported."
                    )
                resolved_key = path[2]
                if resolved_key not in _resolved_source_item_values(
                    state, sheet, source_item
                ):
                    raise ValueError(
                        f"Source-item alias '{alias.name}' requires a weapon with a "
                        f"valid {resolved_key.replace('_', ' ')} Attribute relationship."
                    )


def _validate_runtime_numeric_attribute(
    state: State,
    subject: Sheet | InstancedSheet | Action | Item,
    attribute_id: str,
    *,
    subject_type: Literal["sheet", "action", "item"],
    alias_name: str,
    include_gm_only: bool,
) -> None:
    definition = state.attributes.get(attribute_id)
    if (
        definition is None
        or definition.value_type != "number"
        or subject_type not in definition.subject_types
    ):
        raise ValueError(
            f"Formula alias '{alias_name}' does not reference a numeric "
            f"{subject_type} Attribute."
        )
    if not include_gm_only and definition.visibility != "public":
        raise ValueError(
            f"Formula alias '{alias_name}' references inaccessible Attribute "
            f"'{attribute_id}'."
        )
    bridge = subject.attributes.get(attribute_id)
    if bridge is None or bridge.attribute_id != attribute_id:
        raise ValueError(
            f"Formula alias '{alias_name}' references Attribute '{attribute_id}', but it is "
            f"not attached to the current {subject_type}."
        )
    if bridge.evaluation_error is not None:
        raise ValueError(
            f"Formula alias '{alias_name}' references invalid Attribute '{attribute_id}': "
            f"{bridge.evaluation_error}"
        )
    if _valid_numeric_attribute_value(bridge) is None:
        raise ValueError(
            f"Formula alias '{alias_name}' references Attribute '{attribute_id}', but its "
            "evaluated value is not numeric."
        )


def _formula_execution_context(
    formula: Formula,
    *,
    action_id: str,
    step_id: str,
    formula_id: str | None = None,
    source_item_relationship_id: str | None = None,
    semantic_tags: tuple[str, ...] = (),
) -> FormulaExecutionContext:
    return FormulaExecutionContext.for_formula(
        formula,
        action_id=action_id,
        step_id=step_id,
        formula_id=formula_id,
        source_item_relationship_id=source_item_relationship_id,
        semantic_tags=semantic_tags,
    )


def _resolve_formula_value(
    state: State,
    value: FormulaValueSource,
) -> tuple[Formula, str | None]:
    if isinstance(value, Formula):
        return value, None
    definition = state.formulas.get(value.formula_id)
    if definition is None:
        raise ValueError(f"Formula '{value.formula_id}' does not exist.")
    return definition.formula, value.formula_id


def _matching_formula_effects(
    state: State,
    actor: RuntimeActor,
    context: FormulaExecutionContext,
) -> tuple[EvaluationTimeEffect, ...]:
    return augmentation_service.matching_evaluation_effects(
        state,
        sheet_id=actor.sheet_id,
        instance_id=actor.actor_id if actor.instance is not None else None,
        context=context,
    )


def _validate_matching_formula_effects(
    *,
    state: State,
    formula_root: RuntimeFormulaContext,
    modifiers: tuple[EvaluationTimeEffect, ...],
) -> None:
    for modifier in modifiers:
        if modifier.type != "evaluation_formula_modifier":
            continue
        formula_root.validate_formula(state, modifier.value)


def _evaluate_action_formula(
    *,
    state: State,
    actor: RuntimeActor,
    formula_root: RuntimeFormulaContext,
    formula: FormulaValueSource,
    action_id: str,
    step_id: str,
    source_item_relationship_id: str | None = None,
    semantic_tags: tuple[str, ...] = (),
) -> float | int:
    resolved_formula, formula_id = _resolve_formula_value(state, formula)
    formula_root.validate_formula(state, resolved_formula)
    context = _formula_execution_context(
        resolved_formula,
        action_id=action_id,
        step_id=step_id,
        formula_id=formula_id,
        source_item_relationship_id=source_item_relationship_id,
        semantic_tags=semantic_tags,
    )
    modifiers = () if getattr(formula_root, "prepared_cast", False) else _matching_formula_effects(state, getattr(formula_root, "formula_actor", actor), context)
    _validate_matching_formula_effects(
        state=state,
        formula_root=formula_root,
        modifiers=modifiers,
    )
    return evaluate_numeric_formula(
        formula_root,
        resolved_formula,
        execution_context=context,
        modifiers=modifiers,
    )


def _scale_sigil_value(formula_root: RuntimeFormulaContext, step_id: str, value: float | int) -> float | int:
    multiplier = getattr(formula_root, "power_multipliers", {}).get(step_id)
    if multiplier is None:
        return value
    result = value * multiplier
    if not isfinite(result):
        raise ValueError("Scaled sigil power must be finite.")
    return floor(result)


def _resolve_action_numeric_value(
    *,
    state: State,
    actor: RuntimeActor,
    formula_root: RuntimeFormulaContext,
    value: NumericValueSource,
    action_id: str,
    step_id: str,
    action_values: dict[str, float | int],
    semantic_tags: tuple[str, ...] = (),
    scale_power: bool = True,
) -> float | int:
    if isinstance(value, CalculatedValueReference):
        if value.variable_id not in action_values:
            raise ValueError(
                f"Calculated value '{value.variable_id}' is not available in step "
                f"'{step_id}'."
            )
        result = action_values[value.variable_id]
        return _scale_sigil_value(formula_root, step_id, result) if scale_power else result
    result = _evaluate_action_formula(
        state=state,
        actor=actor,
        formula_root=formula_root,
        formula=value,
        action_id=action_id,
        step_id=step_id,
        source_item_relationship_id=formula_root.source_item_relationship_id,
        semantic_tags=semantic_tags,
    )
    return _scale_sigil_value(formula_root, step_id, result) if scale_power else result


def resolve_runtime_actor(sheet_id: str, state: State | None = None) -> RuntimeActor:
    current_state = _state() if state is None else state
    sheet = current_state.sheets.get(sheet_id)
    if sheet is not None:
        return RuntimeActor(actor_id=sheet_id, sheet_id=sheet_id, sheet=sheet)

    instance = current_state.instanced_sheets.get(sheet_id)
    if instance is None:
        raise ValueError(f"Sheet or instance '{sheet_id}' does not exist.")

    parent_sheet = current_state.sheets.get(instance.parent_id)
    if parent_sheet is None:
        raise ValueError(
            f"Instance '{sheet_id}' references missing parent sheet '{instance.parent_id}'."
        )
    return RuntimeActor(
        actor_id=sheet_id,
        sheet_id=instance.parent_id,
        sheet=parent_sheet,
        instance=instance,
    )


def _resolve_value_container(root: Any, path: list[str]) -> tuple[Any, str]:
    if not path:
        raise ValueError("Mutation path must not be empty.")

    current = root
    for idx, branch in enumerate(path[:-1]):
        if isinstance(current, dict):
            if branch not in current:
                raise ValueError(
                    f"Mutation branch '{branch}' which is idx {idx} does not exist."
                )
            current = current[branch]
            continue

        current = getattr(current, branch, None)
        if current is None:
            raise ValueError(
                f"Mutation branch '{branch}' which is idx {idx} does not exist."
            )

    return current, path[-1]


def _apply_set_value(
    root: dict[str, Any],
    path: list[str],
    value: float | int,
) -> None:
    container, leaf = _resolve_value_container(root, path)
    if isinstance(container, dict):
        container[leaf] = value
        return
    if not hasattr(container, leaf):
        raise ValueError(f"Mutation branch '{leaf}' does not exist.")
    setattr(container, leaf, value)


def _resolve_item_action_source(
    sheet: Sheet | InstancedSheet,
    action_id: str,
    *,
    sheet_id: str,
    state: State,
    relationship_id: str,
) -> tuple[str, ItemActionGrant, Item]:
    inventory = sheet.items
    matches = [
        (bridge_key, bridge)
        for bridge_key, bridge in inventory.items()
        if bridge_key == relationship_id or bridge.relationship_id == relationship_id
    ]
    if not matches:
        raise ValueError(
            f"Sheet item bridge '{relationship_id}' does not exist on sheet "
            f"'{sheet_id}'."
        )
    if len(matches) > 1:
        raise ValueError(
            f"Sheet item relationship '{relationship_id}' is ambiguous on sheet "
            f"'{sheet_id}'."
        )

    bridge_key, bridge = matches[0]
    item = state.items.get(bridge.item_id)
    if item is None:
        raise ValueError(f"Item '{bridge.item_id}' does not exist.")
    if item.interaction_type == "inventory_only":
        raise ValueError(f"Item '{item.name}' does not provide usable actions.")
    grant = next(
        (grant for grant in item.action_grants if grant.action_id == action_id),
        None,
    )
    if grant is None:
        raise ValueError(
            f"Item '{item.id}' does not grant action '{action_id}'."
        )
    if grant.availability == "equipped" and item.interaction_type != "equippable":
        raise ValueError(f"Item '{item.name}' cannot provide equipped actions.")
    if bridge.count <= 0:
        raise ValueError(f"Item '{item.name}' has no remaining quantity.")
    if grant.availability == "equipped" and not bridge.equipped:
        raise ValueError(
            f"Item '{item.name}' must be equipped to use action '{action_id}'."
        )
    if grant.consume_quantity > bridge.count:
        raise ValueError(
            f"Item '{item.name}' requires {grant.consume_quantity} quantity to use "
            f"action '{action_id}', but only {bridge.count} remains."
        )
    return bridge_key, grant, item


def _formula_requires_source_item(formula: Formula) -> bool:
    return any(
        bool(alias.path) and alias.path[0] == "source_item"
        for alias in formula.aliases or []
    )


def _formula_value_requires_source_item(
    value: FormulaValueSource | NumericValueSource | None,
    state: State,
) -> bool:
    if isinstance(value, Formula):
        return _formula_requires_source_item(value)
    if isinstance(value, FormulaReference):
        definition = state.formulas.get(value.formula_id)
        return (
            definition is not None
            and _formula_requires_source_item(definition.formula)
        )
    return False


def _action_requires_source_item(action: Action, state: State) -> bool:
    for step in action.steps:
        values: list[FormulaValueSource | NumericValueSource | None] = []
        if isinstance(step, SendMessageStep):
            values.append(step.message)
        elif isinstance(step, SendRollStep):
            values.extend(roll.value for roll in step.rolls)
        elif isinstance(step, CalculateValueStep):
            values.append(step.value)
        elif isinstance(step, SetValueStep):
            values.extend((step.value, step.min_value, step.max_value))
        elif isinstance(
            step,
            (
                IncrementValueStep,
                DecrementValueStep,
                ResolveDamageStep,
                GainProficiencyUseStep,
            ),
        ):
            values.append(step.amount)
            if isinstance(step, IncrementValueStep | DecrementValueStep):
                values.extend((step.min_value, step.max_value))
        if any(_formula_value_requires_source_item(value, state) for value in values):
            return True
    return False


def _resolve_action(
    sheet: Sheet | InstancedSheet,
    action_id: str,
    *,
    sheet_id: str,
    actor_role: SessionRole,
    source_item_relationship_id: str | None = None,
    state: State | None = None,
) -> ResolvedAction:
    if action_id.startswith("sigil_result_"):
        raise ValueError("Activate this Action through its charged inscription.")
    current_state = _state() if state is None else state
    action = current_state.actions.get(action_id)
    if action is None:
        raise ValueError(f"Action '{action_id}' does not exist.")

    if source_item_relationship_id is not None:
        bridge_key, grant, item = _resolve_item_action_source(
            sheet,
            action_id,
            sheet_id=sheet_id,
            state=current_state,
            relationship_id=source_item_relationship_id,
        )
        return ResolvedAction(
            action=action,
            source_item_bridge_key=bridge_key,
            source_item_grant=grant,
            source_item=item,
        )

    source_item_required = _action_requires_source_item(action, current_state)

    if not source_item_required:
        if actor_role == "dm":
            return ResolvedAction(action=action)

        if any(bridge.entry_id == action_id for bridge in sheet.actions.values()):
            return ResolvedAction(action=action)

    eligible_sources: list[tuple[str, ItemActionGrant, Item]] = []
    inventory = sheet.items
    for bridge_key in inventory:
        try:
            eligible_sources.append(
                _resolve_item_action_source(
                    sheet,
                    action_id,
                    sheet_id=sheet_id,
                    state=current_state,
                    relationship_id=bridge_key,
                )
            )
        except ValueError:
            continue

    if len(eligible_sources) == 1:
        bridge_key, grant, item = eligible_sources[0]
        return ResolvedAction(
            action=action,
            source_item_bridge_key=bridge_key,
            source_item_grant=grant,
            source_item=item,
        )
    if len(eligible_sources) > 1:
        raise ValueError(
            f"Multiple items grant action '{action_id}'; provide a source item "
            "relationship ID."
        )

    if source_item_required:
        raise ValueError(
            f"Action '{action_id}' requires an explicit eligible source item "
            "relationship."
        )

    raise ValueError(
        f"Sheet '{sheet_id}' does not reference action '{action_id}'."
    )


def _validate_caster_target(target: str) -> None:
    if target != "caster":
        raise ValueError(f"Unsupported runtime action target '{target}'.")


def _validate_action_roll_mode(action: Action, roll_mode: str) -> None:
    allowed_modes = {
        "none": {"normal"},
        "check": {"normal", "advantage", "disadvantage"},
        "damage": {"normal", "critical"},
    }[action.roll_mode_kind]
    if roll_mode not in allowed_modes:
        allowed = ", ".join(sorted(allowed_modes))
        raise ValueError(
            f"Action '{action.id}' uses '{action.roll_mode_kind}' roll modes and "
            f"does not allow '{roll_mode}'. Allowed modes: {allowed}."
        )


def _positive_int_amount(amount: float | int, *, label: str) -> int:
    if amount <= 0:
        raise ValueError(f"{label} must be greater than 0.")
    if not isinstance(amount, int):
        raise ValueError(f"{label} must be a whole number.")
    return amount


def _proficiency_bridge_key(actor: RuntimeActor, proficiency_id: str) -> str:
    proficiencies = (
        actor.instance.proficiencies
        if actor.instance is not None
        else actor.sheet.proficiencies
    )
    for bridge_key, bridge in proficiencies.items():
        if (
            bridge_key == proficiency_id
            or bridge.prof_id == proficiency_id
            or bridge.relationship_id == proficiency_id
        ):
            return bridge_key
    raise ValueError(
        f"Sheet '{actor.sheet.id}' does not reference proficiency '{proficiency_id}'."
    )


def _action_proficiency_relationship_id(
    actor: RuntimeActor,
    proficiency_id: str,
) -> str:
    proficiencies = (
        actor.instance.proficiencies
        if actor.instance is not None
        else actor.sheet.proficiencies
    )
    base = f"action_proficiency_{proficiency_id}"
    existing = proficiencies.get(base)
    if existing is None or existing.prof_id == proficiency_id:
        return base

    suffix = 2
    while True:
        candidate = f"{base}_{suffix}"
        existing = proficiencies.get(candidate)
        if existing is None or existing.prof_id == proficiency_id:
            return candidate
        suffix += 1


def _add_missing_action_proficiency_mutations(
    state: State,
    actor: RuntimeActor,
    action: Action,
) -> list[PatchOp]:
    ops: list[PatchOp] = []

    proficiencies = (
        actor.instance.proficiencies
        if actor.instance is not None
        else actor.sheet.proficiencies
    )
    for binding in action.proficiencies:
        if not binding.gain_on_use:
            continue
        proficiency_id = binding.proficiency_id
        definition = state.proficiencies.get(proficiency_id)
        if definition is None:
            raise ValueError(f"Proficiency '{proficiency_id}' does not exist.")
        if any(bridge.prof_id == proficiency_id for bridge in proficiencies.values()):
            continue
        growth_rate = definition.default_growth_rate
        if (
            isinstance(growth_rate, bool)
            or not isinstance(growth_rate, int | float)
            or not isfinite(growth_rate)
            or growth_rate < 0
        ):
            raise ValueError(
                f"Proficiency '{proficiency_id}' has an invalid default growth rate."
            )
        relationship_id = _action_proficiency_relationship_id(actor, proficiency_id)
        bridge = ProficiencyBridge(
            relationship_id=relationship_id,
            prof_id=proficiency_id,
            use_count=0,
            growth_rate=float(growth_rate),
            growth_points=0.0,
        )
        path = state_sync_service.join_path(
            actor.mutation_root,
            actor.actor_id,
            "proficiencies",
            relationship_id,
        )
        ops.append(state_sync_service.add_mutation(state, path, bridge))
    return ops


def gain_explicit_proficiency(state: State, current_actor: RuntimeActor, proficiency_id: str,
                              amount: int) -> tuple[list[PatchOp], str, float]:
    ops: list[PatchOp] = []
    bridge_key = _proficiency_bridge_key(
        current_actor,
        proficiency_id,
    )
    bridge = current_actor.active_sheet.proficiencies[bridge_key]
    growth_points = growth_points_after_uses(
        state,
        sheet_id=current_actor.sheet_id,
        instance_id=(
            current_actor.actor_id
            if current_actor.instance is not None
            else None
        ),
        bridge=bridge,
        quantity=amount,
    )
    use_count_path = state_sync_service.join_path(
        current_actor.mutation_root,
        current_actor.actor_id,
        "proficiencies",
        bridge_key,
        "use_count",
    )
    ops.append(
        state_sync_service.increment_mutation(
            state, use_count_path, amount
        )
    )
    ops.append(
        state_sync_service.set_mutation(
            state,
            state_sync_service.join_path(
                current_actor.mutation_root,
                current_actor.actor_id,
                "proficiencies",
                bridge_key,
                "growth_points",
            ),
            growth_points,
        )
    )
    return ops, bridge_key, growth_points


def _gain_action_proficiency_use_mutations(
    state: State,
    actor: RuntimeActor,
    action: Action,
) -> list[tuple[list[PatchOp], str, float]]:
    mutations: list[tuple[list[PatchOp], str, float]] = []
    for binding in action.proficiencies:
        if not binding.gain_on_use:
            continue
        bridge_key = _proficiency_bridge_key(actor, binding.proficiency_id)
        bridge = actor.active_sheet.proficiencies[bridge_key]
        growth_points = growth_points_after_uses(
            state,
            sheet_id=actor.sheet_id,
            instance_id=actor.actor_id if actor.instance is not None else None,
            bridge=bridge,
            quantity=1,
        )
        use_count_path = state_sync_service.join_path(
            actor.mutation_root,
            actor.actor_id,
            "proficiencies",
            bridge_key,
            "use_count",
        )
        mutations.append(
            (
                [
                    state_sync_service.increment_mutation(state, use_count_path, 1),
                    state_sync_service.set_mutation(
                        state,
                        state_sync_service.join_path(
                            actor.mutation_root,
                            actor.actor_id,
                            "proficiencies",
                            bridge_key,
                            "growth_points",
                        ),
                        growth_points,
                    ),
                ],
                bridge_key,
                growth_points,
            )
        )
    return mutations


def _required_instance_id(actor: RuntimeActor, step_type: str) -> str:
    if actor.instance is None:
        raise ValueError(f"{step_type} steps require an instanced sheet.")
    return actor.actor_id


def _augmentation_mutation_summary(
    augmentation_id: str,
    operation: str,
    result_operation: str,
    reason: str | None,
) -> str:
    summary = f"augmentations.{augmentation_id} {operation}:{result_operation}"
    if reason is not None:
        summary += f":{reason}"
    return summary


def _condition_mutation_summary(
    condition_id: str,
    operation: str,
    result_operation: str,
    reason: str | None,
) -> str:
    summary = f"conditions.{condition_id} {operation}:{result_operation}"
    if reason is not None:
        summary += f":{reason}"
    return summary


def _numeric_path_value(root: Any, path: list[str], state_path: str) -> float | int:
    container, leaf = _resolve_value_container(root, path)
    if isinstance(container, dict):
        if leaf not in container:
            raise ValueError(f"State path {state_path} does not exist.")
        current_value = container[leaf]
    elif hasattr(container, leaf):
        current_value = getattr(container, leaf)
    else:
        raise ValueError(f"State path {state_path} does not exist.")

    if not isinstance(current_value, int | float):
        raise ValueError(f"State path {state_path} is not numeric.")
    return current_value


def _target_root(actor: RuntimeActor) -> Sheet | InstancedSheet:
    if actor.instance is None:
        return actor.sheet
    return actor.instance


def effective_damage_resistance(
    actor: RuntimeActor,
    damage_type: DamageType,
) -> float:
    category = damage_type_category(damage_type)
    resistance_key = damage_type_resistance_key(damage_type)
    source = actor.instance.resistances if actor.instance is not None else actor.sheet.resistances
    resistance = (
        source.resistance
        + getattr(source, category)
        + getattr(source, resistance_key)
    )
    return max(0.0, min(resistance, 1.0))


def synchronize_resource_bounds_mutation(state: State) -> list[PatchOp]:
    ops: list[PatchOp] = []
    for instance_id, instance in sorted(state.instanced_sheets.items()):
        if instance.stats is None:
            continue
        maxima = evaluate_resource_maxima(instance)
        for resource in ("health", "mana"):
            path = state_sync_service.join_path(
                "instanced_sheets",
                instance_id,
                resource,
            )
            if path in state.direct_effect_projections:
                continue
            current = getattr(instance, resource)
            bounded = max(0, min(current, maxima[resource]))
            if resource == "mana":
                bounded = int(bounded)
            else:
                bounded = normalize_numeric_result(bounded)
            if current != bounded:
                ops.append(state_sync_service.set_mutation(state, path, bounded))
        reaction_limit = evaluate_reaction_limit(instance)
        reaction_path = state_sync_service.join_path(
            "instanced_sheets", instance_id, "reactions"
        )
        bounded_reactions = min(_normalize_reactions(instance.reactions), reaction_limit)
        if instance.reactions != bounded_reactions:
            ops.append(
                state_sync_service.set_mutation(state, reaction_path, bounded_reactions)
            )
    return ops


def _normalize_reactions(value: float | int) -> float:
    try:
        normalized = Decimal(str(value)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(
            "Action/reaction points must be a finite number with at most two decimal places."
        ) from exc
    if not isfinite(float(normalized)) or normalized < 0:
        raise ValueError("Action/reaction points must be finite and nonnegative.")
    return float(normalized)


def evaluate_reaction_limit(instance: InstancedSheet) -> float:
    bridge = instance.attributes.get("amount_of_reactions")
    raw = bridge.evaluated_value if bridge is not None else 0
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return 0.0
    return _normalize_reactions(max(0, raw))


def _adjust_action_points_mutation(
    state: State, instance_id: str, delta: int
) -> PatchOp:
    instance = state.instanced_sheets.get(instance_id)
    if instance is None:
        raise ValueError(f"Instance '{instance_id}' does not exist.")
    current = _normalize_reactions(instance.reactions)
    raw_next_value = current + delta
    if raw_next_value < 0:
        raise ValueError(
            "Cannot consume more action/reaction points than are currently available."
        )
    next_value = _normalize_reactions(raw_next_value)
    if next_value > evaluate_reaction_limit(instance):
        raise ValueError(
            "Cannot restore action/reaction points above the current maximum."
        )
    path = state_sync_service.join_path("instanced_sheets", instance_id, "reactions")
    return state_sync_service.set_mutation(state, path, next_value)


async def adjust_instanced_sheet_reactions(
    request: AdjustInstancedSheetReactions,
) -> None:
    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        return None, [_adjust_action_points_mutation(state, request.instance_id, request.delta)]

    await state_sync_service.apply_mutation(mutation, request_id=request.request_id)


async def reset_instanced_sheet_reactions(
    request: ResetInstancedSheetReactions,
) -> None:
    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        instance = state.instanced_sheets.get(request.instance_id)
        if instance is None:
            raise ValueError(f"Instance '{request.instance_id}' does not exist.")
        path = state_sync_service.join_path("instanced_sheets", request.instance_id, "reactions")
        return None, [state_sync_service.set_mutation(state, path, evaluate_reaction_limit(instance))]

    await state_sync_service.apply_mutation(mutation, request_id=request.request_id)


async def reset_instanced_sheet_damage_tracker(
    request: ResetInstancedSheetDamageTracker,
) -> None:
    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        instance = state.instanced_sheets.get(request.instance_id)
        if instance is None:
            raise ValueError(f"Instance '{request.instance_id}' does not exist.")
        if instance.damage_taken_by_type[request.damage_type] == 0:
            return None, []
        path = state_sync_service.join_path(
            "instanced_sheets",
            request.instance_id,
            "damage_taken_by_type",
            request.damage_type,
        )
        return None, [state_sync_service.set_mutation(state, path, 0)]

    await state_sync_service.apply_mutation(mutation, request_id=request.request_id)


def calculate_damage_taken(
    *,
    actor: RuntimeActor,
    damage_type: DamageType,
    raw_damage: float | int,
) -> int:
    if raw_damage < 0:
        raise ValueError("Damage amount must be greater than or equal to 0.")
    resistance = effective_damage_resistance(actor, damage_type)
    damage_taken = raw_damage - (raw_damage * resistance)
    return floor(max(0, damage_taken))


def _increment_damage_tracker_mutation(
    state: State,
    *,
    instance_id: str,
    damage_type: DamageType,
    damage_taken: int,
) -> PatchOp | None:
    if damage_taken <= 0:
        return None
    path = state_sync_service.join_path(
        "instanced_sheets",
        instance_id,
        "damage_taken_by_type",
        damage_type,
    )
    return state_sync_service.increment_mutation(state, path, damage_taken)


def _resolve_damage_amount(
    *,
    actor: RuntimeActor,
    damage_type: DamageType,
    raw_damage: float | int,
) -> int:
    return calculate_damage_taken(
        actor=actor,
        damage_type=damage_type,
        raw_damage=raw_damage,
    )


async def set_instanced_sheet_item_equipped(
    request: SetInstancedSheetItemEquipped,
) -> None:
    def mutation(state: State) -> tuple[None, list]:
        instance = state.instanced_sheets.get(request.instance_id)
        if instance is None:
            raise ValueError(f"Instance '{request.instance_id}' does not exist.")
        bridge = instance.items.get(request.relationship_id)
        if bridge is None:
            raise ValueError(
                f"Instance item bridge '{request.relationship_id}' does not exist."
            )
        item = state.items.get(bridge.item_id)
        if item is None:
            raise ValueError(f"Item '{bridge.item_id}' does not exist.")
        if item.interaction_type != "equippable":
            raise ValueError(f"Item '{item.name}' cannot be equipped.")
        if request.equipped and bridge.count <= 0:
            raise ValueError(f"Item '{item.name}' has no remaining quantity.")
        if request.equipped and bridge.parent_container_id is not None:
            raise ValueError(
                f"Move item '{item.name}' to the root inventory before equipping it."
            )
        if bridge.equipped == request.equipped:
            return None, []

        path = state_sync_service.join_path(
            "instanced_sheets",
            request.instance_id,
            "items",
            request.relationship_id,
            "equipped",
        )
        op = state_sync_service.set_mutation(state, path, request.equipped)
        return None, [op]

    await state_sync_service.apply_mutation(mutation, request_id=request.request_id)


async def apply_instanced_sheet_damage(
    request: ApplyInstancedSheetDamage,
) -> None:
    def mutation(state: State) -> tuple[None, list]:
        actor = resolve_runtime_actor(request.instance_id, state)
        _required_instance_id(actor, "Apply damage")
        path = state_sync_service.join_path(
            "instanced_sheets",
            request.instance_id,
            "health",
        )
        damage_taken = calculate_damage_taken(
            actor=actor,
            damage_type=request.damage_type,
            raw_damage=request.amount,
        )
        current_health = _numeric_path_value(actor.instance, ["health"], path)
        next_health = normalize_numeric_result(max(0, current_health - damage_taken))
        ops = [state_sync_service.set_mutation(state, path, next_health)]
        tracker_op = _increment_damage_tracker_mutation(
            state,
            instance_id=request.instance_id,
            damage_type=request.damage_type,
            damage_taken=damage_taken,
        )
        if tracker_op is not None:
            ops.append(tracker_op)
        return None, ops

    await state_sync_service.apply_mutation(mutation, request_id=request.request_id)


def _bounded_numeric_result(
    value: float | int,
    *,
    min_value: NumericValueSource | None,
    max_value: NumericValueSource | None,
    evaluate_bound: Callable[[NumericValueSource], float | int],
    on_min_violation: str,
    on_max_violation: str,
    state_path: str,
) -> float | int:
    result = value
    if min_value is not None:
        minimum = evaluate_bound(min_value)
        if result < minimum:
            if on_min_violation == "reject":
                raise ValueError(
                    f"State path {state_path} would be below minimum {minimum}."
                )
            result = minimum

    if max_value is not None:
        maximum = evaluate_bound(max_value)
        if result > maximum:
            if on_max_violation == "reject":
                raise ValueError(
                    f"State path {state_path} would be above maximum {maximum}."
                )
            result = maximum

    return normalize_numeric_result(result)


def _has_bounds(step: SetValueStep | IncrementValueStep | DecrementValueStep) -> bool:
    return step.min_value is not None or step.max_value is not None


def _resolve_allowed_runtime_actor(
    request: PerformAction,
    *,
    actor_role: SessionRole,
    assigned_instance_id: str | None = None,
) -> RuntimeActor:
    if request.target_sheet_id is not None:
        raise ValueError(
            "Target sheet execution is not supported for MVP; "
            "actions can only affect the acting sheet or instance."
        )

    actor = resolve_runtime_actor(request.sheet_id)
    if actor.instance is None and actor_role != "dm":
        raise ValueError("Players can only execute actions against an instanced sheet.")
    if actor_role == "player":
        if assigned_instance_id is None:
            raise PermissionError(
                "Claim a sheet access code before editing a player sheet."
            )
        if actor.actor_id != assigned_instance_id:
            raise PermissionError("You can only edit your assigned sheet instance.")
    return actor


async def perform_action(
    request: PerformAction,
    *,
    actor_role: SessionRole = "player",
    assigned_instance_id: str | None = None,
    sigil_request: ActivateSigil | None = None,
) -> ActionExecuted:
    actor = _resolve_allowed_runtime_actor(
        request,
        actor_role=actor_role,
        assigned_instance_id=assigned_instance_id,
    )
    if sigil_request is not None:
        from backend.features.sigils.service import activation_binding
        _, _, resolution, _, _ = activation_binding(_state(), sigil_request, actor_role, assigned_instance_id)
    else:
        resolution = _resolve_action(
            actor.active_sheet,
            request.action_id,
            sheet_id=actor.actor_id,
            actor_role=actor_role,
            source_item_relationship_id=request.source_item_relationship_id,
        )
    action = resolution.action
    _validate_action_roll_mode(action, request.roll_mode)
    steps = action.steps

    bridge_binding: chat_service.Roll20BridgeBinding | None = None
    if any(isinstance(step, SendMessageStep | SendRollStep) for step in steps):
        bridge_binding = chat_service.binding_for_actor(
            actor_role=actor_role,
            assigned_instance_id=assigned_instance_id,
        )
        if not await chat_service.roll20_chat_bridge.is_connected(
            bridge_binding.key
        ):
            raise ValueError(
                "Roll20 chat bridge is not connected for this user."
            )

    def mutation(
        state: State,
    ) -> tuple[tuple[list[str], list[ActionHistoryText], bool], list[Any]]:
        ops: list[Any] = augmentation_service.synchronize_equipment_augmentations_mutation(
            state
        )
        current_actor = resolve_runtime_actor(request.sheet_id, state=state)
        group = []
        power = {}
        modes = {}
        formula_actor = current_actor
        if sigil_request is not None:
            from backend.features.sigils.service import activation_binding
            current_sigil, group, current_resolution, power, modes = activation_binding(
                state, sigil_request, actor_role, assigned_instance_id)
        else:
            current_resolution = _resolve_action(
                current_actor.active_sheet,
                request.action_id,
                sheet_id=current_actor.actor_id,
                actor_role=actor_role,
                source_item_relationship_id=request.source_item_relationship_id,
                state=state,
            )
        current_action = current_resolution.action
        _validate_action_roll_mode(current_action, request.roll_mode)
        current_steps = current_action.steps
        ops.extend(
            _add_missing_action_proficiency_mutations(
                state, current_actor, current_action
            )
        )
        action_values: dict[str, float | int] = {}
        formula_root = RuntimeFormulaContext(
            formula_actor.sheet,
            formula_actor.instance,
            current_action,
            current_resolution.source_item,
            current_resolution.source_item_bridge_key,
            state,
            action_values,
            include_gm_only=actor_role == "dm",
        )

        formula_root.formula_actor = formula_actor
        formula_root.power_multipliers = power
        formula_root.prepared_cast = bool(group)
        applied_mutations: list[str] = []
        if group:
            ops.append(_adjust_action_points_mutation(state, current_actor.actor_id, -1))
            applied_mutations.append("reactions-=1")
        emitted_messages: list[ActionHistoryText] = []
        roll_mode_requires_transform = False
        roll_mode_applied = False
        unresolved_roll_mode = request.roll_mode

        for step in current_steps:
            if isinstance(step, AdjustActionPointsStep):
                instance_id = _required_instance_id(current_actor, "Action point")
                delta = -step.amount if step.operation == "consume" else step.amount
                ops.append(_adjust_action_points_mutation(state, instance_id, delta))
                applied_mutations.append(f"reactions{'+=' if delta > 0 else '-='}{step.amount}")
                continue
            if isinstance(step, SendRollStep):
                expressions: list[str] = []
                step_mode_applied = False
                step_mode_label: str | None = None
                for roll_index, roll in enumerate(step.rolls):
                    roll_formula, formula_id = _resolve_formula_value(state, roll.value)
                    execution_context = _formula_execution_context(
                        roll_formula,
                        action_id=current_action.id,
                        step_id=step.step_id,
                        formula_id=formula_id,
                        source_item_relationship_id=current_resolution.source_item_bridge_key,
                    )
                    modifiers = () if group else _matching_formula_effects(state, formula_actor, execution_context)
                    formula_root.validate_formula(state, roll_formula)
                    _validate_matching_formula_effects(
                        state=state,
                        formula_root=formula_root,
                        modifiers=modifiers,
                    )
                    expression = compose_roll20_expression(
                        formula_root,
                        roll_formula,
                        execution_context=execution_context,
                        modifiers=modifiers,
                    )
                    effective_roll_mode = (
                        resolve_roll_mode(
                            request.roll_mode,
                            execution_context=execution_context,
                            modifiers=modifiers,
                        )
                        if current_action.roll_mode_kind == "check"
                        else request.roll_mode
                    )
                    if effective_roll_mode == "normal":
                        effective_roll_mode = modes.get(step.step_id, "normal")
                    if effective_roll_mode != "normal":
                        roll_mode_requires_transform = True
                        unresolved_roll_mode = effective_roll_mode
                    expression, mode_applied = _roll20_roll_expression(
                        expression, effective_roll_mode
                    )
                    if mode_applied and step_mode_label is None:
                        step_mode_label = {
                            "advantage": "Advantage",
                            "disadvantage": "Disadvantage",
                            "critical": "Critical",
                        }.get(effective_roll_mode)
                    step_mode_applied = step_mode_applied or mode_applied
                    scale_key = f"{step.step_id}:{roll_index}"
                    if scale_key in formula_root.power_multipliers:
                        expression = f"floor(({expression}) * {formula_root.power_multipliers[scale_key]})"
                    expressions.append(expression)
                message = _compose_roll20_template_roll(
                    step,
                    actor_name=current_actor.sheet.name,
                    expressions=expressions,
                    roll_mode_label=step_mode_label,
                )
                message = _apply_roll20_message_visibility(
                    message,
                    request.visibility,
                )
                roll_mode_applied = roll_mode_applied or step_mode_applied
                emitted_messages.append(
                    ActionHistoryText(
                        message,
                        visibility=(
                            "gm_only" if _is_roll20_gm_message(message) else "public"
                        ),
                    )
                )
                continue

            if isinstance(step, SendMessageStep):
                message_formula, formula_id = _resolve_formula_value(
                    state,
                    step.message,
                )
                execution_context = _formula_execution_context(
                    message_formula,
                    action_id=current_action.id,
                    step_id=step.step_id,
                    formula_id=formula_id,
                    source_item_relationship_id=(
                        current_resolution.source_item_bridge_key
                    ),
                )
                modifiers = () if group else _matching_formula_effects(
                    state,
                    formula_actor,
                    execution_context,
                )
                formula_root.validate_formula(state, message_formula)
                _validate_matching_formula_effects(
                    state=state,
                    formula_root=formula_root,
                    modifiers=modifiers,
                )
                message = compose_roll20_message(
                    formula_root,
                    message_formula,
                    execution_context=execution_context,
                    modifiers=modifiers,
                )
                effective_roll_mode = (
                    resolve_roll_mode(
                        request.roll_mode,
                        execution_context=execution_context,
                        modifiers=modifiers,
                    )
                    if current_action.roll_mode_kind == "check"
                    else request.roll_mode
                )
                if effective_roll_mode == "normal":
                    effective_roll_mode = modes.get(step.step_id, "normal")
                if effective_roll_mode != "normal":
                    roll_mode_requires_transform = True
                    unresolved_roll_mode = effective_roll_mode
                message, mode_applied = _apply_roll_mode_to_message(
                    message,
                    effective_roll_mode,
                )
                message = _format_roll20_inline_roll_message(message)
                if step.step_id in formula_root.power_multipliers:
                    multiplier = formula_root.power_multipliers[step.step_id]
                    message = re.sub(r"\[\[(.*?)\]\]", lambda match: f"[[floor(({match.group(1)}) * {multiplier})]]", message)
                message = _apply_roll20_message_visibility(
                    message,
                    request.visibility,
                )
                roll_mode_applied = roll_mode_applied or mode_applied
                emitted_messages.append(
                    ActionHistoryText(
                        message,
                        visibility=(
                            "gm_only" if _is_roll20_gm_message(message) else "public"
                        ),
                    )
                )
                continue

            if isinstance(step, CalculateValueStep):
                if step.variable_id in action_values:
                    raise ValueError(
                        f"Calculated value '{step.variable_id}' is already defined."
                    )
                action_values[step.variable_id] = _evaluate_action_formula(
                    state=state,
                    actor=current_actor,
                    formula_root=formula_root,
                    formula=step.value,
                    action_id=current_action.id,
                    step_id=step.step_id,
                    source_item_relationship_id=(
                        current_resolution.source_item_bridge_key
                    ),
                )
                continue

            if isinstance(step, SetValueStep):
                _validate_caster_target(step.target)
                result = _resolve_action_numeric_value(
                    state=state,
                    actor=current_actor,
                    formula_root=formula_root,
                    value=step.value,
                    action_id=current_action.id,
                    step_id=step.step_id,
                    action_values=action_values,
                )
                path = state_sync_service.join_path(
                    current_actor.mutation_root, current_actor.actor_id, *step.path
                )
                result = _bounded_numeric_result(
                    result,
                    min_value=step.min_value,
                    max_value=step.max_value,
                    evaluate_bound=lambda value: _resolve_action_numeric_value(
                        state=state,
                        actor=current_actor,
                        formula_root=formula_root,
                        value=value,
                        action_id=current_action.id,
                        step_id=step.step_id,
                        action_values=action_values,
                        scale_power=False,
                    ),
                    on_min_violation=step.on_min_violation,
                    on_max_violation=step.on_max_violation,
                    state_path=path,
                )
                op = state_sync_service.set_mutation(state, path, result)
                ops.append(op)
                applied_mutations.append(".".join(step.path) + f"={result}")
                continue

            if isinstance(step, IncrementValueStep):
                _validate_caster_target(step.target)
                amount = _resolve_action_numeric_value(
                    state=state,
                    actor=current_actor,
                    formula_root=formula_root,
                    value=step.amount,
                    action_id=current_action.id,
                    step_id=step.step_id,
                    action_values=action_values,
                )
                path = state_sync_service.join_path(
                    current_actor.mutation_root, current_actor.actor_id, *step.path
                )
                if _has_bounds(step):
                    current_value = _numeric_path_value(
                        _target_root(current_actor),
                        step.path,
                        path,
                    )
                    result = _bounded_numeric_result(
                        current_value + amount,
                        min_value=step.min_value,
                        max_value=step.max_value,
                        evaluate_bound=lambda value: _resolve_action_numeric_value(
                            state=state,
                            actor=current_actor,
                            formula_root=formula_root,
                            value=value,
                            action_id=current_action.id,
                            step_id=step.step_id,
                            action_values=action_values,
                            scale_power=False,
                        ),
                        on_min_violation=step.on_min_violation,
                        on_max_violation=step.on_max_violation,
                        state_path=path,
                    )
                    op = state_sync_service.set_mutation(state, path, result)
                    applied_mutations.append(".".join(step.path) + f"={result}")
                    ops.append(op)
                    continue

                op = state_sync_service.increment_mutation(state, path, amount)
                ops.append(op)
                applied_mutations.append(".".join(step.path) + f"+={amount}")
                continue

            if isinstance(step, DecrementValueStep):
                _validate_caster_target(step.target)
                amount = _resolve_action_numeric_value(
                    state=state,
                    actor=current_actor,
                    formula_root=formula_root,
                    value=step.amount,
                    action_id=current_action.id,
                    step_id=step.step_id,
                    action_values=action_values,
                )
                path = state_sync_service.join_path(
                    current_actor.mutation_root, current_actor.actor_id, *step.path
                )
                if _has_bounds(step):
                    current_value = _numeric_path_value(
                        _target_root(current_actor),
                        step.path,
                        path,
                    )
                    result = _bounded_numeric_result(
                        current_value - amount,
                        min_value=step.min_value,
                        max_value=step.max_value,
                        evaluate_bound=lambda value: _resolve_action_numeric_value(
                            state=state,
                            actor=current_actor,
                            formula_root=formula_root,
                            value=value,
                            action_id=current_action.id,
                            step_id=step.step_id,
                            action_values=action_values,
                            scale_power=False,
                        ),
                        on_min_violation=step.on_min_violation,
                        on_max_violation=step.on_max_violation,
                        state_path=path,
                    )
                    op = state_sync_service.set_mutation(state, path, result)
                    applied_mutations.append(".".join(step.path) + f"={result}")
                    ops.append(op)
                    continue

                op = state_sync_service.decrement_mutation(state, path, amount)
                ops.append(op)
                applied_mutations.append(".".join(step.path) + f"-={amount}")
                continue

            if isinstance(step, ResolveDamageStep):
                _validate_caster_target(step.target)
                _required_instance_id(current_actor, "Resolve damage")
                path = state_sync_service.join_path(
                    "instanced_sheets",
                    current_actor.actor_id,
                    "health",
                )
                current_health = _numeric_path_value(
                    _target_root(current_actor),
                    ["health"],
                    path,
                )
                damage_taken = _resolve_damage_amount(
                    actor=current_actor,
                    damage_type=step.damage_type,
                    raw_damage=_resolve_action_numeric_value(
                        state=state,
                        actor=current_actor,
                        formula_root=formula_root,
                        value=step.amount,
                        action_id=current_action.id,
                        step_id=step.step_id,
                        action_values=action_values,
                        semantic_tags=("damage", step.damage_type),
                    ),
                )
                result = normalize_numeric_result(
                    max(0, current_health - damage_taken)
                )
                op = state_sync_service.set_mutation(state, path, result)
                ops.append(op)
                tracker_op = _increment_damage_tracker_mutation(
                    state,
                    instance_id=current_actor.actor_id,
                    damage_type=step.damage_type,
                    damage_taken=damage_taken,
                )
                if tracker_op is not None:
                    ops.append(tracker_op)
                resistance = effective_damage_resistance(
                    current_actor,
                    step.damage_type,
                )
                applied_mutations.append(
                    f"health={result};damage={damage_taken};"
                    f"type={step.damage_type};resistance={resistance}"
                )
                continue

            if isinstance(step, GainProficiencyUseStep):
                _validate_caster_target(step.target)
                amount = _positive_int_amount(
                    _resolve_action_numeric_value(
                        state=state,
                        actor=current_actor,
                        formula_root=formula_root,
                        value=step.amount,
                        action_id=current_action.id,
                        step_id=step.step_id,
                        action_values=action_values,
                    ),
                    label="Proficiency use gain amount",
                )
                gain_ops, bridge_key, growth_points = gain_explicit_proficiency(
                    state, current_actor, step.proficiency_id, amount)
                ops.extend(gain_ops)
                applied_mutations.append(
                    f"proficiencies.{bridge_key}.use_count+={amount};"
                    f"growth_points={growth_points}"
                )
                continue

            if isinstance(step, ApplyAugmentationStep):
                _validate_caster_target(step.target)
                instance_id = _required_instance_id(
                    current_actor,
                    "Apply augmentation",
                )
                effect = state.standalone_effects.get(step.augmentation_id)
                if effect is None:
                    raise ValueError(
                        f"Standalone effect '{step.augmentation_id}' does not exist."
                    )
                if effect.target.root != "instance" or effect.scope != "instance":
                    raise ValueError(
                        "Action effect steps can only target the acting instance."
                    )
                if step.operation == "apply":
                    result, result_ops = (
                        augmentation_service.apply_standalone_effect_mutation(
                            state,
                            step.augmentation_id,
                            instance_id=instance_id,
                            action_id=current_action.id,
                            step_id=step.step_id,
                        )
                    )
                else:
                    result, result_ops = (
                        augmentation_service.remove_standalone_effect_mutation(
                            state,
                            step.augmentation_id,
                            instance_id=instance_id,
                        )
                    )
                ops.extend(result_ops)
                applied_mutations.append(
                    _augmentation_mutation_summary(
                        step.augmentation_id,
                        step.operation,
                        result.operation,
                        result.reason,
                    )
                )
                continue

            if isinstance(step, ApplyConditionPresetStep):
                _validate_caster_target(step.target)
                instance_id = _required_instance_id(
                    current_actor,
                    "Apply condition preset",
                )
                if step.operation == "apply":
                    result, result_ops = (
                        augmentation_service.apply_condition_preset_mutation(
                            state,
                            instance_id=instance_id,
                            condition_id=step.condition_id,
                            source=ConditionSource(
                                type="action",
                                id=current_action.id,
                                label=current_action.name,
                            ),
                            applied_by_role=actor_role,
                            applied_at_state_version=(
                                state_sync_service.current_version + 1
                            ),
                        )
                    )
                else:
                    result, result_ops = (
                        augmentation_service.remove_condition_preset_mutation(
                            state,
                            instance_id=instance_id,
                            condition_id=step.condition_id,
                        )
                    )
                ops.extend(result_ops)
                applied_mutations.append(
                    _condition_mutation_summary(
                        step.condition_id,
                        step.operation,
                        result.operation,
                        result.reason,
                    )
                )
                continue

            raise ValueError(
                f"Unsupported runtime action step '{step.__class__.__name__}'."
            )

        if roll_mode_requires_transform and not roll_mode_applied:
            if unresolved_roll_mode == "critical":
                raise ValueError(
                    "Critical mode requires an authored Roll20 damage expression."
                )
            raise ValueError(
                f"Roll mode '{unresolved_roll_mode}' requires an authored 1d100 "
                "Roll20 check expression."
            )

        for action_proficiency_ops, action_proficiency_bridge_key, growth_points in (
            _gain_action_proficiency_use_mutations(
                state, current_actor, current_action
            )
        ):
            ops.extend(action_proficiency_ops)
            applied_mutations.append(
                f"proficiencies.{action_proficiency_bridge_key}.use_count+=1;"
                f"growth_points={growth_points}"
            )

        if (
            current_resolution.source_item_grant is not None
            and current_resolution.source_item_bridge_key is not None
            and current_resolution.source_item_grant.consume_quantity > 0
        ):
            consume_quantity = current_resolution.source_item_grant.consume_quantity
            inventory_root = (
                "instanced_sheets" if current_actor.instance is not None else "sheets"
            )
            inventory_owner_id = (
                current_actor.actor_id
                if current_actor.instance is not None
                else current_actor.sheet_id
            )
            path = state_sync_service.join_path(
                inventory_root,
                inventory_owner_id,
                "items",
                current_resolution.source_item_bridge_key,
                "count",
            )
            op = state_sync_service.decrement_mutation(
                state,
                path,
                consume_quantity,
            )
            ops.append(op)
            applied_mutations.append(
                f"items.{current_resolution.source_item_bridge_key}.count"
                f"-={consume_quantity}"
            )
            current_inventory = (
                current_actor.instance.items
                if current_actor.instance is not None
                else current_actor.sheet.items
            )
            source_bridge = current_inventory[current_resolution.source_item_bridge_key]
            if source_bridge.count == 0 and source_bridge.equipped:
                equipped_path = state_sync_service.join_path(
                    inventory_root,
                    inventory_owner_id,
                    "items",
                    current_resolution.source_item_bridge_key,
                    "equipped",
                )
                ops.append(
                    state_sync_service.set_mutation(state, equipped_path, False)
                )
                applied_mutations.append(
                    f"items.{current_resolution.source_item_bridge_key}.equipped=false"
                )

        if group:
            from backend.features.sigils.service import sigil_op
            for circle in group:
                circle.charge = None
                applied_mutations.append(f"sigils.{current_sigil.id}.{circle.id}.discharged")
            current_sigil.revision += 1
            ops.append(sigil_op(state, current_sigil))
        return (applied_mutations, emitted_messages, bool(ops)), ops

    async def deliver_messages(
        result: tuple[list[str], list[ActionHistoryText], bool],
    ) -> None:
        _, messages, _ = result
        if not messages:
            return
        if bridge_binding is None:
            raise RuntimeError("Roll20 bridge binding was not resolved.")
        for message in messages:
            await chat_service.roll20_chat_bridge.send(
                Roll20ChatMessage(
                    message_id=str(uuid4()),
                    message=message.text,
                    request_id=request.request_id,
                ),
                binding_key=bridge_binding.key,
                await_delivery=True,
            )

    applied_mutations, emitted_messages, _ = (
        await state_sync_service.apply_mutation(
            mutation,
            request_id=request.request_id,
            before_commit=deliver_messages,
        )
    )

    def history_mutation(state: State) -> tuple[None, list[Any]]:
        entry_id = f"action_history_{uuid4()}"
        entry = ActionHistoryEntry(
            id=entry_id,
            request_id=request.request_id,
            action_id=action.id,
            action_name=action.name,
            actor_role=actor_role,
            actor_sheet_id=actor.sheet_id,
            actor_instance_id=(actor.actor_id if actor.instance is not None else None),
            target_sheet_id=request.target_sheet_id,
            created_at=datetime.now(timezone.utc).isoformat(),
            state_version=state_sync_service.current_version + 1,
            status="success",
            public_summary=f"{action.name} completed.",
            gm_summary=(
                f"{action.name} completed with {len(emitted_messages)} message(s) "
                f"and {len(applied_mutations)} mutation(s)."
            ),
            emitted_messages=[
                ActionHistoryText(message.text, visibility=message.visibility)
                for message in emitted_messages
            ],
            mutation_summaries=[
                ActionHistoryText(summary, visibility="gm_only")
                for summary in applied_mutations
            ],
        )
        removed_ids = record_action_history_entry(state, entry)
        ops: list[Any] = [
            PatchOp(
                op="remove",
                path=state_sync_service.join_path("action_history", removed_id),
            )
            for removed_id in removed_ids
        ]
        ops.append(
            PatchOp(
                op="add",
                path=state_sync_service.join_path("action_history", entry_id),
                value=entry,
            )
        )
        return None, ops

    await state_sync_service.apply_audit_mutation(history_mutation)

    return ActionExecuted(
        response_id=None,
        sheet_id=request.sheet_id,
        action_id=request.action_id,
        applied_mutations=applied_mutations,
        emitted_messages=[message.text for message in emitted_messages],
        request_id=request.request_id,
    )
