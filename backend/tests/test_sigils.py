import asyncio
from copy import deepcopy
from dataclasses import asdict

import pytest

from backend.core.request_registry import request_registry
from backend.features.sigils import service
from backend.features.sigils.schema import (
    SigilCommand, ActivateSigil, DeleteSigil, DischargeSigil, DuplicateSigil, ImbueSigil, PreviewSigil, SaveSigil, SetSigilAuthoringAccess,
)
from backend.features.state_sync.service import state_sync_service as sync
from backend.protocol.socket import normalize_server_event, parse_application_request
from backend.state.models.action import Action, DecrementValueStep, IncrementValueStep, SendRollStep, RollResult
from backend.state.models.formula import Formula, FormulaAliases
from backend.state.models.sigil import Sigil, SigilNode
from backend.state.models.state import State
from backend.state.store import StateSingleton
from backend.tests.test_sheet_runtime import _build_sheet_state, _build_instance_state


@pytest.fixture
def state():
    original = StateSingleton._state
    template = _build_sheet_state()
    imbuer = _build_instance_state(template)
    activator = _build_instance_state(template)
    imbuer.can_inscribe_sigils = True
    imbuer.stats.arcane = 14
    activator.stats.arcane = 2
    activator.mana = 10
    action = Action("spell", "Stored spell", steps=[
        DecrementValueStep("cost", ["mana"], Formula([], "3.5")),
        IncrementValueStep("power", ["health"], Formula([FormulaAliases("power", ["stats", "arcane"])], "@power")),
        IncrementValueStep("restore_mana", ["mana"], Formula([], "1")),
    ])
    current = State(sheets={template.id: template}, instanced_sheets={"imbuer": imbuer, "activator": activator}, actions={"spell": action})
    StateSingleton._state = current
    from backend.state.models.item import Item, ItemBridge
    from backend.state.models.shared import Bridge
    current.items["stone"] = Item.from_dict(dict(id="stone", name="Stone", price="", description=""))
    for key in ("copy1", "copy2"):
        imbuer.items[key] = ItemBridge(key, 1, False, "stone")
    imbuer.actions["spell"] = Bridge(relationship_id="spell", entry_id="spell")
    imbuer.reactions = activator.reactions = 2
    action.steps[1].amount.tags = ["spell", "healing"]
    yield current
    StateSingleton._state = original


def save_request(**changes):
    values = dict(type="save_sigil", sigil_id="sigil", owner_instance_id="imbuer",
                  item_relationship_id="copy1", nodes=[dict(id="root", name="Inscription", diameter=1.5)])
    values.update(changes)
    for node in values["nodes"]:
        node.setdefault("action_id", "spell")
    return SaveSigil(**values)


def node_request(model, instance_id="imbuer", **changes):
    return model(type={ImbueSigil: "imbue_sigil", ActivateSigil: "activate_sigil",
                       DischargeSigil: "discharge_sigil", PreviewSigil: "preview_sigil",
                       SigilCommand: "sigil_command"}[model], sigil_id=changes.pop("sigil_id", "sigil"),
                 node_id=changes.pop("node_id", "root"), instance_id=instance_id, **changes)


async def invite(state, key="root", holder="imbuer", recipient="imbuer"):
    await service.command(node_request(SigilCommand, holder, operation="invite", node_id=key,
        recipient_id=recipient, expected_revision=state.sigils["sigil"].revision), "player", holder)
    node = service.require_node(state.sigils["sigil"], key)
    args = dict(invitation=node.invitation, spell_id="spell", node_id=key)
    quote = await service.preview(node_request(PreviewSigil, recipient, **args), "player", recipient)
    return node_request(ImbueSigil, recipient, quote=quote.quote, **args)


async def imbue(state, key="root"):
    await service.imbue(await invite(state, key), "player", "imbuer")


async def give(state, holder="imbuer", target="activator"):
    await service.command(node_request(SigilCommand, holder, operation="give", recipient_id=target,
        expected_revision=state.sigils["sigil"].revision), "player", holder)


@pytest.mark.parametrize("failure", ["execution", "delivery", "persist"])
def test_activation_failure_preserves_charge_and_resources(state, monkeypatch, failure):
    async def scenario():
        if failure == "delivery":
            state.actions["spell"].steps.append(SendRollStep("roll", "Power", "default", [RollResult("Power", Formula([], "10"))]))
        await service.save(save_request(), "dm", None)
        await imbue(state)
        await give(state)
        if failure == "execution":
            # Mutation path valid when charging; a runtime resource cannot be evaluated as a number.
            state.instanced_sheets["activator"].health = "bad"
        elif failure == "delivery":
            from backend.features.chat.service import roll20_chat_bridge
            async def connected(*args, **kwargs): return True
            async def fail(*args, **kwargs): raise RuntimeError("delivery failed")
            monkeypatch.setattr(roll20_chat_bridge, "is_connected", connected)
            monkeypatch.setattr(roll20_chat_bridge, "send", fail)
        elif failure == "persist":
            def fail(): raise OSError("disk failed")
            monkeypatch.setattr(StateSingleton, "dumpState", fail)
        before = deepcopy(state.to_dict(include_private=True))
        with pytest.raises((ValueError, RuntimeError, TypeError, OSError)):
            await service.activate(node_request(ActivateSigil, "activator"), "player", "activator")
        assert state.to_dict(include_private=True) == before
    asyncio.run(scenario())


