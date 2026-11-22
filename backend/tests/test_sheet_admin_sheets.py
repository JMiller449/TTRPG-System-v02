import asyncio
from copy import deepcopy

import pytest

from backend.features.chat import service as chat_service
from backend.features.sheet_access import service as sheet_access_service
from backend.features.sheet_admin.sheets.schema import ResistancesPayload
from backend.routes.ws import handle_client_payload, websocket_sessions
from backend.state.default_actions import required_sheet_action_ids
from backend.state.models.access_code import SheetAccessCode
from backend.state.models.action import Action
from backend.state.models.attribute import (
    AttributeBridge,
    AttributeDefinition,
    AttributeValue,
    synchronize_required_sheet_attributes,
)
from backend.state.models.augmentation import Augmentation, StandaloneEffectApplication
from backend.state.models.condition import ActiveCondition
from backend.state.models.encounter import EncounterPreset
from backend.state.models.item import Item
from backend.state.models.proficiency import Proficiency, ProficiencyBridge
from backend.state.models.shared import Bridge
from backend.state.models.sheet import InstancedSheet, Sheet
from backend.state.store import DEFAULT_STATE, StateSingleton


class FakeWebSocket:
    def __init__(self) -> None:
        self.accepted = False
        self.sent_messages: list[dict] = []

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, payload: dict) -> None:
        self.sent_messages.append(payload)
        if payload.get("type") == "chat_message":
            chat_service.roll20_chat_bridge.acknowledge_delivery(
                chat_service.Roll20ChatDelivery(
                    message_id=payload["message_id"],
                    success=True,
                    type="chat_delivery",
                ),
                websocket=self,
            )

    async def receive_text(self) -> str:
        raise RuntimeError("receive_text not implemented for FakeWebSocket")


def _reset_state() -> None:
    StateSingleton._state = deepcopy(DEFAULT_STATE)


async def _connect_assigned_player(
    websocket: FakeWebSocket,
    *,
    sheet_id: str = "mage_template",
    instance_id: str = "mage_instance",
) -> None:
    await websocket_sessions.connect(websocket, role="player")
    await websocket_sessions.assign_player_sheet(
        websocket,
        sheet_id=sheet_id,
        instance_id=instance_id,
    )


def _formula_payload(text: str, aliases: list[dict] | None = None) -> dict:
    return {
        "aliases": aliases,
        "text": text,
    }


def _resistances_payload(**overrides: float) -> dict:
    payload = {
        "resistance": 0.0,
        "physical": 0.0,
        "magical": 0.0,
        "slashing": 0.0,
        "bludgeoning": 0.0,
        "piercing": 0.0,
        "arcane": 0.0,
        "fire": 0.0,
        "water": 0.0,
        "earth": 0.0,
        "wind": 0.0,
        "light": 0.0,
        "dark": 0.0,
        "lightning": 0.0,
        "ice": 0.0,
        "time": 0.0,
        "gravity": 0.0,
        "psychic": 0.0,
    }
    payload.update(overrides)
    return payload


@pytest.mark.parametrize("value", [-0.01, 1.01, float("inf"), float("nan")])
def test_resistance_payload_rejects_values_outside_zero_to_one(value: float) -> None:
    with pytest.raises(ValueError):
        ResistancesPayload(**_resistances_payload(fire=value))


def _sheet_payload(
    sheet_id: str = "mage_template",
    name: str = "Mage Template",
    notes: str = "",
) -> dict:
    return {
        "id": sheet_id,
        "name": name,
        "notes": notes,
        "dm_only": False,
        "xp_given_when_slayed": 25,
        "xp_cap": "A",
        "racial_hp_multiplier": 1.0,
        "proficiencies": {},
        "items": {},
        "stats": {
            "strength": 10,
            "dexterity": 11,
            "constitution": 12,
            "perception": 13,
            "arcane": 14,
            "will": 15,
            "lifting": _formula_payload("@strength * 2"),
            "carry_weight": _formula_payload("@strength * 3"),
            "acrobatics": _formula_payload("@dexterity"),
            "stamina": _formula_payload("@constitution"),
            "reaction_time": _formula_payload("@dexterity"),
            "health": _formula_payload("@constitution * 10"),
            "endurance": _formula_payload("@constitution * 2"),
            "pain_tolerance": _formula_payload("@will"),
            "sight_distance": _formula_payload("@perception * 4"),
            "intuition": _formula_payload("@perception"),
            "registration": _formula_payload("@arcane"),
            "mana": _formula_payload("@arcane * 8"),
            "control": _formula_payload("@arcane"),
            "sensitivity": _formula_payload("@arcane"),
            "charisma": _formula_payload("@will"),
            "mental_fortitude": _formula_payload("@will * 2"),
            "courage": _formula_payload("@will"),
        },
        "resistances": _resistances_payload(),
        "slayed_record": {},
        "actions": {},
    }


def _proficiency_payload(proficiency_id: str = "magic_prof") -> dict:
    return {
        "id": proficiency_id,
        "name": proficiency_id.replace("_", " ").title(),
        "description": "Test proficiency.",
    }


