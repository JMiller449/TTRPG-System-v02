from copy import deepcopy
from dataclasses import asdict
from uuid import uuid4
from backend.core.transport import PatchOp
from backend.features.session.models import SessionRole
from backend.features.sheet_runtime.schema import ActionExecuted

from backend.features.sheet_runtime import service as runtime
from backend.features.sheet_runtime.schema import PerformAction
from backend.features.state_sync.service import state_sync_service as sync
from backend.features.inventory.service import validate_inventory
from .casting import combine, known_spells, prepare, spell_catalog
from .geometry import arrange, validate_drawing
from . import interactions
from backend.protocol.state_schema import ActionPayload
from .schema import ProposeSigilAction, ReviewSigilAction, ActionDefinitionPayload
from backend.state.models.sigil import RimCircle, Sigil, SigilNode
from backend.state.models.state import State
from backend.state.store import StateSingleton
from .schema import (SigilCommand, CirclePreview, ActivateSigil, DeleteSigil, DischargeSigil, DuplicateSigil, ImbueSigil, PreviewSigil, SaveSigil, SetSigilAuthoringAccess, SigilPreview)


def ensure_authoring(state: State, role: SessionRole, assigned: str | None) -> None:
    if role == "dm":
        return
    instance = state.instanced_sheets.get(assigned)
    if role != "player" or instance is None or not instance.can_inscribe_sigils:
        raise PermissionError("The GM has not enabled sigil creation for your character.")


async def set_authoring_access(request: SetSigilAuthoringAccess, role: SessionRole) -> None:
    if role != "dm":
        raise PermissionError("Only the GM can select players for sigil creation.")

    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        instance = state.instanced_sheets.get(request.instance_id)
        if instance is None:
            raise ValueError("Character instance does not exist.")
        parent = state.sheets.get(instance.parent_id)
        if parent is None or parent.dm_only:
            raise ValueError("Select a player character for sigil creation.")
        path = sync.join_path("instanced_sheets", request.instance_id, "can_inscribe_sigils")
        ops = []
        if request.enabled:
            for key, other in state.instanced_sheets.items():
                if key != request.instance_id and other.can_inscribe_sigils:
                    ops.append(sync.set_mutation(state, sync.join_path(
                        "instanced_sheets", key, "can_inscribe_sigils"), False))
        return None, [*ops, sync.set_mutation(state, path, request.enabled)]

    await sync.apply_mutation(mutation, request_id=request.request_id)


def ensure_actor(state: State, instance_id: str, role: SessionRole, assigned: str | None) -> None:
    if role != "dm" and (role != "player" or assigned != instance_id):
        raise PermissionError("You can only use your assigned character.")
    if instance_id not in state.instanced_sheets:
        raise ValueError("Sigils require an existing character instance.")


def projection(state: State, assigned: str | None, dm: bool) -> dict:
    result = {}
    for key, sigil in state.sigils.items():
        holder = dm or (assigned and sigil.owner_instance_id == assigned)
        data = asdict(sigil)
        data.pop("source_signatures", None)
        if not dm and not (holder and assigned == sigil.creator_id and
                           getattr(state.instanced_sheets.get(assigned), "can_inscribe_sigils", False)):
            data.pop("proposals", None)
        if not holder:
            data.pop("custom_actions", None)
        instance = state.instanced_sheets.get(sigil.owner_instance_id)
        template = state.sheets.get(instance.parent_id) if instance else None
        if template:
            data["holder_name"] = template.name if dm or not template.dm_only else "GM"
        if not holder:
            data["nodes"] = [n for n in data["nodes"] if assigned and n["recipient_id"] == assigned]
            if not data["nodes"]:
                continue
            data["item_relationship_id"] = None
            data["location"] = ""
        for node in data["nodes"]:
            if node["charge"]:
                cast = node["charge"].pop("prepared", None)
                node["charge"]["roll_mode_kind"] = cast["kind"] if cast else "none"
                imbuer = state.instanced_sheets.get(node["charge"]["imbuer_instance_id"])
                if not dm and imbuer and state.sheets[imbuer.parent_id].dm_only:
                    node["charge"]["imbuer_instance_id"] = "NPC"
            previous = state.instanced_sheets.get(node["last_imbuer_instance_id"])
            if not dm and previous and state.sheets[previous.parent_id].dm_only:
                node["last_imbuer_instance_id"] = "NPC"
        result[key] = data
    return result