@pytest.mark.parametrize("kind", ["cycle", "duplicate", "missing_parent", "diameter"])
def test_invalid_hierarchy(kind):
    nodes = [SigilNode("root", "Root", 1), SigilNode("child", "Child", 1, "root")]
    if kind == "cycle":
        nodes += [SigilNode("a", "A", 1, "b"), SigilNode("b", "B", 1, "a")]
    elif kind == "duplicate":
        nodes.append(SigilNode("child", "Duplicate", 1, "root"))
    elif kind == "missing_parent":
        nodes[1].parent_id = "missing"
    elif kind == "diameter":
        with pytest.raises(ValueError): SigilNode("bad", "Bad", float("nan"))
        return
    with pytest.raises(ValueError): Sigil("sigil", "owner", nodes)


def test_arbitrary_depth_serialization_is_iterative():
    nodes = [SigilNode(str(i), "Node", 1, str(i - 1) if i else None) for i in range(2000)]
    sigil = Sigil("deep", "owner", nodes)
    assert Sigil.from_dict(asdict(sigil)) == sigil


def test_contracts_registered_and_transport_parse():
    request = save_request()
    assert request_registry.resolve(request.model_dump()).request == request
    assert parse_application_request(request.model_dump()) == request


def test_authoring_permission_defaults_off_and_persists(state):
    from backend.state.migrations import migrate_persisted_state
    raw = state.to_dict(include_private=True)
    for instance in raw["instanced_sheets"].values():
        instance.pop("can_inscribe_sigils")
    migrated = migrate_persisted_state({"schema_version": 58, "state": raw})
    restored = State.from_dict(migrated.state)
    assert all(not instance.can_inscribe_sigils for instance in restored.instanced_sheets.values())
    restored.instanced_sheets["imbuer"].can_inscribe_sigils = True
    assert State.from_dict(restored.to_dict(include_private=True)).instanced_sheets["imbuer"].can_inscribe_sigils


def test_authoring_access_route_requires_dm_and_existing_player(state):
    async def scenario():
        from backend.features.session.models import WebSocketSession
        from backend.tests.test_sheet_runtime import FakeWebSocket
        request = SetSigilAuthoringAccess(type="set_sigil_authoring_access", instance_id="imbuer", enabled=True)
        with pytest.raises(PermissionError):
            await request_registry.dispatch(WebSocketSession(FakeWebSocket(), role="player"), request.model_dump())
        request.instance_id = "missing"
        with pytest.raises(ValueError, match="does not exist"):
            await service.set_authoring_access(request, "dm")
        request.instance_id = "imbuer"
        state.sheets["mage_template"].dm_only = True
        with pytest.raises(ValueError, match="player character"):
            await service.set_authoring_access(request, "dm")
    asyncio.run(scenario())


def test_nodes_charge_independently_and_round_trip_through_backup_import(state):
    async def scenario():
        request = save_request()
        request.nodes.append(type(request.nodes[0])(id="child", name="Child", diameter=2, action_id="spell"))
        await service.save(request, "dm", None)
        await imbue(state)
        await imbue(state, "child")
        assert state.instanced_sheets["imbuer"].mana == 18
        from backend.features.state_backup.service import export_state_backup, import_state_backup
        from backend.features.session.models import WebSocketSession
        from backend.tests.test_sheet_runtime import FakeWebSocket
        backup = export_state_backup()
        expected = deepcopy(state.sigils)
        await import_state_backup(WebSocketSession(FakeWebSocket(), role="dm"), persisted_state_json=backup.persisted_state_json)
        restored = StateSingleton.getState()
        assert restored.sigils == expected
        StateSingleton.dumpState()
        assert StateSingleton.initializeState().sigils == expected
    asyncio.run(scenario())


def test_power_scaling_preserves_authored_mutation_bounds(state):
    async def scenario():
        step = state.actions["spell"].steps[1]
        step.max_value = Formula([], "100")
        step.on_max_violation = "clamp"
        await service.save(save_request(), "dm", None)
        await imbue(state)
        await give(state)
        await service.activate(node_request(ActivateSigil, "activator"), "dm", None)
        # 90 + (14 * 1.5) clamps at the authored 100, not a multiplied 150.
        assert state.instanced_sheets["activator"].health == 100
    asyncio.run(scenario())


def test_imbuement_reuses_calculated_value_mana_dependencies(state):
    async def scenario():
        from backend.state.models.action import CalculateValueStep, CalculatedValueReference
        action = state.actions["spell"]
        action.steps.insert(0, CalculateValueStep("calculate_cost", "mana_cost",
            Formula([FormulaAliases("arcane", ["stats", "arcane"])], "@arcane / 4")))
        action.steps[1].amount = CalculatedValueReference("mana_cost")
        await service.save(save_request(), "dm", None)
        await imbue(state)
        assert state.instanced_sheets["imbuer"].mana == 25
        assert state.instanced_sheets["imbuer"].health == 90
    asyncio.run(scenario())