def test_dm_can_create_sheet(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            payload = _sheet_payload(notes="GM-only template notes.")
            payload["profile"] = {
                "species": "  High Elf  ",
                "background": "Archivist",
                "backstory": "Raised among the old libraries.",
            }
            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet",
                    "sheet": payload,
                },
            )

            sheet = StateSingleton.getState().sheets["mage_template"]
            assert sheet.name == "Mage Template"
            assert sheet.notes == "GM-only template notes."
            assert sheet.profile.species == "High Elf"
            assert sheet.profile.background == "Archivist"
            assert "baseline_check_strength" in StateSingleton.getState().actions
            assert "attack" not in StateSingleton.getState().actions
            assert "parry" not in StateSingleton.getState().actions
            assert "weapon_attack" in StateSingleton.getState().actions
            assert "weapon_damage" in StateSingleton.getState().actions
            assert (
                StateSingleton.getState()
                .actions["baseline_check_strength"]
                .roll_mode_kind
                == "check"
            )
            assert (
                StateSingleton.getState().actions["weapon_attack"].roll_mode_kind
                == "check"
            )
            block_reference = (
                StateSingleton.getState().actions["block"].steps[0].rolls[0].value
            )
            assert StateSingleton.getState().formulas[
                block_reference.formula_id
            ].formula.aliases[0].path == ["sheet", "stats", "strength"]
            assert sheet.actions["default_baseline_check_strength"].entry_id == (
                "baseline_check_strength"
            )
            assert sheet.actions["default_dodge"].entry_id == "dodge"
            assert sheet.actions["default_block"].entry_id == "block"
            assert "default_attack" not in sheet.actions
            assert "default_parry" not in sheet.actions
            assert "default_weapon_attack" not in sheet.actions
            sheet_op = next(
                op
                for op in websocket.sent_messages[0]["ops"]
                if op["path"] == "/sheets/mage_template"
            )
            assert sheet_op["op"] == "add"
            assert sheet_op["value"]["id"] == "mage_template"
            assert sheet_op["value"]["profile"]["species"] == "High Elf"
            projection_op = next(
                op
                for op in websocket.sent_messages[0]["ops"]
                if op["path"] == "/sheets/mage_template/evaluated_stats"
            )
            assert projection_op["path"] == "/sheets/mage_template/evaluated_stats"
            assert projection_op["value"]["strength"] == 10
            assert {
                op["path"]
                for op in websocket.sent_messages[0]["ops"]
                if op["path"].startswith("/actions/")
            } == {
                "/actions/baseline_check_strength",
                "/actions/baseline_check_dexterity",
                "/actions/baseline_check_constitution",
                "/actions/baseline_check_perception",
                "/actions/baseline_check_arcane",
                "/actions/baseline_check_will",
                "/actions/dodge",
                "/actions/block",
                "/actions/weapon_attack",
                "/actions/weapon_damage",
                "/actions/weapon_parry",
                "/actions/weapon_contest",
            }
            assert websocket.sent_messages[0]["type"] == "state_patch"
            assert websocket.sent_messages[0]["request_id"] == "req-1"
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_sheet_create_and_update_save_authored_attributes_atomically(
    monkeypatch,
) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")
            await handle_client_payload(
                websocket,
                {
                    "type": "create_attribute",
                    "attribute": {
                        "id": "combat_rating",
                        "name": "Combat Rating",
                        "subject_types": ["sheet"],
                        "value_type": "number",
                        "default_value": {
                            "type": "formula",
                            "formula": {
                                "aliases": [
                                    {
                                        "name": "strength",
                                        "path": ["stats", "strength"],
                                    },
                                    {
                                        "name": "dexterity",
                                        "path": ["stats", "dexterity"],
                                    },
                                ],
                                "text": "@strength + @dexterity",
                            },
                        },
                    },
                },
            )
            assert websocket.sent_messages[-1]["type"] == "state_patch"
            assert "combat_rating" in StateSingleton.getState().attributes
            payload = _sheet_payload()
            payload["attributes"] = {
                "combat_rating": {
                    "relationship_id": "sheet-attribute-combat-rating",
                    "attribute_id": "combat_rating",
                    "value": {
                        "type": "formula",
                        "formula": {
                            "aliases": [
                                {
                                    "name": "strength",
                                    "path": ["stats", "strength"],
                                },
                                {
                                    "name": "dexterity",
                                    "path": ["stats", "dexterity"],
                                },
                            ],
                            "text": "@strength + @dexterity",
                        },
                    },
                }
            }
            await handle_client_payload(
                websocket,
                {"type": "create_sheet", "sheet": payload},
            )

            sheet = StateSingleton.getState().sheets["mage_template"]
            assert sheet.attributes["combat_rating"].evaluated_value == 21
            assert "amount_of_reactions" in sheet.attributes
            assert websocket.sent_messages[-1]["type"] == "state_patch"
            created = next(
                op["value"]
                for op in websocket.sent_messages[-1]["ops"]
                if op["path"] == "/sheets/mage_template"
            )
            assert created["attributes"]["combat_rating"]["evaluated_value"] == 21

            payload["name"] = "Updated Mage Template"
            payload["attributes"]["combat_rating"]["value"] = {
                "type": "number",
                "value": 30,
            }
            await handle_client_payload(
                websocket,
                {
                    "type": "update_sheet",
                    "sheet_id": "mage_template",
                    "sheet": payload,
                },
            )
            updated = StateSingleton.getState().sheets["mage_template"]
            assert updated.name == "Updated Mage Template"
            assert updated.attributes["combat_rating"].relationship_id == (
                "sheet-attribute-combat-rating"
            )
            assert updated.attributes["combat_rating"].evaluated_value == 30
            assert websocket.sent_messages[-1]["type"] == "state_patch"
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_sheet_create_rejects_cross_stat_attribute_dependency_cycle(
    monkeypatch,
) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")
            await handle_client_payload(
                websocket,
                {
                    "type": "create_attribute",
                    "attribute": {
                        "id": "health_bonus",
                        "name": "Health Bonus",
                        "subject_types": ["sheet"],
                        "value_type": "number",
                        "default_value": {
                            "type": "formula",
                            "formula": {
                                "aliases": [
                                    {"name": "health", "path": ["stats", "health"]}
                                ],
                                "text": "@health",
                            },
                        },
                    },
                },
            )
            assert websocket.sent_messages[-1]["type"] == "state_patch"
            assert "health_bonus" in StateSingleton.getState().attributes
            payload = _sheet_payload()
            payload["stats"]["health"] = _formula_payload(
                "@health_bonus",
                [{"name": "health_bonus", "path": ["attributes", "health_bonus"]}],
            )
            payload["attributes"] = {
                "health_bonus": {
                    "relationship_id": "sheet-attribute-health-bonus",
                    "attribute_id": "health_bonus",
                    "value": {
                        "type": "formula",
                        "formula": {
                            "aliases": [
                                {"name": "health", "path": ["stats", "health"]}
                            ],
                            "text": "@health",
                        },
                    },
                }
            }
            await handle_client_payload(
                websocket,
                {"type": "create_sheet", "sheet": payload},
            )

            assert websocket.sent_messages[-1]["type"] == "error"
            assert "dependency cycle" in websocket.sent_messages[-1]["reason"]
            assert "mage_template" not in StateSingleton.getState().sheets
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_set_sheet_notes(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "set_sheet_notes",
                    "sheet_id": "mage_template",
                    "notes": "Visible to the GM as backend template notes.",
                },
            )

            assert state.sheets["mage_template"].notes == (
                "Visible to the GM as backend template notes."
            )
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "ops": [
                        {
                            "op": "set",
                            "path": "/sheets/mage_template/notes",
                            "value": "Visible to the GM as backend template notes.",
                        }
                    ],
                    "state_version": 1,
                    "type": "state_patch",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_player_cannot_set_sheet_notes(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "set_sheet_notes",
                    "sheet_id": "mage_template",
                    "notes": "Player edit attempt.",
                },
            )

            assert state.sheets["mage_template"].notes == ""
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Only a DM can edit backend notes.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_set_sheet_notes_rejects_missing_sheet(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "set_sheet_notes",
                    "sheet_id": "missing",
                    "notes": "No sheet exists.",
                },
            )

            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Sheet 'missing' does not exist.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_default_baseline_check_executes_as_sheet_action(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            await chat_service.roll20_chat_bridge.reset()
            websocket = FakeWebSocket()
            bridge_socket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")
            await chat_service.roll20_chat_bridge.connect(bridge_socket)

            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet",
                    "sheet": _sheet_payload(),
                },
            )
            await handle_client_payload(
                websocket,
                {
                    "type": "perform_action",
                    "sheet_id": "mage_template",
                    "action_id": "baseline_check_strength",
                },
            )

            assert websocket.sent_messages[-1] == {
                "response_id": None,
                "sheet_id": "mage_template",
                "action_id": "baseline_check_strength",
                "applied_mutations": [],
                "emitted_messages": [
                    "&{template:simple} {{rname=Strength Check}} "
                    "{{r1=[[(1d100 / 100) * (10)]]}} {{normal=1}} "
                    "{{charname=Mage Template}}"
                ],
                "type": "action_executed",
                "request_id": "req-2",
            }
            assert bridge_socket.sent_messages == [
                {
                    "message_id": bridge_socket.sent_messages[0]["message_id"],
                    "message": (
                        "&{template:simple} {{rname=Strength Check}} "
                        "{{r1=[[(1d100 / 100) * (10)]]}} {{normal=1}} "
                        "{{charname=Mage Template}}"
                    ),
                    "type": "chat_message",
                    "request_id": "req-2",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_default_dodge_and_block_presets_execute_as_sheet_actions(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            await chat_service.roll20_chat_bridge.reset()
            websocket = FakeWebSocket()
            bridge_socket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")
            await chat_service.roll20_chat_bridge.connect(bridge_socket)

            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet",
                    "sheet": _sheet_payload(),
                },
            )
            for action_id in ("dodge", "block"):
                await handle_client_payload(
                    websocket,
                    {
                        "type": "perform_action",
                        "sheet_id": "mage_template",
                        "action_id": action_id,
                    },
                )

            assert websocket.sent_messages[-1] == {
                "response_id": None,
                "sheet_id": "mage_template",
                "action_id": "block",
                "applied_mutations": [],
                "emitted_messages": [
                    "&{template:simple} {{rname=Block}} "
                    "{{r1=[[floor((10) * (1d100 / 100))]]}} {{normal=1}} "
                    "{{charname=Mage Template}}"
                ],
                "type": "action_executed",
                "request_id": "req-3",
            }
            assert bridge_socket.sent_messages == [
                {
                    "message_id": bridge_socket.sent_messages[0]["message_id"],
                    "message": (
                        "&{template:simple} {{rname=Dodge}} "
                        "{{r1=[[floor((11) * (1d100 / 100))]]}} {{normal=1}} "
                        "{{charname=Mage Template}}"
                    ),
                    "type": "chat_message",
                    "request_id": "req-2",
                },
                {
                    "message_id": bridge_socket.sent_messages[1]["message_id"],
                    "message": (
                        "&{template:simple} {{rname=Block}} "
                        "{{r1=[[floor((10) * (1d100 / 100))]]}} {{normal=1}} "
                        "{{charname=Mage Template}}"
                    ),
                    "type": "chat_message",
                    "request_id": "req-3",
                },
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_update_sheet(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "update_sheet",
                    "sheet_id": "mage_template",
                    "sheet": _sheet_payload(name="Renamed Mage"),
                },
            )

            assert state.sheets["mage_template"].name == "Renamed Mage"
            sheet_op = next(
                op
                for op in websocket.sent_messages[0]["ops"]
                if op["path"] == "/sheets/mage_template"
            )
            assert sheet_op == {
                "op": "set",
                "path": "/sheets/mage_template",
                "value": sheet_op["value"],
            }
            assert {
                bridge.entry_id
                for bridge in state.sheets["mage_template"].actions.values()
            }.issuperset(required_sheet_action_ids())
            assert any(
                op["path"] == "/sheets/mage_template/evaluated_stats"
                for op in websocket.sent_messages[0]["ops"]
            )
            assert sheet_op["value"]["name"] == "Renamed Mage"
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_update_sheet_replaces_attribute_bridges_from_complete_payload(
    monkeypatch,
) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.attributes["level"] = AttributeDefinition(
                id="level",
                name="Level",
                description="Character level.",
                subject_types=["sheet"],
                value_type="number",
                default_value=AttributeValue(type="number", value=1),
            )
            state.attributes["movement"] = AttributeDefinition(
                id="movement",
                name="Movement",
                description="Manual movement note.",
                subject_types=["sheet"],
                value_type="number",
                default_value=AttributeValue(type="number", value=0),
            )
            sheet = Sheet.from_dict(_sheet_payload())
            sheet.attributes["level"] = AttributeBridge(
                relationship_id="sheet_attribute_level",
                attribute_id="level",
                value=AttributeValue(type="number", value=2),
            )
            sheet.attributes["movement"] = AttributeBridge(
                relationship_id="sheet_attribute_movement",
                attribute_id="movement",
                value=AttributeValue(type="number", value=30),
            )
            state.sheets["mage_template"] = sheet
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            payload = _sheet_payload(name="Renamed Mage")
            payload["attributes"] = {
                "level": {
                    "relationship_id": "sheet_attribute_level",
                    "attribute_id": "level",
                    "value": {"type": "number", "value": 5},
                }
            }

            await handle_client_payload(
                websocket,
                {
                    "type": "update_sheet",
                    "sheet_id": "mage_template",
                    "sheet": payload,
                },
            )

            updated = state.sheets["mage_template"]
            assert updated.name == "Renamed Mage"
            assert updated.attributes["level"].value.value == 5
            assert updated.attributes["level"].evaluated_value == 5
            assert "movement" not in updated.attributes
            assert "amount_of_reactions" in updated.attributes
            assert websocket.sent_messages[0]["type"] == "state_patch"
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_delete_sheet(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "delete_sheet",
                    "sheet_id": "mage_template",
                },
            )

            assert "mage_template" not in state.sheets
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "ops": [
                        {
                            "op": "remove",
                            "path": "/sheets/mage_template",
                            "value": None,
                        }
                    ],
                    "state_version": 1,
                    "type": "state_patch",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_delete_sheet_rejects_instance_dependency(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            state.encounter_presets["mage_encounter"] = EncounterPreset.from_dict(
                {
                    "id": "mage_encounter",
                    "name": "Mage Encounter",
                    "entries": [{"template_id": "mage_template", "count": 1}],
                    "updated_at": "2026-06-28T00:00:00Z",
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {"type": "delete_sheet", "sheet_id": "mage_template"},
            )

            assert "mage_template" in state.sheets
            assert state.encounter_presets["mage_encounter"].entries[0].template_id == (
                "mage_template"
            )
            assert websocket.sent_messages[0]["reason"] == (
                "Sheet 'mage_template' cannot be deleted while referenced by "
                "spawned instances: mage_instance. Despawn those instances first."
            )
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_delete_sheet_removes_encounter_preset_references(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.sheets["other_template"] = Sheet.from_dict(
                _sheet_payload("other_template")
            )
            state.encounter_presets["mixed_encounter"] = EncounterPreset.from_dict(
                {
                    "id": "mixed_encounter",
                    "name": "Mixed Encounter",
                    "entries": [
                        {"template_id": "mage_template", "count": 2},
                        {"template_id": "other_template", "count": 1},
                    ],
                    "updated_at": "2026-06-28T00:00:00Z",
                }
            )
            state.encounter_presets["mage_encounter"] = EncounterPreset.from_dict(
                {
                    "id": "mage_encounter",
                    "name": "Mage Encounter",
                    "entries": [{"template_id": "mage_template", "count": 1}],
                    "updated_at": "2026-06-28T00:00:00Z",
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {"type": "delete_sheet", "sheet_id": "mage_template"},
            )

            assert "mage_template" not in state.sheets
            assert "mage_encounter" not in state.encounter_presets
            mixed_encounter = state.encounter_presets["mixed_encounter"]
            assert [
                (entry.template_id, entry.count) for entry in mixed_encounter.entries
            ] == [("other_template", 1)]
            assert mixed_encounter.updated_at != "2026-06-28T00:00:00Z"
            assert [
                (operation["op"], operation["path"])
                for operation in websocket.sent_messages[0]["ops"]
            ] == [
                ("remove", "/encounter_presets/mage_encounter"),
                ("set", "/encounter_presets/mixed_encounter"),
                ("remove", "/sheets/mage_template"),
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_create_instanced_sheet(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            payload = _sheet_payload()
            payload["profile"] = {
                "species": "High Elf",
                "height": "6 ft 1 in",
                "weight": "175 lb",
                "backstory": "Template history.",
            }
            state.sheets["mage_template"] = Sheet.from_dict(payload)
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "create_instanced_sheet",
                    "instance_id": "mage_instance",
                    "parent_sheet_id": "mage_template",
                    "notes": "Instance table notes.",
                    "health": 100,
                    "mana": 20,
                },
            )

            instance = state.instanced_sheets["mage_instance"]
            assert instance.parent_id == "mage_template"
            assert instance.notes == "Instance table notes."
            assert instance.profile == state.sheets["mage_template"].profile
            assert instance.profile is not state.sheets["mage_template"].profile
            assert instance.profile.height == "6 ft 1 in"
            assert instance.health == 100
            assert instance.mana == 20
            assert instance.resistances.fire == 0.0
            assert instance.augments == {}
            assert instance.stats == state.sheets["mage_template"].stats
            assert instance.stats is not state.sheets["mage_template"].stats
            assert instance.items == state.sheets["mage_template"].items
            instance_payload = websocket.sent_messages[0]["ops"][0]["value"]
            assert instance_payload["stats"]["strength"] == 10
            assert instance_payload["items"] == {}
            assert instance_payload["profile"]["species"] == "High Elf"
            assert websocket.sent_messages[0]["request_id"] == "req-1"
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_instanced_sheet_defaults_are_evaluated_and_copied_by_backend(
    monkeypatch,
) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            payload = _sheet_payload()
            payload["stats"]["health"]["aliases"] = [
                {"name": "constitution", "path": ["stats", "constitution"]}
            ]
            payload["stats"]["mana"]["aliases"] = [
                {"name": "arcane", "path": ["stats", "arcane"]}
            ]
            payload["resistances"]["fire"] = 0.25
            state.sheets["mage_template"] = Sheet.from_dict(payload)
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "create_instanced_sheet",
                    "instance_id": "mage_instance",
                    "parent_sheet_id": "mage_template",
                },
            )

            instance = state.instanced_sheets["mage_instance"]
            assert instance.health == 120
            assert instance.mana == 112
            assert instance.resistances.fire == 0.25
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_set_unassigned_stat_points_on_instance(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "set_instanced_sheet_unassigned_stat_points",
                    "instance_id": "mage_instance",
                    "value": 6,
                },
            )

            assert state.instanced_sheets["mage_instance"].unassigned_stat_points == 6
            assert websocket.sent_messages[0]["ops"][0] == {
                "op": "set",
                "path": "/instanced_sheets/mage_instance/unassigned_stat_points",
                "value": 6,
            }
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_player_can_allocate_unassigned_core_stat_points(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                    "unassigned_stat_points": 4,
                },
                template=state.sheets["mage_template"],
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "allocate_instanced_sheet_stat_points",
                    "instance_id": "mage_instance",
                    "allocations": {
                        "strength": 2,
                        "arcane": 1,
                        "will": 0,
                    },
                },
            )

            instance = state.instanced_sheets["mage_instance"]
            assert instance.stats is not None
            assert instance.stats.strength == 12
            assert instance.stats.arcane == 15
            assert instance.stats.will == 15
            assert instance.unassigned_stat_points == 1
            paths = {op["path"] for op in websocket.sent_messages[0]["ops"]}
            assert {
                "/instanced_sheets/mage_instance/stats/strength",
                "/instanced_sheets/mage_instance/stats/arcane",
                "/instanced_sheets/mage_instance/unassigned_stat_points",
                "/instanced_sheets/mage_instance/evaluated_stats",
            }.issubset(paths)
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_stat_point_allocation_rejects_substats(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                    "unassigned_stat_points": 1,
                },
                template=state.sheets["mage_template"],
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "allocate_instanced_sheet_stat_points",
                    "instance_id": "mage_instance",
                    "allocations": {"reaction_time": 1},
                },
            )

            instance = state.instanced_sheets["mage_instance"]
            assert instance.unassigned_stat_points == 1
            assert "reaction_time" not in instance.stat_bonuses
            assert websocket.sent_messages[0]["type"] == "error"
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_constitution_allocation_increases_current_and_max_health(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            sheet_payload = _sheet_payload()
            sheet_payload["stats"]["constitution"] = 10
            sheet_payload["stats"]["health"] = _formula_payload("@constitution")
            state.sheets["mage_template"] = Sheet.from_dict(sheet_payload)
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 8,
                    "mana": 20,
                    "augments": {},
                    "unassigned_stat_points": 1,
                },
                template=state.sheets["mage_template"],
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "allocate_instanced_sheet_stat_points",
                    "instance_id": "mage_instance",
                    "allocations": {"constitution": 1},
                },
            )

            instance = state.instanced_sheets["mage_instance"]
            assert instance.stats is not None
            assert instance.stats.constitution == 11
            assert instance.health == 9
            assert instance.unassigned_stat_points == 0
            health_ops = [
                op
                for op in websocket.sent_messages[0]["ops"]
                if op["path"]
                in {
                    "/instanced_sheets/mage_instance/health",
                    "/instanced_sheets/mage_instance/evaluated_max_health",
                }
            ]
            assert {op["path"]: op["value"] for op in health_ops} == {
                "/instanced_sheets/mage_instance/health": 9,
                "/instanced_sheets/mage_instance/evaluated_max_health": 11,
            }
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_stat_point_allocation_rejects_overspend(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                    "unassigned_stat_points": 1,
                },
                template=state.sheets["mage_template"],
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "allocate_instanced_sheet_stat_points",
                    "instance_id": "mage_instance",
                    "allocations": {
                        "strength": 2,
                    },
                },
            )

            instance = state.instanced_sheets["mage_instance"]
            assert instance.stats is not None
            assert instance.stats.strength == 10
            assert instance.unassigned_stat_points == 1
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": (
                        "Instance 'mage_instance' only has 1 unassigned stat point(s)."
                    ),
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_delete_instanced_sheet_and_runtime_dependencies(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "At table",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            state.active_conditions["condition:burning:mage_instance"] = (
                ActiveCondition(
                    application_id="condition:burning:mage_instance",
                    condition_id="burning",
                    condition_name="Burning",
                    description="On fire.",
                    visibility="public",
                    instance_id="mage_instance",
                    augmentation_ids=["condition_aug"],
                )
            )
            state.standalone_effect_applications["standalone:mage_instance:bless"] = (
                StandaloneEffectApplication.from_dict(
                    {
                        "application_id": "standalone:mage_instance:bless",
                        "definition_id": "bless",
                        "instance_id": "mage_instance",
                        "source": {"type": "action", "id": "bless_action"},
                    }
                )
            )
            state.augmentations["condition_aug"] = Augmentation.from_dict(
                {
                    "id": "condition_aug",
                    "name": "Burning Damage",
                    "source": {
                        "type": "condition",
                        "id": "burning",
                        "application_id": "condition:burning:mage_instance",
                    },
                    "scope": "instance",
                    "target": {"root": "instance", "path": ["health"]},
                    "effect": {
                        "type": "formula_modifier",
                        "operation": "subtract",
                        "value": {"text": "1"},
                    },
                    "applied": False,
                    "applied_target_id": None,
                    "lifecycle_owner": "condition",
                }
            )
            state.augmentations["standalone:mage_instance:bless"] = (
                Augmentation.from_dict(
                    {
                        "id": "standalone:mage_instance:bless",
                        "name": "Bless",
                        "source": {
                            "type": "action",
                            "id": "bless_action",
                            "application_id": "standalone:mage_instance:bless",
                        },
                        "scope": "instance",
                        "target": {"root": "instance", "path": ["mana"]},
                        "effect": {
                            "type": "formula_modifier",
                            "operation": "add",
                            "value": {"text": "1"},
                        },
                        "applied": True,
                        "applied_target_id": "mage_instance",
                        "lifecycle_owner": "action",
                    }
                )
            )
            state.sheet_access_codes["PLAYER1"] = SheetAccessCode(
                code="PLAYER1",
                sheet_id="mage_template",
                instance_id="mage_instance",
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "delete_instanced_sheet",
                    "instance_id": "mage_instance",
                },
            )

            assert "mage_instance" not in state.instanced_sheets
            assert "condition:burning:mage_instance" not in state.active_conditions
            assert "standalone:mage_instance:bless" not in (
                state.standalone_effect_applications
            )
            assert "condition_aug" not in state.augmentations
            assert "standalone:mage_instance:bless" not in state.augmentations
            assert "PLAYER1" not in state.sheet_access_codes
            assert websocket.sent_messages[0]["type"] == "state_patch"
            assert websocket.sent_messages[0]["request_id"] == "req-1"
            assert {op["path"] for op in websocket.sent_messages[0]["ops"]} >= {
                "/active_conditions/condition:burning:mage_instance",
                "/standalone_effect_applications/standalone:mage_instance:bless",
                "/augmentations/condition_aug",
                "/augmentations/standalone:mage_instance:bless",
                "/instanced_sheets/mage_instance",
            }
            assert websocket.sent_messages[1] == {
                "response_id": None,
                "codes": [],
                "request_id": "req-1",
                "type": "sheet_access_codes",
            }
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_delete_instanced_sheet_rejects_missing_instance(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "delete_instanced_sheet",
                    "instance_id": "missing_instance",
                },
            )

            assert websocket.sent_messages[0]["type"] == "error"
            assert websocket.sent_messages[0]["reason"] == (
                "Instanced sheet 'missing_instance' does not exist."
            )
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_player_can_set_instanced_sheet_notes(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "set_instanced_sheet_notes",
                    "instance_id": "mage_instance",
                    "notes": "Player-authored instance notes.",
                },
            )

            assert state.instanced_sheets["mage_instance"].notes == (
                "Player-authored instance notes."
            )
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "ops": [
                        {
                            "op": "set",
                            "path": "/instanced_sheets/mage_instance/notes",
                            "value": "Player-authored instance notes.",
                        }
                    ],
                    "state_version": 1,
                    "type": "state_patch",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_set_instanced_sheet_notes(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "Player note.",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "set_instanced_sheet_notes",
                    "instance_id": "mage_instance",
                    "notes": "DM correction.",
                },
            )

            assert state.instanced_sheets["mage_instance"].notes == "DM correction."
            assert websocket.sent_messages[0]["ops"] == [
                {
                    "op": "set",
                    "path": "/instanced_sheets/mage_instance/notes",
                    "value": "DM correction.",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_proficiency_cap_is_validated_and_changed_only_by_dm_for_one_instance(
    monkeypatch,
) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            for instance_id in ("mage_instance", "sibling"):
                state.instanced_sheets[instance_id] = InstancedSheet.from_dict(
                    {"parent_id": "mage_template", "health": 100, "mana": 20}
                )
            await websocket_sessions.reset()
            dm = FakeWebSocket()
            player = FakeWebSocket()
            await websocket_sessions.connect(dm, role="dm")
            await _connect_assigned_player(player)
            request = {
                "type": "set_instanced_sheet_proficiency_cap",
                "instance_id": "mage_instance",
                "proficiency_cap_percent": 300,
            }

            await handle_client_payload(player, request)
            assert player.sent_messages[-1]["type"] == "error"
            assert state.instanced_sheets["mage_instance"].proficiency_cap_percent == 100

            await handle_client_payload(dm, {**request, "proficiency_cap_percent": 99})
            assert dm.sent_messages[-1]["type"] == "error"

            await handle_client_payload(dm, request)
            assert state.instanced_sheets["mage_instance"].proficiency_cap_percent == 300
            assert state.instanced_sheets["sibling"].proficiency_cap_percent == 100
            assert dm.sent_messages[-1]["ops"] == [
                {
                    "op": "set",
                    "path": "/instanced_sheets/mage_instance/proficiency_cap_percent",
                    "value": 300,
                }
            ]
            assert player.sent_messages[-1]["ops"] == dm.sent_messages[-1]["ops"]

            await handle_client_payload(dm, {**request, "proficiency_cap_percent": 100})
            assert state.instanced_sheets["mage_instance"].proficiency_cap_percent == 100
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_set_instanced_sheet_notes_rejects_missing_instance(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "set_instanced_sheet_notes",
                    "instance_id": "missing",
                    "notes": "No instance exists.",
                },
            )

            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Instance 'missing' does not exist.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_player_can_set_assigned_character_profile(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            template = Sheet.from_dict(_sheet_payload())
            state.sheets["mage_template"] = template
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                },
                template=template,
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "set_instanced_sheet_profile",
                    "instance_id": "mage_instance",
                    "profile": {
                        "species": "  Moon Elf  ",
                        "pronouns": "she/her",
                        "height": "5 ft 10 in",
                        "weight": "150 lb",
                        "personality_traits": "Always asks one more question.",
                        "backstory": "Left home to map forgotten roads.",
                    },
                },
            )

            profile = state.instanced_sheets["mage_instance"].profile
            assert profile.species == "Moon Elf"
            assert profile.height == "5 ft 10 in"
            assert profile.weight == "150 lb"
            assert profile.backstory == "Left home to map forgotten roads."
            assert websocket.sent_messages[0]["ops"][0]["path"] == (
                "/instanced_sheets/mage_instance/profile"
            )
            assert websocket.sent_messages[0]["ops"][0]["value"]["species"] == (
                "Moon Elf"
            )
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_player_cannot_set_another_character_profile(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            template = Sheet.from_dict(_sheet_payload())
            state.sheets["mage_template"] = template
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                },
                template=template,
            )
            state.instanced_sheets["other_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                },
                template=template,
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "set_instanced_sheet_profile",
                    "instance_id": "other_instance",
                    "profile": {"species": "Forbidden edit"},
                },
            )

            assert state.instanced_sheets["other_instance"].profile.species == ""
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "You can only edit your assigned sheet instance.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_set_any_character_profile(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            template = Sheet.from_dict(_sheet_payload())
            state.sheets["mage_template"] = template
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                },
                template=template,
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "set_instanced_sheet_profile",
                    "instance_id": "mage_instance",
                    "profile": {"species": "Human", "background": "Guard"},
                },
            )

            assert state.instanced_sheets["mage_instance"].profile.species == "Human"
            assert state.instanced_sheets["mage_instance"].profile.background == "Guard"
            assert websocket.sent_messages[0]["type"] == "state_patch"
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_player_can_set_instanced_sheet_health(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "set_instanced_sheet_resource",
                    "instance_id": "mage_instance",
                    "resource": "health",
                    "value": 87.5,
                },
            )

            assert state.instanced_sheets["mage_instance"].health == 87.5
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "ops": [
                        {
                            "op": "set",
                            "path": "/instanced_sheets/mage_instance/health",
                            "value": 87.5,
                        }
                    ],
                    "state_version": 1,
                    "type": "state_patch",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_adjust_instanced_sheet_mana(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "adjust_instanced_sheet_resource",
                    "instance_id": "mage_instance",
                    "resource": "mana",
                    "delta": -7,
                },
            )

            assert state.instanced_sheets["mage_instance"].mana == 13
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "ops": [
                        {
                            "op": "set",
                            "path": "/instanced_sheets/mage_instance/mana",
                            "value": 13,
                        }
                    ],
                    "state_version": 1,
                    "type": "state_patch",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_adjust_instanced_sheet_resource_rejects_below_zero(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 5,
                    "augments": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "adjust_instanced_sheet_resource",
                    "instance_id": "mage_instance",
                    "resource": "mana",
                    "delta": -6,
                },
            )

            assert state.instanced_sheets["mage_instance"].mana == 5
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Current resource value cannot be below zero.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_unauthenticated_client_cannot_adjust_instanced_sheet_resource(
    monkeypatch,
) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()

            await handle_client_payload(
                websocket,
                {
                    "type": "adjust_instanced_sheet_resource",
                    "instance_id": "mage_instance",
                    "resource": "health",
                    "delta": -5,
                },
            )

            assert state.instanced_sheets["mage_instance"].health == 100
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Authenticate first to edit current resources.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_set_instanced_sheet_resource_rejects_fractional_mana(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "set_instanced_sheet_resource",
                    "instance_id": "mage_instance",
                    "resource": "mana",
                    "value": 12.5,
                },
            )

            assert state.instanced_sheets["mage_instance"].mana == 20
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "value: Value error, Mana must be a whole number.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_create_instanced_sheet_with_resistances(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "create_instanced_sheet",
                    "instance_id": "mage_instance",
                    "parent_sheet_id": "mage_template",
                    "health": 100,
                    "mana": 20,
                    "resistances": _resistances_payload(
                        resistance=0.1,
                        magical=0.2,
                        fire=0.25,
                    ),
                },
            )

            instance = state.instanced_sheets["mage_instance"]
            assert instance.resistances.resistance == 0.1
            assert instance.resistances.magical == 0.2
            assert instance.resistances.fire == 0.25
            assert websocket.sent_messages[0]["ops"][0]["value"]["resistances"] == (
                _resistances_payload(
                    resistance=0.1,
                    magical=0.2,
                    fire=0.25,
                )
            )
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_instanced_sheet_copies_template_owned_content(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.actions["custom_action"] = Action.from_dict(
                {"id": "custom_action", "name": "Custom Action", "steps": []}
            )
            state.proficiencies["magic_prof"] = Proficiency.from_dict(
                _proficiency_payload("magic_prof")
            )
            payload = _sheet_payload()
            payload["stats"]["health"]["aliases"] = [
                {"name": "constitution", "path": ["stats", "constitution"]}
            ]
            payload["stats"]["mana"]["aliases"] = [
                {"name": "arcane", "path": ["stats", "arcane"]}
            ]
            sheet = Sheet.from_dict(payload)
            sheet.actions["custom_action_bridge"] = Bridge(
                relationship_id="custom_action_bridge",
                entry_id="custom_action",
            )
            sheet.proficiencies["magic_prof_bridge"] = ProficiencyBridge(
                relationship_id="magic_prof_bridge",
                prof_id="magic_prof",
                use_count=3,
                growth_rate=1.5,
            )
            sheet.resistances.fire = 0.25
            state.sheets["mage_template"] = sheet
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "create_instanced_sheet",
                    "instance_id": "mage_instance",
                    "parent_sheet_id": "mage_template",
                },
            )

            instance = state.instanced_sheets["mage_instance"]
            assert instance.actions == sheet.actions
            assert instance.proficiencies == sheet.proficiencies
            assert instance.attributes == sheet.attributes
            assert instance.resistances.fire == 0.25
            instance.actions["custom_action_bridge"].entry_id = "changed"
            assert sheet.actions["custom_action_bridge"].entry_id == "custom_action"
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_create_instanced_sheet_with_access_code(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        monkeypatch.setattr(
            sheet_access_service, "_generate_access_code", lambda: "MAGE2026"
        )
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "create_instanced_sheet",
                    "instance_id": "mage_instance",
                    "parent_sheet_id": "mage_template",
                    "health": 100,
                    "mana": 20,
                    "generate_access_code": True,
                },
            )

            assert state.sheet_access_codes["MAGE2026"].sheet_id == "mage_template"
            assert state.sheet_access_codes["MAGE2026"].instance_id == "mage_instance"
            assert websocket.sent_messages[0]["type"] == "state_patch"
            assert websocket.sent_messages[0]["ops"][0]["path"] == (
                "/instanced_sheets/mage_instance"
            )
            assert websocket.sent_messages[1] == {
                "response_id": None,
                "codes": [
                    {
                        "code": "MAGE2026",
                        "sheet_id": "mage_template",
                        "instance_id": "mage_instance",
                        "active": True,
                    }
                ],
                "type": "sheet_access_codes",
                "request_id": "req-1",
            }
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_dm_can_snapshot_instanced_sheet_as_new_template(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.actions["custom_action"] = Action.from_dict(
                {"id": "custom_action", "name": "Custom Action", "steps": []}
            )
            state.proficiencies["magic_prof"] = Proficiency.from_dict(
                _proficiency_payload("magic_prof")
            )
            template = Sheet.from_dict(_sheet_payload())
            template.actions["custom_action_bridge"] = Bridge(
                relationship_id="custom_action_bridge",
                entry_id="custom_action",
            )
            template.proficiencies["magic_prof_bridge"] = ProficiencyBridge(
                relationship_id="magic_prof_bridge",
                prof_id="magic_prof",
                use_count=1,
                growth_rate=1.0,
            )
            state.sheets["mage_template"] = template
            synchronize_required_sheet_attributes(template)
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "notes": "Evolved character notes.",
                    "health": 1,
                    "mana": 2,
                    "augments": {
                        "temporary": {
                            "relationship_id": "temporary",
                            "entry_id": "buff",
                        }
                    },
                },
                template=template,
            )
            instance = state.instanced_sheets["mage_instance"]
            instance.stats.strength = 18
            instance.resistances.fire = 0.4
            instance.profile.species = "Evolved Elf"
            instance.profile.backstory = "The character's current history."
            instance.attributes["level"].value = AttributeValue(type="number", value=5)
            instance.attributes["level"].evaluated_value = 5
            instance.proficiencies["magic_prof_bridge"].use_count = 7
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet_from_instance",
                    "instance_id": "mage_instance",
                    "sheet_id": "mage_checkpoint",
                    "name": "Mage Checkpoint",
                },
            )

            snapshot = state.sheets["mage_checkpoint"]
            assert snapshot.name == "Mage Checkpoint"
            assert snapshot.notes == "Evolved character notes."
            assert snapshot.stats.strength == 18
            assert snapshot.resistances.fire == 0.4
            assert snapshot.profile.species == "Evolved Elf"
            assert snapshot.profile.backstory == "The character's current history."
            assert snapshot.attributes["level"].evaluated_value == 5
            assert snapshot.actions == instance.actions
            assert snapshot.proficiencies["magic_prof_bridge"].use_count == 7
            assert not hasattr(snapshot, "xp_cap")
            assert snapshot.xp_given_when_slayed == 0
            assert "augments" not in websocket.sent_messages[0]["ops"][0]["value"]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_player_cannot_create_instanced_sheet(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "create_instanced_sheet",
                    "instance_id": "mage_instance",
                    "parent_sheet_id": "mage_template",
                    "health": 100,
                    "mana": 20,
                },
            )

            assert state.instanced_sheets == {}
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "This request requires an authenticated DM session.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_create_instanced_sheet_rejects_missing_parent_sheet(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "create_instanced_sheet",
                    "instance_id": "mage_instance",
                    "parent_sheet_id": "missing",
                    "health": 100,
                    "mana": 20,
                },
            )

            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Sheet 'missing' does not exist.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_create_instanced_sheet_rejects_duplicate_instance(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            state.instanced_sheets["mage_instance"] = InstancedSheet.from_dict(
                {
                    "parent_id": "mage_template",
                    "health": 100,
                    "mana": 20,
                    "augments": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "create_instanced_sheet",
                    "instance_id": "mage_instance",
                    "parent_sheet_id": "mage_template",
                    "health": 100,
                    "mana": 20,
                },
            )

            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Instance 'mage_instance' already exists.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_player_cannot_create_sheet(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await _connect_assigned_player(websocket)

            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet",
                    "sheet": _sheet_payload(),
                },
            )

            assert StateSingleton.getState().sheets == {}
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "This request requires an authenticated DM session.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_update_sheet_rejects_id_change(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            await handle_client_payload(
                websocket,
                {
                    "type": "update_sheet",
                    "sheet_id": "mage_template",
                    "sheet": _sheet_payload(sheet_id="other_template"),
                },
            )

            assert set(state.sheets) == {"mage_template"}
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Sheet ID cannot be changed.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_create_sheet_rejects_missing_embedded_action_reference(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            sheet = _sheet_payload()
            sheet["actions"] = {
                "bridge-1": {
                    "relationship_id": "bridge-1",
                    "entry_id": "missing_action",
                }
            }

            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet",
                    "sheet": sheet,
                },
            )

            assert StateSingleton.getState().sheets == {}
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Action 'missing_action' does not exist.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_equipping_weapon_does_not_attach_item_level_proficiency(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.items["axe"] = Item.from_dict(
                {
                    "id": "axe",
                    "name": "Axe",
                    "interaction_type": "equippable",
                    "description": "",
                    "price": "",
                    "weight": 0,
                    "attribute_profile": "weapon",
                    "action_grants": [
                        {
                            "action_id": "weapon_attack",
                            "availability": "equipped",
                            "consume_quantity": 0,
                        }
                    ],
                    "attributes": {},
                }
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")
            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet",
                    "sheet": _sheet_payload(),
                },
            )
            websocket.sent_messages.clear()

            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet_item_bridge",
                    "sheet_id": "mage_template",
                    "bridge": {
                        "relationship_id": "equipped-axe",
                        "count": 1,
                        "equipped": True,
                        "item_id": "axe",
                    },
                },
            )

            assert state.sheets["mage_template"].proficiencies == {}
            assert {op["path"] for op in websocket.sent_messages[0]["ops"]} == {
                "/sheets/mage_template/items/equipped-axe",
                "/sheets/mage_template/current_carried_weight",
            }
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_create_sheet_rejects_missing_embedded_item_reference(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            sheet = _sheet_payload()
            sheet["items"] = {
                "bridge-1": {
                    "relationship_id": "bridge-1",
                    "count": 1,
                    "equipped": True,
                    "item_id": "missing_item",
                }
            }

            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet",
                    "sheet": sheet,
                },
            )

            assert StateSingleton.getState().sheets == {}
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Item 'missing_item' does not exist.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_create_sheet_rejects_missing_embedded_proficiency_reference(
    monkeypatch,
) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            sheet = _sheet_payload()
            sheet["proficiencies"] = {
                "magic": {
                    "relationship_id": "magic",
                    "prof_id": "missing_prof",
                    "use_count": 0,
                    "growth_rate": 1.0,
                }
            }

            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet",
                    "sheet": sheet,
                },
            )

            assert StateSingleton.getState().sheets == {}
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Proficiency 'missing_prof' does not exist.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_update_sheet_rejects_missing_embedded_proficiency_reference(
    monkeypatch,
) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.proficiencies["magic_prof"] = Proficiency.from_dict(
                _proficiency_payload()
            )
            state.sheets["mage_template"] = Sheet.from_dict(_sheet_payload())
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            sheet = _sheet_payload()
            sheet["proficiencies"] = {
                "magic": {
                    "relationship_id": "magic",
                    "prof_id": "missing_prof",
                    "use_count": 0,
                    "growth_rate": 1.0,
                }
            }

            await handle_client_payload(
                websocket,
                {
                    "type": "update_sheet",
                    "sheet_id": "mage_template",
                    "sheet": sheet,
                },
            )

            assert state.sheets["mage_template"].proficiencies == {}
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Proficiency 'missing_prof' does not exist.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())