def require_sigil(state: State, sigil_id: str, role: SessionRole, assigned: str | None, *, manage: bool = False) -> Sigil:
    sigil = state.sigils.get(sigil_id)
    if sigil is None:
        raise ValueError("Sigil does not exist.")
    if role != "dm" and (role != "player" or assigned != sigil.owner_instance_id or
                         (manage and assigned != sigil.creator_id)):
        raise PermissionError("The original creator must hold the item to edit it." if manage else "You must hold this item.")
    return sigil


def require_node(sigil: Sigil, node_id: str) -> SigilNode:
    for node in sigil.nodes:
        if node.id == node_id:
            return node
    raise ValueError("Sigil node does not exist.")


def validate_references(state: State, sigil: Sigil) -> None:
    owner = state.instanced_sheets.get(sigil.owner_instance_id)
    bridge = owner.items.get(sigil.item_relationship_id) if owner else None
    if not bridge or bridge.item_id not in state.items:
        raise ValueError("Select an existing inventory item for this inscription.")
    if bridge.count != 1:
        raise ValueError("An inscribed inventory entry must contain exactly one item copy.")
    if any(other.id != sigil.id and other.owner_instance_id == sigil.owner_instance_id and
           other.item_relationship_id == sigil.item_relationship_id and not other.legacy
           for other in state.sigils.values()):
        raise ValueError("Add sigils to the existing inscription on this item.")
    sigil.item_name = state.items[bridge.item_id].name


def guard_inventory(previous: State, state: State) -> None:
    """Guard inventory ownership and prevent bypassing the activation route."""
    generated = {key for key in state.actions if key.startswith(interactions.PREFIX)}
    if generated:
        for sheet in (*state.sheets.values(), *state.instanced_sheets.values()):
            if any(bridge.entry_id in generated for bridge in sheet.actions.values()):
                raise ValueError("Sigil result Actions cannot be assigned directly.")
        if any(g.action_id in generated for item in state.items.values() for g in item.action_grants):
            raise ValueError("A sigil result cannot be granted by every copy of an item.")
    for sigil in state.sigils.values():
        for group_id, action_id in sigil.custom_actions.items():
            if action_id not in generated:
                raise ValueError("Restore standard activation before deleting a linked Action.")
            if interactions.changed(previous, state, state.actions[action_id]):
                interactions.validate(state, interactions.group_for(sigil.nodes, group_id),
                                      ActionDefinitionPayload.model_validate(asdict(state.actions[action_id])))
    for key, record in previous.sigils.items():
        if record.legacy or key not in state.sigils:
            continue
        current = state.sigils[key]
        old_owner = previous.instanced_sheets.get(record.owner_instance_id)
        owner = state.instanced_sheets.get(current.owner_instance_id)
        before = old_owner.items.get(record.item_relationship_id) if old_owner else None
        after = owner.items.get(current.item_relationship_id) if owner else None
        if before and (not after or before.item_id != after.item_id or after.count != 1
                       or after.item_id not in state.items):
            raise ValueError("Give the inscribed item or remove its inscription before changing this copy.")


def clear_invitation(node: SigilNode) -> None:
    node.invitation = node.recipient_id = node.requested_spell = None
    node.recipient_name = ""


def sigil_op(state: State, sigil: Sigil) -> PatchOp:
    return sync.set_mutation(state, sync.join_path("sigils", sigil.id), sigil)


def draft_nodes(request: SaveSigil | PreviewSigil) -> list[SigilNode]:
    nodes = [SigilNode(n.id, n.name, n.diameter, x=n.x, y=n.y, action_id=n.action_id,
                       rim=[RimCircle(c.diameter, c.angle) for c in n.rim]) for n in request.nodes]
    arrange(nodes)
    return nodes