@pytest.mark.parametrize("roll_mode", ["normal", "critical"])
def test_scaled_roll_output_uses_imbuer_values_and_activator_bridge(state, monkeypatch, roll_mode):
    async def scenario():
        from backend.features.chat import service as chat
        sent = []
        async def connected(*args, **kwargs): return True
        async def deliver(message, **kwargs): sent.append((message.message, kwargs))
        monkeypatch.setattr(chat.roll20_chat_bridge, "is_connected", connected)
        monkeypatch.setattr(chat.roll20_chat_bridge, "send", deliver)
        state.actions["spell"].roll_mode_kind = "damage"
        state.actions["spell"].steps.append(SendRollStep("roll", "Spell power", "default", [
            RollResult("Power", Formula([FormulaAliases("arcane", ["stats", "arcane"])], "@arcane"))]))
        request = save_request()

        await service.save(request, "dm", None)
        await imbue(state)
        assert sent == []
        await give(state)
        await service.activate(node_request(ActivateSigil, "activator", roll_mode=roll_mode), "player", "activator")
        assert len(sent) == 1
        if roll_mode == "critical":
            assert "Critical" in sent[0][0]
        assert "14" in sent[0][0] and "* 1.5" in sent[0][0]
        assert sent[0][1]["await_delivery"] is True
        assert sent[0][1]["binding_key"] == chat.binding_for_actor(actor_role="player", assigned_instance_id="activator").key
        assert state.sigils["sigil"].nodes[0].charge is None
    asyncio.run(scenario())



@pytest.mark.parametrize("distance,count", [(0, 1), (1, 1), (2, 1), (2.01, 2)])
def test_legacy_contact_layout_for_migration(distance, count):
    from math import pi, sqrt
    from backend.features.sigils.geometry import layout
    a, b = SigilNode("a", "A", 2), SigilNode("b", "B", 2, x=distance)
    layout([a, b])
    assert len({a.group_id, b.group_id}) == count
    expected = {0: pi, 1: 4*pi/3 + sqrt(3)/2, 2: 2*pi, 2.01: pi}[distance]
    assert a.area == pytest.approx(expected)
    assert b.multiplier == pytest.approx(2 * expected if count == 1 else 2)
    assert a.parent_id is b.parent_id is None


def test_nested_group_requires_all_and_spends_one_ap_after_handoff(state):
    async def scenario():
        await service.save(save_request(nodes=[
            dict(id="root", name="Ring", diameter=2),
            dict(id="a", name="Child", diameter=.8, x=.5),
            dict(id="b", name="Sibling", diameter=.8, x=-.5),
        ]), "player", "imbuer")
        root, a, b = state.sigils["sigil"].nodes
        assert a.parent_id == b.parent_id == root.id
        await imbue(state)
        with pytest.raises(ValueError, match="Every sigil"):
            await service.activate(node_request(ActivateSigil), "player", "imbuer")
        await imbue(state, "a")
        await imbue(state, "b")
        await give(state)
        with pytest.raises(PermissionError):
            await service.activate(node_request(ActivateSigil), "player", "imbuer")
        with pytest.raises(PermissionError):
            await service.save(save_request(expected_revision=7), "player", "imbuer")
        assert "copy1" not in state.instanced_sheets["imbuer"].items
        holder = state.instanced_sheets["activator"]
        mana, ap = holder.mana, holder.reactions
        await service.activate(node_request(ActivateSigil, "activator"), "player", "activator")
        assert holder.reactions == ap - 1 and holder.mana == mana + 3
        assert all(n.charge is None for n in state.sigils["sigil"].nodes)
    asyncio.run(scenario())


@pytest.mark.parametrize("cost,paid", [(0, 1), (.25, 1), (1, 1), (3.5, 5)])
def test_zero_minimum_immutable_cast_and_double_acceptance(state, cost, paid):
    async def scenario():
        state.actions["spell"].steps[0].amount.text = str(cost)
        await service.save(save_request(), "player", "imbuer")
        request = await invite(state)
        await service.imbue(request, "player", "imbuer")
        assert state.instanced_sheets["imbuer"].mana == 30 - paid
        with pytest.raises(PermissionError):
            await service.imbue(request, "player", "imbuer")
        await give(state)
        del state.actions["spell"]
        del state.instanced_sheets["imbuer"]
        holder = state.instanced_sheets["activator"]
        before = holder.health
        await service.activate(node_request(ActivateSigil, "activator"), "player", "activator")
        assert holder.health == before + 21
    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["mana", "knowledge", "tag", "quote", "transfer", "actor"])
