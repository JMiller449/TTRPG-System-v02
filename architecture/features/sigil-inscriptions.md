# Sigil inscriptions

The active rules in [§9.5](../../reference-docs/Chip_TTRPG_System.md#95-sigil-inscriptions)
define one spell, charge and multiplier per complete sigil. An item can carry
several such sigils. A single activation releases one sigil array.

## State and access

[Sigil](../../backend/state/models/sigil.py) lives in State.sigils. Each new
inscription holds a single inventory relationship, its current owner_instance_id
(holder), immutable creator_id, location text and complete sigils with stable IDs.
A single inscription can contain multiple independent arrays. Item definitions
and catalogue Actions stay shared. Only the GM and the selected creator in
possession can configure an inscription. Selecting a creator revokes the prior
selection. A player who receives an item can activate it, request imbuement or
give it away. The original creator needs it back to edit.

The [service](../../backend/features/sigils/service.py) validates the claimed
character and holder inside state_sync. A handoff checks inventory validity,
retains the single relationship ID, moves it to the recipient's inventory root
unequipped, clears pending requests and carries charges. Empty a container before
giving it away. The ordinary inventory mutation guard rejects removal, substitution
or stacking that would strand an inscription. Changing the arrangement requires
discharging all sigils first. Discarding a charge gives no refund. Duplication
starts a separate uncharged arrangement on another item.

## Geometry

Each node represents one complete sigil. Its `action_id` is the spell on the
core for a simple sigil or the single binding shared by **all** satellites
for a composite. The composite core carries no spell. The existing `rim`
field stores satellite diameters and angles. The schema allows neither
per-satellite spell overrides nor nested satellites. A composite still
uses one imbuement, one charge and one release roll.

[geometry.py](../../backend/features/sigils/geometry.py) checks equal angular
spacing, smaller satellites and positive clearance between all boundaries
except each satellite and its own core. The smallest core enclosing the
entire child drawing is its parent. Only nodes sharing an immediate parent
are siblings. A root and all its descendants form an array. The first node
in that array supplies the stable `group_id` for existing Action references.
The exposed-arc integral counts overlaps once within each sigil. The empty
core contributes area and diameter to composite power under §9.5.

The [placement shortcuts](../../frontend/src/features/sigils/sigilPlacement.ts)
search for space inside a parent. Add root sigil starts a separate array.
Moving a core translates its descendants. Dragging any satellite rotates the
whole set. Adding or removing satellites redistributes their centers evenly.
The editor highlights invalid drops and restores the prior layout. The server
validates previews and saves and supplies authoritative relationships and power.
Older drawings with illegal contact remain loadable. Correct the geometry
before charging or activating them. Existing charge and custom Action locks
still apply when editing a drawing.

## Requests and preparation

[Typed routes](../../backend/features/sigils/route.py) register the sigil
contract. A holder uses preview_sigil for the directory and sigil_command for
invite, cancel or give. A recipient can decline or use preview_sigil to request
a quote, then imbue_sigil to accept. A player can request a GM-selected NPC
without seeing hidden characters. The GM selects the NPC for the quote and
acceptance. Pending requests live on complete sigils and survive reconnection. Saving
configuration and giving the item invalidate them. Revision checks protect
edits and handoffs. Acceptance revalidates the invitation, assigned spell,
quote and available mana under the state lock.

[casting.py](../../backend/features/sigils/casting.py) recognizes an Action by
the existing spell tag on a formula used in its pipeline. Only directly assigned
Actions count as known. The designer chooses a required spell from the
catalog at inscription. Only the imbuer must know it. The server enforces this
binding on every request, quote and charge, including recharges. For an eligible spell, configure a caster mana decrement
or the numeric action_mana_cost attribute. Explicit decrements take precedence.
Costs must be deterministic. The imbuer pays `max(1, floor(p × m))` once
per complete sigil, using its pre-roll multiplier and base casting cost `m`. Source-item formulas use the runtime's eligible
source resolution. Consumable grants cannot supply a cast.

The server expands caster aliases, referenced formulas and matching modifiers,
retains unrolled dice and local calculated-value dependencies, and stores private
prepared steps. Bound and explicit proficiency gains run on the imbuer after
preparation. The one-minute reminder is informational. A charge contains its
original spell name, attribution and paid mana. Historical values cannot be
recovered for pre-v60 charges. Review legacy positions, discard old charges,
attach an individual copy and save before re-imbuing.

Schema v61 keeps each v60 node, binding and prepared charge intact, recomputes
its individual multiplier and expires invitations. Missing bindings require
the creator or GM to choose a spell. Existing overlaps never imply satellite membership.

## Custom activation

[SigilInteraction](../../frontend/src/features/sigils/SigilInteraction.tsx)
loads the spell inputs and compatible templates through the interaction
preview. The existing Action and Formula editors support ordered original
effects, calculations based on stored results, messages, roll cards, conditions
and augmentations. The creator or GM submits `propose_sigil_action`. Only the
GM can approve, reject or restore standard activation via `review_sigil_action`.
The [interaction service](../../backend/features/sigils/interactions.py) checks
the revision, spell definitions and referenced formulas before approval.
Approval creates a persistent Action and links it to one array on this copy
in the same transaction. A pending review locks design edits. To change an
approved layout, spell or location, the GM first restores standard activation.

The GM can edit the linked Action in the normal Action Builder. Generated
Actions cannot be executed directly, assigned to sheets, granted by item
definitions or used as spells. Compatible templates require the same ordered
spell bindings. Each new approval generates a separate Action with independent
Action-owned formulas. Explicit shared catalog formulas remain shared.
The catalog stores placeholders. Release binds them to private prepared steps,
evaluates each stored numeric input once and reuses the scaled value wherever
referenced. Retained effects use the original prepared steps.

## Release and UI

[Sheet runtime](../../backend/features/sheet_runtime/service.py) receives one
transient Action containing the selected array's stored steps. Local variable
and step IDs are scoped per complete sigil. The holder spends one AP. The runtime skips
new caster modifiers and proficiency awards, applies power to the appropriate
rolls and numeric health/damage effects, and clears all array charges in one
mutation. Existing mutation targets, history, audience and Roll20 acknowledgements
apply. Existing condition and augmentation references still require their
definitions. There is no new targeting system. Rollback restores AP and charges
but cannot recall messages already delivered externally.

Public snapshots and patch replay project the current holder's inscriptions and
only requested sigils for other players. Proposals are visible only to the GM
and the authorized creator holding the item. The projected holder_name identifies
the requester. GM-only holders appear as GM to players. Prepared steps stay in
private saves.
The [frontend](../../frontend/src/features/sigils/) uses SigilManagementPage and
SigilNodeEditor for placement, SigilInteraction for custom Actions, SigilRequests at app level for modal requests,
and ItemSigilControls in both inventory layouts. sigilItemActions projects a
single temporary command per ready array. Both invocation paths send
activate_sigil. Unrelated items have no sigil controls.

## Verification

See [backend tests](../../backend/tests/test_sigils.py), the frontend sigil
component and selector tests, the sheet equipment tests and the protocol,
state-sync and sheet runtime suites.
