# Sheets and Instances

## Purpose and model

The character system separates reusable authored templates from spawned,
session-specific characters and enemies. Templates live in `State.sheets` as
`Sheet` records. Spawned copies live in `State.instanced_sheets` as
`InstancedSheet` records keyed by instance ID and linked back through
`parent_id`.

[`backend/state/models/sheet.py`](../../backend/state/models/sheet.py) defines
both shapes. A template owns authored name/visibility, notes, character profile,
XP metadata, stats, resource-maximum formulas, resistances, attributes, action bridges,
proficiency bridges, and starting item bridges. An instance owns the copied
runtime versions of stats, formulas, resistances, attributes, actions,
proficiencies, and inventory plus current health, mana, notes, character profile, unassigned stat
points, permanent stat bonuses, cumulative per-type damage trackers, and active
augmentation bridges.

The current persisted model distinguishes player-facing versus GM-only
templates with `dm_only` rather than storing separate template classes.

## Template authoring

DM-only typed routes under
[`backend/features/sheet_admin/sheets/`](../../backend/features/sheet_admin/sheets/)
create, update, and delete templates. Create/update requests are complete
definitions: referenced actions, items, proficiencies, attributes, formulas,
and profiles are validated together before a mutation is committed.

Template action, item, and proficiency assignments use relationship bridges
instead of embedding definitions. Bridge IDs distinguish multiple
relationships and let item-granted behavior identify the exact inventory
source. Required baseline actions are enforced by
[`backend/state/default_actions.py`](../../backend/state/default_actions.py) so
templates cannot omit, duplicate, or remove system checks, Dodge, and Block.

The primary frontend workflow is
[`frontend/src/features/sheets/TemplateEditorForm.tsx`](../../frontend/src/features/sheets/TemplateEditorForm.tsx),
with the library and creation pages in the same feature directory. The editor
uses contextual creation dialogs for referenced definitions while final save
still submits one complete backend-validated template.

## Spawning and runtime ownership

`create_instanced_sheet` deep-copies template-owned runtime content. The
instance then evolves independently: later inventory, stat, proficiency,
attribute, resistance, and action edits do not rewrite the source template or
sibling instances. When values such as current HP, current mana, or
resistances are not supplied, the backend evaluates and copies valid defaults
from the template.

Level remains the required backend-owned `level` Attribute throughout this
lifecycle. Template validation attaches it when omitted, spawning deep-copies
it, instance edits patch that one bridge, and snapshot creation copies the
instance's current value back into the new template. Load synchronization and
schema migration attach a default Level 1 only when an existing template or
instance has no Level bridge, preserving authored values.

Character profiles are structured, non-mechanical flavor text. They include
species, background, alignment, pronouns, age, height, weight, eyes, skin,
hair, appearance, personality traits, ideals, bonds, flaws, allies and
organizations, and free-form backstory. Height and weight intentionally remain
text and do not participate in inventory weight or formulas. A template profile
is copied into each new instance; later instance edits are independent.

Encounter presets use the same pure instance builder for each requested copy,
so count-based encounter spawning has the same field-copy and resource-default
semantics without generating player access codes.

An instance can optionally receive a generated player access code as part of
DM creation. Access and claim behavior is documented in
[Authentication, sessions, and sheet access](../platform/authentication-sessions-and-sheet-access.md).

`create_sheet_from_instance` snapshots an evolved instance into a new
checkpoint template. It copies authored/evolved character structure but does
not copy runtime-only current health, current mana, unassigned points, active
augmentations/effects/conditions, or other transient application state.

## Runtime edits

DMs can edit spawned-sheet definitions and assignments through instance routes.
Players can edit only explicitly allowed fields on their assigned character,
including notes, character profile, current resources, allocated granted stat points, inventory
operations, equipment, and action execution. Entity IDs in a player request are
validated against the current session assignment.

Action pins are instance-owned `pinned_action_ids`, keyed by the available
action relationship (including an exact item-granted action relationship).
Players and DMs with access to that instance can set the ordered list. A state
mutation hook removes pins when an assigned action is deleted or an item action
is no longer available, so pins never authorize or resurrect inaccessible
actions.

The shared character display is implemented by
[`frontend/src/features/sheets/SheetViewerPage.tsx`](../../frontend/src/features/sheets/SheetViewerPage.tsx),
[`PlayerCharacterSheet.tsx`](../../frontend/src/features/sheets/PlayerCharacterSheet.tsx),
and focused sections under `components/`. GM and player views share
authoritative rendering while controls differ by role.

The shared display separates the former compact Overview into dedicated Stats
and Statuses destinations. Stats uses the full stat
presentation while retaining player point allocation and GM point adjustments,
formula editing, and provenance controls. Statuses owns active conditions and
standalone effects; players retain their public runtime projection while GMs
retain source/timing details and condition removal. Assigned actions, including
pinned actions, remain executable and pinnable from the Actions destination.