def test_stale_approval_cannot_charge(state, change):
    async def scenario():
        await service.save(save_request(), "player", "imbuer")
        request = await invite(state)
        mage = state.instanced_sheets["imbuer"]
        if change == "mana":
            mage.mana = 0
        if change == "knowledge":
            mage.actions.clear()
        if change == "tag":
            state.actions["spell"].steps[1].amount.tags.clear()
        if change == "quote":
            state.actions["spell"].steps[0].amount.text = "4"
        if change == "transfer":
            await give(state)
        before = mage.mana
        with pytest.raises((PermissionError, ValueError)):
            await service.imbue(request, "player", "activator" if change == "actor" else "imbuer")
        assert state.instanced_sheets["imbuer"].mana == before
        assert not state.sigils["sigil"].nodes[0].charge
    asyncio.run(scenario())


def test_remote_imbuer_redaction_decline_and_creator_exclusivity(state):
    async def scenario():
        await service.save(save_request(), "player", "imbuer")
        await give(state)
        request = await invite(state, holder="activator")
        pending = await sync.snapshot(role="player", assigned_instance_id="imbuer")
        assert pending.state["sigils"]["sigil"]["nodes"][0]["invitation"] == request.invitation
        assert pending.state["sigils"]["sigil"]["holder_name"] == "Mage Template"
        assert pending.state["sigils"]["sigil"]["item_relationship_id"] is None
        await service.command(node_request(SigilCommand, operation="decline", invitation=request.invitation,
            expected_revision=2), "player", "imbuer")
        assert not (await sync.snapshot(role="player", assigned_instance_id="imbuer")).state["sigils"]
        await service.imbue(await invite(state, holder="activator"), "player", "imbuer")
        received = await sync.snapshot(role="player", assigned_instance_id="activator")
        assert "prepared" not in received.state["sigils"]["sigil"]["nodes"][0]["charge"]
        grant = SetSigilAuthoringAccess(type="set_sigil_authoring_access", instance_id="activator", enabled=True)
        await service.set_authoring_access(grant, "dm")
        assert not state.instanced_sheets["imbuer"].can_inscribe_sigils
        with pytest.raises(PermissionError):
            await service.manage(DeleteSigil(type="delete_sigil", sigil_id="sigil", expected_revision=5),
                                 "player", "activator")
    asyncio.run(scenario())


def test_concurrent_activation_and_replay(state):
    async def scenario():
        await service.save(save_request(), "player", "imbuer")
        await imbue(state)
        intent = node_request(ActivateSigil, request_id="once")
        results = await asyncio.gather(*(service.activate(intent, "player", "imbuer")
                                         for _ in range(2)), return_exceptions=True)
        assert sum(isinstance(r, Exception) for r in results) == 1
        assert not state.sigils["sigil"].nodes[0].charge
    asyncio.run(scenario())



def test_imbuer_growth_and_deferred_numeric_dice(state, monkeypatch):
    from backend.state.models.action import (
        ActionProficiencyBinding, AdjustActionPointsStep, CalculateValueStep, CalculatedValueReference,
    )
    from backend.state.models.proficiency import Proficiency
    from backend.features.formula_runtime import service as formulas
    rolls = []
    def roll(match):
        rolls.append(match[0])
        return "4"
    monkeypatch.setattr(formulas, "_roll_dice_expression", roll)
    async def scenario():
        state.proficiencies["fire"] = Proficiency("fire", "Fire", "")
        spell = state.actions["spell"]
        spell.proficiencies = [ActionProficiencyBinding("fire")]
        spell.steps[1].amount = CalculatedValueReference("hit")
        spell.steps.insert(1, CalculateValueStep("amount", "hit", Formula([], "1d6", ["spell"])))
        spell.steps.append(AdjustActionPointsStep("ap", amount=5))
        await service.save(save_request(), "player", "imbuer")
        await give(state)
        approval = await invite(state, holder="activator")
        await service.imbue(approval, "player", "imbuer")
        assert rolls == []
        assert next(iter(state.instanced_sheets["imbuer"].proficiencies.values())).use_count == 1
        holder = state.instanced_sheets["activator"]
        before = holder.reactions
        await service.activate(node_request(ActivateSigil, "activator"), "player", "activator")
        assert rolls == ["1d6"] and holder.health == 96
        assert holder.reactions == before - 1 and holder.proficiencies == {}
    asyncio.run(scenario())


def test_private_npc_quote_and_single_approval(state):
    async def scenario():
        npc = deepcopy(state.instanced_sheets["imbuer"])
        npc.parent_id = "hidden"
        state.instanced_sheets["npc"] = npc
        template = deepcopy(state.sheets["mage_template"])
        template.dm_only = True
        state.sheets["hidden"] = template
        await service.save(save_request(), "player", "imbuer")
        choices = await service.preview(node_request(PreviewSigil, mode="directory"), "player", "imbuer")
        assert "npc" not in choices.recipients and "gm:npc" in choices.recipients
        await service.command(node_request(SigilCommand, operation="invite", expected_revision=0,
                              recipient_id="gm:npc", spell_id="spell"), "player", "imbuer")
        args = dict(invitation=state.sigils["sigil"].nodes[0].invitation, spell_id="spell")
        with pytest.raises(PermissionError):
            await service.preview(node_request(PreviewSigil, **args), "player", "imbuer")
        preview = await service.preview(node_request(PreviewSigil, "npc", **args), "dm", None)
        await service.imbue(node_request(ImbueSigil, "npc", quote=preview.quote, **args), "dm", None)
        assert state.instanced_sheets["npc"].mana == 25
    asyncio.run(scenario())


