from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from math import isfinite
import hashlib
import re
from typing import Any

from backend.state.default_actions import (
    BASELINE_SHEET_CHECKS,
    CANONICAL_ACTION_PRESETS,
    WEAPON_ACTION_IDS,
    canonical_action_formula_definitions,
    normalize_weapon_action_grant_payloads,
    seeded_global_action_payloads,
)
from backend.state.models.damage import DAMAGE_TYPES

CURRENT_STATE_SCHEMA_VERSION = 61

_LEGACY_ITEM_REVIEW_NOTE = (
    "Migration note: legacy item effect text remains in the public description. "
    "Review the interaction type and convert any mechanics to actions or augmentations."
)


class PersistedStateError(RuntimeError):
    """Raised when persisted state cannot be safely loaded or migrated."""


@dataclass(frozen=True)
class StateMigrationResult:
    state: dict[str, Any]
    source_version: int
    migrated: bool


PersistedEnvelope = dict[str, Any]
Migration = Callable[[PersistedEnvelope], PersistedEnvelope]


def _migrate_v0_to_v1(envelope: PersistedEnvelope) -> PersistedEnvelope:
    return {
        "schema_version": 1,
        "state": envelope["state"],
    }


def _legacy_description_value(description: str, label: str) -> str:
    prefix = f"{label}:"
    for line in description.splitlines():
        stripped = line.strip()
        if stripped.startswith(prefix):
            return stripped[len(prefix) :].strip()
    return ""


def _migrate_legacy_item_description(
    description: str,
) -> tuple[str, str, str, bool]:
    category = _legacy_description_value(description, "Type")
    rank = _legacy_description_value(description, "Rank")
    immediate = _legacy_description_value(description, "Immediate Effects")
    non_immediate = _legacy_description_value(description, "Non-Immediate Effects")
    labels = ("Type:", "Rank:", "Immediate Effects:", "Non-Immediate Effects:")
    retained_lines = [
        line.strip()
        for line in description.splitlines()
        if line.strip() and not line.strip().startswith(labels)
    ]
    reference_lines = [
        *retained_lines,
        *(
            [f"Immediate effect (legacy reference): {immediate}"]
            if immediate
            else []
        ),
        *(
            [f"Non-immediate effect (legacy reference): {non_immediate}"]
            if non_immediate
            else []
        ),
    ]
    return "\n".join(reference_lines), category, rank, bool(immediate or non_immediate)