async def save(request: SaveSigil, role: SessionRole, assigned: str | None) -> None:
    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        ensure_authoring(state, role, assigned)
        ensure_actor(state, request.owner_instance_id, role, assigned)
        old = state.sigils.get(request.sigil_id)
        if old:
            require_sigil(state, old.id, role, assigned, manage=True)
            if request.expected_revision != old.revision:
                raise ValueError("Sigil changed; reload before saving.")
            if old.owner_instance_id != request.owner_instance_id:
                raise ValueError("Sigil ownership cannot be changed by configuration edits.")
        elif request.expected_revision is not None:
            raise ValueError("Sigil was deleted; reload before saving.")
        if request.access_instance_ids:
            raise ValueError("Give the item to transfer access.")
        if any(n.mana_cost_step_ids or n.power_step_ids or n.parent_id for n in request.nodes):
            raise ValueError("Spell effects and containment are determined by the server.")
        nodes = draft_nodes(request)
        catalog = spell_catalog(state)
        if any(n.action_id not in catalog for n in nodes):
            raise ValueError("Choose a required spell Action for every sigil.")
        result = Sigil(request.sigil_id, request.owner_instance_id, nodes,
            item_relationship_id=request.item_relationship_id, revision=old.revision + 1 if old else 0,
            creator_id=old.creator_id if old else request.owner_instance_id, location=request.location)
        validate_references(state, result)
        if old:
            if not old.legacy and old.item_relationship_id != result.item_relationship_id:
                raise ValueError("Duplicate the inscription to use another item.")
            def design(record: Sigil) -> list:
                return [(n.id, n.diameter, n.x, n.y, n.rim, n.action_id) for n in record.nodes]
            if old.custom_actions and (design(old) != design(result) or old.location != result.location):
                raise ValueError("Ask the GM to restore standard activation before changing a custom design.")
            result.custom_actions = old.custom_actions.copy()
            if old.proposals:
                raise ValueError("Review pending Actions before editing the inscription.")
            if any(n.charge for n in old.nodes):
                def shape(record: Sigil) -> list:
                    return [(n.id, n.diameter, n.x, n.y, n.rim) for n in record.nodes]
                if old.legacy or shape(old) != shape(result) or old.item_relationship_id != result.item_relationship_id:
                    raise ValueError("Discharge all sigils before changing the arrangement.")
            previous = {n.id: n for n in old.nodes}
            for node in nodes:
                if prior := previous.get(node.id):
                    node.charge = deepcopy(prior.charge)
                    node.last_imbuer_instance_id = prior.last_imbuer_instance_id
                    if (prior.charge or (any(n.charge for n in old.nodes) and prior.action_id)) and prior.action_id != node.action_id:
                        raise ValueError("Discharge all sigils before changing their spells.")
        return None, [sigil_op(state, result)]
    await sync.apply_mutation(mutation, request_id=request.request_id)


async def manage(request: DeleteSigil | DuplicateSigil, role: SessionRole, assigned: str | None) -> None:
    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        ensure_authoring(state, role, assigned)
        original = require_sigil(state, request.sigil_id, role, assigned, manage=True)
        if request.type == "delete_sigil":
            if request.expected_revision != original.revision:
                raise ValueError("Sigil changed; reload before deleting.")
            _, op = sync.remove_mutation(state, sync.join_path("sigils", original.id))
            return None, [op]
        result = deepcopy(original)
        result.item_relationship_id = request.item_relationship_id
        result.id = f"sigil_{uuid4()}"
        result.revision = 0
        if original.legacy or any(n.action_id not in spell_catalog(state) for n in original.nodes):
            raise ValueError("Review all spell requirements before duplicating.")
        result.custom_actions.clear()
        result.proposals.clear()
        result.source_signatures.clear()
        result.legacy = False
        for node in result.nodes:
            node.id = f"node_{uuid4()}"
            node.charge = node.last_imbuer_instance_id = None
            clear_invitation(node)
        result.nodes[0].name += " copy"
        arrange(result.nodes)
        validate_references(state, result)
        return None, [sigil_op(state, result)]
    await sync.apply_mutation(mutation, request_id=request.request_id)