def test_reject_inventory_detachment_and_charged_reconfiguration(state):
    async def scenario():
        await service.save(save_request(), "player", "imbuer")
        await imbue(state)
        with pytest.raises(ValueError, match="Discharge"):
            await service.save(save_request(expected_revision=2, nodes=[
                dict(id="root", name="Larger", diameter=4)]), "player", "imbuer")
        with pytest.raises(ValueError, match="inscribed"):
            await sync.apply_mutation(lambda current: (None, [sync.set_mutation(current,
                "/instanced_sheets/imbuer/items/copy1/count", 2)]))
        assert state.instanced_sheets["imbuer"].items["copy1"].count == 1
        assert state.sigils["sigil"].nodes[0].charge
    asyncio.run(scenario())


def test_migration_preserves_legacy_charge_for_manual_recovery():
    from backend.state.migrations import _migrate_v59_to_v60
    old = {"state": {"instanced_sheets": {"a": {"can_inscribe_sigils": True},
        "b": {"can_inscribe_sigils": True}}, "sigils": {"old": dict(
            owner_instance_id="a", access_instance_ids=["b"], nodes=[{"charge": {"mana_paid": 5}}])}}}
    result = _migrate_v59_to_v60(old)
    legacy = result["state"]["sigils"]["old"]
    assert legacy["legacy"] and legacy["creator_id"] == "a"
    assert not legacy["access_instance_ids"] and legacy["nodes"][0]["charge"]["mana_paid"] == 5
    assert not any(s["can_inscribe_sigils"] for s in result["state"]["instanced_sheets"].values())



def test_decimal_cost_and_tiny_gap_between_arrays(state):
    async def scenario():
        state.actions["spell"].steps[0].amount = Formula([], "100")
        await service.save(save_request(nodes=[dict(id="root", name="Small", diameter=.29, x=.1),
            dict(id="edge", name="Separate", diameter=.31, x=.40000001)]), "player", "imbuer")
        await imbue(state)
        root, edge = state.sigils["sigil"].nodes
        assert root.group_id != edge.group_id
        assert root.charge.mana_paid == 29
    asyncio.run(scenario())


def test_mixed_spells_fail_together_and_leave_other_group_available(state):
    async def scenario():
        from backend.state.models.shared import Bridge
        from backend.state.models.action import ResolveDamageStep
        state.actions["fire"] = Action("fire", "Fire", steps=[
            DecrementValueStep("cost", ["mana"], Formula([], "1")),
            ResolveDamageStep("power", "Fire", Formula([], "2", ["spell", "damage"])),
        ])
        state.instanced_sheets["imbuer"].actions["fire"] = Bridge(relationship_id="fire", entry_id="fire")
        await service.save(save_request(nodes=[
            dict(id="root", name="Healing", diameter=2),
            dict(id="second", name="Fire", diameter=1, action_id="fire"),
            dict(id="alone", name="Separate", diameter=1, x=8),
        ]), "player", "imbuer")
        await imbue(state)
        await imbue(state, "alone")
        await service.command(node_request(SigilCommand, operation="invite", node_id="second",
            recipient_id="imbuer", spell_id="fire", expected_revision=4), "player", "imbuer")
        args = dict(invitation=state.sigils["sigil"].nodes[1].invitation, node_id="second", spell_id="fire")
        quote = await service.preview(node_request(PreviewSigil, **args), "player", "imbuer")
        await service.imbue(node_request(ImbueSigil, quote=quote.quote, **args), "player", "imbuer")
        await give(state)
        state.instanced_sheets["activator"].reactions = 0
        intent = node_request(ActivateSigil, "activator")
        before = state.to_dict(include_private=True)
        with pytest.raises(ValueError, match="action/reaction"):
            await service.activate(intent, "player", "activator")
        assert state.to_dict(include_private=True) == before
        state.instanced_sheets["activator"].reactions = 1
        await service.activate(intent, "player", "activator")
        assert [bool(n.charge) for n in state.sigils["sigil"].nodes] == [False, False, True]
        assert state.instanced_sheets["activator"].reactions == 0
    asyncio.run(scenario())


def test_composite_firebolt_cost_and_one_roll(state, monkeypatch):
    from backend.features.formula_runtime import service as formulas
    rolls = []

    def roll(match):
        rolls.append(match[0])
        return "4"

    monkeypatch.setattr(formulas, "_roll_dice_expression", roll)

    async def scenario():
        spell = state.actions["spell"]
        spell.steps[0].amount.text = "10"
        spell.steps[1].amount = Formula([], "1d6", ["spell", "healing"])
        await service.save(save_request(nodes=[dict(id="root", name="Ring", diameter=1,
            rim=[dict(diameter=.6, angle=a) for a in (0, 180)])]), "player", "imbuer")
        root = state.sigils["sigil"].nodes[0]
        assert root.area == pytest.approx(1.1044752863529874)
        assert root.multiplier == pytest.approx(2.4298456299765725)
        await imbue(state)
        assert not rolls and state.instanced_sheets["imbuer"].mana == 6
        await give(state)
        holder = state.instanced_sheets["activator"]
        before, ap = holder.health, holder.reactions
        await service.activate(node_request(ActivateSigil, "activator"), "player", "activator")
        assert rolls == ["1d6"] and holder.health == before + 9
        assert holder.reactions == ap - 1
    asyncio.run(scenario())