def _migrate_v1_to_v2(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    sheets = state.get("sheets", {})
    equipped_item_ids: set[str] = set()

    if isinstance(sheets, dict):
        for sheet in sheets.values():
            if not isinstance(sheet, dict):
                continue
            bridges = sheet.get("items", {})
            if not isinstance(bridges, dict):
                continue
            for bridge in bridges.values():
                if not isinstance(bridge, dict):
                    continue
                equipped = bool(bridge.get("equipped", bridge.get("active", False)))
                bridge["equipped"] = equipped
                bridge.pop("active", None)
                if equipped and isinstance(bridge.get("item_id"), str):
                    equipped_item_ids.add(bridge["item_id"])

    items = state.get("items", {})
    if isinstance(items, dict):
        for item_id, item in items.items():
            if not isinstance(item, dict):
                continue

            description = item.get("description", "")
            if not isinstance(description, str):
                description = str(description)
            (
                migrated_description,
                category,
                rank,
                effect_text_present,
            ) = _migrate_legacy_item_description(
                description
            )
            item["description"] = migrated_description
            item["category"] = item.get("category") or category
            item["rank"] = item.get("rank") or rank

            augmentations = item.get("augmentation_templates", [])
            grants = item.get("action_grants", [])
            valid_grants = (
                [grant for grant in grants if isinstance(grant, dict)]
                if isinstance(grants, list)
                else []
            )
            has_equippable_signal = (
                item_id in equipped_item_ids
                or bool(augmentations)
                or any(grant.get("availability") == "equipped" for grant in valid_grants)
            )
            has_consumable_signal = any(
                grant.get("availability") == "carried"
                and isinstance(grant.get("consume_quantity", 0), int)
                and not isinstance(grant.get("consume_quantity", 0), bool)
                and grant.get("consume_quantity", 0) > 0
                for grant in valid_grants
            )

            if has_equippable_signal or (valid_grants and not has_consumable_signal):
                item["interaction_type"] = "equippable"
            elif has_consumable_signal:
                item["interaction_type"] = "consumable"
            else:
                item["interaction_type"] = "inventory_only"

            inferred_inventory_needs_review = (
                item["interaction_type"] == "inventory_only" and bool(category or rank)
            )
            if (
                effect_text_present
                or (has_equippable_signal and has_consumable_signal)
                or inferred_inventory_needs_review
            ):
                gm_notes = item.get("gm_notes", "")
                if not isinstance(gm_notes, str):
                    gm_notes = str(gm_notes)
                if _LEGACY_ITEM_REVIEW_NOTE not in gm_notes:
                    item["gm_notes"] = "\n".join(
                        part for part in (gm_notes.strip(), _LEGACY_ITEM_REVIEW_NOTE) if part
                    )

    return {
        "schema_version": 2,
        "state": state,
    }


def _migrate_v2_to_v3(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    state.setdefault("equipment_effect_projections", {})
    for augmentation in state.get("augmentations", {}).values():
        if not isinstance(augmentation, dict):
            continue
        augmentation.setdefault("lifecycle_owner", "manual")
        source = augmentation.get("source")
        if isinstance(source, dict):
            source.setdefault("relationship_id", None)
            source.setdefault("application_id", None)
    return {
        "schema_version": 3,
        "state": state,
    }


def _migrate_v3_to_v4(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    items = state.get("items", {})
    if isinstance(items, dict):
        for item_id, item in items.items():
            if not isinstance(item, dict):
                continue

            description = item.get("description", "")
            if not isinstance(description, str):
                description = str(description)
            migrated_description, category, rank, _ = _migrate_legacy_item_description(
                description
            )
            item["description"] = migrated_description
            item["category"] = item.get("category") or category
            item["rank"] = item.get("rank") or rank

            templates = item.get("augmentation_templates", [])
            if not isinstance(templates, list):
                continue
            for template in templates:
                if not isinstance(template, dict):
                    continue
                source = template.get("source")
                if not isinstance(source, dict):
                    source = {}
                    template["source"] = source
                source.update(
                    {
                        "type": "item",
                        "id": item_id,
                        "label": item.get("name", ""),
                        "relationship_id": None,
                        "application_id": None,
                    }
                )
                template["lifecycle_owner"] = "equipment"
                template["applied"] = False
                template["applied_target_id"] = None

    return {
        "schema_version": 4,
        "state": state,
    }


def _migrate_v4_to_v5(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    active_conditions = state.setdefault("active_conditions", {})
    if not isinstance(active_conditions, dict):
        active_conditions = {}
        state["active_conditions"] = active_conditions

    presets = state.get("condition_presets", {})
    augmentations = state.get("augmentations", {})
    if isinstance(augmentations, dict):
        grouped: dict[str, list[tuple[str, dict]]] = {}
        for augmentation_id, augmentation in augmentations.items():
            if not isinstance(augmentation, dict) or not augmentation.get("applied"):
                continue
            source = augmentation.get("source")
            if not isinstance(source, dict) or source.get("type") != "condition":
                continue
            condition_id = source.get("id")
            instance_id = augmentation.get("applied_target_id")
            if not isinstance(condition_id, str) or not isinstance(instance_id, str):
                continue
            application_id = source.get("application_id")
            if not isinstance(application_id, str) or not application_id:
                application_id = f"condition:{condition_id}:{instance_id}"
                source["application_id"] = application_id
            grouped.setdefault(application_id, []).append(
                (augmentation_id, augmentation)
            )

        for application_id, entries in grouped.items():
            if application_id in active_conditions:
                continue
            _, first = entries[0]
            source = first["source"]
            condition_id = source["id"]
            instance_id = first["applied_target_id"]
            preset = presets.get(condition_id, {}) if isinstance(presets, dict) else {}
            if not isinstance(preset, dict):
                preset = {}
            active_conditions[application_id] = {
                "application_id": application_id,
                "condition_id": condition_id,
                "condition_name": preset.get("name") or source.get("label") or condition_id,
                "description": preset.get("description", ""),
                "visibility": preset.get("visibility", "public"),
                "instance_id": instance_id,
                "augmentation_ids": sorted(augmentation_id for augmentation_id, _ in entries),
            }

    return {
        "schema_version": 5,
        "state": state,
    }


def _migrate_v5_to_v6(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    for collection_name in (
        "standalone_effects",
        "standalone_effect_applications",
    ):
        if not isinstance(state.get(collection_name), dict):
            state[collection_name] = {}

    return {"schema_version": 6, "state": state}


def _amount_of_reactions_formula_payload() -> dict[str, Any]:
    return {
        "type": "formula",
        "value": None,
        "formula": {
            "text": "@registration + @reaction_time",
            "aliases": [
                {"name": "registration", "path": ["stats", "registration"]},
                {"name": "reaction_time", "path": ["stats", "reaction_time"]},
            ],
            "tags": [],
        },
    }


def _migrate_v6_to_v7(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    attributes = state.setdefault("attributes", {})
    if not isinstance(attributes, dict):
        attributes = {}
        state["attributes"] = attributes
    attributes["amount_of_reactions"] = {
        "id": "amount_of_reactions",
        "name": "Amount of Reactions",
        "description": (
            "Informational derived reaction amount. Combat spending and turn "
            "enforcement remain manual."
        ),
        "subject_types": ["sheet"],
        "value_type": "number",
        "default_value": _amount_of_reactions_formula_payload(),
        "unit": "reactions",
        "visibility": "public",
        "validation_options": [],
        "reference_kind": None,
        "required": True,
    }

    sheets = state.get("sheets", {})
    if isinstance(sheets, dict):
        for sheet in sheets.values():
            if not isinstance(sheet, dict):
                continue
            sheet_attributes = sheet.setdefault("attributes", {})
            if not isinstance(sheet_attributes, dict):
                sheet_attributes = {}
                sheet["attributes"] = sheet_attributes
            sheet_attributes.setdefault(
                "amount_of_reactions",
                {
                    "relationship_id": "required_attribute_amount_of_reactions",
                    "attribute_id": "amount_of_reactions",
                    "value": _amount_of_reactions_formula_payload(),
                    "evaluated_value": None,
                    "evaluation_error": None,
                },
            )

    return {"schema_version": 7, "state": state}


def _literal_attribute_value(value_type: str, value: Any) -> dict[str, Any]:
    return {"type": value_type, "value": value, "formula": None}


def _weapon_attribute_definition(
    attribute_id: str,
    name: str,
    value_type: str,
    default_value: Any,
    *,
    description: str,
    unit: str = "",
    validation_options: list[str] | None = None,
    reference_kind: str | None = None,
) -> dict[str, Any]:
    return {
        "id": attribute_id,
        "name": name,
        "description": description,
        "subject_types": ["item"],
        "value_type": value_type,
        "default_value": _literal_attribute_value(value_type, default_value),
        "unit": unit,
        "visibility": "public",
        "validation_options": validation_options or [],
        "reference_kind": reference_kind,
        "required": True,
        "required_profile": "weapon",
    }


def _migrate_v7_to_v8(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    attributes = state.setdefault("attributes", {})
    if not isinstance(attributes, dict):
        attributes = {}
        state["attributes"] = attributes
    for definition in attributes.values():
        if isinstance(definition, dict):
            definition.setdefault("required_profile", None)

    weapon_definitions = (
        _weapon_attribute_definition(
            "weapon_type",
            "Weapon Type",
            "text",
            "",
            description="Authored weapon family or form, such as Sword or Bow.",
        ),
        _weapon_attribute_definition(
            "weapon_base_damage",
            "Base Damage",
            "number",
            0,
            description="Flat weapon damage used by eligible weapon actions.",
            unit="damage",
        ),
        _weapon_attribute_definition(
            "weapon_governing_stat",
            "Governing Stat",
            "enum",
            "strength",
            description="Core sheet stat used by eligible weapon actions.",
            validation_options=[
                "strength",
                "dexterity",
                "constitution",
                "perception",
                "arcane",
                "will",
            ],
        ),
        _weapon_attribute_definition(
            "weapon_damage_types",
            "Physical Damage Types",
            "list",
            [],
            description="Physical damage types this weapon can deal.",
            validation_options=["Slashing", "Bludgeoning", "Piercing"],
        ),
        _weapon_attribute_definition(
            "weapon_reach",
            "Reach",
            "number",
            0,
            description="Authored reach for display and future eligible actions.",
        ),
        _weapon_attribute_definition(
            "weapon_proficiency",
            "Proficiency",
            "reference",
            "",
            description="Proficiency definition used by eligible weapon actions.",
            reference_kind="proficiency",
        ),
        _weapon_attribute_definition(
            "weapon_proficiency_growth_rate",
            "Proficiency Growth Rate",
            "number",
            0,
            description="Growth rate supplied when this weapon grants proficiency use.",
        ),
    )
    for definition in weapon_definitions:
        attributes[definition["id"]] = definition

    items = state.get("items", {})
    if isinstance(items, dict):
        for item in items.values():
            if isinstance(item, dict):
                item.setdefault("attribute_profile", None)
                item.setdefault("attributes", {})

    return {"schema_version": 8, "state": state}


def _action_attribute_definition(
    attribute_id: str,
    name: str,
    value_type: str,
    default_value: Any,
    *,
    description: str,
    unit: str = "",
    validation_options: list[str] | None = None,
    reference_kind: str | None = None,
) -> dict[str, Any]:
    return {
        "id": attribute_id,
        "name": name,
        "description": description,
        "subject_types": ["action"],
        "value_type": value_type,
        "default_value": _literal_attribute_value(value_type, default_value),
        "unit": unit,
        "visibility": "public",
        "validation_options": validation_options or [],
        "reference_kind": reference_kind,
        "required": False,
        "required_profile": None,
        "backend_owned": True,
    }


def _migrate_v8_to_v9(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    attributes = state.setdefault("attributes", {})
    if not isinstance(attributes, dict):
        attributes = {}
        state["attributes"] = attributes
    for definition in attributes.values():
        if isinstance(definition, dict):
            definition.setdefault("backend_owned", False)
    for attribute_id in (
        "amount_of_reactions",
        "weapon_type",
        "weapon_base_damage",
        "weapon_governing_stat",
        "weapon_damage_types",
        "weapon_reach",
        "weapon_proficiency",
        "weapon_proficiency_growth_rate",
    ):
        definition = attributes.get(attribute_id)
        if isinstance(definition, dict):
            definition["backend_owned"] = True

    rank_options = [
        "F",
        "F+",
        "E",
        "E+",
        "D",
        "D+",
        "C",
        "C+",
        "B",
        "B+",
        "A",
        "A+",
        "S",
        "S+",
        "SS",
        "SS+",
    ]
    action_definitions = (
        _action_attribute_definition(
            "action_rank",
            "Rank",
            "enum",
            "F",
            description="Authored action or skill rank.",
            validation_options=rank_options,
        ),
        _action_attribute_definition(
            "action_range",
            "Range",
            "number",
            0,
            description=(
                "Informational action range unless a step explicitly consumes it."
            ),
        ),
        _action_attribute_definition(
            "action_target_count",
            "Target Count",
            "number",
            1,
            description="Informational target count; it does not enforce targeting.",
            unit="targets",
        ),
        _action_attribute_definition(
            "action_area",
            "Area",
            "text",
            "",
            description="Informational area or shape description.",
        ),
        _action_attribute_definition(
            "action_mana_cost",
            "Mana Cost",
            "number",
            0,
            description=(
                "Authored mana cost; no resource change occurs unless a step uses it."
            ),
            unit="mana",
        ),
        _action_attribute_definition(
            "action_base_spell_damage",
            "Base Spell Damage",
            "number",
            0,
            description="Flat spell damage available to eligible spell formulas.",
            unit="damage",
        ),
        _action_attribute_definition(
            "action_proficiency",
            "Proficiency",
            "reference",
            "",
            description="Proficiency definition used by eligible action formulas.",
            reference_kind="proficiency",
        ),
    )
    for definition in action_definitions:
        attributes[definition["id"]] = definition

    for action in state.get("actions", {}).values():
        if isinstance(action, dict):
            action.setdefault("attributes", {})

    return {"schema_version": 9, "state": state}


def _is_old_generic_action(action: Any, action_id: str) -> bool:
    if not isinstance(action, dict):
        return False
    expected_stat = {
        "attack": "strength",
        "dodge": "dexterity",
        "parry": "dexterity",
        "block": "constitution",
    }.get(action_id)
    if expected_stat is None:
        return False
    if action.get("name") != action_id.title():
        return False
    if not str(action.get("notes", "")).startswith("Default editable action preset"):
        return False
    steps = action.get("steps")
    if not isinstance(steps, list) or len(steps) != 1:
        return False
    message = steps[0].get("message") if isinstance(steps[0], dict) else None
    if not isinstance(message, dict):
        return False
    return message.get("text") == (
        f"{action_id.title()}: /r (1d100 / 100) * @{expected_stat}"
    )


def _migrate_v9_to_v10(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    actions = state.setdefault("actions", {})
    if not isinstance(actions, dict):
        actions = {}
        state["actions"] = actions

    canonical_actions = seeded_global_action_payloads()
    for obsolete_id in ("attack", "parry"):
        if _is_old_generic_action(actions.get(obsolete_id), obsolete_id):
            actions.pop(obsolete_id, None)
    for action_id, payload in canonical_actions.items():
        if action_id in {"dodge", "block"} and _is_old_generic_action(
            actions.get(action_id), action_id
        ):
            actions[action_id] = payload
            continue
        actions.setdefault(action_id, payload)

    sheets = state.get("sheets", {})
    if isinstance(sheets, dict):
        for sheet in sheets.values():
            if not isinstance(sheet, dict):
                continue
            bridges = sheet.get("actions", {})
            if not isinstance(bridges, dict):
                continue
            for relationship_id, action_id in (
                ("default_attack", "attack"),
                ("default_parry", "parry"),
            ):
                bridge = bridges.get(relationship_id)
                if isinstance(bridge, dict) and bridge.get("entry_id") == action_id:
                    bridges.pop(relationship_id, None)

    return {"schema_version": 10, "state": state}


def _sheet_attribute_definition(
    attribute_id: str,
    name: str,
    default_value: int,
    *,
    description: str,
    unit: str = "",
) -> dict[str, Any]:
    return {
        "id": attribute_id,
        "name": name,
        "description": description,
        "subject_types": ["sheet"],
        "value_type": "number",
        "default_value": _literal_attribute_value("number", default_value),
        "unit": unit,
        "visibility": "public",
        "validation_options": [],
        "reference_kind": None,
        "required": False,
        "required_profile": None,
        "backend_owned": True,
    }


def _migrate_v10_to_v11(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    attributes = state.setdefault("attributes", {})
    if not isinstance(attributes, dict):
        attributes = {}
        state["attributes"] = attributes

    definitions = (
        _sheet_attribute_definition(
            "level",
            "Level",
            1,
            description="Current character or creature level.",
        ),
        _sheet_attribute_definition(
            "movement",
            "Movement",
            30,
            description=(
                "Normal movement allocation for manual Roll20 play; this value is "
                "not enforced by the app."
            ),
            unit="feet",
        ),
        _sheet_attribute_definition(
            "mana_regeneration",
            "Mana Regeneration",
            10,
            description=(
                "Percent of maximum mana regenerated per hour. Time advancement "
                "and regeneration remain manual."
            ),
            unit="% max mana per hour",
        ),
    )
    for definition in definitions:
        attributes[definition["id"]] = definition

    return {"schema_version": 11, "state": state}


def _item_attribute_definition(
    attribute_id: str,
    name: str,
    value_type: str,
    default_value: Any,
    *,
    description: str,
    unit: str = "",
) -> dict[str, Any]:
    return {
        "id": attribute_id,
        "name": name,
        "description": description,
        "subject_types": ["item"],
        "value_type": value_type,
        "default_value": _literal_attribute_value(value_type, default_value),
        "unit": unit,
        "visibility": "public",
        "validation_options": [],
        "reference_kind": None,
        "required": False,
        "required_profile": None,
        "backend_owned": True,
    }


def _migrate_v11_to_v12(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    attributes = state.setdefault("attributes", {})
    if not isinstance(attributes, dict):
        attributes = {}
        state["attributes"] = attributes

    definitions = (
        _item_attribute_definition(
            "item_attribute",
            "Attribute",
            "text",
            "",
            description=(
                "Authored item attribute such as Fire. Display data unless an "
                "eligible action or augmentation explicitly consumes it."
            ),
        ),
        _item_attribute_definition(
            "item_mana_efficiency",
            "Mana Efficiency",
            "number",
            100,
            description=(
                "Authored mana-conductivity efficiency. This does not execute "
                "mana behavior by itself."
            ),
            unit="%",
        ),
        _item_attribute_definition(
            "item_flat_effect_bonus",
            "Flat Effect Bonus",
            "number",
            0,
            description=(
                "Flat bonus available as authored item data for eligible formulas "
                "or effects."
            ),
            unit="bonus",
        ),
        _item_attribute_definition(
            "item_mana_regeneration_modifier",
            "Mana Regeneration Modifier",
            "number",
            0,
            description=(
                "Authored mana-regeneration modifier. Time advancement and "
                "regeneration remain manual."
            ),
            unit="%",
        ),
    )
    for definition in definitions:
        attributes[definition["id"]] = definition

    return {"schema_version": 12, "state": state}


def _seeded_weapon_family_proficiency_payloads() -> dict[str, dict[str, Any]]:
    names = {
        "long_swords": "Long Swords",
        "short_swords": "Short Swords",
        "spears": "Spears",
        "shields": "Shields",
        "pugilists": "Pugilists",
        "staffs": "Staffs",
        "bows": "Bows",
        "throwing": "Throwing",
        "knives": "Knives",
        "axes": "Axes",
    }
    descriptions = {
        "long_swords": "Weapon-family proficiency for long sword use.",
        "short_swords": "Weapon-family proficiency for short sword use.",
        "spears": "Weapon-family proficiency for spear use.",
        "shields": "Weapon-family proficiency for shield use.",
        "pugilists": "Weapon-family proficiency for unarmed and pugilist use.",
        "staffs": "Weapon-family proficiency for staff use.",
        "bows": "Weapon-family proficiency for bow use.",
        "throwing": "Weapon-family proficiency for thrown weapon use.",
        "knives": "Weapon-family proficiency for knife use.",
        "axes": "Weapon-family proficiency for axe use.",
    }
    return {
        proficiency_id: {
            "id": proficiency_id,
            "name": names[proficiency_id],
            "description": descriptions[proficiency_id],
            "category": "weapon_family",
        }
        for proficiency_id in names
    }


def _migrate_v12_to_v13(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    proficiencies = state.setdefault("proficiencies", {})
    if not isinstance(proficiencies, dict):
        proficiencies = {}
        state["proficiencies"] = proficiencies

    seeded = _seeded_weapon_family_proficiency_payloads()
    for proficiency_id, proficiency in list(proficiencies.items()):
        if not isinstance(proficiency, dict):
            continue
        proficiency.setdefault(
            "category",
            "weapon_family" if proficiency_id in seeded else "custom",
        )

    for proficiency_id, proficiency in seeded.items():
        proficiencies.setdefault(proficiency_id, proficiency)

    return {"schema_version": 13, "state": state}


def _normalize_legacy_attribute_references(value: Any) -> Any:
    if isinstance(value, list):
        if value and value[0] == "facts":
            value[0] = "attributes"
        for entry in value:
            _normalize_legacy_attribute_references(entry)
        return value

    if not isinstance(value, dict):
        return value

    if "fact_id" in value and "attribute_id" not in value:
        value["attribute_id"] = value.pop("fact_id")
    else:
        value.pop("fact_id", None)

    relationship_id = value.get("relationship_id")
    if isinstance(relationship_id, str):
        value["relationship_id"] = relationship_id.replace(
            "required_fact_",
            "required_attribute_",
        ).replace("_fact", "_attribute")

    for entry in value.values():
        _normalize_legacy_attribute_references(entry)
    return value


def _merge_legacy_attribute_collection(owner: dict[str, Any]) -> None:
    legacy_attributes = owner.pop("facts", {})
    current_attributes = owner.get("attributes", {})
    if not isinstance(legacy_attributes, dict):
        legacy_attributes = {}
    if not isinstance(current_attributes, dict):
        current_attributes = {}
    owner["attributes"] = {
        **legacy_attributes,
        **current_attributes,
    }
    _normalize_legacy_attribute_references(owner["attributes"])


def _migrate_v13_to_v14(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    _merge_legacy_attribute_collection(state)

    for collection_name in ("sheets", "items", "actions"):
        collection = state.get(collection_name, {})
        if not isinstance(collection, dict):
            continue
        for entry in collection.values():
            if not isinstance(entry, dict):
                continue
            _merge_legacy_attribute_collection(entry)
            if collection_name == "items":
                if "fact_profile" in entry and "attribute_profile" not in entry:
                    entry["attribute_profile"] = entry.pop("fact_profile")
                else:
                    entry.pop("fact_profile", None)

    _normalize_legacy_attribute_references(state)
    return {"schema_version": 14, "state": state}


def _normalize_formula_path_references(value: Any) -> None:
    if isinstance(value, list):
        for entry in value:
            _normalize_formula_path_references(entry)
        return

    if not isinstance(value, dict):
        return

    path = value.get("path")
    if isinstance(path, list):
        value["path"] = [
            "attributes" if segment == "facts" else segment
            for segment in path
        ]

    for entry in value.values():
        _normalize_formula_path_references(entry)


def _proficiency_bridge_relationship_id(
    proficiencies: dict[str, Any],
    proficiency_id: str,
) -> str:
    base = f"weapon_proficiency_{proficiency_id}"
    existing = proficiencies.get(base)
    if not isinstance(existing, dict) or existing.get("prof_id") == proficiency_id:
        return base

    suffix = 2
    while True:
        candidate = f"{base}_{suffix}"
        existing = proficiencies.get(candidate)
        if not isinstance(existing, dict) or existing.get("prof_id") == proficiency_id:
            return candidate
        suffix += 1


def _weapon_attribute_value(item: dict[str, Any], attribute_id: str) -> Any:
    attributes = item.get("attributes")
    if not isinstance(attributes, dict):
        return None
    bridge = attributes.get(attribute_id)
    if not isinstance(bridge, dict) or bridge.get("evaluation_error") is not None:
        return None
    return bridge.get("evaluated_value", bridge.get("value", {}).get("value"))


def _sync_equipped_weapon_proficiencies_payload(state: dict[str, Any]) -> None:
    items = state.get("items", {})
    sheets = state.get("sheets", {})
    global_proficiencies = state.get("proficiencies", {})
    if (
        not isinstance(items, dict)
        or not isinstance(sheets, dict)
        or not isinstance(global_proficiencies, dict)
    ):
        return

    for sheet in sheets.values():
        if not isinstance(sheet, dict):
            continue
        sheet_items = sheet.get("items", {})
        sheet_proficiencies = sheet.setdefault("proficiencies", {})
        if not isinstance(sheet_items, dict) or not isinstance(sheet_proficiencies, dict):
            continue
        for item_bridge in sheet_items.values():
            if not isinstance(item_bridge, dict) or not item_bridge.get("equipped"):
                continue
            item = items.get(item_bridge.get("item_id"))
            if not isinstance(item, dict) or item.get("attribute_profile") != "weapon":
                continue
            proficiency_id = _weapon_attribute_value(item, "weapon_proficiency")
            growth_rate = _weapon_attribute_value(
                item,
                "weapon_proficiency_growth_rate",
            )
            if (
                not isinstance(proficiency_id, str)
                or not proficiency_id
                or proficiency_id not in global_proficiencies
            ):
                continue
            if (
                isinstance(growth_rate, bool)
                or not isinstance(growth_rate, int | float)
                or growth_rate < 0
            ):
                continue
            if any(
                isinstance(bridge, dict) and bridge.get("prof_id") == proficiency_id
                for bridge in sheet_proficiencies.values()
            ):
                continue
            relationship_id = _proficiency_bridge_relationship_id(
                sheet_proficiencies,
                proficiency_id,
            )
            sheet_proficiencies[relationship_id] = {
                "relationship_id": relationship_id,
                "prof_id": proficiency_id,
                "use_count": 0,
                "growth_rate": growth_rate,
            }


def _migrate_v14_to_v15(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    _normalize_formula_path_references(state)

    items = state.get("items", {})
    if isinstance(items, dict):
        for item in items.values():
            if not isinstance(item, dict) or item.get("attribute_profile") != "weapon":
                continue
            grants = item.get("action_grants", [])
            if not isinstance(grants, list):
                grants = []
            item["action_grants"] = normalize_weapon_action_grant_payloads(
                grant for grant in grants if isinstance(grant, dict)
            )

    sheets = state.get("sheets", {})
    if isinstance(sheets, dict):
        for sheet in sheets.values():
            if not isinstance(sheet, dict):
                continue
            actions = sheet.get("actions", {})
            if not isinstance(actions, dict):
                continue
            sheet["actions"] = {
                relationship_id: bridge
                for relationship_id, bridge in actions.items()
                if not (
                    isinstance(bridge, dict)
                    and bridge.get("entry_id") in WEAPON_ACTION_IDS
                )
            }

    _sync_equipped_weapon_proficiencies_payload(state)
    return {"schema_version": 15, "state": state}


def _restore_projected_base_value(
    state: dict[str, Any],
    target_path: str,
    base_value: Any,
) -> None:
    if not target_path.startswith("/"):
        return
    segments = [
        segment.replace("~1", "/").replace("~0", "~")
        for segment in target_path[1:].split("/")
    ]
    if not segments:
        return

    current: Any = state
    for segment in segments[:-1]:
        if isinstance(current, dict):
            current = current.get(segment)
        elif isinstance(current, list):
            try:
                current = current[int(segment)]
            except (IndexError, TypeError, ValueError):
                return
        else:
            return
        if current is None:
            return

    leaf = segments[-1]
    if isinstance(current, dict) and leaf in current:
        current[leaf] = deepcopy(base_value)
    elif isinstance(current, list):
        try:
            current[int(leaf)] = deepcopy(base_value)
        except (IndexError, TypeError, ValueError):
            return


def _migrate_v15_to_v16(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])

    projections = state.get("equipment_effect_projections", {})
    if isinstance(projections, dict):
        for projection in projections.values():
            if not isinstance(projection, dict):
                continue
            target_path = projection.get("target_path")
            if isinstance(target_path, str) and "base_value" in projection:
                _restore_projected_base_value(
                    state,
                    target_path,
                    projection["base_value"],
                )
    state["equipment_effect_projections"] = {}

    augmentations = state.get("augmentations")
    equipment_augmentation_ids: set[str] = set()
    if isinstance(augmentations, dict):
        equipment_augmentation_ids = {
            augmentation_id
            for augmentation_id, augmentation in augmentations.items()
            if isinstance(augmentation, dict)
            and augmentation.get("lifecycle_owner") == "equipment"
        }
        state["augmentations"] = {
            augmentation_id: augmentation
            for augmentation_id, augmentation in augmentations.items()
            if augmentation_id not in equipment_augmentation_ids
        }

    sheets = state.get("sheets", {})
    instances = state.get("instanced_sheets", {})
    if isinstance(sheets, dict) and isinstance(instances, dict):
        for instance in instances.values():
            if not isinstance(instance, dict):
                continue
            template = sheets.get(instance.get("parent_id"))
            if not isinstance(template, dict):
                continue
            instance.setdefault("items", deepcopy(template.get("items", {})))
            instance.setdefault("stats", deepcopy(template.get("stats", {})))
            augments = instance.get("augments", {})
            if isinstance(augments, dict):
                instance["augments"] = {
                    relationship_id: bridge
                    for relationship_id, bridge in augments.items()
                    if not (
                        relationship_id in equipment_augmentation_ids
                        or (
                            isinstance(bridge, dict)
                            and bridge.get("entry_id") in equipment_augmentation_ids
                        )
                    )
                }

    return {"schema_version": 16, "state": state}


def _migrate_v16_to_v17(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    sheets = state.get("sheets", {})
    instances = state.get("instanced_sheets", {})
    if isinstance(sheets, dict) and isinstance(instances, dict):
        for instance in instances.values():
            if not isinstance(instance, dict):
                continue
            template = sheets.get(instance.get("parent_id"))
            if not isinstance(template, dict):
                continue
            instance.setdefault("actions", deepcopy(template.get("actions", {})))
            instance.setdefault("attributes", deepcopy(template.get("attributes", {})))
            instance.setdefault(
                "proficiencies",
                deepcopy(template.get("proficiencies", {})),
            )

    return {"schema_version": 17, "state": state}


def _migrate_v17_to_v18(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    state["parties"] = {}
    state["kill_registry"] = {}
    state["xp_adjustments"] = {}

    sheets = state.get("sheets", {})
    if isinstance(sheets, dict):
        for sheet in sheets.values():
            if not isinstance(sheet, dict):
                continue
            sheet.pop("slayed_record", None)
            for field_name in ("xp_given_when_slayed", "xp_cap"):
                try:
                    value = Decimal(str(sheet.get(field_name, 0)))
                    if not value.is_finite():
                        raise InvalidOperation
                    sheet[field_name] = float(
                        value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    )
                except (InvalidOperation, ValueError):
                    sheet[field_name] = 0.0

    # The projection collection is no longer equipment-only: it also backs
    # standalone/action-controlled direct effects. Rename the persisted key to
    # match, preserving any populated projections.
    if "equipment_effect_projections" in state:
        state["direct_effect_projections"] = state.pop("equipment_effect_projections")
    else:
        state.setdefault("direct_effect_projections", {})
    return {"schema_version": 18, "state": state}


def _migrate_v18_to_v19(envelope: PersistedEnvelope) -> PersistedEnvelope:
    # Condition presets are pure definitions: their effects are authored inline as
    # augmentation_templates. The parallel augmentation_ids list was never consumed by
    # the apply path, so drop it. (ActiveCondition.augmentation_ids remains — that is the
    # live per-application list.)
    state = deepcopy(envelope["state"])
    # Version 18 existed independently on both sides of the merge. Make this
    # rename idempotent so checkpoints written by either history upgrade safely.
    if "equipment_effect_projections" in state:
        state["direct_effect_projections"] = state.pop("equipment_effect_projections")
    else:
        state.setdefault("direct_effect_projections", {})
    presets = state.get("condition_presets", {})
    if isinstance(presets, dict):
        for preset in presets.values():
            if isinstance(preset, dict):
                preset.pop("augmentation_ids", None)
    return {"schema_version": 19, "state": state}


def _migrate_v19_to_v20(envelope: PersistedEnvelope) -> PersistedEnvelope:
    # Active conditions gained source/timing metadata (why/who/when applied). Backfill
    # explicit defaults for pre-existing applications; their true origin is unknown.
    state = deepcopy(envelope["state"])
    active_conditions = state.get("active_conditions", {})
    if isinstance(active_conditions, dict):
        for active_condition in active_conditions.values():
            if not isinstance(active_condition, dict):
                continue
            active_condition.setdefault("source", {"type": "other", "id": None, "label": None})
            active_condition.setdefault("applied_at", None)
            active_condition.setdefault("applied_by_role", None)
            active_condition.setdefault("applied_at_state_version", None)
    return {"schema_version": 20, "state": state}


def _iter_dicts(collection: Any) -> list[dict]:
    if not isinstance(collection, dict):
        return []
    return [value for value in collection.values() if isinstance(value, dict)]


def _upgrade_lifecycle_dict(lifecycle: Any) -> None:
    # Old shape: {duration, expires_at, removal_condition} (all free text, notes-only).
    # New shape: {mode, remaining, expires_at, remove_when_source_inactive, notes}. Old free
    # text can't be reliably parsed into a mode, so preserve it in `notes` and default to manual.
    if not isinstance(lifecycle, dict) or "mode" in lifecycle:
        return
    duration = lifecycle.pop("duration", None)
    removal_condition = lifecycle.pop("removal_condition", None)
    note_parts = [
        str(part).strip()
        for part in (duration, removal_condition)
        if isinstance(part, str) and part.strip()
    ]
    lifecycle["mode"] = "manual"
    lifecycle["remaining"] = None
    lifecycle.setdefault("expires_at", None)
    lifecycle["remove_when_source_inactive"] = False
    lifecycle["notes"] = " / ".join(note_parts) if note_parts else None


def _migrate_v20_to_v21(envelope: PersistedEnvelope) -> PersistedEnvelope:
    # Structure the augmentation lifecycle: descriptive free-text fields become an explicit
    # (declarative) mode + counter. Applies everywhere a lifecycle is persisted.
    state = deepcopy(envelope["state"])

    for augmentation in _iter_dicts(state.get("augmentations")):
        _upgrade_lifecycle_dict(augmentation.get("lifecycle"))

    for definition in _iter_dicts(state.get("standalone_effects")):
        _upgrade_lifecycle_dict(definition.get("lifecycle"))

    for preset in _iter_dicts(state.get("condition_presets")):
        for template in preset.get("augmentation_templates", []) or []:
            if isinstance(template, dict):
                _upgrade_lifecycle_dict(template.get("lifecycle"))

    for item in _iter_dicts(state.get("items")):
        for template in item.get("augmentation_templates", []) or []:
            if isinstance(template, dict):
                _upgrade_lifecycle_dict(template.get("lifecycle"))

    return {"schema_version": 21, "state": state}


def _migrate_v21_to_v22(envelope: PersistedEnvelope) -> PersistedEnvelope:
    # Standalone effects gained a declarative stacking config; applications gained a stack index.
    state = deepcopy(envelope["state"])
    for definition in _iter_dicts(state.get("standalone_effects")):
        definition.setdefault("stacking", {"mode": "unique", "max_stacks": None})
    for application in _iter_dicts(state.get("standalone_effect_applications")):
        application.setdefault("stack_index", 0)
    return {"schema_version": 22, "state": state}


def _formula_payload(text: str, aliases: list[tuple[str, list[str]]]) -> dict[str, Any]:
    return {
        "text": text,
        "aliases": [
            {"name": name, "path": path}
            for name, path in aliases
        ],
        "tags": [],
    }


def _corrected_health_formula_payload() -> dict[str, Any]:
    return _formula_payload(
        "floor(@constitution)",
        [("constitution", ["stats", "constitution"])],
    )


def _corrected_mana_formula_payload() -> dict[str, Any]:
    return _formula_payload(
        "floor(@arcane)",
        [("arcane", ["stats", "arcane"])],
    )


_LEGACY_STAT_NAMES = {
    "strength",
    "dexterity",
    "constitution",
    "perception",
    "arcane",
    "will",
    "lifting",
    "carry_weight",
    "acrobatics",
    "stamina",
    "reaction_time",
    "health",
    "endurance",
    "pain_tolerance",
    "sight_distance",
    "intuition",
    "registration",
    "mana",
    "control",
    "sensitivity",
    "charisma",
    "mental_fortitude",
    "courage",
}


def _normalize_legacy_resource_formula(value: Any) -> dict[str, Any]:
    formula = deepcopy(value) if isinstance(value, dict) else {"text": str(value)}
    aliases = formula.get("aliases")
    if isinstance(aliases, list):
        for alias in aliases:
            if not isinstance(alias, dict):
                continue
            path = alias.get("path")
            if (
                isinstance(path, list)
                and len(path) == 1
                and path[0] in _LEGACY_STAT_NAMES
            ):
                alias["path"] = ["stats", path[0]]
    else:
        text = formula.get("text", "")
        names = sorted(
            name
            for name in set(re.findall(r"@([A-Za-z_][A-Za-z0-9_]*)", text))
            if name in _LEGACY_STAT_NAMES
        )
        formula["aliases"] = [
            {"name": name, "path": ["stats", name]}
            for name in names
        ] or None
    formula.setdefault("tags", [])
    return formula


def _rewrite_resource_bound_formula_aliases(value: Any) -> None:
    if isinstance(value, list):
        for entry in value:
            _rewrite_resource_bound_formula_aliases(entry)
        return
    if not isinstance(value, dict):
        return

    aliases = value.get("aliases")
    if isinstance(aliases, list):
        for alias in aliases:
            if not isinstance(alias, dict):
                continue
            path = alias.get("path")
            if path == ["stats", "health"]:
                alias["path"] = ["max_health"]
            elif path == ["stats", "mana"]:
                alias["path"] = ["max_mana"]

    for entry in value.values():
        _rewrite_resource_bound_formula_aliases(entry)


def _rewrite_legacy_action_resource_bounds(value: Any) -> None:
    if isinstance(value, list):
        for entry in value:
            _rewrite_legacy_action_resource_bounds(entry)
        return
    if not isinstance(value, dict):
        return

    for key, entry in value.items():
        if key == "max_value":
            _rewrite_resource_bound_formula_aliases(entry)
        else:
            _rewrite_legacy_action_resource_bounds(entry)


def _migrate_v22_to_v23(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    # Version 23 was independently used for XP tracking and resource formulas.
    # Apply both shape changes here so version-22 checkpoints receive both.
    state.setdefault("parties", {})
    state.setdefault("kill_registry", {})
    state.setdefault("xp_adjustments", {})

    sheets = state.get("sheets", {})
    legacy_maxima: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}

    if isinstance(sheets, dict):
        for sheet_id, sheet in sheets.items():
            if not isinstance(sheet, dict):
                continue
            sheet.pop("slayed_record", None)
            for field_name in ("xp_given_when_slayed", "xp_cap"):
                try:
                    value = Decimal(str(sheet.get(field_name, 0)))
                    if not value.is_finite():
                        raise InvalidOperation
                    sheet[field_name] = float(
                        value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    )
                except (InvalidOperation, ValueError):
                    sheet[field_name] = 0.0
            stats = sheet.get("stats")
            if not isinstance(stats, dict):
                continue
            legacy_health = _normalize_legacy_resource_formula(
                stats.get("health", _corrected_health_formula_payload())
            )
            legacy_mana = _normalize_legacy_resource_formula(
                stats.get("mana", _corrected_mana_formula_payload())
            )
            legacy_maxima[sheet_id] = (legacy_health, legacy_mana)
            sheet.setdefault("racial_hp_multiplier", 1.0)
            sheet.setdefault("max_health", legacy_health)
            sheet.setdefault("max_mana", legacy_mana)
            sheet.setdefault("stat_bonuses", {})
            stats["health"] = _corrected_health_formula_payload()
            stats["mana"] = _corrected_mana_formula_payload()

    instances = state.get("instanced_sheets", {})
    if isinstance(instances, dict):
        for instance in instances.values():
            if not isinstance(instance, dict):
                continue
            parent_id = instance.get("parent_id")
            parent_maxima = legacy_maxima.get(parent_id)
            stats = instance.get("stats")
            if isinstance(stats, dict):
                legacy_health = _normalize_legacy_resource_formula(
                    stats.get(
                        "health",
                        parent_maxima[0]
                        if parent_maxima is not None
                        else _corrected_health_formula_payload(),
                    )
                )
                legacy_mana = _normalize_legacy_resource_formula(
                    stats.get(
                        "mana",
                        parent_maxima[1]
                        if parent_maxima is not None
                        else _corrected_mana_formula_payload(),
                    )
                )
                stats["health"] = _corrected_health_formula_payload()
                stats["mana"] = _corrected_mana_formula_payload()
            else:
                legacy_health = _normalize_legacy_resource_formula(
                    parent_maxima[0]
                    if parent_maxima is not None
                    else _corrected_health_formula_payload()
                )
                legacy_mana = _normalize_legacy_resource_formula(
                    parent_maxima[1]
                    if parent_maxima is not None
                    else _corrected_mana_formula_payload()
                )
            instance.setdefault("racial_hp_multiplier", 1.0)
            instance.setdefault("max_health", legacy_health)
            instance.setdefault("max_mana", legacy_mana)
            instance.setdefault("stat_bonuses", {})

    _rewrite_legacy_action_resource_bounds(state.get("actions", {}))
    return {"schema_version": 23, "state": state}


def _migrate_v23_to_v24(envelope: PersistedEnvelope) -> PersistedEnvelope:
    # Existing version-23 checkpoints may come from either pre-merge history.
    # The version-23 migration is idempotent, so replay it to converge their shapes.
    migrated = _migrate_v22_to_v23(
        {"schema_version": 22, "state": envelope["state"]}
    )
    return {"schema_version": 24, "state": migrated["state"]}


_LEGACY_WEIGHT_PATTERN = re.compile(
    r"^\+?(?:\d+(?:\.\d*)?|\.\d+)\s*(?:lb|lbs|pound|pounds)?$",
    re.IGNORECASE,
)


def _migrate_legacy_weight(item_id: str, value: Any) -> float:
    if isinstance(value, bool):
        raise PersistedStateError(f"Item '{item_id}' has invalid legacy weight.")
    if isinstance(value, int | float):
        weight = float(value)
    elif isinstance(value, str):
        normalized = value.strip()
        if not normalized:
            return 0.0
        if _LEGACY_WEIGHT_PATTERN.fullmatch(normalized) is None:
            raise PersistedStateError(
                f"Item '{item_id}' has unsupported legacy weight '{value}'."
            )
        number = re.match(r"^\+?(?:\d+(?:\.\d*)?|\.\d+)", normalized)
        if number is None:
            raise PersistedStateError(f"Item '{item_id}' has invalid legacy weight.")
        weight = float(number.group(0))
    else:
        raise PersistedStateError(f"Item '{item_id}' has invalid legacy weight.")
    if not isfinite(weight) or weight < 0:
        raise PersistedStateError(
            f"Item '{item_id}' weight must be finite and nonnegative."
        )
    return weight


def _migrate_v24_to_v25(envelope: PersistedEnvelope) -> PersistedEnvelope:
    # Version 24 existed on both sides of the merge. Replay the idempotent
    # resource/stat convergence before applying inventory normalization so
    # checkpoints written by either history reach the same version-25 shape.
    converged = _migrate_v22_to_v23(
        {"schema_version": 22, "state": envelope["state"]}
    )
    state = deepcopy(converged["state"])
    items = state.get("items", {})
    if isinstance(items, dict):
        for item_id, item in items.items():
            if not isinstance(item, dict):
                continue
            item["weight"] = _migrate_legacy_weight(
                str(item_id),
                item.get("weight", ""),
            )
            item.setdefault("can_contain_items", False)
            item.setdefault("contents_weight_behavior", "normal")

    for collection_name in ("sheets", "instanced_sheets"):
        sheets = state.get(collection_name, {})
        if not isinstance(sheets, dict):
            continue
        for sheet in sheets.values():
            if not isinstance(sheet, dict):
                continue
            inventory = sheet.get("items")
            if not isinstance(inventory, dict):
                continue
            for bridge in inventory.values():
                if isinstance(bridge, dict):
                    bridge.setdefault("parent_container_id", None)

    return {"schema_version": 25, "state": state}


def _legacy_weapon_roll_payload(action_id: str) -> dict[str, Any]:
    payload = _legacy_v29_canonical_payloads()[action_id]
    message = payload["steps"][0]["message"]
    if action_id == "weapon_parry":
        payload["notes"] = (
            "Spreadsheet Weapon Parry attempt: proficiency times d100 fraction "
            "times Dexterity. This intentionally differs from the prose Parry rule."
        )
        message["text"] = (
            "Weapon Parry: /r floor(@weapon_proficiency * "
            "(1d100 / 100) * @dexterity)"
        )
    else:
        message["text"] = (
            "Weapon Contest: /r floor(@weapon_proficiency * "
            "(1d100 / 100) * @weapon_stat)"
        )
    return payload


def _migrate_v25_to_v26(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    actions = state.get("actions")
    if isinstance(actions, dict):
        canonical = _legacy_v29_canonical_payloads()
        for action_id in ("weapon_parry", "weapon_contest"):
            if actions.get(action_id) == _legacy_weapon_roll_payload(action_id):
                actions[action_id] = canonical[action_id]
    return {"schema_version": 26, "state": state}


def _migrate_v26_to_v27(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    state.setdefault("player_kill_visibility", {})
    kill_registry = state.get("kill_registry")
    if isinstance(kill_registry, dict):
        for kill in kill_registry.values():
            if not isinstance(kill, dict):
                continue
            kill.setdefault("submitted_by_role", "dm")
            kill.setdefault("submitted_by_instance_id", None)
            kill.setdefault("submitted_by_name", None)
    return {"schema_version": 27, "state": state}


def _migrate_v27_to_v28(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    items = state.get("items", {})
    if isinstance(items, dict):
        for item in items.values():
            if not isinstance(item, dict):
                continue
            item.setdefault("player_visible", True)
            item.setdefault("approval_status", "approved")
            item.setdefault("submitted_by_instance_id", None)
            item.setdefault("submitted_by_name", None)
    return {"schema_version": 28, "state": state}


def _migrate_v28_to_v29(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    actions = state.get("actions", {})
    if isinstance(actions, dict):
        for action in actions.values():
            if not isinstance(action, dict):
                continue
            steps = action.get("steps", [])
            if not isinstance(steps, list):
                continue
            for step in steps:
                if isinstance(step, dict) and step.get("type") == "send_message":
                    step.setdefault("visibility", "public")
    return {"schema_version": 29, "state": state}


def _legacy_v29_canonical_payloads() -> dict[str, dict[str, Any]]:
    return {
        preset.id: {
            "id": preset.id,
            "name": preset.label,
            "roll_mode_kind": preset.roll_mode_kind,
            "notes": preset.description,
            "steps": [
                {
                    "step_id": "roll",
                    "type": "send_message",
                    "visibility": "public",
                    "message": {
                        "aliases": [
                            {"name": name, "path": list(path)}
                            for name, path in preset.aliases
                        ],
                        "text": preset.message_text,
                        "tags": list(preset.tags),
                    },
                }
            ],
            "attributes": {},
        }
        for preset in CANONICAL_ACTION_PRESETS
        if preset.seed_global
    }


def _legacy_v29_baseline_payloads() -> dict[str, dict[str, Any]]:
    return {
        f"baseline_check_{stat_name}": {
            "id": f"baseline_check_{stat_name}",
            "name": f"{label} Check",
            "roll_mode_kind": "check",
            "notes": "Default baseline sheet check. Emits a Roll20 d100 stat check.",
            "steps": [
                {
                    "step_id": "roll",
                    "type": "send_message",
                    "visibility": "public",
                    "message": {
                        "aliases": [{"name": stat_name, "path": ["stats", stat_name]}],
                        "text": f"{label} Check: /r (1d100 / 100) * @{stat_name}",
                        "tags": [],
                    },
                }
            ],
            "attributes": {},
        }
        for stat_name, label in BASELINE_SHEET_CHECKS
    }


def _migrate_v29_to_v30(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    actions = state.get("actions")
    if isinstance(actions, dict):
        replacements = seeded_global_action_payloads()
        legacy = {
            **_legacy_v29_canonical_payloads(),
            **_legacy_v29_baseline_payloads(),
        }
        for action_id, old_payload in legacy.items():
            if actions.get(action_id) != old_payload:
                continue
            if action_id in replacements:
                actions[action_id] = replacements[action_id]
                continue
            stat_name = action_id.removeprefix("baseline_check_")
            label = dict(BASELINE_SHEET_CHECKS)[stat_name]
            replacement = deepcopy(old_payload)
            replacement["steps"] = [
                {
                    "step_id": "roll",
                    "type": "send_roll",
                    "title": f"{label} Check",
                    "presentation": "simple",
                    "visibility": "public",
                    "rolls": [
                        {
                            "label": "Result",
                            "value": {
                                "aliases": [
                                    {"name": stat_name, "path": ["stats", stat_name]}
                                ],
                                "text": f"(1d100 / 100) * @{stat_name}",
                                "tags": [],
                            },
                        }
                    ],
                }
            ]
            actions[action_id] = replacement
    return {"schema_version": 30, "state": state}


def _migrate_v30_to_v31(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    actions = state.get("actions", {})
    if isinstance(actions, dict):
        for action in actions.values():
            if not isinstance(action, dict):
                continue
            steps = action.get("steps", [])
            if not isinstance(steps, list):
                continue
            for step in steps:
                if (
                    isinstance(step, dict)
                    and step.get("type") in ("send_message", "send_roll")
                ):
                    step.pop("visibility", None)
    return {"schema_version": 31, "state": state}


def _migrate_v31_to_v32(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    instances = state.get("instanced_sheets", {})
    if isinstance(instances, dict):
        for instance in instances.values():
            if not isinstance(instance, dict):
                continue
            instance.setdefault("reactions", 0)
            instance.setdefault("contribution_points", 0)
            instance.setdefault("pinned_action_ids", [])
    state.setdefault("contribution_point_transactions", {})
    return {"schema_version": 32, "state": state}


def _legacy_v32_canonical_payloads() -> dict[str, dict[str, Any]]:
    legacy = deepcopy(seeded_global_action_payloads())
    for payload in legacy.values():
        payload["steps"] = [
            step
            for step in payload.get("steps", [])
            if step.get("type") != "gain_proficiency_use"
        ]
    return legacy


def _migrate_v32_to_v33(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    actions = state.get("actions")
    if isinstance(actions, dict):
        replacements = seeded_global_action_payloads()
        for action_id, legacy_payload in _legacy_v32_canonical_payloads().items():
            if actions.get(action_id) == legacy_payload:
                actions[action_id] = replacements[action_id]
    return {"schema_version": 33, "state": state}


def _migrate_v33_to_v34(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    items = state.get("items", {})
    if isinstance(items, dict):
        for item in items.values():
            if isinstance(item, dict):
                item.setdefault("catalog_folder", "")
    return {"schema_version": 34, "state": state}


def _migrate_v34_to_v35(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    empty_profile = {
        "species": "",
        "background": "",
        "alignment": "",
        "pronouns": "",
        "age": "",
        "height": "",
        "weight": "",
        "eyes": "",
        "skin": "",
        "hair": "",
        "appearance": "",
        "personality_traits": "",
        "ideals": "",
        "bonds": "",
        "flaws": "",
        "allies_and_organizations": "",
        "backstory": "",
    }
    for collection_name in ("sheets", "instanced_sheets"):
        collection = state.get(collection_name, {})
        if not isinstance(collection, dict):
            continue
        for sheet in collection.values():
            if isinstance(sheet, dict):
                sheet.setdefault("profile", deepcopy(empty_profile))
    return {"schema_version": 35, "state": state}


def _migrate_v35_to_v36(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    attributes = state.get("attributes")
    if isinstance(attributes, dict):
        level_definition = attributes.get("level")
        if isinstance(level_definition, dict):
            level_definition["required"] = True

    default_level_bridge = {
        "relationship_id": "required_attribute_level",
        "attribute_id": "level",
        "value": {"type": "number", "value": 1},
        "evaluated_value": 1,
        "evaluation_error": None,
    }
    for collection_name in ("sheets", "instanced_sheets"):
        collection = state.get(collection_name, {})
        if not isinstance(collection, dict):
            continue
        for sheet in collection.values():
            if not isinstance(sheet, dict):
                continue
            attached_attributes = sheet.setdefault("attributes", {})
            if isinstance(attached_attributes, dict):
                attached_attributes.setdefault("level", deepcopy(default_level_bridge))
    return {"schema_version": 36, "state": state}


def _migrate_v36_to_v37(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    proficiencies = state.get("proficiencies", {})
    if isinstance(proficiencies, dict):
        for proficiency in proficiencies.values():
            if isinstance(proficiency, dict):
                proficiency.setdefault("default_growth_rate", 0.01)
    return {"schema_version": 37, "state": state}


def _migrate_v37_to_v38(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    actions = state.get("actions", {})
    if isinstance(actions, dict):
        for action in actions.values():
            if not isinstance(action, dict):
                continue
            steps = action.get("steps")
            if not isinstance(steps, list):
                continue
            action["steps"] = [
                step
                for step in steps
                if not (
                    isinstance(step, dict)
                    and step.get("type") == "gain_proficiency_use"
                    and step.get("proficiency_reference") == "action_attribute"
                )
            ]
    return {"schema_version": 38, "state": state}


def _action_reaction_point_formula_payload() -> dict[str, Any]:
    return {
        "type": "formula",
        "value": None,
        "formula": {
            "text": (
                "1"
                " + min(1, floor(max(0, @reaction_time) / 20))"
                " + min(1, floor(max(0, @reaction_time) / 40))"
                " + min(1, floor(max(0, @reaction_time) / 60))"
                " + min(1, floor(max(0, @reaction_time) / 80))"
                " + 3 * min(1, floor(max(0, @reaction_time) / 100))"
                " + min(1, floor(max(0, @reaction_time) / 130))"
                " + min(1, floor(max(0, @reaction_time) / 160))"
                " + min(1, floor(max(0, @reaction_time) / 190))"
                " + min(1, floor(max(0, @reaction_time) / 220))"
                " + min(1, floor(max(0, @reaction_time) / 250))"
                " + min(1, floor(max(0, @reaction_time) / 280))"
                " + min(1, floor(max(0, @reaction_time) / 310))"
                " + min(1, floor(max(0, @reaction_time) / 340))"
                " + 4 * min(1, floor(max(0, @reaction_time) / 400))"
            ),
            "aliases": [
                {"name": "reaction_time", "path": ["stats", "reaction_time"]}
            ],
            "tags": [],
        },
    }


def _is_legacy_amount_of_reactions_value(value: Any) -> bool:
    if not isinstance(value, dict) or value.get("type") != "formula":
        return False
    formula = value.get("formula")
    if not isinstance(formula, dict):
        return False
    return (
        formula.get("text") == "@registration + @reaction_time"
        and formula.get("aliases")
        == [
            {"name": "registration", "path": ["stats", "registration"]},
            {"name": "reaction_time", "path": ["stats", "reaction_time"]},
        ]
        and formula.get("tags", []) == []
    )


def _migrate_v38_to_v39(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    attributes = state.get("attributes", {})
    if isinstance(attributes, dict):
        definition = attributes.get("amount_of_reactions")
        if isinstance(definition, dict) and _is_legacy_amount_of_reactions_value(
            definition.get("default_value")
        ):
            definition.update(
                {
                    "name": "Action / Reaction Points",
                    "description": (
                        "Shared action and reaction point maximum derived from the "
                        "Reaction Time threshold table. Spending and turn resets "
                        "remain manual."
                    ),
                    "default_value": _action_reaction_point_formula_payload(),
                    "unit": "points",
                    "required": True,
                    "backend_owned": True,
                }
            )

    for collection_name in ("sheets", "instanced_sheets"):
        collection = state.get(collection_name, {})
        if not isinstance(collection, dict):
            continue
        for subject in collection.values():
            if not isinstance(subject, dict):
                continue
            attached = subject.get("attributes", {})
            if not isinstance(attached, dict):
                continue
            bridge = attached.get("amount_of_reactions")
            if not isinstance(bridge, dict) or not _is_legacy_amount_of_reactions_value(
                bridge.get("value")
            ):
                continue
            bridge["value"] = _action_reaction_point_formula_payload()
            bridge["evaluated_value"] = None
            bridge["evaluation_error"] = None

    return {"schema_version": 39, "state": state}


def _legacy_catalog_folder_id(
    *,
    catalog: str,
    parent_id: str | None,
    name: str,
) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_") or "folder"
    identity = f"{catalog}\0{parent_id or ''}\0{name.casefold()}".encode("utf-8")
    digest = hashlib.sha1(identity).hexdigest()[:10]
    return f"catalog_folder_{catalog}_{slug}_{digest}"


def _migrate_v39_to_v40(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    folders = state.setdefault("catalog_folders", {})
    entries = state.setdefault("catalog_entries", {})
    items = state.get("items", {})
    if not isinstance(folders, dict):
        folders = {}
        state["catalog_folders"] = folders
    if not isinstance(entries, dict):
        entries = {}
        state["catalog_entries"] = entries

    folder_ids_by_parent_and_name: dict[tuple[str | None, str], str] = {}

    def ensure_folder(name: str, parent_id: str | None) -> str:
        key = (parent_id, name.casefold())
        existing_id = folder_ids_by_parent_and_name.get(key)
        if existing_id is not None:
            return existing_id
        folder_id = _legacy_catalog_folder_id(
            catalog="items",
            parent_id=parent_id,
            name=name,
        )
        suffix = 2
        while folder_id in folders and (
            not isinstance(folders[folder_id], dict)
            or folders[folder_id].get("catalog") != "items"
            or folders[folder_id].get("parent_id") != parent_id
            or str(folders[folder_id].get("name", "")).casefold() != name.casefold()
        ):
            folder_id = f"{folder_id}_{suffix}"
            suffix += 1
        folders.setdefault(
            folder_id,
            {
                "id": folder_id,
                "catalog": "items",
                "name": name,
                "parent_id": parent_id,
                "position": len(folders),
            },
        )
        folder_ids_by_parent_and_name[key] = folder_id
        return folder_id

    if isinstance(items, dict):
        for position, (item_id, item) in enumerate(items.items()):
            if not isinstance(item, dict):
                continue
            folder_name = str(item.pop("catalog_folder", "") or "").strip()
            category_name = str(item.pop("category", "") or "").strip()
            parent_id = ensure_folder(folder_name, None) if folder_name else None
            if category_name and category_name.casefold() != folder_name.casefold():
                parent_id = ensure_folder(category_name, parent_id)
            placement_id = f"items:{item_id}"
            entries.setdefault(
                placement_id,
                {
                    "id": placement_id,
                    "catalog": "items",
                    "entry_id": item_id,
                    "folder_id": parent_id,
                    "position": position,
                },
            )

    return {"schema_version": 40, "state": state}


def _migrate_v40_to_v41(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    items = state.get("items", {})
    if isinstance(items, dict):
        for item in items.values():
            if not isinstance(item, dict):
                continue
            legacy_visible = bool(item.pop("player_visible", True))
            item.setdefault(
                "player_catalog_access",
                {
                    "mode": "all" if legacy_visible else "none",
                    "instance_ids": [],
                },
            )
    return {"schema_version": 41, "state": state}


def _normalized_legacy_tag(value: str) -> str:
    return " ".join(value.split()).casefold()


def _migrate_v41_to_v42(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    tags = state.setdefault("tags", {})
    if not isinstance(tags, dict):
        tags = {}
        state["tags"] = tags

    common = {
        "check",
        "hit",
        "attack",
        "damage",
        "healing",
        "dodge",
        "block",
        "parry",
        "contest",
        "stealth",
        "spell",
        "weapon",
        "mana_regeneration",
        "physical",
        "magical",
        "arcane",
        "slashing",
        "bludgeoning",
        "piercing",
        "fire",
        "water",
        "earth",
        "wind",
        "light",
        "dark",
        "lightning",
        "ice",
        "time",
        "gravity",
        "psychic",
    }

    discovered: set[str] = set(common)

    def normalize_references(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"tags", "required_tags", "excluded_tags"} and isinstance(
                    child, list
                ):
                    normalized: list[str] = []
                    for tag in child:
                        if not isinstance(tag, str):
                            continue
                        tag_id = _normalized_legacy_tag(tag)
                        if tag_id and tag_id not in normalized:
                            normalized.append(tag_id)
                            discovered.add(tag_id)
                    value[key] = normalized
                    continue
                normalize_references(child)
            return
        if isinstance(value, list):
            for child in value:
                normalize_references(child)

    roots = {key: value for key, value in state.items() if key != "tags"}
    normalize_references(roots)
    for tag_id in sorted(discovered):
        tags.setdefault(
            tag_id,
            {
                "id": tag_id,
                "name": tag_id.replace("_", " ").title(),
                "description": "",
            },
        )
    items = state.get("items", {})
    if isinstance(items, dict):
        for item in items.values():
            if isinstance(item, dict):
                item.setdefault("tags", [])
    state.setdefault("item_templates", {})
    return {"schema_version": 42, "state": state}


def _legacy_attribute_value(item: dict, attribute_id: str) -> object:
    attributes = item.get("attributes", item.get("facts", {}))
    if not isinstance(attributes, dict):
        return None
    bridge = attributes.get(attribute_id)
    if not isinstance(bridge, dict):
        return None
    value = bridge.get("value")
    if not isinstance(value, dict) or value.get("type") == "formula":
        return None
    return value.get("value")


def _migrate_v42_to_v43(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    tags = state.setdefault("tags", {})
    items = state.get("items", {})
    if isinstance(items, dict):
        for item in items.values():
            if not isinstance(item, dict):
                continue
            item_tags = item.setdefault("tags", [])
            if not isinstance(item_tags, list):
                item_tags = []
                item["tags"] = item_tags
            if item.get("attribute_profile") == "weapon":
                for label in (
                    "weapon",
                    _legacy_attribute_value(item, "weapon_type"),
                ):
                    if not isinstance(label, str):
                        continue
                    tag_id = _normalized_legacy_tag(label)
                    if not tag_id:
                        continue
                    if tag_id not in item_tags:
                        item_tags.append(tag_id)
                    tags.setdefault(
                        tag_id,
                        {
                            "id": tag_id,
                            "name": label.strip(),
                            "description": "",
                        },
                    )
                damage_types = _legacy_attribute_value(item, "weapon_damage_types")
                if isinstance(damage_types, list):
                    for label in damage_types:
                        if not isinstance(label, str):
                            continue
                        tag_id = _normalized_legacy_tag(label)
                        if not tag_id:
                            continue
                        if tag_id not in item_tags:
                            item_tags.append(tag_id)
                        tags.setdefault(
                            tag_id,
                            {
                                "id": tag_id,
                                "name": label.strip(),
                                "description": "",
                            },
                        )
            attributes = item.get("attributes", item.get("facts", {}))
            if isinstance(attributes, dict):
                attributes.pop("weapon_type", None)
                attributes.pop("weapon_damage_types", None)
                attributes.pop("weapon_proficiency_growth_rate", None)
            item.pop("attribute_profile", None)
            item.pop("fact_profile", None)

    attributes = state.get("attributes", state.get("facts", {}))
    if isinstance(attributes, dict):
        attributes.pop("weapon_type", None)
        attributes.pop("weapon_damage_types", None)
        attributes.pop("weapon_proficiency_growth_rate", None)
        for definition in attributes.values():
            if isinstance(definition, dict):
                definition.pop("required_profile", None)
        for attribute_id in (
            "weapon_base_damage",
            "weapon_governing_stat",
            "weapon_reach",
            "weapon_proficiency",
        ):
            definition = attributes.get(attribute_id)
            if isinstance(definition, dict):
                definition["required"] = False
    return {"schema_version": 43, "state": state}


def _migrate_v43_to_v44(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    state.setdefault("item_templates", {})
    return {"schema_version": 44, "state": state}


def _migrate_v44_to_v45(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    for registry_name in ("items", "item_templates"):
        registry = state.get(registry_name, {})
        if not isinstance(registry, dict):
            continue
        for item in registry.values():
            if isinstance(item, dict):
                item.setdefault("storage_capacity_weight", None)
    return {"schema_version": 45, "state": state}


def _migrate_v45_to_v46(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    instances = state.get("instanced_sheets", {})
    if isinstance(instances, dict):
        for instance in instances.values():
            if isinstance(instance, dict):
                instance.setdefault(
                    "damage_taken_by_type",
                    {damage_type: 0 for damage_type in DAMAGE_TYPES},
                )
    return {"schema_version": 46, "state": state}


def _migrate_v46_to_v47(envelope: PersistedEnvelope) -> PersistedEnvelope:
    """Move item/condition inline effects into the canonical effect registry."""
    state = deepcopy(envelope["state"])
    effects = state.setdefault("standalone_effects", {})
    entries = state.setdefault("catalog_entries", {})
    if not isinstance(effects, dict):
        effects = {}
        state["standalone_effects"] = effects
    if not isinstance(entries, dict):
        entries = {}
        state["catalog_entries"] = entries

    effect_position = 1 + max(
        (
            int(entry.get("position", 0))
            for entry in entries.values()
            if isinstance(entry, dict) and entry.get("catalog") == "effects"
        ),
        default=-1,
    )

    def centralize(
        *,
        owner_registry: str,
        owner_id: str,
        templates: Any,
    ) -> list[str]:
        nonlocal effect_position
        if not isinstance(templates, list):
            return []
        effect_ids: list[str] = []
        for index, template in enumerate(templates):
            if not isinstance(template, dict):
                continue
            legacy_id = str(template.get("id") or index)
            identity = (
                f"{owner_registry}\0{owner_id}\0{legacy_id}\0{index}"
            ).encode("utf-8")
            effect_id = f"effect_migrated_{hashlib.sha1(identity).hexdigest()[:16]}"
            suffix = 2
            base_effect_id = effect_id
            while effect_id in effects:
                effect_id = f"{base_effect_id}_{suffix}"
                suffix += 1

            target = deepcopy(template.get("target", {}))
            if isinstance(target, dict) and target.get("root") == "sheet":
                target["root"] = "instance"
            effects[effect_id] = {
                "id": effect_id,
                "name": str(template.get("name") or "Migrated Effect"),
                "description": str(template.get("description") or ""),
                "scope": "instance",
                "target": target,
                "effect": deepcopy(template.get("effect", {})),
                "active": bool(template.get("active", True)),
                "lifecycle": deepcopy(
                    template.get(
                        "lifecycle",
                        {
                            "mode": "manual",
                            "remaining": None,
                            "expires_at": None,
                            "remove_when_source_inactive": False,
                            "notes": None,
                        },
                    )
                ),
                "stacking": {"mode": "unique", "max_stacks": None},
            }
            placement_id = f"effects:{effect_id}"
            entries.setdefault(
                placement_id,
                {
                    "id": placement_id,
                    "catalog": "effects",
                    "entry_id": effect_id,
                    "folder_id": None,
                    "position": effect_position,
                },
            )
            effect_position += 1
            effect_ids.append(effect_id)
        return effect_ids

    for registry_name in ("items", "item_templates"):
        registry = state.get(registry_name, {})
        if not isinstance(registry, dict):
            continue
        for owner_id, item in registry.items():
            if not isinstance(item, dict):
                continue
            templates = item.pop("augmentation_templates", [])
            existing_ids = item.get("effect_ids", [])
            if not isinstance(existing_ids, list):
                existing_ids = []
            item["effect_ids"] = list(
                dict.fromkeys(
                    [
                        *(str(effect_id) for effect_id in existing_ids),
                        *centralize(
                            owner_registry=registry_name,
                            owner_id=str(owner_id),
                            templates=templates,
                        ),
                    ]
                )
            )

    conditions = state.get("condition_presets", {})
    if isinstance(conditions, dict):
        for owner_id, condition in conditions.items():
            if not isinstance(condition, dict):
                continue
            templates = condition.pop("augmentation_templates", [])
            existing_ids = condition.get("effect_ids", [])
            if not isinstance(existing_ids, list):
                existing_ids = []
            condition["effect_ids"] = list(
                dict.fromkeys(
                    [
                        *(str(effect_id) for effect_id in existing_ids),
                        *centralize(
                            owner_registry="condition_presets",
                            owner_id=str(owner_id),
                            templates=templates,
                        ),
                    ]
                )
            )

    return {"schema_version": 47, "state": state}


def _migrate_v47_to_v48(envelope: PersistedEnvelope) -> PersistedEnvelope:
    """Move authored consumer formulas into the canonical formula registry."""
    state = deepcopy(envelope["state"])
    formulas = state.setdefault("formulas", {})
    entries = state.setdefault("catalog_entries", {})
    if not isinstance(formulas, dict):
        formulas = {}
        state["formulas"] = formulas
    if not isinstance(entries, dict):
        entries = {}
        state["catalog_entries"] = entries

    formula_position = 1 + max(
        (
            int(entry.get("position", 0))
            for entry in entries.values()
            if isinstance(entry, dict) and entry.get("catalog") == "formulas"
        ),
        default=-1,
    )

    for formula_id, definition in canonical_action_formula_definitions().items():
        formulas.setdefault(formula_id, asdict(definition))
        placement_id = f"formulas:{formula_id}"
        if placement_id in entries:
            continue
        entries[placement_id] = {
            "id": placement_id,
            "catalog": "formulas",
            "entry_id": formula_id,
            "folder_id": None,
            "position": formula_position,
        }
        formula_position += 1

    def centralize(raw: object, *, identity: str) -> object:
        nonlocal formula_position
        if not isinstance(raw, dict) or raw.get("type") == "formula_reference":
            return raw
        if not isinstance(raw.get("text"), str):
            return raw
        digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:16]
        base_formula_id = f"formula_migrated_{digest}"
        formula_id = base_formula_id
        suffix = 2
        while formula_id in formulas:
            formula_id = f"{base_formula_id}_{suffix}"
            suffix += 1
        formulas[formula_id] = {
            "id": formula_id,
            "formula": deepcopy(raw),
        }
        placement_id = f"formulas:{formula_id}"
        entries[placement_id] = {
            "id": placement_id,
            "catalog": "formulas",
            "entry_id": formula_id,
            "folder_id": None,
            "position": formula_position,
        }
        formula_position += 1
        return {"type": "formula_reference", "formula_id": formula_id}

    def centralize_attribute_values(registry_name: str, registry: object) -> None:
        if not isinstance(registry, dict):
            return
        for owner_id, owner in registry.items():
            if not isinstance(owner, dict):
                continue
            attributes = owner.get("attributes", owner.get("facts", {}))
            if not isinstance(attributes, dict):
                continue
            for attribute_id, bridge in attributes.items():
                if not isinstance(bridge, dict):
                    continue
                value = bridge.get("value")
                if isinstance(value, dict) and value.get("type") == "formula":
                    value["formula"] = centralize(
                        value.get("formula"),
                        identity=(
                            f"{registry_name}\0{owner_id}\0attributes\0"
                            f"{attribute_id}\0{bridge.get('relationship_id', '')}"
                        ),
                    )

    attributes = state.get("attributes", {})
    if isinstance(attributes, dict):
        for attribute_id, definition in attributes.items():
            if not isinstance(definition, dict):
                continue
            default_value = definition.get("default_value")
            if (
                isinstance(default_value, dict)
                and default_value.get("type") == "formula"
            ):
                default_value["formula"] = centralize(
                    default_value.get("formula"),
                    identity=f"attributes\0{attribute_id}\0default_value",
                )

    for registry_name in (
        "sheets",
        "instanced_sheets",
        "items",
        "item_templates",
        "actions",
    ):
        centralize_attribute_values(registry_name, state.get(registry_name, {}))

    actions = state.get("actions", {})
    if isinstance(actions, dict):
        formula_fields = {
            "amount",
            "max_value",
            "message",
            "min_value",
            "value",
        }
        for action_id, action in actions.items():
            if not isinstance(action, dict):
                continue
            for step_index, step in enumerate(action.get("steps", []) or []):
                if not isinstance(step, dict):
                    continue
                step_identity = str(step.get("step_id") or step_index)
                for field_name in formula_fields:
                    if field_name in step:
                        step[field_name] = centralize(
                            step[field_name],
                            identity=(
                                f"actions\0{action_id}\0{step_identity}\0{field_name}"
                            ),
                        )
                for roll_index, roll in enumerate(step.get("rolls", []) or []):
                    if isinstance(roll, dict) and "value" in roll:
                        roll["value"] = centralize(
                            roll["value"],
                            identity=(
                                f"actions\0{action_id}\0{step_identity}\0rolls\0"
                                f"{roll_index}"
                            ),
                        )

    effects = state.get("standalone_effects", {})
    if isinstance(effects, dict):
        for effect_id, definition in effects.items():
            if not isinstance(definition, dict):
                continue
            effect = definition.get("effect")
            if isinstance(effect, dict) and "value" in effect:
                effect["value"] = centralize(
                    effect["value"],
                    identity=f"standalone_effects\0{effect_id}\0value",
                )

    return {"schema_version": 48, "state": state}


def _migrate_v48_to_v49(envelope: PersistedEnvelope) -> PersistedEnvelope:
    from backend.state.models.xp_progression import XpProgression
    from backend.state.models.attribute import AttributeBridge, sheet_attribute_definitions

    state = deepcopy(envelope["state"])
    state.setdefault("xp_progression", asdict(XpProgression()))
    definition = sheet_attribute_definitions()["xp_growth_rate"]
    state.setdefault("attributes", {})[definition.id] = asdict(definition)
    for registry in ("sheets", "instanced_sheets"):
        for sheet in state.get(registry, {}).values():
            sheet.pop("xp_cap", None)
            sheet.setdefault("attributes", {}).setdefault(
                definition.id,
                asdict(AttributeBridge(
                    relationship_id="required_attribute_xp_growth_rate",
                    attribute_id=definition.id,
                    value=deepcopy(definition.default_value),
                    evaluated_value=1,
                )),
            )
    return {"schema_version": 49, "state": state}


def _migrate_v49_to_v50(envelope: PersistedEnvelope) -> PersistedEnvelope:
    from backend.state.models.xp_progression import XpProgression

    state = deepcopy(envelope["state"])
    config = state.setdefault("xp_progression", asdict(XpProgression()))
    old_defaults = {
        "mode": "tuning", "base_xp": 100, "growth_exponent": 2,
        "milestone_interval": 25, "milestone_multiplier": 1,
        "rounding": 10, "expression": "100 * @level ** 2",
    }
    if config == old_defaults:
        state["xp_progression"] = asdict(XpProgression())
    else:
        config.setdefault("growth_increase_per_milestone", 0.02)
    return {"schema_version": 50, "state": state}


def _migrate_v50_to_v51(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    config = state.setdefault("xp_progression", {})
    old_increase = config.pop("growth_increase_per_milestone", 0.02)
    config.setdefault("growth_multiplier_per_milestone", 1 + old_increase)
    return {"schema_version": 51, "state": state}


def _migrate_v51_to_v52(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    for record in state.get("kill_registry", {}).values():
        record.setdefault("quantity", 1)
    return {"schema_version": 52, "state": state}


def _migrate_v52_to_v53(envelope: PersistedEnvelope) -> PersistedEnvelope:
    """Move proficiency ownership from item/action Attributes onto actions."""

    state = deepcopy(envelope["state"])
    actions = state.get("actions", {})
    formulas = state.setdefault("formulas", {})

    def reference_value(subject: dict[str, Any], attribute_id: str) -> str | None:
        attributes = subject.get("attributes", {})
        bridge = attributes.get(attribute_id) if isinstance(attributes, dict) else None
        if not isinstance(bridge, dict):
            return None
        value = bridge.get("value")
        candidate = value.get("value") if isinstance(value, dict) else None
        if not isinstance(candidate, str) or not candidate:
            candidate = bridge.get("evaluated_value")
        return candidate if isinstance(candidate, str) and candidate else None

    item_grants: dict[str, list[tuple[dict[str, Any], dict[str, Any], str]]] = {}
    for registry_name in ("items", "item_templates"):
        registry = state.get(registry_name, {})
        if not isinstance(registry, dict):
            continue
        for item in registry.values():
            if not isinstance(item, dict):
                continue
            proficiency_id = reference_value(item, "weapon_proficiency")
            grants = item.get("action_grants", [])
            if proficiency_id and isinstance(grants, list):
                for grant in grants:
                    action_id = grant.get("action_id") if isinstance(grant, dict) else None
                    if isinstance(action_id, str):
                        item_grants.setdefault(action_id, []).append(
                            (item, grant, proficiency_id)
                        )
            attributes = item.get("attributes")
            if isinstance(attributes, dict):
                attributes.pop("weapon_proficiency", None)

    def rewrite_action(
        action: dict[str, Any],
        *,
        action_id: str,
        source_proficiency_id: str | None,
        source_gain_on_use: bool,
    ) -> None:
        action_proficiency_id = reference_value(action, "action_proficiency")
        attributes = action.get("attributes")
        if isinstance(attributes, dict):
            attributes.pop("action_proficiency", None)

        existing_bindings = action.get("proficiencies", [])
        bindings: list[dict[str, Any]] = []
        if isinstance(existing_bindings, list):
            bindings = [
                deepcopy(binding)
                for binding in existing_bindings
                if isinstance(binding, dict)
                and isinstance(binding.get("proficiency_id"), str)
                and binding["proficiency_id"]
            ]
        for proficiency_id, gain_on_use in (
            (action_proficiency_id, True),
            (source_proficiency_id, source_gain_on_use),
        ):
            if not proficiency_id:
                continue
            existing = next(
                (
                    binding
                    for binding in bindings
                    if binding["proficiency_id"] == proficiency_id
                ),
                None,
            )
            if existing is None:
                bindings.append(
                    {"proficiency_id": proficiency_id, "gain_on_use": gain_on_use}
                )
            elif gain_on_use:
                existing["gain_on_use"] = True
        action["proficiencies"] = bindings

        steps = action.get("steps", [])
        if isinstance(steps, list):
            migrated_steps = []
            for step in steps:
                if not isinstance(step, dict):
                    migrated_steps.append(step)
                    continue
                if (
                    step.get("type") == "gain_proficiency_use"
                    and step.get("proficiency_reference") == "source_item_weapon"
                ):
                    continue
                step.pop("proficiency_reference", None)
                migrated_steps.append(step)
            action["steps"] = migrated_steps

        replacements = {
            ("action", "resolved", "proficiency_modifier"): action_proficiency_id,
            ("source_item", "resolved", "proficiency_modifier"): source_proficiency_id,
        }
        formula_cache: dict[str, str] = {}

        def rewrite_formula(formula: dict[str, Any]) -> None:
            aliases = formula.get("aliases")
            if not isinstance(aliases, list):
                return
            retained = []
            text = formula.get("text", "")
            for alias in aliases:
                path = tuple(alias.get("path", [])) if isinstance(alias, dict) else ()
                if path not in replacements:
                    retained.append(alias)
                    continue
                proficiency_id = replacements[path]
                if proficiency_id:
                    alias["path"] = [
                        "action",
                        "resolved",
                        "proficiencies",
                        proficiency_id,
                        "modifier",
                    ]
                    retained.append(alias)
                elif isinstance(text, str):
                    text = re.sub(
                        rf"@{re.escape(str(alias.get('name', '')))}\b", "0", text
                    )
            formula["aliases"] = retained
            formula["text"] = text

        def walk(value: Any) -> None:
            if isinstance(value, list):
                for entry in value:
                    walk(entry)
                return
            if not isinstance(value, dict):
                return
            if value.get("type") == "formula_reference":
                original_id = value.get("formula_id")
                definition = formulas.get(original_id)
                if not isinstance(original_id, str) or not isinstance(definition, dict):
                    return
                original_formula = definition.get("formula")
                original_aliases = (
                    original_formula.get("aliases")
                    if isinstance(original_formula, dict)
                    else None
                )
                if not isinstance(original_aliases, list) or not any(
                    isinstance(alias, dict)
                    and tuple(alias.get("path", [])) in replacements
                    for alias in original_aliases
                ):
                    return
                if original_id not in formula_cache:
                    digest = hashlib.sha1(
                        f"{action_id}\0{original_id}".encode("utf-8")
                    ).hexdigest()[:16]
                    migrated_id = f"formula_action_proficiencies_{digest}"
                    migrated = deepcopy(definition)
                    migrated["id"] = migrated_id
                    formula = migrated.get("formula")
                    if isinstance(formula, dict):
                        rewrite_formula(formula)
                    formulas[migrated_id] = migrated
                    formula_cache[original_id] = migrated_id
                value["formula_id"] = formula_cache[original_id]
                return
            if "text" in value and "aliases" in value:
                rewrite_formula(value)
                return
            for entry in value.values():
                walk(entry)

        walk(action.get("steps", []))

    if isinstance(actions, dict):
        for original_action_id, original_action in list(actions.items()):
            if not isinstance(original_action, dict):
                continue
            grants = item_grants.get(original_action_id, [])
            grows_source = any(
                isinstance(step, dict)
                and step.get("type") == "gain_proficiency_use"
                and step.get("proficiency_reference") == "source_item_weapon"
                for step in original_action.get("steps", [])
            )
            source_ids = sorted({entry[2] for entry in grants})
            if len(source_ids) <= 1:
                rewrite_action(
                    original_action,
                    action_id=original_action_id,
                    source_proficiency_id=source_ids[0] if source_ids else None,
                    source_gain_on_use=grows_source,
                )
                continue

            for source_id in source_ids:
                digest = hashlib.sha1(
                    f"{original_action_id}\0{source_id}".encode("utf-8")
                ).hexdigest()[:10]
                migrated_action_id = f"{original_action_id}_proficiency_{digest}"
                migrated_action = deepcopy(original_action)
                migrated_action["id"] = migrated_action_id
                rewrite_action(
                    migrated_action,
                    action_id=migrated_action_id,
                    source_proficiency_id=source_id,
                    source_gain_on_use=grows_source,
                )
                actions[migrated_action_id] = migrated_action
                for _item, grant, proficiency_id in grants:
                    if proficiency_id == source_id:
                        grant["action_id"] = migrated_action_id
            rewrite_action(
                original_action,
                action_id=original_action_id,
                source_proficiency_id=None,
                source_gain_on_use=False,
            )

    attributes = state.get("attributes")
    if isinstance(attributes, dict):
        attributes.pop("weapon_proficiency", None)
        attributes.pop("action_proficiency", None)
    return {"schema_version": 53, "state": state}


def _migrate_v53_to_v54(envelope: PersistedEnvelope) -> PersistedEnvelope:
    # State construction observes existing values as unknown-source baselines.
    state = deepcopy(envelope["state"])
    state.setdefault("stat_point_history", {})
    return {"schema_version": 54, "state": state}


def _migrate_v54_to_v55(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    history = state.get("stat_point_history", {})
    if isinstance(history, dict):
        for entry in history.values():
            if not isinstance(entry, dict) or entry.get("kind") != "baseline":
                continue
            changes = entry.get("changes", {})
            if not isinstance(changes, dict):
                continue
            for parts in changes.values():
                if not isinstance(parts, dict):
                    continue
                imported = parts.pop("legacy_unknown", 0)
                if isinstance(imported, int) and not isinstance(imported, bool) and imported:
                    parts["starting"] = parts.get("starting", 0) + imported
            entry["reason"] = "Existing balance imported as starter points."
    return {"schema_version": 55, "state": state}


def _migrate_v55_to_v56(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = deepcopy(envelope["state"])
    proficiencies = state.get("proficiencies", {})
    if isinstance(proficiencies, dict):
        for proficiency in proficiencies.values():
            if isinstance(proficiency, dict):
                default_tags: list[str] = []
                if proficiency.get("category") == "weapon_family":
                    default_tags.append("weapon")
                    if proficiency.get("id") in {"long_swords", "short_swords"}:
                        default_tags.append("sword")
                    elif proficiency.get("id") == "knives":
                        default_tags.append("dagger")
                proficiency.setdefault("tags", default_tags)
    for registry_name in ("sheets", "instanced_sheets"):
        registry = state.get(registry_name, {})
        if not isinstance(registry, dict):
            continue
        for owner in registry.values():
            if not isinstance(owner, dict):
                continue
            bridges = owner.get("proficiencies", {})
            if not isinstance(bridges, dict):
                continue
            for bridge in bridges.values():
                if not isinstance(bridge, dict) or "growth_points" in bridge:
                    continue
                use_count = bridge.get("use_count", 0)
                growth_rate = bridge.get("growth_rate", 0)
                if (
                    isinstance(use_count, int)
                    and not isinstance(use_count, bool)
                    and isinstance(growth_rate, int | float)
                    and not isinstance(growth_rate, bool)
                    and isfinite(growth_rate)
                ):
                    bridge["growth_points"] = min(
                        1.0, max(0.0, use_count * float(growth_rate))
                    )
    return {"schema_version": 56, "state": state}


def _migrate_v60_to_v61(envelope: PersistedEnvelope) -> PersistedEnvelope:
    # Existing nodes are individually paid spells. Never infer rim membership.
    from backend.features.sigils.geometry import arrange, layout
    from backend.state.models.sigil import SigilNode
    state = envelope["state"]
    for record in state.get("sigils", {}).values():
        if record.get("legacy"):
            continue
        nodes = [SigilNode.from_dict(raw) for raw in record["nodes"]]
        try:
            arrange(nodes)
        except ValueError:
            # Keep historical charges readable even for drawings that now need repair.
            from math import pi
            layout(nodes)
            for node in nodes:
                node.area = pi * (node.diameter / 2) ** 2
                node.multiplier = node.diameter
        for raw, node in zip(record["nodes"], nodes):
            raw.update(rim=[], group_id=node.group_id, parent_id=node.parent_id,
                       area=node.area, multiplier=node.multiplier, invitation=None,
                       recipient_id=None, recipient_name="", requested_spell=None)
        record["revision"] = record.get("revision", 0) + 1
    return {"schema_version": 61, "state": state}


def _migrate_v59_to_v60(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = envelope["state"]
    authors = [s for s in state.get("instanced_sheets", {}).values() if s.get("can_inscribe_sigils")]
    if len(authors) > 1:
        for sheet in authors:
            sheet["can_inscribe_sigils"] = False
    for sigil in state.get("sigils", {}).values():
        sigil["creator_id"] = sigil["owner_instance_id"]
        sigil["access_instance_ids"] = []
        sigil["legacy"] = True
    return {"schema_version": 60, "state": state}


def _migrate_v58_to_v59(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = envelope["state"]
    for instance in state.get("instanced_sheets", {}).values():
        instance.setdefault("can_inscribe_sigils", False)
    return {"schema_version": 59, "state": state}


def _migrate_v57_to_v58(envelope: PersistedEnvelope) -> PersistedEnvelope:
    state = envelope["state"]
    state.setdefault("sigils", {})
    return {"schema_version": 58, "state": state}


def _migrate_v56_to_v57(envelope: PersistedEnvelope) -> PersistedEnvelope:
    """Promote item templates to independent, private item definitions."""
    state = deepcopy(envelope["state"])
    items = state.setdefault("items", {})
    templates = state.setdefault("item_templates", {})
    if not isinstance(items, dict) or not isinstance(templates, dict):
        state["item_templates"] = {}
        return {"schema_version": 57, "state": state}
    if not templates:
        folders = state.get("catalog_folders", {})
        if isinstance(folders, dict):
            for folder_id, folder in list(folders.items()):
                if isinstance(folder, dict) and folder.get("catalog") == "item_templates":
                    folders.pop(folder_id, None)
        entries = state.get("catalog_entries", {})
        if isinstance(entries, dict):
            for placement_id, entry in list(entries.items()):
                if isinstance(entry, dict) and entry.get("catalog") == "item_templates":
                    entries.pop(placement_id, None)
        state["item_templates"] = {}
        return {"schema_version": 57, "state": state}

    def available_id(preferred: str, occupied: set[str]) -> str:
        if preferred not in occupied:
            occupied.add(preferred)
            return preferred
        suffix = 1
        while f"{preferred}{suffix}" in occupied:
            suffix += 1
        result = f"{preferred}{suffix}"
        occupied.add(result)
        return result

    def available_name(preferred: str, occupied: set[str]) -> str:
        if preferred.casefold() not in occupied:
            occupied.add(preferred.casefold())
            return preferred
        match = re.fullmatch(r"(.*?)(\d+)", preferred)
        base = match.group(1) if match and match.group(1) else preferred
        suffix = int(match.group(2)) + 1 if match and match.group(1) else 1
        while f"{base}{suffix}".casefold() in occupied:
            suffix += 1
        result = f"{base}{suffix}"
        occupied.add(result.casefold())
        return result

    occupied_item_ids = set(items)
    occupied_names = {
        str(item.get("name", "")).strip().casefold()
        for item in items.values()
        if isinstance(item, dict)
    }
    migrated_ids: dict[str, str] = {}
    for template_id, template in templates.items():
        if not isinstance(template, dict):
            continue
        item_id = available_id(str(template_id), occupied_item_ids)
        migrated_ids[str(template_id)] = item_id
        item = deepcopy(template)
        item["id"] = item_id
        name = str(item.get("name", template_id)).strip() or str(template_id)
        item["name"] = available_name(name, occupied_names)
        item["player_catalog_access"] = {"mode": "none", "instance_ids": []}
        item["approval_status"] = "approved"
        item["submitted_by_instance_id"] = None
        item["submitted_by_name"] = None
        attributes = item.get("attributes", {})
        if isinstance(attributes, dict):
            for attribute_id, bridge in attributes.items():
                if not isinstance(bridge, dict):
                    continue
                digest = hashlib.sha1(
                    f"{item_id}\0{attribute_id}".encode("utf-8")
                ).hexdigest()[:16]
                bridge["relationship_id"] = f"migrated_item_attribute_{digest}"
        items[item_id] = item

    folders = state.setdefault("catalog_folders", {})
    entries = state.setdefault("catalog_entries", {})
    if isinstance(folders, dict) and isinstance(entries, dict) and migrated_ids:
        occupied_folder_ids = set(folders)
        item_root_names = {
            str(folder.get("name", "")).casefold()
            for folder in folders.values()
            if isinstance(folder, dict)
            and folder.get("catalog") == "items"
            and folder.get("parent_id") is None
        }
        root_name = available_name("Former Templates", item_root_names)
        root_id = available_id("items_former_templates", occupied_folder_ids)
        root_positions = [
            folder.get("position", 0)
            for folder in folders.values()
            if isinstance(folder, dict)
            and folder.get("catalog") == "items"
            and folder.get("parent_id") is None
            and isinstance(folder.get("position", 0), int)
        ]
        folders[root_id] = {
            "id": root_id,
            "catalog": "items",
            "name": root_name,
            "parent_id": None,
            "position": max(root_positions, default=-1) + 1,
        }

        template_folders = {
            folder_id: folder
            for folder_id, folder in list(folders.items())
            if isinstance(folder, dict) and folder.get("catalog") == "item_templates"
        }
        folder_ids = {
            folder_id: available_id(
                f"items_from_templates_{folder_id}", occupied_folder_ids
            )
            for folder_id in template_folders
        }
        for old_id, folder in template_folders.items():
            new_id = folder_ids[old_id]
            old_parent = folder.get("parent_id")
            folders[new_id] = {
                **deepcopy(folder),
                "id": new_id,
                "catalog": "items",
                "parent_id": folder_ids.get(old_parent, root_id),
            }

        template_placements = {
            str(entry.get("entry_id")): entry
            for entry in entries.values()
            if isinstance(entry, dict) and entry.get("catalog") == "item_templates"
        }
        for old_id, new_id in migrated_ids.items():
            placement = template_placements.get(old_id, {})
            entries[f"items:{new_id}"] = {
                "id": f"items:{new_id}",
                "catalog": "items",
                "entry_id": new_id,
                "folder_id": folder_ids.get(placement.get("folder_id"), root_id),
                "position": placement.get("position", 0),
            }
        for folder_id in template_folders:
            folders.pop(folder_id, None)
        for placement_id, entry in list(entries.items()):
            if isinstance(entry, dict) and entry.get("catalog") == "item_templates":
                entries.pop(placement_id, None)

    state["item_templates"] = {}
    return {"schema_version": 57, "state": state}


MIGRATIONS: dict[int, Migration] = {
    0: _migrate_v0_to_v1,
    1: _migrate_v1_to_v2,
    2: _migrate_v2_to_v3,
    3: _migrate_v3_to_v4,
    4: _migrate_v4_to_v5,
    5: _migrate_v5_to_v6,
    6: _migrate_v6_to_v7,
    7: _migrate_v7_to_v8,
    8: _migrate_v8_to_v9,
    9: _migrate_v9_to_v10,
    10: _migrate_v10_to_v11,
    11: _migrate_v11_to_v12,
    12: _migrate_v12_to_v13,
    13: _migrate_v13_to_v14,
    14: _migrate_v14_to_v15,
    15: _migrate_v15_to_v16,
    16: _migrate_v16_to_v17,
    17: _migrate_v17_to_v18,
    18: _migrate_v18_to_v19,
    19: _migrate_v19_to_v20,
    20: _migrate_v20_to_v21,
    21: _migrate_v21_to_v22,
    22: _migrate_v22_to_v23,
    23: _migrate_v23_to_v24,
    24: _migrate_v24_to_v25,
    25: _migrate_v25_to_v26,
    26: _migrate_v26_to_v27,
    27: _migrate_v27_to_v28,
    28: _migrate_v28_to_v29,
    29: _migrate_v29_to_v30,
    30: _migrate_v30_to_v31,
    31: _migrate_v31_to_v32,
    32: _migrate_v32_to_v33,
    33: _migrate_v33_to_v34,
    34: _migrate_v34_to_v35,
    35: _migrate_v35_to_v36,
    36: _migrate_v36_to_v37,
    37: _migrate_v37_to_v38,
    38: _migrate_v38_to_v39,
    39: _migrate_v39_to_v40,
    40: _migrate_v40_to_v41,
    41: _migrate_v41_to_v42,
    42: _migrate_v42_to_v43,
    43: _migrate_v43_to_v44,
    44: _migrate_v44_to_v45,
    45: _migrate_v45_to_v46,
    46: _migrate_v46_to_v47,
    47: _migrate_v47_to_v48,
    48: _migrate_v48_to_v49,
    49: _migrate_v49_to_v50,
    50: _migrate_v50_to_v51,
    51: _migrate_v51_to_v52,
    52: _migrate_v52_to_v53,
    53: _migrate_v53_to_v54,
    54: _migrate_v54_to_v55,
    55: _migrate_v55_to_v56,
    56: _migrate_v56_to_v57,
    57: _migrate_v57_to_v58,
    58: _migrate_v58_to_v59,
    59: _migrate_v59_to_v60,
    60: _migrate_v60_to_v61,
}


def build_persisted_state(state: dict[str, Any]) -> PersistedEnvelope:
    return {
        "schema_version": CURRENT_STATE_SCHEMA_VERSION,
        "state": state,
    }


def migrate_persisted_state(raw: Any) -> StateMigrationResult:
    if not isinstance(raw, dict):
        raise PersistedStateError("Persisted state must be a JSON object.")

    if "schema_version" not in raw:
        envelope: PersistedEnvelope = {
            "schema_version": 0,
            "state": raw,
        }
    else:
        version = raw.get("schema_version")
        state = raw.get("state")
        if not isinstance(version, int) or isinstance(version, bool):
            raise PersistedStateError("Persisted state schema_version must be an integer.")
        if not isinstance(state, dict):
            raise PersistedStateError("Persisted state envelope must contain an object state.")
        envelope = {
            "schema_version": version,
            "state": state,
        }

    source_version = envelope["schema_version"]
    if source_version > CURRENT_STATE_SCHEMA_VERSION:
        raise PersistedStateError(
            "Persisted state schema version "
            f"{source_version} is newer than supported version "
            f"{CURRENT_STATE_SCHEMA_VERSION}."
        )

    while envelope["schema_version"] < CURRENT_STATE_SCHEMA_VERSION:
        version = envelope["schema_version"]
        migration = MIGRATIONS.get(version)
        if migration is None:
            raise PersistedStateError(
                f"No persisted state migration is registered for version {version}."
            )
        envelope = migration(envelope)

    state = envelope.get("state")
    if not isinstance(state, dict):
        raise PersistedStateError("Migrated persisted state must contain an object state.")

    return StateMigrationResult(
        state=state,
        source_version=source_version,
        migrated=source_version != CURRENT_STATE_SCHEMA_VERSION,
    )