def item_for(state: State, request: SigilCommand | ActivateSigil | ImbueSigil | PreviewSigil,
             role: SessionRole, assigned: str | None) -> tuple[Sigil, SigilNode]:
    ensure_actor(state, request.instance_id, role, assigned)
    sigil = deepcopy(state.sigils.get(request.sigil_id))
    if not sigil or sigil.legacy:
        raise ValueError("Review and save the inscription first.")
    validate_references(state, sigil)
    return sigil, require_node(sigil, request.node_id)


def check_invitation(node: SigilNode, actor: str, invitation: str | None, state: State, role: SessionRole) -> None:
    npc = (node.recipient_id == "gm:npc" and role == "dm" and
           state.sheets[state.instanced_sheets[actor].parent_id].dm_only)
    if not invitation or node.invitation != invitation or (node.recipient_id != actor and not npc) or node.charge:
        raise PermissionError("This imbuement request is no longer available.")


def directory(state: State, role: SessionRole) -> dict[str, str]:
    return {"gm:npc": "NPC (GM chooses)", **{key: state.sheets[actor.parent_id].name
            for key, actor in state.instanced_sheets.items()
            if actor.parent_id in state.sheets and (role == "dm" or not state.sheets[actor.parent_id].dm_only)}}


async def command(request: SigilCommand, role: SessionRole, assigned: str | None) -> None:
    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        sigil, node = item_for(state, request, role, assigned)
        if sigil.revision != request.expected_revision:
            raise ValueError("The inscription changed. Reopen the item.")
        ops = []
        if request.operation == "decline":
            if not (role == "dm" and node.recipient_id == "gm:npc" and node.invitation == request.invitation):
                check_invitation(node, request.instance_id, request.invitation, state, role)
            clear_invitation(node)
        else:
            if request.instance_id != sigil.owner_instance_id:
                raise PermissionError("Only the current holder can use this item.")
            target = request.recipient_id
            if request.operation == "cancel":
                if not request.invitation or node.invitation != request.invitation:
                    raise ValueError("This request is no longer pending.")
                clear_invitation(node)
            elif not target or target not in directory(state, role):
                raise ValueError("Select an available recipient.")
            elif request.operation == "invite":
                validate_drawing(sigil.nodes)
                if node.charge or node.invitation:
                    raise ValueError("This sigil is charged or already awaiting an imbuer.")
                if not node.action_id or node.action_id not in spell_catalog(state):
                    raise ValueError("The creator must select a valid spell for this sigil.")
                if request.spell_id and request.spell_id != node.action_id:
                    raise ValueError("Only the inscribed spell may be requested.")
                node.invitation = str(uuid4())
                node.recipient_id = target
                node.recipient_name = directory(state, role)[target]
                node.requested_spell = node.action_id
            else:
                if target == "gm:npc" or target == sigil.owner_instance_id:
                    raise ValueError("Choose a different holder.")
                key = sigil.item_relationship_id
                source = state.instanced_sheets[sigil.owner_instance_id].items
                dest = state.instanced_sheets[target].items
                if key in dest or any(b.parent_container_id == key for b in source.values()):
                    raise ValueError("Empty the container or resolve a duplicate inventory ID first.")
                bridge = deepcopy(source[key])
                bridge.equipped = False
                bridge.parent_container_id = None
                validate_inventory({**dest, key: bridge}, state.items)
                _, removal = sync.remove_mutation(state, sync.join_path(
                    "instanced_sheets", sigil.owner_instance_id, "items", key))
                ops.extend([removal, sync.add_mutation(state, sync.join_path(
                    "instanced_sheets", target, "items", key), bridge)])
                sigil.owner_instance_id = target
                for circle in sigil.nodes:
                    clear_invitation(circle)
        sigil.revision += 1
        return None, [*ops, sigil_op(state, sigil)]
    await sync.apply_mutation(mutation, request_id=request.request_id)