Dense is now the default high-frequency character destination. It projects the
same authoritative instance data into a fixed dashboard with internally
scrolling action, kill, status, Attribute, Proficiency, and inventory regions.
Player stat buttons stage only positive allocations from the current unspent
balance and submit through the existing atomic allocation request; GM stat
buttons open the existing signed adjustment dialog. Action rows sort real instance
pins first, mutate the same `pinned_action_ids`, and execute each Action through
its compatible per-row roll modes. Inventory search is presentation-local while
quantity, equipment, storage, addition, proposal, and removal controls retain
their existing role-aware requests. The expanded Stats, Statuses, and task
destinations remain available for deeper work through the Characters subtree in
the shared console sidebar.

Dense kill history intentionally keeps only a compact chronological
recent-record ledger and the role-appropriate Add Kill entry point. Each ledger
row keeps the enemy and awarded XP prominent while placing its timestamp,
credit, participant count, and optional recorder on one secondary line. Summary
grouping, search, date/participant filters, and the Summary/Feed switch remain
in the full Kills destination.

The GM Characters workspace is the default post-authentication destination.
Its selected-instance Management destination consolidates infrequent lifecycle
operations: player access-code generation/rotation, snapshotting the evolved
instance into a new template, and confirmed despawning. It also houses the
GM's per-instance [proficiency cap](proficiencies.md) setting. These controls reuse
the existing feature-owned requests and do not place private access codes in
ordinary snapshot state. Snapshot authors enter only a display name; the
frontend derives a unique internal template ID from that name and the current
template registry. Enemy instances omit the player-access controls.

Sheet templates and spawned instances each participate in an independent
display-only [catalog organization](catalog-organization.md) scope. The template
library uses the shared nested browser. In the GM character workspace, the
character name is the searchable active-sheet picker and Organize Sheets is a
GM-only Characters subsection that renders the spawned-sheet catalog browser
inline. This replaces the former full-width context strip and organizer modal.
Folder placement does not change template inheritance, instance ownership,
access codes, parties, or runtime behavior.

On desktop, the template builder fills the remaining console workspace while
its step rail and active section own independent vertical scrolling. The builder
uses the workspace Panel as its single page heading; its navigation footer
remains anchored, and changing sections resets the active section to its top.
The document-flow mobile layout retains ordinary page scrolling.

The builder's Attributes step uses the shared compact Attribute collection:
attached and required Attributes render as summary cards, optional attachment
opens the catalog picker, and selecting a card opens its focused draft editor.
Required defaults and template-draft mutation semantics are unchanged.

The shared character display exposes the profile through a dedicated
Backstory destination. Both a DM and the assigned player submit the complete profile
through `set_instanced_sheet_profile`; backend instance-access validation is
the authorization boundary. Template profiles are authored through the DM-only
template builder. Snapshotting an evolved instance into a template copies its
current profile along with its other durable character structure.

Both character views use one consolidated identity header containing the
character name, Health and Mana, Level, and the XP projection. Level is
read-only for Players; in the GM view its display opens a focused inline editor
that submits through the DM-only instanced-sheet Attribute mutation. XP remains
independently derived, and neither XP readiness nor a Level edit performs
automatic advancement or stat distribution.

Character section selection is owned by the surrounding console shell. Opening
Characters selects Dense and expands its nested section navigation in the left
sidebar. Shared destinations appear for both roles, while Action History and
Management are GM-only. The selected sheet region renders directly below the
identity header without a duplicate horizontal tab bar. Changing the selected
character resets the section to Dense.

Health and Mana values and meters interpolate from their distinct resource
colors toward the danger color as the authoritative current-to-maximum ratio
falls. The interpolation is eased and text is blended toward the normal sheet
color so ordinary depletion remains restrained while near-empty resources are
still legible. This is a continuous presentation of depletion rather than a
frontend-invented critical threshold. The header does not repeat the numeric
difference from maximum because the fraction and meter already communicate that
relationship. The identity/resource, advancement, and tab regions share one
continuous header surface instead of being separated by full-width rules and
contrasting background bands.

## Deletion and dependencies

A template cannot be deleted while spawned instances depend on it. Template
deletion automatically removes its entries from encounter presets and deletes
any preset left empty. Deleting an instance removes its active conditions,
standalone effect applications, associated augmentations, player access codes,
current XP party membership, and the instance itself. Historical kill
participant snapshots remain intact because they record the participant
identity at kill time rather than depend on current party membership.

## Principal tests

- [`backend/tests/test_sheet_admin_sheets.py`](../../backend/tests/test_sheet_admin_sheets.py)
  covers complete authoring, spawning, defaults, snapshots, deletion, player
  edits, and dependency validation.
- Sheet bridge behavior is covered by the action, item, and proficiency bridge
  test modules under [`backend/tests/`](../../backend/tests/).
- Frontend builder, library, display, navigation, and section behavior is
  covered by tests under
  [`frontend/src/features/sheets/`](../../frontend/src/features/sheets/).

## Non-goals

Instances are character-sheet runtime copies, not map tokens. Token targeting,
initiative, turns, cross-sheet attack resolution, and automated combat remain
outside the current MVP.