def test_create_sheet_rejects_non_sheet_attribute_bridge(monkeypatch) -> None:
    async def scenario() -> None:
        original_state = deepcopy(StateSingleton.getState())
        monkeypatch.setattr(StateSingleton, "dumpState", lambda: None)
        try:
            _reset_state()
            state = StateSingleton.getState()
            state.attributes["item_only_attribute"] = AttributeDefinition(
                id="item_only_attribute",
                name="Item Only",
                description="Invalid for sheets.",
                subject_types=["item"],
                value_type="text",
                default_value=AttributeValue(type="text", value=""),
            )
            await websocket_sessions.reset()
            websocket = FakeWebSocket()
            await websocket_sessions.connect(websocket, role="dm")

            sheet = _sheet_payload()
            sheet["attributes"] = {
                "item_only_attribute": {
                    "relationship_id": "sheet_attribute_item_only",
                    "attribute_id": "item_only_attribute",
                    "value": {"type": "text", "value": "invalid"},
                }
            }

            await handle_client_payload(
                websocket,
                {
                    "type": "create_sheet",
                    "sheet": sheet,
                },
            )

            assert StateSingleton.getState().sheets == {}
            assert websocket.sent_messages == [
                {
                    "response_id": None,
                    "reason": "Sheet Attribute 'item_only_attribute' does not exist.",
                    "type": "error",
                    "request_id": "req-1",
                }
            ]
        finally:
            StateSingleton._state = original_state

    asyncio.run(scenario())