def validate_recharge(state: State, sigil: Sigil, node: SigilNode) -> None:
    validate_drawing(sigil.nodes)
    # An incompatible source edit must be resolved before charging the imbuer.
    if custom := sigil.custom_actions.get(node.group_id):
        group = interactions.group_for(sigil.nodes, node.group_id)
        if custom not in state.actions:
            raise ValueError("The GM must review the missing custom Action.")
        interactions.validate(state, group, ActionDefinitionPayload.model_validate(asdict(state.actions[custom])))


async def imbue(request: ImbueSigil, role: SessionRole, assigned: str | None) -> None:
    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        sigil, node = item_for(state, request, role, assigned)
        check_invitation(node, request.instance_id, request.invitation, state, role)
        if node.action_id != request.spell_id or node.requested_spell != request.spell_id:
            raise ValueError("Select the requested spell.")
        validate_recharge(state, sigil, node)
        actor = runtime.resolve_runtime_actor(request.instance_id, state)
        charge = prepare(state, node, request.instance_id, request.spell_id, role)
        if request.quote != charge.action_signature:
            raise ValueError("The spell or cost changed. Refresh the preview.")
        if actor.instance.mana < charge.mana_paid:
            raise ValueError("Insufficient mana to imbue this sigil.")
        node.charge = charge
        node.last_imbuer_instance_id = request.instance_id
        clear_invitation(node)
        sigil.revision += 1
        action = state.actions[charge.action_id]
        ops = runtime._add_missing_action_proficiency_mutations(state, actor, action)
        for proficiency_id, amount in charge.prepared["grants"]:
            gains, _, _ = runtime.gain_explicit_proficiency(state, actor, proficiency_id, amount)
            ops.extend(gains)
        for gains, _, _ in runtime._gain_action_proficiency_use_mutations(state, actor, action):
            ops.extend(gains)
        return None, [*ops, sync.set_mutation(state, sync.join_path(
            "instanced_sheets", request.instance_id, "mana"), actor.instance.mana - charge.mana_paid),
            sigil_op(state, sigil)]
    await sync.apply_mutation(mutation, request_id=request.request_id)


async def discharge(request: DischargeSigil, role: SessionRole, assigned: str | None) -> None:
    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        ensure_authoring(state, role, assigned)
        sigil = deepcopy(require_sigil(state, request.sigil_id, role, assigned, manage=True))
        node = require_node(sigil, request.node_id)
        if not node.charge:
            raise ValueError("Sigil node is uncharged.")
        node.charge = None
        sigil.revision += 1
        return None, [sigil_op(state, sigil)]
    await sync.apply_mutation(mutation, request_id=request.request_id)


async def interaction(request: ProposeSigilAction | ReviewSigilAction, role: SessionRole,
                      assigned: str | None) -> None:
    def mutation(state: State) -> tuple[None, list[PatchOp]]:
        ensure_authoring(state, role, assigned)
        sigil = deepcopy(require_sigil(state, request.sigil_id, role, assigned, manage=True))
        validate_references(state, sigil)
        if (sigil.legacy or request.expected_revision != sigil.revision or
                request.instance_id != sigil.owner_instance_id):
            raise ValueError("The design changed. Reopen the inscription.")
        key = request.node_id
        group = interactions.group_for(sigil.nodes, key)
        ops: list[PatchOp] = []
        if isinstance(request, ProposeSigilAction) or request.decision == "approve":
            validate_drawing(sigil.nodes)
        if isinstance(request, ProposeSigilAction):
            if key in sigil.proposals:
                raise ValueError("The GM must review the pending Action first.")
            draft = request.action.model_copy(update={"id": "draft"})
            interactions.validate(state, group, draft)
            sigil.proposals[key] = draft.model_dump(mode="json")
            sigil.source_signatures[key] = interactions.fingerprint(state, group, draft)
        else:
            if role != "dm":
                raise PermissionError("Only the GM can review a sigil Action.")
            if request.decision == "standard":
                sigil.custom_actions.pop(key, None)
            elif key not in sigil.proposals:
                raise ValueError("This proposal is no longer pending.")
            elif request.decision == "approve":
                draft = ActionDefinitionPayload.model_validate(sigil.proposals[key])
                if sigil.source_signatures.get(key) != interactions.fingerprint(state, group, draft):
                    raise ValueError("The spells, effects or formulas changed. Reject this draft and request a new one.")
                action, ops = interactions.create(state, group, draft)
                sigil.custom_actions[key] = action.id
            sigil.proposals.pop(key, None)
            sigil.source_signatures.pop(key, None)
        sigil.revision += 1
        return None, [*ops, sigil_op(state, sigil)]
    await sync.apply_mutation(mutation, request_id=request.request_id)