def test_composite_parent_and_two_children_have_independent_power(state):
    from backend.features.sigils.geometry import arrange
    from backend.state.models.sigil import RimCircle
    root = SigilNode("a", "Black", 4, rim=[RimCircle(1, 0), RimCircle(1, 180)])
    child = SigilNode("b", "Yellow", 1, x=-.7, rim=[RimCircle(.3, 45), RimCircle(.3, 225)])
    peer = SigilNode("c", "Magenta", 1, x=.8)
    arrange([root])
    expected = root.multiplier
    arrange([root, child, peer])
    assert child.parent_id == peer.parent_id == root.id
    assert child.group_id == peer.group_id == root.id
    assert root.multiplier == expected and peer.multiplier == 1
    assert child.multiplier == pytest.approx(child.area * 1.6)


def test_spells_required_on_design_and_recharge(state):
    async def scenario():
        with pytest.raises(ValueError, match="required spell"):
            await service.save(save_request(nodes=[dict(id="root", name="A", diameter=1, action_id=None)]), "dm", None)
        await service.save(save_request(), "player", "imbuer")
        await imbue(state)
        await service.activate(node_request(ActivateSigil), "player", "imbuer")
        with pytest.raises(ValueError, match="inscribed spell"):
            await service.command(node_request(SigilCommand, operation="invite", recipient_id="imbuer",
                spell_id="wrong", expected_revision=state.sigils["sigil"].revision), "player", "imbuer")
        request = await invite(state)
        with pytest.raises(ValueError, match="requested spell"):
            await service.imbue(request.model_copy(update={"spell_id": "other"}), "player", "imbuer")
        await service.imbue(request, "player", "imbuer")
    asyncio.run(scenario())


def test_custom_action_approval_order_private_cast_and_repeated_output(state, monkeypatch):
    from backend.features.sigils.schema import ProposeSigilAction, ReviewSigilAction
    from backend.features.formula_runtime import service as formulas
    from backend.features.chat import service as chat
    messages, rolls = [], []

    async def connected(*args, **kwargs):
        return True

    async def deliver(message, **kwargs):
        messages.append(message.message)

    def roll(match):
        rolls.append(match[0])
        return "4"

    monkeypatch.setattr(chat.roll20_chat_bridge, "is_connected", connected)
    monkeypatch.setattr(chat.roll20_chat_bridge, "send", deliver)
    monkeypatch.setattr(formulas, "_roll_dice_expression", roll)

    async def scenario():
        state.actions["spell"].steps[1].amount = Formula([], "1d6", ["spell", "healing"])
        await service.save(save_request(), "player", "imbuer")
        base = dict(sigil_id="sigil", node_id="root", instance_id="imbuer")
        draft = (await service.preview(node_request(PreviewSigil, mode="interaction"), "player", "imbuer")).draft_action
        raw = draft.model_dump(mode="json")
        raw["name"] = "Combined result"
        raw["steps"] = [raw["steps"][0], dict(type="send_roll", step_id="output", title="Result",
            presentation="default", rolls=[dict(label="Power", value=dict(
                text="@power + @power", aliases=[dict(name="power", path=["action_values","sigil_1_1"])]))]),
            raw["steps"][-1]]
        proposal = ProposeSigilAction(type="propose_sigil_action", expected_revision=0, action=raw, **base)
        await service.interaction(proposal, "player", "imbuer")
        assert len(state.actions) == 1
        assert "proposals" not in state.to_dict()["sigils"]["sigil"]
        review = ReviewSigilAction(type="review_sigil_action", expected_revision=1, decision="approve", **base)
        with pytest.raises(PermissionError):
            await service.interaction(review, "player", "imbuer")
        await service.interaction(review, "dm", None)
        result_id = state.sigils["sigil"].custom_actions["root"]
        assert state.actions[result_id].name == "Combined result"
        with pytest.raises(ValueError, match="changed"):
            await service.interaction(review, "dm", None)
        with pytest.raises(ValueError, match="charged inscription"):
            service.runtime._resolve_action(state.instanced_sheets["imbuer"], result_id,
                                            sheet_id="imbuer", actor_role="dm", state=state)
        await imbue(state)
        await give(state)
        holder = state.instanced_sheets["activator"]
        before, ap = holder.health, holder.reactions
        await service.activate(node_request(ActivateSigil, "activator"), "player", "activator")
        assert holder.health == before and holder.mana == 11 and holder.reactions == ap - 1
        assert rolls == ["1d6"] and len(messages) == 1
        assert "6" in messages[0] and "1d6" not in messages[0]
        assert len(state.actions) == 2
    asyncio.run(scenario())