def activation_binding(state: State, request: ActivateSigil, role: SessionRole, assigned: str | None
                       ) -> tuple[Sigil, list[SigilNode], runtime.ResolvedAction, dict, dict]:
    sigil, node = item_for(state, request, role, assigned)
    if sigil.owner_instance_id != request.instance_id:
        raise PermissionError("You must hold the inscribed item.")
    group = [n for n in sigil.nodes if n.group_id == node.group_id]
    validate_drawing(sigil.nodes)
    action, power, modes = combine(group)
    if custom := sigil.custom_actions.get(node.group_id):
        if custom not in state.actions or not custom.startswith(interactions.PREFIX):
            raise ValueError("The GM must review the missing custom Action.")
        action, power, modes = interactions.bind(state, group, state.actions[custom], action, power, modes)
    return sigil, group, runtime.ResolvedAction(action), power, modes


async def activate(request: ActivateSigil, role: SessionRole, assigned: str | None) -> ActionExecuted:
    _, _, resolution, _, _ = activation_binding(StateSingleton.getState(), request, role, assigned)
    intent = PerformAction(type="perform_action", sheet_id=request.instance_id,
        action_id=resolution.action.id, visibility=request.visibility, roll_mode=request.roll_mode,
        request_id=request.request_id)
    return await runtime.perform_action(intent, actor_role=role, assigned_instance_id=assigned,
                                        sigil_request=request)


async def preview(request: PreviewSigil, role: SessionRole, assigned: str | None) -> SigilPreview:
    def query(state: State) -> SigilPreview:
        ensure_actor(state, request.instance_id, role, assigned)
        result = SigilPreview(request_id=request.request_id, sigil_id=request.sigil_id,
                              node_id=request.node_id, mana_cost=0, multiplier=1)
        if request.mode == "layout":
            ensure_authoring(state, role, assigned)
            nodes = draft_nodes(request)
            result.spells = spell_catalog(state)
            result.circles = [CirclePreview.model_validate(asdict(n)) for n in nodes]
            return result
        sigil, node = item_for(state, request, role, assigned)
        if request.mode == "interaction":
            ensure_authoring(state, role, assigned)
            require_sigil(state, sigil.id, role, assigned, manage=True)
            group = interactions.group_for(sigil.nodes, node.group_id)
            draft, result.inputs = interactions.blueprint(state, group)
            result.draft_action = ActionPayload.model_validate(draft.model_dump(mode="json"))
            spells = [n.action_id for n in group]
            for other in state.sigils.values():
                for key, action_id in other.custom_actions.items():
                    if spells == [n.action_id for n in other.nodes if n.group_id == key]:
                        result.templates.append(action_id)
            return result
        if request.mode == "directory":
            if sigil.owner_instance_id != request.instance_id:
                raise PermissionError("You must hold this item.")
            result.recipients = directory(state, role)
            result.spells = {k: v for k, v in spell_catalog(state).items() if k == node.action_id}
            return result
        check_invitation(node, request.instance_id, request.invitation, state, role)
        result.multiplier = node.multiplier
        result.available = state.instanced_sheets[request.instance_id].mana
        result.spells = {key: name for key, name in known_spells(state, request.instance_id).items()
                         if node.action_id == key == node.requested_spell}
        if request.spell_id:
            if request.spell_id not in result.spells:
                raise ValueError("Choose a known spell matching this request.")
            validate_recharge(state, sigil, node)
            charge = prepare(state, node, request.instance_id, request.spell_id, role)
            result.mana_cost = charge.mana_paid
            result.quote = charge.action_signature
        return result

    return await sync.read_state(query)