@pytest.mark.parametrize("count", [1, 2, 3], ids=["D", "E", "C"])
def test_one_roll_per_complete_sigil_in_connected_group(state, monkeypatch, count):
    from backend.features.formula_runtime import service as formulas
    rolls = []
    monkeypatch.setattr(formulas, "_roll_dice_expression", lambda m: rolls.append(m[0]) or "2")

    async def scenario():
        spell = state.actions["spell"]
        spell.steps[0].amount.text = "1"
        spell.steps[1].amount = Formula([], "1d6", ["spell", "healing"])
        rim = [dict(diameter=.2, angle=a) for a in (0, 180)]
        nodes = [dict(id="root", name="Black", diameter=2, rim=rim),
                 dict(id="yellow", name="Yellow", x=-.4, diameter=.6, rim=rim),
                 dict(id="magenta", name="Magenta", x=.4, diameter=.6)]
        await service.save(save_request(nodes=nodes[:count]), "player", "imbuer")
        for n in nodes[:count]:
            await imbue(state, n["id"])
        assert not rolls
        before = state.instanced_sheets["imbuer"].reactions
        await service.activate(node_request(ActivateSigil, node_id=nodes[count-1]["id"]), "player", "imbuer")
        assert rolls == ["1d6"] * count
        assert state.instanced_sheets["imbuer"].reactions == before - 1
        assert all(not n.charge for n in state.sigils["sigil"].nodes)
    asyncio.run(scenario())


def test_v60_to_v61_keeps_separate_casts_and_expires_old_quotes(state):
    from backend.state.migrations import _migrate_v60_to_v61

    async def scenario():
        await service.save(save_request(nodes=[dict(id="root", name="A", diameter=2),
                                              dict(id="b", name="B", diameter=1)]), "player", "imbuer")
        await imbue(state)
        await invite(state, "b")
        raw = asdict(state.sigils["sigil"])
        for n in raw["nodes"]:
            n.pop("rim")
            n["multiplier"] = 99
        old_charge = deepcopy(raw["nodes"][0]["charge"])
        raw["nodes"][1]["action_id"] = None
        result = _migrate_v60_to_v61({"state": {"sigils": {"sigil": raw}}})
        restored = Sigil.from_dict(result["state"]["sigils"]["sigil"])
        a, b = restored.nodes
        assert a.multiplier == 2 and b.multiplier == 1 and b.parent_id == a.id
        assert not a.rim and not b.rim and asdict(a.charge) == old_charge
        assert not b.invitation and not b.recipient_id and not b.action_id
        assert restored.revision == state.sigils["sigil"].revision + 1
    asyncio.run(scenario())


def test_custom_action_protects_inputs_review_and_independent_templates(state):
    from backend.features.sigils.schema import ProposeSigilAction, ReviewSigilAction

    async def scenario():
        await service.save(save_request(), "player", "imbuer")
        base = dict(sigil_id="sigil", node_id="root", instance_id="imbuer")
        draft = (await service.preview(node_request(PreviewSigil, mode="interaction"), "player", "imbuer")).draft_action
        raw = draft.model_dump(mode="json")
        proposal = ProposeSigilAction(type="propose_sigil_action", expected_revision=0, action=raw, **base)
        bad = proposal.model_copy(deep=True)
        bad.action.steps[0].value.text = "100"
        with pytest.raises(ValueError, match="read-only"):
            await service.interaction(bad, "player", "imbuer")
        await service.interaction(proposal, "player", "imbuer")
        review = ReviewSigilAction(type="review_sigil_action", expected_revision=1, decision="approve", **base)
        state.actions["spell"].notes = "Revised"
        with pytest.raises(ValueError, match="changed"):
            await service.interaction(review, "dm", None)
        await service.interaction(review.model_copy(update={"decision": "reject"}), "dm", None)
        assert not state.sigils["sigil"].proposals and len(state.actions) == 1
        await service.interaction(proposal.model_copy(update={"expected_revision": 2}), "player", "imbuer")
        await service.interaction(review.model_copy(update={"expected_revision": 3}), "dm", None)
        first = state.sigils["sigil"].custom_actions["root"]
        await service.save(save_request(sigil_id="copy", item_relationship_id="copy2"), "player", "imbuer")
        preview = await service.preview(node_request(PreviewSigil, sigil_id="copy", mode="interaction"), "player", "imbuer")
        assert preview.templates == [first]
        base["sigil_id"] = "copy"
        copy = ProposeSigilAction(type="propose_sigil_action", expected_revision=0, action=asdict(state.actions[first]), **base)
        await service.interaction(copy, "player", "imbuer")
        assert not state.sigils["copy"].custom_actions
        await service.interaction(review.model_copy(update=base), "dm", None)
        second = state.sigils["copy"].custom_actions["root"]
        assert first != second
        assert state.actions[first].steps[1].message.formula_id != state.actions[second].steps[1].message.formula_id
        from backend.features.sheet_admin.actions import service as actions
        from backend.features.sheet_admin.actions.schema import ActionDefinitionPayload
        edit = ActionDefinitionPayload.model_validate(asdict(state.actions[first]))
        edit.name = "GM revision"
        await actions._update_action(first, edit)
        assert state.actions[first].name == "GM revision" and state.actions[second].name != "GM revision"
        invalid = edit.model_dump(mode="json")
        invalid["steps"][0]["value"] = {"text": "500"}
        with pytest.raises(ValueError, match="read-only"):
            await actions._update_action(first, ActionDefinitionPayload.model_validate(invalid))
        await imbue(state)
        state.actions["spell"].steps[1].step_id = "revised_power"
        await service.activate(node_request(ActivateSigil), "player", "imbuer")
        assert not state.sigils["sigil"].nodes[0].charge
        mana = state.instanced_sheets["imbuer"].mana
        with pytest.raises(ValueError, match="stored spell inputs"):
            await invite(state)
        assert state.instanced_sheets["imbuer"].mana == mana
    asyncio.run(scenario())


@pytest.mark.parametrize("diameter,x", [(2, 2), (2, 1.9), (2, 0), (1, .5), (.31, .845)])
def test_touching_or_crossing_cores_are_invalid_in_preview_and_save(state, diameter, x):
    async def scenario():
        nodes = [dict(id="root", name="Outer", diameter=2),
                 dict(id="other", name="Other", diameter=diameter, x=x)]
        with pytest.raises(ValueError, match="gap"):
            await service.preview(node_request(PreviewSigil, mode="layout", nodes=nodes), "player", "imbuer")
        with pytest.raises(ValueError, match="gap"):
            await service.save(save_request(nodes=nodes), "player", "imbuer")
        assert not state.sigils
    asyncio.run(scenario())


@pytest.mark.parametrize("diameter,angles,error", [
    (1, [0], "smaller"), (1.1, [0], "smaller"), (.2, [0, 120], "evenly"),
    (.2, [0, 120, 240, 360], "evenly"), (.8, [0, 90, 180, 270], "gap"),
    (.5, list(range(0,360,60)), "gap"),
])
def test_satellites_require_size_spacing_and_clearance(diameter, angles, error):
    from backend.features.sigils.geometry import arrange
    from backend.state.models.sigil import RimCircle
    with pytest.raises(ValueError, match=error):
        arrange([SigilNode("a", "A", 1, rim=[RimCircle(diameter, a) for a in angles])])


def test_array_membership_requires_full_satellite_clearance():
    from backend.features.sigils.geometry import arrange
    from backend.state.models.sigil import RimCircle
    root = SigilNode("a", "A", 2, rim=[RimCircle(.4, a) for a in (370, 130, 250)])
    child = SigilNode("b", "B", .4, x=.75)
    with pytest.raises(ValueError, match="gap"):
        arrange([root, child])
    child.x = 0
    child.rim = [RimCircle(.1, 90)]
    sibling = SigilNode("c", "C", .4, x=.4)
    with pytest.raises(ValueError, match="gap"):
        arrange([root, child, sibling])
    sibling.x += 1e-8
    independent = SigilNode("d", "D", 1, x=3)
    arrange([child, root, sibling, independent])
    assert sibling.parent_id == child.parent_id == root.id
    assert independent.parent_id is root.parent_id is None
    assert root.group_id == child.group_id == sibling.group_id != independent.group_id
    child.x = -.79
    child.rim[0].angle = 180
    with pytest.raises(ValueError, match="gap"):
        arrange([child, root])


def test_satellites_cannot_specify_another_spell_or_have_satellites():
    from pydantic import ValidationError
    for forbidden in ({"action_id": "other"}, {"rim": [{"diameter": .1, "angle": 0}]}):
        with pytest.raises(ValidationError, match="Extra inputs"):
            save_request(nodes=[dict(id="root", name="Black", diameter=1,
                                     rim=[dict(diameter=.2, angle=0, **forbidden)])])


def test_historical_touching_roots_remain_readable_but_need_repair(state):
    from backend.state.migrations import _migrate_v60_to_v61

    async def scenario():
        await service.save(save_request(nodes=[dict(id="root", name="A", diameter=1),
                                              dict(id="b", name="B", diameter=1, x=2)]), "player", "imbuer")
        raw = asdict(state.sigils["sigil"])
        raw["nodes"][1]["x"] = 1
        result = _migrate_v60_to_v61({"state": {"sigils": {"sigil": raw}}})
        record = Sigil.from_dict(result["state"]["sigils"]["sigil"])
        state.sigils["sigil"] = record
        with pytest.raises(ValueError, match="gap"):
            await invite(state)
        await service.save(save_request(expected_revision=record.revision,
            nodes=[dict(id="root", name="A", diameter=1),
                   dict(id="b", name="B", diameter=1, x=1.000001)]), "player", "imbuer")
        await imbue(state)
        await service.activate(node_request(ActivateSigil), "player", "imbuer")
        a, b = state.sigils["sigil"].nodes
        assert a.group_id != b.group_id
    asyncio.run(scenario())
