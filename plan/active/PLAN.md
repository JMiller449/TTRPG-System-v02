# TTRPG System Plan

> LLM note: Before editing code, reference the repo-root `README.md` for the backend-first contract model, protocol/codegen workflow, and implementation rules.

This is the active plan for the project. It intentionally focuses on what the app is for, what is already implemented, and what remains before it is comfortable to use at the table as a character sheet and authored-action dice roller.

The detailed historical implementation logs are preserved in:

- `plan/archived/backend_takeover.md`
- `plan/archived/backend_tasks.md`
- `plan/archived/frontend_tasks.md`
- `plan/archived/backend_plan.md`
- `plan/archived/tmp_system_goals_questions.md`
- `plan/archived/backend_completed.md`
- `plan/archived/frontend_completed.md`
- `plan/archived/Completed.md`
- `plan/archived/resolved_bugs_2026-06-25.md`

Keep AGENTS, README files, policy docs, and rules/reference documents as source material. The highest rules authority for active rules text is `reference-docs/Chip_TTRPG_System.md`; answered implementation rulings live in `reference-docs/rule-decisions-needed-answered.md`. Archived PDFs remain preserved for history.

## 1. Product Purpose

Build a backend-authoritative Chip TTRPG character sheet and action roller.

The app should be usable for local table play where:

- The GM authors character/enemy templates, attributes, stats, proficiencies, formulas, items, conditions, standalone effects, and actions.
- The GM instantiates templates into playable sheets and assigns player access codes.
- Players view their assigned sheet, track current state, edit permitted notes/resources, and execute assigned actions.
- Frequent low-friction state changes are tracked authoritatively, including HP, mana, conditions, equipment, item quantity, proficiency increases, and other approved action mutations.
- Ability, skill, spell, item, and weapon rolls are represented as authored
  actions, executed through the backend, and emitted to Roll20 chat through the
  Firefox/Violentmonkey userscript.
- Roll20 remains the table surface and play log for MVP.

The app is not a full VTT. Maps, token targeting, initiative, turn automation, cross-sheet attack resolution, and full combat automation remain outside the character-sheet/dice-roller MVP.

## 2. Architecture Rules

- Backend owns auth/session truth, canonical game state, validation, calculations, mutations, snapshots, patches, persistence, and redaction.
- Frontend renders authoritative state, submits intents, keeps UI state local, and reconciles to backend snapshots/patches.
- Gameplay math and persisted outcomes must not be finalized in frontend code.
- Public app operations cross the websocket boundary through explicit backend transport schemas registered in the request registry.
- Frontend protocol types and route-contract metadata are generated from backend route contracts; centralized typed request builders consume that generated contract.
- Raw mutation paths are internal backend primitives. User-facing authoring uses backend metadata, typed payloads, and validated selectors.
- Roll20 integration is output-only chat delivery through the authenticated
  Violentmonkey userscript bridge. Roll20 never mutates backend state.
- Roll20 chat is the table play log. The in-app action history is a bounded backend-owned audit/status stream, not a second authoritative roll log.

## Sigil arrays and satellite geometry — implemented (2026-12-18)

- [x] Added a [one-page guide for players, creators and the GM](../../reference-docs/sigil-quick-guide.md)
  covering imbuement, activation, handoffs, array placement and custom Actions.

This clarification supersedes earlier descriptions of contact-based activation
and rim placement. See [§9.5](../../reference-docs/Chip_TTRPG_System.md#95-sigil-inscriptions)
for the official terms and [sigil architecture](../../architecture/features/sigil-inscriptions.md)
for the implementation.

- [x] Steps 1–3. Reproduced the contact-based sibling label and placement
  shortcut. Confirmed that roots are independent and siblings share a parent.
  A composite's empty core contributes geometry and power. Every satellite
  shares the exact spell, charge and roll of that sigil.
- [x] Steps 4–5. Approved using one binding per sigil and retaining the
  existing wire format. Derive arrays by strict containment. Allow any
  positive clearance above numerical noise. Validate diameters, equal angular
  intervals and boundary clearance on the server. Preserve existing records
  for review if a drawing needs correction.
- [x] Step 6. Added separate root creation, placement inside a common parent,
  automatic satellite spacing and rotation, descendant movement and cancelled
  invalid drops. Fixed a toolbar height change that shifted the diagram
  during selection. Confirmed the seven-circle Image C layout and another
  root on one item in the isolated browser. A drag of (−40, +5) pixels moved
  all seven circles together and left the other root stationary. Verified
  collision rollback and opposite satellites after rotation.
- [x] Full suites passed with 739 backend tests and 623 frontend tests.
  Scoped ESLint, TypeScript and production build passed. Existing warnings
  concern the modal input test and the size of the main production bundle.

## Composite sigils and custom activation — implemented (2026-12-18)

Steps 1–3 established the rules in
[§9.5](../../reference-docs/Chip_TTRPG_System.md#95-sigil-inscriptions)
and identified the changes below. See the
[current architecture](../../architecture/features/sigil-inscriptions.md)
for the implemented behavior and Step 6 for verification.

### Confirmed behavior

- A circle is part of a drawing. A complete sigil has one required spell,
  one charge and its own power calculation. A connected arrangement releases
  its sigils together for 1 AP and zero activation mana. Parent and child
  sigils contribute no area or power to one another.
- Image C has three spell bindings. Black with red and blue forms the parent.
  Magenta and yellow with green and cyan are the two child sigils. Image D
  has one spell binding. All three spells in C release on the same activation.
- Roll the stored spell once per complete sigil on release. Image C has three
  rolls, D has one and E has two. Reuse that sigil's result `s` across its
  circles and any custom steps that reference it. A single circle gives
  `P = d × s`. A composite gives `P_total = A × sum(d_i × s)`, where A
  counts the area of that sigil's circles only, with overlaps counted once.
- [x] Documented the confirmed pre-roll power multiplier in §9.5 with
  worked Firebolt examples. Use `p = d` for a single circle and
  `p = A × sum(d_i)` for a composite. Preserve full precision until
  applying `M = max(1, FLOOR(p × m))` at imbuement or §2.2 rounding to
  `P = p × s` at release.
- Choose the exact spell Action at inscription. Only the imbuer must know
  the spell. Every charge and recharge must match, including NPC requests.
- Standard activation releases the stored effects. An optional GM-approved
  interaction belongs to the inscription on that item copy. It can sequence
  effects, replace selected effects and combine existing formula outputs.
  Each custom interaction or result creates a new persistent Action. Keep
  the ordinary inventory and sheet Action experience for holders.
- The GM can edit a generated Action directly in the existing Action Builder.
  Validated changes apply to its linked inscription. Reusing an approved
  Action as a template for a compatible inscription starts an independent
  draft with remapped spell inputs. Require fresh GM approval and create a
  separate Action. Do not copy charges, caster values or approval.

### Findings and reuse from the initial investigation

- [Geometry](../../backend/features/sigils/geometry.py) previously used one
  connected component for both area and activation. Running approximate C
  and D layouts through it produced seven and three charge slots respectively,
  each with a single shared area. Separate stable sigil identity and circle
  membership from activation grouping. Reuse the union calculation within
  each sigil. Explicit membership avoids guessing intent from near-rim drops.
- [Save and imbuement](../../backend/features/sigils/service.py) reject a
  spell on save and allow the recipient to choose later. Reuse the tagged
  [spell catalog and known-spell check](../../backend/features/sigils/casting.py).
  Expose the catalog before saving. Persist the required Action ID separately
  from charge and invitation state. Enforce it on save, invite, quote, accept,
  recharge and release. Keep it across discharge, transfer and duplication.
- Follow [contextual Action editing](../../frontend/src/features/sheets/components/TemplateContextualCreateDialog.tsx).
  Reuse [ActionEditorForm](../../frontend/src/features/actions/components/ActionEditorForm.tsx),
  its step ordering and validation, the shared Formula picker, customization,
  [FormulaVariableInput](../../frontend/src/features/variables/components/FormulaVariableInput.tsx)
  and backend variable metadata. Offer existing spell outputs by sigil ID,
  source step ID and result index. Display friendly names even when the same
  spell appears twice. Keep optional controls inside Sigils.
- [Action validation](../../backend/features/sheet_admin/actions/schema.py)
  requires calculated inputs to precede their use. Generate read-only source
  inputs for the definition and bind them to prepared casts at release. Validate
  the combined steps and preserve required calculations when replacing
  output steps. Resolve every mechanical
  output to a stored spell or an allowed existing formula. Check references
  and arithmetic on the backend. Reuse the existing expression evaluator.
- The [normal Action save path](../../backend/features/sheet_admin/actions/service.py)
  promotes customized formulas into the shared catalog. Use the editor's
  submit callback for a private proposal instead. Reuse the pending/review
  pattern from [item proposals](../../backend/features/sheet_admin/items/service.py)
  with separate sigil permissions and payloads. Item review itself grants an
  inventory copy. Sigil review must never do so or grant catalog edit access.
- On GM approval, reuse `build_action_creation_mutations` as the existing
  [item wizard](../../backend/features/sheet_admin/items/service.py) does.
  Create the Action and any required Formula definitions, link the new Action
  ID to this inscription and record approval in one state-sync transaction.
  Bind to the specific inventory relationship, never a shared item grant.
  Store input references in the definition. Keep private cast values out
  of both catalogs. A rejected or superseded proposal creates no definitions.
- [Normal Action resolution](../../backend/features/sheet_runtime/service.py)
  permits direct GM execution and assigned or item-granted player Actions.
  Mark generated Actions as sigil-only and enforce it on the backend for
  direct execution, assignment, grants and spell selection. Guard catalog
  edits and deletion of referenced definitions. Invalidate outdated reviews.
- Reuse [prepared casts](../../backend/features/sigils/casting.py) and the
  [sheet runtime](../../backend/features/sheet_runtime/service.py) for one
  activation transaction, AP, discharge, history, Roll20 and rollback. For
  custom effects, resolve the approved Action with this charge's values
  and retain its ID in history. Repeated activations use the same definition.
  Standard release keeps the existing temporary execution path. Restrict
  proposed steps and aliases on the server. Prevent extra costs, progression,
  arbitrary state writes and accidental application of damage to the holder.
  Roll20 returns delivery status only. Shared numeric results need one backend
  calculation reused by every dependent step, including displayed output.
  Preserve ordinary Roll20 dice when only a chat expression is needed.

### Safeguards identified during investigation

- Recommend binding approval to the item copy, layout, location, spell
  requirements, referenced effects and interaction revision. Recharging and
  handing over the same item should preserve approval. Creator edits need
  fresh review. Treat an explicit GM save as approval after validating it
  against the linked inscription. Never expose prepared casts or private proposals
  through player snapshots, patches, replay or invitations. Never silently
  run a stale interaction or both a replacement and its original effect.
- Existing saves cannot reliably identify intended composites. Preserve
  existing paid charges and frozen casts. Require explicit review before
  regrouping circles or assigning missing spell requirements. Never merge
  paid charges automatically.
- Drawing decision for §9.5. Use explicit membership. Dragging a central
  circle moves its rim circles. Dragging a rim circle changes its angle.
  Free movement changes containment and array membership, never the number
  of spells. The later geometry clarification requires a gap between sigils.
- Baseline on the current implementation passed 182 backend tests and 128
  frontend tests covering sigils and related Action, Formula and runtime
  behavior. New coverage will need C/D/E roll counts, wrong-spell recharge,
  direct GM edits, independent template copies with fresh approval,
  partial replacements, repeated references to the same roll, approval
  invalidation, private replay, transfer, copy, migration and failure rollback.
  Check that approval creates exactly one Action per custom result, retries
  are safe, normal activation creates none and direct use cannot bypass charges.

### Step 4 — implementation order and verification

1. In `backend/state/models/sigil.py`, keep stable node IDs for complete
   sigils and store rim diameters and angles on their owner. Migrate v60
   records one-to-one, preserving charges and known bindings. Expire obsolete
   invitations and flag missing bindings for review. Retain pre-v60 recovery.
2. In `geometry.py`, expand rim positions for contact tests. Run the existing
   area integral per sigil. Derive the nearest enclosing parent and connected
   groups separately. Use that multiplier in `casting.prepare` and release.
   Check §9.5's 24-mana, 9-damage Firebolt and independent parent/child costs.
3. Extend sigil schemas, routes, state projection and typed request builders.
   Use existing server spell metadata for design and validate the binding at
   every transition. Regenerate the protocol. Test mismatches, replay and
   visibility for author, holder, remote imbuer, NPC and GM.
4. In `backend/features/sigils/`, add private interaction proposal and
   GM review. Use stable source identities, earlier calculated values and
   ordered retained effects. Use the shared Action creation transaction,
   the Action editor update path and runtime guards. Test denial, stale
   approval, edits, copies, single evaluation and atomic failure.
5. Adapt the existing sigil diagram, request dialog and inventory selectors.
   Embed ActionEditorForm with the shared Formula controls, filtered steps,
   source descriptions, template selection and a GM review view. Keep
   activation in both existing character Action surfaces. Test locks,
   redraw, duplicate spells, required bindings and projected custom Actions.
6. Check backup/reload, type generation, frontend build, backend and frontend
   suites. Exercise a representative complete flow with isolated data. Update
   current architecture and record remaining integration limitations.

### Step 5 — self-review

Approved with revisions. Treat group identity and sigil identity separately.
Never infer a composite from overlap or combine old charges. Keep proposals
private until approved and avoid changes to shared item grants. Generate
only the result Action on approval. Retain the source spell and its stored
values. Revalidate read-only inputs, changed definitions and dependent steps
before spending anything. Guard the ordinary Action execution path including
GM execution. A copied template needs its own approval. No live save conversion
or changes to Roll20, targeting or combat automation are required for testing.

### Step 6 — implementation and verification

- [x] Added explicit rim membership, per-sigil area and power, required
  spell selection, independent charge slots and a single activation per
  connected group. Schema v61 keeps paid v60 casts separate and expires
  outstanding quotes. Unbound designs require spell selection before use.
- [x] Added private proposals, GM review and item-specific result Actions
  through the existing Action and Formula builders. The GM can edit linked
  Actions. Copying a template requires matching spell IDs in the same order
  and a new approval. Each approved copy owns its generated formulas.
- [x] Verified one release roll per complete sigil in D, E and C, 24 mana
  and 9 power for the documented composite Firebolt, repeated result reuse,
  partial replacement, stale reviews, GM edits, migration and charge safety.
  Checked the generated WebSocket contract, full backend and frontend suites,
  scoped lint, TypeScript and production build.
- [x] In an isolated browser session, Ara inscribed a sword with Firebolt
  and two rim circles. The GM approved Ember pulse. Ben paid 24 mana, Ara
  handed the sword to Cor, and Cor activated it and requested a recharge.
  Ben paid another 24 mana and the GM saw the item fully charged again.
  The local bridge acknowledged delivery. Live Roll20 rendering remains
  unverified. No campaign checkpoint was used.

## Item-based sigils (2026-12-18)

This section records the earlier per-circle implementation. The composite
sigil implementation above and [§9.5](../../reference-docs/Chip_TTRPG_System.md#95-sigil-inscriptions)
supersede its rules for spell selection, charges, mana and power.

### Step 4 — implementation order

1. Extend `backend/state/models/sigil.py`, State, migrations and the public
   projections. Separate creator from holder, bind to a single inventory copy,
   store inscription location, circle positions, private casts and requests.
   Keep legacy records recoverable. Restrict configuration to GM or the one
   selected creator in possession. Replace sharing by physical handoff.
2. In `backend/features/sigils/`, derive containment and connected components
   from meter coordinates, including tangent and overlapping circles. Integrate
   exposed circular arcs for union area. Return preview results to the editor.
   Each connected group requires every circle charged. Singletons use diameter
   alone. Mixed spells retain their effects and scale each power by diameter
   times group area.
3. Reuse assigned Actions, spell tags, mana attributes and formula runtime.
   Supply minimal explicit metadata for ambiguous spell definitions. Resolve
   cost, effects and casting values on acceptance, keeping dice for Roll20.
   Deduct max(1, floor(diameter × mana)) and grant proficiency once to the
   imbuer. Display one minute with no timer or combat restriction.
4. Register typed requests in sigil schema/route/service. Holder selects an
   imbuer and optional spell. Player or GM for NPC reviews a server quote.
   Accept, decline, cancel and invalidate through state_sync. Filter snapshots,
   replay and patches. Move inscribed copies using validate_inventory in one
   transaction, clearing old access and stale requests.
5. Reuse sheet_runtime, Action history and acknowledged chat delivery for one
   atomic activation per connected group. Validate possession, readiness and
   AP, charge one AP, resolve all outputs, discharge together, roll back on
   error. Preserve ordinary Actions and existing targeting boundaries.
6. Regenerate backendProtocol.ts, extend builders/adapters/store, replace the
   technical tree editor with SVG placement, snapping, numeric controls and
   server previews. Use a global request dialog and existing full/dense item
   and Action controls. Restrict navigation and search to authors and GM.
7. Update architecture and active rules. Exercise geometry, migration, session
   filtering, mixed spells, snapshot independence, duplicate acceptance,
   transfer, rollback, activation and UI reconciliation. Run protocol checks,
   backend and frontend suites, lint, production build and diff checks.

### Step 5 — self-review

Approved for implementation. Derive groups from geometry within an inscription,
allow sibling roots and keep disconnected groups independent. Lock geometry while
charged to prevent changing paid power. Use immutable prepared steps in a single
transient Action so AP, rollback and history run once. Never accept client-authored
spell steps or reveal stored expressions via sync. Revalidate the quoted cost
and invitation inside the lock. Resolve preview intents explicitly. Legacy
charges lack historical stats and need visible recovery. Chat already delivered
before a failure cannot be recalled. No map, targeting, timers or general trade UI.

### Step 6 — implementation and verification

- [x] Item-bound inscriptions, server geometry, creator-only player editing,
  charged placement locks, transfer and private stored casting values in v60.
- [x] Added `sigil_command`, revised preview, accept and save payloads,
  regenerated client contracts and connected creator, inventory, Actions
  and recipient dialogs. Deploy backend and frontend together.
- [x] Reused the existing formula `spell` tag and direct character assignments
  for eligibility. No new Action classification or spell catalogue. Inviting
  a private NPC routes to the GM for NPC selection. Each inventory copy has
  one arrangement with any number of disconnected components.
- [x] Updated rules and [architecture](../../architecture/features/sigil-inscriptions.md).
  Existing saved charges require manual review and fresh imbuement. If an old
  save enabled several creators, the GM chooses one after migration.
- [x] Automated verification on Windows. 716 backend tests and 616 frontend
  tests passed, plus protocol generation, TypeScript, production build, lint
  and whitespace checks. Vite retains the large-bundle warning.
- [x] Multiplayer browser walkthrough (2026-12-18). Four isolated Chrome
  sessions used the local app and real WebSocket routes with a temporary
  campaign. The GM selected Ara, who drew 2 m and 1 m nested circles on
  one silver sword. Ben reopened a player request and paid 10 mana. The GM
  chose Ember for the other circle and paid 20 NPC mana. Cor received the
  unequipped sword. A disconnected bridge preserved both charges and AP.
  A local test receiver on /ws/chat acknowledged two Firebolt messages at
  2π and π power. The group discharged for one AP and no holder mana.
  Cor requested recharge from inventory. Ben paid 20, then declined the next
  request at zero mana. Ember supplied the final 10. Both imbuers reached
  two proficiency uses. Cor returned the sword from Dense, Ara regained edit
  access, the GM verified the holder, and Cor received it again and activated
  from Actions with the AP refill prompt.
- [x] Fixed stale dialog selection, obscured item controls, duplicate labels,
  missing holder and insufficient-mana feedback, and pinning of temporary
  sigil Actions. The protocol adds the projected holder_name display field.
- [x] Fixed scrolling in the creator and GM sigil editors. Verified that
  scrolling reaches Save configuration at five viewport sizes in Chrome,
  including with player creation access expanded in the GM view.
- [x] Reproduced missed drops and automatic reframing in the local creator
  session. Kept the diagram steady after dragging, made snapping optional
  by default and added child and sibling placement for new and existing
  circles. Verified drag distance, rim contact and changing parents in the
  demo. Added regression tests for placement, pointer release and locks.
- [ ] Live Roll20 check only. Confirm the Firefox userscript submits both
  messages and Roll20 renders the results in a designated test game.

## Item-attached sigil Actions and weapon status (2026-10-11)

- [x] Clear optional item attachment in the main sigil configuration, selecting an
  exact inventory copy and disabling stacked/missing choices. Reuses the existing
  persisted item relationship; charged bindings still require discharge to change.
- [x] Inventory and Dense weapon/item cards show each bound node's Action and
  charged/uncharged status, with activation and imbue/recharge controls. Charged
  nodes appear in the character Action list and disappear from available commands
  on discharge; status/configuration remain on the item. Separate copies stay
  independent without modifying shared Item grants or Action definitions.
- [x] Shared invocation helper sends `activate_sigil` instead of ordinary casting
  for these entries, forwarding roll mode and audience. Inventory activation
  retains Action-point recovery; activation remains backend-authoritative and
  preserves acknowledgement/rollback guarantees. Optional activation roll mode
  defaults to normal; regenerated contracts need no persisted migration.
- [x] Verified with 703 backend tests, 588 frontend tests, TypeScript, focused lint,
  exact-copy inventory rendering, charge-to-discharge UI, invocation routing,
  recharge, stale/stacked item rejection, and critical Roll20 output. Production
  build and diff whitespace checks passed. Architecture documents updated in this change.

## Selected-player sigil authoring (2026-10-11)

- [x] GM **Players who can create sigils** selection on the Sigils page; persisted
  per-instance `can_inscribe_sigils`, default off. Schema v59 migrates existing
  characters without changing sigils or charge state; new characters default off.
- [x] DM-only permission route and backend checks inside create/save/duplicate/
  delete transactions. Selected players manage only their own sigils. Revocation
  hides creation/editor controls and discards unsaved drafts; sidebar/navigation
  search omit Sigils unless authoring is allowed or existing sigils are accessible.
  Existing use, imbuement/recharge, and activation permissions remain separate.
- [x] Regenerated contracts, centralized request builder, and architecture updates.
  Tested unauthorized direct requests, grants/revocation, migration/round-trip,
  retained activation access, UI visibility, and authoritative checkbox changes.
  Verification: 702 backend tests and 583 frontend tests passed, TypeScript and
  focused lint, production build, and diff whitespace checks passed.

## Sigil inscription implementation (2026-10-11)

- Goal and requirements: dedicated persistent nested inscriptions, per-node Action
  bindings and prepaid mana charges, inventory-copy references, and activation by
  an authorized character using the stored imbuer's variables. The user authorized
  bypassing human gates while retaining all six AGENTS workflow steps.
- Investigation: reviewed the root contract rules, four policy documents,
  architecture for Actions, Items, formulas, characters, authentication, state
  sync, durability and frontend transport; inspected linked models, execution,
  projections, registry/codegen and existing runtime/contract tests.
- Reviewed plan: add canonical sigils and schema-v58 migration; register typed
  management/runtime/preview routes; reuse state-sync and Action/formula/delivery/
  history execution; separate formula provider from activator; configure explicit
  per-node cost/power step references; add redaction and revision guards;
  regenerate contracts and integrate shared catalogue UI and snapshot/patch state.
- Hardening: iterative hierarchy validation avoids recursion limits; duplicates
  never copy charges; charged bindings/diameters cannot change; explicit casting
  costs preserve unrelated mana effects; power scales consumers/outputs; revocation
  replaces the player-visible registry; discharge shares execution rollback and
  delivery acknowledgements. Action/Formula signatures reject changed definitions;
  missing references never fall back to activator stats. Nonfinite scaling rejects.
- [x] Implementation and verification complete: backend `features/sigils/`, `state/models/sigil.py`, existing
  runtime/state-sync/protocol/migration integration; frontend `features/sigils/`,
  centralized builders, navigation, event adapters and normalized server state.
  See [Sigil inscriptions](../../architecture/features/sigil-inscriptions.md).
- Compatibility: old checkpoints gain an empty registry. Inventory references
  require count 1. Source-item formulas require the imbuer's referenced item.
  Variables use the original imbuer's current stats; Action mutations and
  successful-use growth belong to the activator. Missing references preserve
  recoverable configuration; stale charges can be discarded without refund.
- Validation: 27 dedicated backend tests cover hierarchy/deep serialization,
  invalid IDs/cycles/references, floored mana costs, insufficient mana, independent
  node charges, recharge, another activator, original Action preservation,
  execution/delivery/checkpoint rollback, concurrent/replayed requests, deletion,
  revision guards, redaction/revocation, inventory copies, save/load and backup
  import/export. Frontend tests cover hierarchy operations, deep traversal,
  charge/revocation synchronization, preview parsing and selected-character
  activation. Final verification: 699 backend tests and 580 frontend tests passed;
  TypeScript, focused frontend lint, production build, and diff whitespace checks
  passed. Build retains the existing large-bundle warning.
- Deferred rules: combined `P_total = sum(P_i) * A`, overlap and nested interactions
  remain unautomated. The supplied request's section 5 specifies diameter power
  and floored mana. Neither `reference-docs/Chip_TTRPG_System.md` nor
  `reference-docs/rule-decisions-needed-answered.md` contains a sigil/inscription
  section, so no exact active-rule section exists for combined area/interactions.
  Preserve the hierarchy and require approved rules before implementing these.

## 3. Current Usable Baseline

The core character-sheet and authored-action dice-roller MVP is implemented.

- [x] Skill point provenance and append-only audit: spawned, level-up, manual,
  and unknown legacy sources; player allocations and source reconciliation;
  DM history with actors/timestamps/before-and-after values; exact compensating
  undo; checkpoint v54 migration; shared character-sheet summary and DM controls.
  See [architecture](../../architecture/features/stat-point-provenance.md).
  Level-up awards remain explicit GM assignments under active rules §8.1.
  Major-stat hover/focus now separates Starter, User assigned, DM assigned, and
  active augmentations; schema v55 treats imported pre-ledger balances as Starter.
  GM major-stat clicks use a signed point-adjustment dialog and a delta backend
  intent instead of the former inline resulting-value editor, allowing manual
  removal of points awarded by mistake. GMs can grant or remove unspent points
  from the provenance panel; the backend prevents a negative pool and the
  append-only audit labels those transactions as “Gave unassigned points” or
  “Removed unassigned points.” Corrections that lower Health or Mana maxima
  clamp the current resource in the same authoritative mutation.
  Verified with 664 backend tests, 554 frontend tests, TypeScript checking,
  production build, and focused lint/format checks.

Backend:

- FastAPI websocket app clients connect on `/ws`; the Roll20 bridge connects on `/ws/chat`.
- App sessions authenticate as `player` or `dm`; bridge sessions authenticate as `service`.
- Player-accessible `get_roll20_bridge_sync_config` returns a signed token
  scoped to the requesting DM or claimed player-sheet instance for immediate
  userscript sync.
- `/ws/chat` maintains one active connection per binding. The newest Roll20 tab
  replaces only the prior tab for that binding, while other users remain
  connected.
- State sync sends full snapshots, ordered patches, version tracking, replay where possible, forced resync fallback, and role-based redaction.
- State persists through `state_dumpy.json`, with schema migrations, backup fallback, JSON export/import, and DM-only undo.
- Typed route families exist for auth, resync, sheets, sheet instances, notes, resources, stats, attributes, formulas, actions, proficiencies, items, item bridges, action bridges, proficiency bridges, conditions, standalone effects, encounters, XP tracking, Roll20 bridge status, manual damage intake, and action execution.
- XP tracking is instance-based and registry-backed. DMs manage temporary proximity parties, record or correct historical kills, control which enemy names players may select for final-blow submissions, and apply explicit XP adjustments; participant distributions use two-decimal precision, template-linked awards follow the enemy's current canonical XP, and character totals are derived from the registry rather than stored independently.
- Sheet instances now own the spawned copy of template-built content, including stats, resistances, actions, attributes, proficiencies, and inventory. GM instance edits mutate the spawned sheet rather than the source template, and a DM can snapshot an evolved instance back into a new checkpoint template without copying runtime-only health, mana, augments, or active effects.
- Player action execution authorizes explicit assignments against the acting instance's copied action bridges, so later instance assignment/removal is independent of the parent template in both the UI and backend runtime.
- Encounter preset counts spawn independent copies through the same canonical instance builder as `create_instanced_sheet`, including actions, proficiencies, attributes, inventory, resistances, custom maximum-resource formulas, racial HP multiplier, stat bonuses, and authoritative starting-resource evaluation. Encounter spawning retains collision-safe IDs and does not generate player access codes.
- `perform_action` executes backend-authored action pipelines against explicit sheet/instance IDs.
- Supported action step behavior includes calculated values, Roll20 messages, bounded set/increment/decrement mutations, semantic damage, proficiency gain, augmentation application/removal, and condition application/removal.
- Each `perform_action` invocation selects public or GM Roll20 visibility. GM
  output uses Roll20 whispers for both plain text and styled/inline dice, and
  remains GM-only in action-history projections.
- Formula evaluation is backend-owned and supports arithmetic, dice expressions, aliases, dataclass/dict traversal, cycle guards, `min`, `max`, `floor`, `ceil`, and `round`.
- Attributes are typed backend records for sheets, items, and actions. Required attributes are backend-owned, backfilled, redacted correctly, and evaluated authoritatively.
- Items support `equippable`, `consumable`, and `inventory_only` interaction types; equipment lifecycle, wearer effects, granted actions, quantity consumption, source-item action context, player catalog visibility, and player-submission approval are backend-authoritative.
- Items explicitly grant shared actions and attach only the source-item Attributes
  those actions/effects consume. Proficiencies are bound to actions, with any
  number of independently growth-enabled bindings per action; equipping an item
  alone does not add proficiency state. Weapon family/type and damage
  classifications are managed tags rather than item profiles.
- Assigned players can record a positive quantity of qualifying uses against an
  existing Proficiency on their own character. This append-only backend intent
  cannot set/reduce progression, change growth, manage assignments, or target
  another instance; GMs retain the existing full correction editor.
- GMs can set a higher proficiency cap for each spawned character from
  Characters → Management. Instances default to 100%, and lowering the cap
  preserves earned progress for later restoration.
- Damage/resistance uses canonical damage types, fractional resistance values, cap/clamp rules, one final floor, semantic damage action steps, and manual amount/type damage intake. Spawned instances cumulatively track authoritative post-resistance damage by type for GM display and per-type reset.
- Action history is persisted as a bounded audit/status stream with DM/player redaction.

Frontend:

- React/Vite app uses the authoritative websocket backend only; runtime mock authority has been removed.
- Player and GM views share authoritative sheet rendering with role-specific visibility and controls.
- Character sheets split the former compact Overview into expanded Stats and
  Statuses destinations. Stats preserves player allocation and GM grant/edit
  controls; Statuses preserves role-specific condition/effect visibility and
  GM condition and standalone-effect application removal derived from current
  authoritative inflictions rather than persisted temporary Actions. Both the
  Dense and expanded condition sections let the GM directly apply an existing
  condition definition without authoring an Action.
- Character sheets default to a fixed Dense dashboard backed by authoritative
  runtime data. It supports staged player stat allocation and GM grants, real
  action pins and per-action rolls, action-point management, kill workflows,
  condition/effect controls, Attribute and Proficiency workflows, and searchable
  inventory mutation while retaining the expanded task destinations.
- GM authoring exists for templates/sheets, attributes, formulas, actions, proficiencies, items, conditions, standalone effects, encounters, and XP tracking.
- The GM XP workspace manages temporary parties of spawned player sheets, a filterable/editable kill registry, arbitrary kill entries, manual adjustments, monster XP defaults, player kill-option visibility, and derived character XP goals. Party identity is never persisted into historical kills; participant instance/name snapshots, party size, percentage, and submission attribution are retained, while template-linked awards rederive when canonical monster XP changes.
- Template Builder is the primary complete sheet-authoring workflow, with contextual create dialogs for missing Attributes, Actions, Items, and Proficiencies.
- A generated character code now authenticates a player and selects the backend-validated sheet instance in one step; shared player and GM session codes remain supported.
- Server-confirmed login codes persist in origin-scoped browser storage and are
  revalidated automatically after refresh. Confirmed character claims made after
  shared-player login are replayed separately; Exit and rejected credentials
  clear the applicable saved access so users can switch characters or roles.
- Character sheets display stats, resources, attributes, actions, conditions, equipment, proficiencies, standalone effects, notes, and kill tracking where permitted.
- Nested storage is presented from authoritative inventory relationships: the
  main inventory shows root entries, container cards open direct contents in a
  focused dialog, and nested containers navigate within that dialog instead of
  expanding into the card grid.
- Inventory quantity controls support focused positive whole-number bulk Add and
  Subtract adjustments from both full and Dense layouts while preserving the
  single-copy stepper and backend-authoritative validation.
- Character kill history and XP progress are projections filtered from the authoritative registry for the selected spawned instance. Players may record a final blow only against a DM-exposed enemy name; the backend derives the submitting character, canonical XP, and current party participants. Ungrouped kills record one participant at 100 percent credit; grouped kills include every current party member, and later party or visibility changes do not rewrite history.
- Character Kills defaults to a compact enemy summary that combines case/whitespace-equivalent names and batch quantities (for example, `60× Zombie`), with a Summary/Feed switch for the chronological record details.
- Dense Recent Kill Records use a single-column compact ledger: enemy and awarded XP remain prominent while timestamp, credit, participant count, and optional recorder share one secondary line. The full Kills destination retains its detailed cards.
- The deterministic development seed gives Example Player 2 eight kill records totaling 144 enemies across repeated and single-batch groups for Summary/Feed testing, while Example Player 1 retains the in-progress XP fixture.
- Player sheets show read-only current resistances and an XP progress bar for their assigned sheet. The GM spawned-sheet workspace is clearly separated from template authoring and includes a snapshot-as-template action.
- GM Characters can despawn spawned sheet instances through a backend-authoritative delete-instance request that also clears runtime conditions/effects and player access codes tied to that instance.
- GM Characters can grant arbitrary unassigned stat points to a spawned sheet instance; assigned players can stage them across the six core stats, undo only staged additions, and lock them in through a backend-authoritative allocation request. Substats are not allocation targets.
- GM and assigned players can edit permitted current resources/notes; GM-only edits remain gated.
- Health and Mana expose their entire summary cards as accessible editor triggers
  rather than limiting activation to the numeric values; their editors dismiss on
  outside click or Escape without a redundant Cancel action.
- The Health editor accepts a positive whole amount and has separate Damage and
  Heal buttons. Damage uses the selected type for backend resistance resolution.
- Action controls execute assigned explicit actions and item-granted actions through typed `perform_action` requests.
- Weapon action controls resolve through item-granted source items rather than direct sheet action bridges.
- Frontend shell and navigation have been reorganized for table use: persistent session status, a shared role-filtered grouped sidebar, compact searchable action commands, and grouped GM workspaces. The sidebar uses one destination registry and the GM visual hierarchy for both roles; players see only Characters and Extension while backend authorization remains authoritative.
- Character sections are nested under Characters in the shared left sidebar. Opening Characters defaults to Dense; shared sections appear for both roles, while character Action History, Management, and Organize Sheets remain GM-only. The former horizontal sheet tab row was removed to increase usable workspace height and eliminate duplicate navigation.
- GM spawned-sheet context is integrated into the character workspace: the character name is the searchable active-sheet picker, and a GM-only Organize Sheets subsection renders folder organization inline. The former full-width context strip and organizer modal were removed to recover sheet height without changing frontend-local selection or catalog semantics.
- Authenticated workspaces use the full viewport without a duplicate title/status header. Backend, extension, Roll20, pending-request, History, and Exit controls live in a persistent shared-sidebar footer beneath the independently scrolling navigation; the History overlay opens upward from its lower-viewport trigger.
- The shared sidebar has a fixed role-filtered navigation search above its scroll region. Results include top-level workspaces and contextual character subsections, automatically highlight the top match, and support wrapping Up/Down selection, Enter activation, Escape clearing, and pointer selection.
- Player navigation presents exactly one active destination: opening the Extension
  tool collapses the Characters subtree; returning to Characters selects Dense.
- Character resistance destinations use a full-width responsive summary with separate
  core and damage-type groups instead of inheriting the generic horizontal form columns.
- Character inventory destinations keep the equipment list and item-proposal form in
  stable responsive work areas, with desktop scrolling isolated to the owned-item
  catalog instead of moving the add controls and proposal form with the list.
- Attributes, Proficiencies, and Kills are separate full-width character-sheet
  destinations instead of nested disclosures inside a generic Details tab, with
  one page-level heading per destination rather than repeated section titles;
  authoritative attributes use a bounded responsive card grid instead of stretched
  compact Overview rows.
- Player kill history relies on pushed websocket tracker updates after its
  initial load and presents records in a compact responsive card grid without a manual refresh control.
- Character notes use a full-width responsive writing workspace with an explicit
  saved/pending state instead of inheriting the generic horizontal column layout.
- The frontend visual system now follows the dense R6 console reference layout: a full-height grouped role-aware rail with a persistent operational footer, non-blocking toast feedback, compact authoritative character workspace, vertical template section rail, and reusable catalog/editor authoring pages. This was a presentation-only pivot and did not add or remove application capabilities.
- Shared authoring catalogs initialize every folder collapsed. Search still reveals matching nested
  paths temporarily, and manual expansion remains local presentation state.
- Character Actions surfaces resolve backend-authoritative direct assignments and eligible
  item-granted actions, including their exact item source, roll mode, and invocation visibility.
- Roll modes are action-specific: check actions support normal/advantage/disadvantage; damage actions support normal/critical.
- Roll20 bridge disconnected state fails fast with visible client feedback.
- The DM and player **Extension** workspace stages Violentmonkey installation, installs
  the hosted userscript, automatically detects its version on navigation without
  an intermediate Continue gate, synchronizes the current
  development or production endpoint, refreshes status, and sends a
  best-effort test message without persisting the signed bridge token in
  frontend state. Its discovery/sync handshake supports Violentmonkey's
  isolated content context; scoped bindings require userscript 1.1.0 or newer.
  Discovery retries during its bounded timeout so page/userscript startup
  ordering cannot force a refresh for an already-installed bridge.
  Configuration sync is independent of the live Roll20 editor connection;
  disconnected status is represented as state rather than a failed request.
  The installation checklist uses responsive, self-contained step cards so its
  controls remain separated from their labels while the workflow makes balanced
  use of the available workspace.
  The sidebar status footer reports live userscript discovery as Extension
  Connected or Extension Not Detected instead of presenting backend state sync
  as a generic Synced badge.
  Every authenticated workspace requests its binding-specific bridge status
  immediately, then receives per-session broadcasts for connection changes.
- GM console navigation, persistent toolbar, state backup UI, mobile layout refinement, and request feedback are implemented.
- Frontend build, lint, and test suites were recorded as passing after the completed implementation tracks.
- GM/player console panels keep a fixed remaining-height workspace across navigation tabs, and HP/mana editing opens as an anchored overlay instead of resizing the sheet.
- GM Characters is the default session workspace and owns active character selection, sheet
  detail, action execution, filtered per-sheet history, formula-stat editing, resistances, and
  instance management. The former dashboard and its duplicate fixed quick-action runner were
  removed. GM Action History remains the global actor-labelled audit stream.
- GM sheet Actions uses the player-style searchable command grid for execution while retaining GM assignment management below it.
- Sheet action command bars now align the result count, search, joined type filters, roll mode,
  and audience as one labeled responsive toolbar. This presentation-only cleanup preserves the
  existing action filtering and backend-authoritative execution behavior.
- GM Action assignment management is inline with the command catalog: direct assignments expose
  compact Pin/Remove controls, Add Existing opens a catalog dialog, and Create Action opens the
  shared validated Action editor before automatically assigning the newly created definition.
  The former horizontally scrolling replacement manager is removed.
- Spawned-sheet Action creation uses character-specific copy and a wide, bounded dialog with a
  compact preset sidebar, scrollable editor workspace, and sticky save footer. Contextual dialogs
  now override the generic modal width correctly instead of compressing full editors to 620px.
- Action Authoring is split beneath the Actions sidebar destination into Catalog and Guided.
  Catalog keeps the nested browser beside the complete editor; Guided turns a name and common
  behavior into one Action draft and hands it back to that Catalog editor. Opening, creating, or
  duplicating stays in Catalog. Duplicates are
  independent drafts with fresh relationship IDs and collision-safe incrementing names.
  Steps render as compact summaries with explicit Edit controls; a selected step temporarily
  replaces the overview instead of expanding the page vertically. Character-context creation
  reuses that focused view inside its existing modal, so it never stacks a second dialog.
- [x] Add a guided weapon builder to Item Maker without expanding the raw Item or Action builders.
  The builder creates the equippable weapon itself, prefixes generated Action names, independently
  includes Attack, Damage, and Parry, supports additional modes, selects the formula proficiency,
  optional additional growth proficiencies, and AP cost per Action, and previews the batch. One
  authoritative `create_weapon_with_actions` request atomically creates the Item, standard weapon
  Attributes, rule-correct ordinary Actions, and equipped grants; failures roll back the complete
  batch. Generated Items and Actions remain independently editable through their normal builders.
- Items are consolidated beneath one expandable sidebar destination with Catalog and Wizard.
  Catalog keeps its nested browser beside the complete editor; Wizard owns coordinated guided
  creation. Item Templates and their redundant catalog/builder screens are retired. Schema
  version 57 promotes legacy templates to private ordinary Items under Former Templates. New
  duplicates are independent drafts with fresh relationship IDs and collision-safe incrementing
  names while referenced Actions, Effects, Proficiencies, Tags, and formulas remain shared.
- Styled Roll steps separate card settings from result formulas: the step overview summarizes a
  required Primary Result and the optional Secondary Result supported by damage/default cards,
  while each result opens as a focused in-editor layer for its label, source, formula, and tags.
- The sidebar-footer Toast History panel renders through the document overlay layer while remaining
  anchored to its History control, preventing filtered workspace stacking contexts from covering
  the panel.
- Character inventory is now a full-width responsive card grid. Its permanent catalog picker,
  selected-item preview, and player proposal column moved into Add Existing and Create/Propose
  dialogs. GM-created Items reuse validated authoring and automatically attach after authoritative
  creation; player proposals retain backend approval requirements. Large Item editors are bounded
  to the viewport with an explicit scroll region and a sticky create/save footer.
- Character Attributes now use compact value cards instead of embedding every value/formula editor.
  Formula expressions and aliases are available on hover or keyboard focus; clicking a GM card
  opens its focused editor. Add Existing and Create Attribute use dialogs, and a newly created
  definition attaches only after its authoritative create response succeeds. The creation dialog
  is viewport-bounded with a dedicated scroll region and sticky create controls.
- Character Proficiencies now use compact progression cards instead of permanent add/edit forms.
  Clicking a GM card opens its assignment, use-count, and growth editor; Add Existing and Create
  Proficiency use focused dialogs. Newly created definitions are linked after their authoritative
  create response using the definition's default growth rate.
- GM Tracked Kills exposes an Add Kill dialog scoped to the selected character, reusing the
  authoritative kill registry and current party resolution for registered or arbitrary enemies.
  Player final-blow recording remains limited to GM-exposed enemy templates. Shared modal focus
  setup now runs only on mount, so controlled-field rerenders do not return keyboard focus to the
  close button while the GM types.
- Template snapshots no longer expose their internal template ID as an editable GM field. The
  Management workflow derives a readable unique ID from the snapshot name and existing registry,
  while the backend contract continues receiving the required stable identifier.
- Action draft Attributes now use compact cards inside their disclosure. Add Existing opens a
  nested catalog dialog, clicking a card opens its focused draft value/formula editor, and the
  redundant nested headings and permanent attachment controls are removed.
- Item draft Attributes now use the same compact disclosure treatment: attached values render as
  summary cards, Add Existing opens a nested catalog dialog, and card editing happens in a focused
  draft value/formula dialog instead of expanding permanent controls in the Item builder.
- Item-owned Equipment Effects now render as compact attached-effect cards with inline removal.
  Add Effect and card editing use Action-step-style focused navigation within the current Item
  builder, avoiding nested dialogs when authoring from a character sheet. Automatic equip/unequip
  ownership and backend effect behavior are unchanged.
- Frontend theme tokens now centralize the active dark console palette, and legacy white/light component surfaces in authoring, picker, roll, XP, item, template, and sheet CSS have been replaced with semantic theme variables.
- Frontend readability/compactness pass (2026-07-04): raw IDs removed from all user-facing surfaces (access codes, sheet headers, proficiency/selector editors now use names with auto-derived IDs), builder pages gained plain-language subtitles and rewritten helper copy, radius tokens sharpened with nested boxed rows flattened to dividers, and overflowing legacy panel content now flows into horizontal swipe columns instead of vertical scrolling. Presentation-only; no capability or protocol changes.
- GM spawned-sheet management consolidation (2026-07-31): infrequent character administration lives in a dedicated GM-only Management destination. Player-code generation/rotation, template snapshots, and despawning operate on the selected instance. GM Unassigned Stat Points and Contribution Points controls are collapsed by default with their current values retained in the summaries; the Action / Reaction balance remains visible in the character header while its controls live with the Actions catalog. The consolidation reuses existing backend contracts and does not change gameplay behavior.
- Shared Player/GM sheet presentation (2026-08-29): both consoles now render the same full-width frameless character-sheet surface, shared sidebar section navigation, expanded Stats and Statuses destinations, and desktop density. The shared identity header consolidates character identity, Health/Mana, Level, and Experience; GM Level editing opens only when its display is selected instead of occupying permanent header space. Player navigation switches only between the character sheet and extension setup; GM-only history, management, editing, and private projections remain capability-controlled inside the shared sheet. The prior GM-only width cap, density treatment, and taller-display Player divergence were removed so shared component and style cleanup applies to both roles directly. No backend authority, protocol, or gameplay behavior changed.
- Character resource hierarchy (2026-08-29): Health and Mana values and meters now use an eased, text-softened interpolation from their distinct resource colors toward the danger color as the authoritative remaining percentage falls. Redundant current-minus-maximum badges were removed, and no arbitrary frontend warning threshold was introduced. The identity/resources and advancement regions now share one continuous header surface without full-width separator rules or contrasting bands. Presentation-only; resource mutation and clamping behavior are unchanged.
- Full-width workspace surfaces (2026-08-29): shared workspace stacks no longer impose a blanket 1360px cap or automatic centering, and every authenticated destination Panel now opts into an explicit workspace variant without redundant strong outer framing. This includes stacked Backup & Undo panels and Extension in either role shell; Extension's synchronized state also fills the destination instead of nesting a centered, independently framed panel. Features own any intentionally narrower reading/form measure, while nested cards and dialogs retain their semantic boundaries. Non-interactive Action History records use the same softened outline treatment as character stat cards. Presentation-only; no protocol or behavior changed.
- XP workspace consistency (2026-08-29): Parties, Kill Registry, and XP Progress now share one lightweight inner-surface treatment for their primary navigation, entry, and management regions. The progress registry no longer falls back to unrelated ungrouped sections, while the full-width workspace remains free of redundant outer framing. Presentation-only; XP authority and protocol behavior are unchanged.
- Derived formula stats are integrated with their evaluated values on the character Stats destination.
  Hover or keyboard focus explains the stored expression and aliases; a GM click opens a focused
  modal for that substat only. The duplicate Formula Stats tab and multi-stat editor list were
  removed, while players retain read-only formula explanations.
- Spawned-sheet headers show the handbook-defined Dexterity-based Dodge chance and movement speed in the shared GM and Player sheet viewer, while Action / Reaction controls live with the Actions catalog. Dodge comes from backend-evaluated sheet stats, while movement is a backend-projected value based on the greatest Dexterity threshold met; values beyond the documented table display `GM discretion`. Neither rule is recalculated by the frontend.
- GM Action / Reaction Point parity (2026-08-09): the Characters workspace now exposes the existing Spend, Restore, and Reset controls for both player-character and monster instances. The same authoritative runtime routes enforce bounds; assigned players remain limited to their own player character.
- GM Attributes layout cleanup (2026-07-31): optional-Attribute attachment now owns a compact full-width toolbar above the card collection instead of consuming the first grid cell, attached Attribute cards use the available width in a responsive grid, and value/formula actions use the shared control styling with aligned fields and buttons. Presentation-only; authoritative Attribute behavior is unchanged.
- Formula-tag selector cleanup (2026-07-31): the shared managed-tag picker presents tags as compact wrapping toggle chips, with selected treatment, hidden checkbox chrome, hover/focus feedback, description tooltips, and a permanently visible scrollbar gutter for its bounded list. Its catalog remains visible and searchable inside narrow formula editors, while folder controls keep full-width hierarchy rows. Catalog organization and saved tag semantics are unchanged.
- Authoring-form validation consistency (2026-07-31): required fields are visibly marked before interaction across entity creation pages and contextual editors; pristine drafts remain neutral; failed create/save attempts highlight the relevant controls and show one concise form-level explanation. Ordinary incomplete drafts no longer produce silent no-ops or disabled submit controls, while pending requests and unavailable backend-provided metadata still disable actions when necessary. Feature-owned validation and backend-authoritative requests remain unchanged.
- Toast feedback and session history (2026-07-31): pending, success, error, transport, and bridge feedback now appears as dismissible overlay toasts instead of consuming a permanent shell row. Pending toasts remain until resolution; success and error toasts expire after four and eight seconds. The persistent sidebar footer exposes a History control beside Pending with up to 50 frontend-only lifecycle records, timestamps, messages, request IDs, individual removal, and Clear All; this history clears on refresh or session reset and is never persisted or sent to the backend.
- Template Builder newcomer pass (2026-07-04): sections are grouped into core setup, optional starting content, advanced customization, and final review; validation is deferred until review; empty states explain safe defaults; derived formulas and the full resistance matrix are progressively disclosed; and contextual creation dialogs now identify the quickest valid path in table-facing language. Presentation-only; backend validation and authoring contracts are unchanged.
- Template Builder scroll containment (2026-08-29): desktop builders keep the single workspace heading and footer actions anchored while the step rail and active section scroll independently inside the remaining console height. The redundant inner draft-title/status strip was removed; editing an existing template is identified by the workspace title, while control mode remains in Details and validation readiness remains in Review. Section navigation resets the active content to its top; mobile retains document-flow scrolling. Presentation-only; template authoring behavior is unchanged.
- Template Builder Attribute cleanup (2026-08-29): required and attached Attributes now render as compact summary cards, optional attachment opens the shared catalog dialog, and value/formula editing opens only after selecting a card. The section retains its contextual reusable-Attribute action and existing draft/default semantics.

Repository documentation:

- `architecture/README.md` indexes current platform and feature architecture in independent documents verified against backend routes/services, state models, frontend flows, and focused tests. `AGENTS.md` directs future work to those documents and requires them to be updated when a material architecture or feature change would make them inaccurate.

## 4. MVP Character Sheet And Dice Roller Acceptance

For the MVP to be considered usable at the table:

- GM can create a complete player or enemy template with stats, derived attributes, proficiencies, item inventory, conditions/effects, and assigned actions.
- GM can instantiate a template into a backend-owned sheet instance.
- GM can generate or rotate a player access code for an instance.
- Player can claim the code and see only their permitted sheet data.
- Player can adjust permitted current resources/notes and see authoritative updates.
- GM can edit base/template data, current resources, inventory, equipment, proficiencies, notes, and conditions with authoritative patch updates.
- Player can execute assigned actions and item-granted actions.
- Ability/skill/spell/weapon rolls emit auditable Roll20 chat output with sheet/action context and roll mode labels where relevant.
- Authored Roll20 output can be sent publicly or whispered to the GM, including
  both dice rolls and non-roll messages.
- Authored actions can mutate current sheet state for common table needs, including resource changes, healing, damage, condition/effect application, and proficiency gains.
- Equipment effects and consumable quantity changes are enforced by the backend.
- Manual damage intake can apply typed resistance, update current health, and increment the GM-private per-type damage tracker.
- Roll20 bridge failure is visible immediately instead of silently queueing or losing actions.
- State survives restart and can be exported/imported by the DM.
- Permission failures and validation errors are surfaced to the acting user.

## 5. Remaining Work Before First Table Use

No large architecture feature is currently missing for the stated character-sheet and authored-action dice-roller goal. The remaining work is a readiness pass: content, smoke testing, and any defects found while using the real table workflow.

- [x] Deploy the production application at `https://bossadapt.org/ttrpg/`:
  - Cloudflare and Nginx serve the Vite frontend under `/ttrpg/`.
  - Nginx proxies `/ttrpg/ws` and `/ttrpg/ws/chat` to loopback Uvicorn.
  - `ttrpg.service` runs as `www-data` from `/srv/ttrpg` with generated
    production authentication codes and private checkpoint permissions.
  - `just bootstrap` handles first installation; `just deploy-all` performs
    tested maintenance-mode routine deployments and reinstalls backend
    dependencies from `backend/requirements.txt`.
  - The manual `Deploy Production` GitHub Actions workflow verifies and
    packages without production credentials, then uses a protected
    `production` environment to deploy the same archives through the local
    maintenance-mode deployment sequence. The local `just deploy-all` command
    remains available as an equivalent fallback.
  - Production started with fresh default state, and a second deployment
    preserved the generated production checkpoint.
  - Direct readiness, public HTTPS, SPA fallback, production-default rejection,
    and both authenticated public WebSockets were verified on 2026-07-04.
- [ ] Complete the final hosted Roll20 browser smoke test by installing
      Violentmonkey and the production-hosted userscript from both the DM and a
      claimed player's **Extension** page, running **Sync Bridge** in each browser,
      opening active Roll20 editor tabs, and confirming each authored action reaches
      Roll20 exactly once through its originating user's connection.

- [x] Resolve the 2026-07-05 builder and table-readiness defects:
  - Template Builder footer actions now walk through sections with destination-specific
    labels and provide an explicit early-review option throughout optional content.
  - The Actions section lists mandatory system checks, Dodge, and Block as locked defaults;
    backend create/update paths enforce them so they cannot be duplicated or removed.
  - Formula-backed sheet stats are evaluated by the backend and projected through
    snapshots and patches instead of being parsed as numeric formula text by the frontend.
  - Default instance Health, Mana, and resistances are initialized from the template by
    the backend when the DM does not explicitly override them.
  - The Extension workspace presents the Violentmonkey/userscript setup as an ordered
    install, Roll20 refresh, app reload, and re-login sequence, explicitly noting that
    first-time extension installation cannot inject into an already-open Roll20 page.
  - Successful authored actions populate the persisted, bounded action-history audit
    stream through non-undoable authoritative patches; live patches use the same
    role-filtered string payloads as snapshots for both DMs and assigned players. The
    GM has a global actor-labelled history page, and character history tabs filter by
    their selected sheet and instance.
  - Template inventory bridges now define spawn defaults while character instances own
    live item quantities, equipped state, and runtime stats. Item use and equipment
    effects are isolated per instance; assigned players may add visible catalog items,
    remove or equip their own items, and propose mundane items for DM review. Quantity,
    containment, and mechanical item authoring remain DM-owned.

- [x] Resolve the 2026-07-11 QC mechanical-accuracy and navigation findings:
  - Sheet formula defaults now match the active rules document, including whole-number floors,
    Dexterity-based Reaction Time, Health-based Endurance, and Perception-based Intuition.
  - Current HP/Mana are independent from formula-backed Health/Mana substats. Maximum HP and
    Mana are backend-authored formulas, projected separately, and current resources are clamped
    to authoritative bounds after mutations. Mana remains whole-numbered.
  - New templates require a positive racial HP multiplier and expose editable maximum-resource
    formulas. Persisted schema v23 migrates legacy pools and action formula aliases.
  - Resistance input is restricted to finite `0..1` fractions and runtime effective resistance
    is clamped at both bounds before damage is floored.
  - Character codes authenticate and select their instance in one step; landing-page copy now
    explains character, shared-player, and GM codes.
  - Player stat allocation is restricted to the six core stats; substats are not allocation targets.
  - The Actions catalog uses a responsive vertical grid with conventional vertical scrolling,
    and request-scoped Roll20 failures no longer produce duplicate persistent error banners.
  - Protocol types, starter examples, focused regression tests, production build, and backend
    suite were updated together. Automated turn/round behavior remains explicitly out of scope.

- [x] Resolve the 2026-07-12 builder and inventory findings:
  - Long Action Builder drafts now use one vertical editor scroll region with a sticky final
    action footer, keeping Save Action keyboard- and pointer-reachable at constrained heights.
  - Action Attributes use the same direct attach-and-edit draft workflow as Item Attributes;
    the redundant standalone Attribute preset control is no longer exposed.
  - Action proficiency bindings are sourced only from the authoritative proficiency registry;
    stale IDs are shown as invalid and rejected independently by backend validation.
  - Item create/edit authoring uses one local draft and one complete final item request, including
    attributes, action grants, effects, numeric weight, and storage configuration.
  - Persisted schema v25 migrates legacy pound strings to finite nonnegative numeric pounds,
    defaults existing items to non-storage, and defaults inventory entries to root containment.
  - Backend-authoritative carried-weight projections count quantities and equipped items, honor
    weight-negating containment, and reconcile through snapshots and patches.
  - Inventory containment supports accessible root/container moves, nesting, read-only display,
    and validation against self/cycles/missing or stacked destinations, equipped moves, and
    nonempty-container removal.

- [x] Resolve the 2026-07-12 interaction coverage and Roll20 accuracy findings:
  - Active rules authority is `reference-docs/Chip_TTRPG_System.md`, followed by
    `reference-docs/rule-decisions-needed-answered.md`; archived PDFs are historical references.
  - Concrete weapon Parry and Contest actions can use the documented `1 + Proficiency`
    multiplier through their action-owned bindings. Generic weapon presets provide the source
    weapon/stat scaffold without assuming a campaign proficiency.
  - Player proficiency gains mutate the acting instance without changing its template or siblings.
  - Action mutations commit only after correlated Roll20 delivery acknowledgement; delivery
    failure, timeout, disconnect, or bridge replacement returns a request-scoped error and rolls
    backend state back before persistence or patch broadcast.
  - Userscript delivery preserves exact message text, reports bounded failure reasons, and drops
    queued work from stale bridge generations.
  - A multi-message action can still partially reach Roll20 if an early message succeeds and a
    later message fails; Roll20 provides no deletion transaction for retracting the earlier chat.

- [x] Resolve the 2026-07-13 per-user Roll20 extension ticket:
  - Extension setup is available to both DMs and players after a player claims a sheet.
  - Sync issues a signed DM- or instance-scoped bridge token without exposing the service secret.
  - Backend bridge connections, status events, sends, and delivery acknowledgements are isolated
    by binding; no message falls back to another user's browser.
  - The userscript stores and reports its binding label, detects mismatched character sync, and
    migrates legacy service-code configuration to a DM-only binding.
  - Same-binding Roll20 tabs retain newest-wins behavior while different users coexist.

- [x] Resolve the 2026-07-13 player inventory and item-approval ticket:
  - DMs can publish or hide item definitions from the player add-item catalog; hidden
    definitions are redacted unless the assigned character already carries the item.
  - Assigned players can add one copy of a published item or remove an item from their
    own inventory through instance-derived, backend-authoritative requests.
  - Players can propose non-mechanical equippable or inventory-only items. Proposals are
    visible only to the submitting character and DM while pending.
  - DM approval atomically publishes the definition and grants one copy to the submitter;
    denial deletes the proposal. Persisted schema v28 publishes existing items to preserve
    the pre-ticket catalog behavior and backfills approval metadata.

- [x] Add per-invocation Roll20 visibility to action execution:
  - Character action runners offer Public and GM Only beside the roll-mode controls;
    the choice applies to that execution without rewriting the authored action.
  - The backend formats GM invocations as `/w gm` after inline-roll and roll-mode
    processing, covering every styled roll and ordinary message step uniformly.
  - GM-directed output is retained as GM-only action-history text.
  - Persisted schema v31 removes the superseded per-step visibility introduced by v29.

- [x] Add native styled Roll20 roll output to authored actions:
  - `send_roll` steps author a title, simple/damage/default card presentation, and one or
    two labeled formula results without raw template syntax; visibility is chosen at execution.
  - Backend composition owns formula expansion, modifiers, roll modes, actor labels,
    template safety, native Roll20 formatting, and GM whispers.
  - Baseline stat checks, Dodge, Block, weapon actions, and spell presets use styled cards.
  - Persisted schema v30 upgrades exact built-in defaults while preserving customized actions.

- [x] Fix Action Authoring save lifecycle feedback:
  - Create/update keeps the current draft visible and disables conflicting editor controls while
    the correlated request is pending.
  - A rejected save retains the draft for correction or retry; a successful save selects the
    authoritative action and shows an inline created/saved confirmation.
  - A pristine new-action draft no longer displays `Name is required` as though a save failed.

- [x] Replace separate formula variable insertion fields with inline `@` autocomplete:
  - Formula-bearing action, formula, attribute, sheet, item, condition, and effect editors search
    their backend-provided variable catalogs when an author types `@` in the formula itself.
  - Action formulas index the action's current proficiency bindings by definition ID
    and name, then insert the matching action-scoped numeric modifier alias.
  - Keyboard or pointer selection replaces the active mention at the cursor and upserts the
    correct canonical, sheet-relative, attribute-relative, or action-scoped alias.
  - Earlier calculated action values participate in the same search instead of requiring a second
    calculated-value insertion control.
  - Formula tags use the shared managed tag hierarchy across the same editors,
    inline action-step formulas, and augmentation selectors. Consumer fields
    select existing tag IDs; tag creation and nesting live in Rules Data → Tags.

- [x] Create or verify the starter campaign data needed for an actual session:
  - player templates
  - enemy templates
  - core required Attributes and campaign-specific optional Attributes
  - proficiency definitions and sheet proficiency bridges
  - common items, equipment, consumables, and inventory-only records
  - common conditions and standalone effects
  - default and campaign-specific actions for checks, spells, weapons, resource costs, healing, damage, and proficiency gain
  - encounter presets for expected sessions
  - Covered by reusable `backend/dev/dm_examples.py` seed content,
    `backend/dev/seed.py`, and `backend/tests/test_dm_examples_acceptance.py`.
    `just seed` atomically installs the validated starter campaign for UI and
    table smoke testing. The acceptance test authors the starter data through
    websocket routes, persists/reloads it, executes representative actions,
    applies/removes a condition, consumes an item, gains proficiency use, and
    spawns an encounter preset.
- [ ] Run an end-to-end local table smoke test:
  - start backend and frontend
  - install Violentmonkey and the userscript through both DM and player Extension pages
  - run Sync Bridge in each browser and reload each Roll20 editor page
  - authenticate as GM
  - create or import a complete player template
  - instantiate it and generate a player access code
  - authenticate as player and claim that code
  - adjust HP/mana/notes from the permitted role
  - equip an item with a wearer effect
  - use a consumable action and confirm quantity consumption
  - execute a check action with normal, advantage, and disadvantage where allowed
  - execute a damage action with normal and critical where allowed
  - apply manual typed damage and confirm resistance math
  - apply and remove a condition/effect through approved actions or GM controls
  - confirm DM and player actions reach only their respective Roll20 connections and
    disconnected per-user bridge failures are visible
  - export state, restart, and confirm state reloads correctly
- [ ] Fix any defects found by that smoke test before calling the sheet/roller table-ready.
- [ ] Add or update focused tests for smoke-test defects that represent contract, permission, persistence, formula, equipment, or action-execution regressions.
- [ ] Write a short table-use runbook in the README or a dedicated doc covering:
  - required backend/frontend/userscript startup steps
  - local auth code setup
  - GM sheet creation and player access-code workflow
  - how rolls are represented as authored actions
  - the Roll20 bridge failure behavior
  - backup/export/import expectations

- [x] Checklist verification follow-up (2026-07-19): verified the existing
      action builder, item/proficiency, inventory weight/container, effects,
      party XP, Roll20 binding, level-attribute, player inventory/visibility, and
      item approval flows against their backend routes, persistence, redaction,
      and focused tests. Added the legacy-compatible authoritative shared
      action/reaction-point balance,
      nonnegative contribution-point balances with audit records, and persistent
      per-instance action pins with stale-reference cleanup (schema v32).
- [x] Allow claimed players to set and adjust contribution points on their own
      instance while preserving GM access and rejecting cross-sheet mutations.
- [x] Resolve the 2026-07-19 table-feedback usability and character-detail follow-up:
  - [x] Base-template and current-instance formula variables are unambiguous. During
        character action execution, ordinary rooted `sheet` aliases such as `@arc` resolve
        through the spawned character's authoritative current values, while explicit
        read-only `template` variables such as `@template_arc` retain access to the parent
        template. Existing stored `sheet.stats.*` action formulas gain the corrected runtime
        behavior without a persistence migration. Regression coverage includes authoring
        metadata and validation, picker paths, instance stat advancement, styled Roll20
        output, and explicit template reads. Complete-token alias expansion also prevents
        overlapping names such as `@arc` and `@arcane` from replacing each other by prefix or
        leaking suffixes such as `ane` into Roll20 output, regardless of alias order.
  - [x] The backend-provided action-formula catalog exposes visible numeric sheet
        Attribute definitions as read-only `sheet.attributes.<attribute_id>` variables with
        stable, formula-safe `@sheet_attribute_*` aliases. Action execution reads the acting
        spawned instance's authoritative evaluated Attribute value without falling back to
        the parent template or definition default. Catalog and runtime enforcement exclude
        or clearly reject missing definitions, detached bridges, nonnumeric definitions or
        evaluated values, evaluation errors, and role-inaccessible Attributes. Backend and
        frontend tests cover picker paths, alias stability, visibility, invalid references,
        and current-instance execution.
  - [x] The GM party workspace organizes spawned character sheets through the existing
        backend-authoritative named parties in a navigator with membership counts and a
        derived Unassigned view. Only the selected party's roster editor is expanded. Its
        membership draft reuses the sheet-instance hierarchy as a searchable, collapsible
        checkbox tree for individual or folder-wide multi-selection, with `Save Party` as the
        only commit action. Party navigation remains frontend-local while membership
        persistence, exclusivity, XP participation, stable instance IDs, and despawn cleanup
        continue to use the established `save_party` state and protocol contract. Focused UI
        tests cover party navigation, unassigned characters, multi-member editing, and
        request payloads.
  - [x] Item definitions expose backend-authoritative player catalog access for no
        players, all players, or selected spawned player-sheet instance IDs. The item editor
        uses the sheet-instance catalog hierarchy as a searchable, collapsible checkbox tree
        with individual selection, partial folder states, and descendant bulk selection.
        Folder selection snapshots current stable IDs and later folder moves do not alter
        authorization. Player snapshots and inventory additions enforce the claimed instance,
        item allow-lists remain private, owned unavailable items remain renderable, and
        instance removal reconciles stale selections. Schema 41 migrates the former global
        visibility toggle losslessly to all/none access.
  - [x] Storage items distinguish normally counted contents from weight-ignoring contents;
        authoritative carried-weight calculation, containment validation, nesting, and the
        corresponding GM authoring controls are implemented. Storage definitions now also
        support finite pound limits or unlimited capacity. Backend validation rejects
        over-capacity moves, quantity changes, and definition edits; snapshots expose current
        container loads. DMs and assigned players organize unequipped instance inventory
        through the same nested drag-and-drop UI and accessible destination dialog, while
        player requests remain restricted to the claimed sheet. Container contents open in a
        dedicated nested-inventory dialog, while a compact per-item Move dialog offers root and
        valid-container destinations without persistent location fields. Content-sized inventory
        rows prevent tall container cards from overlapping at constrained display heights.
        Schema 45 preserves existing containers as unlimited.
  - [x] A DM can remove an equipped item from a spawned character. Nonempty storage
        containers must still be emptied first, and equipment-owned effects reconcile through
        the authoritative state-sync hooks. Deleting the underlying item definition now
        atomically removes all template and spawned-instance copies, including equipped
        copies; contents of deleted container definitions are preserved at root inventory.
  - [x] A shared, subject-specific confirmation boundary now guards destructive controls
        before they mutate a draft or submit an authoritative request. Coverage includes
        template deletion and instance despawning; item, action, formula, proficiency,
        Attribute, condition, effect, and encounter definitions; pending-item denial; parties
        and party membership;
        kills and XP adjustments, historical kill participants, inventory entries, active
        conditions, item/condition effects, encounter entries, item action grants, and sheet
        or template action/proficiency/item/Attribute assignments. Cancelling preserves the
        current draft and emits no request; accepting retains all existing backend dependency,
        authorization, containment, and error validation. Focused tests cover message clarity,
        cancellation, acceptance, request suppression, and representative relationship and
        inventory removals.
  - [x] Replaced item-owned free-form category/folder text with reusable
        backend-persisted catalog organization. Top-level folder and entry records support
        independent nested trees for actions, attributes, conditions, effects, formulas,
        items, item templates, proficiencies, tags, sheet templates, and spawned sheet
        instances. Shared frontend
        catalog UI supports root/folder creation actions, nesting, collapse/expand,
        rename/delete, search, and drag-and-drop placement. Consumer pickers reuse the
        hierarchy for inventory, template/sheet assignments, catalog references,
        encounters, access codes, parties, XP flows, and active-sheet selection. Players
        receive only branches for records already visible to them. Folder placement remains
        presentation metadata and never changes mechanics, visibility, permissions, or
        ownership. Schema 40 converts legacy item category/folder text into nested folders.
        Encounter-driven folder creation is deliberately deferred.
  - [x] Added first-class managed tags. Tags have
        stable backend definitions, their own nested display catalog, DM CRUD, and
        reference-safe deletion. Items, reusable formulas, inline
        action-step formulas, and augmentation required/excluded selectors all use
        the same managed tag IDs; consumer selectors cannot create free-form tags.
        The former copy-based Item Template registry and its separate builder/catalog
        were retired in schema 57; legacy entries migrate to private ordinary Items,
        and Catalog duplication now creates independent drafts with fresh relationship
        IDs and no player availability. Item attribute profiles
        and automatic weapon-action grants are removed: weapon/damage classifications
        are tags, action/effect inputs are optional attached Attributes, granted
        actions are selected explicitly and validated against those Attributes, and
        proficiency growth comes from the proficiency definition. Schemas 42–44
        migrate tags, legacy weapon metadata, and the historical template registry.
  - [x] Spawned characters and monsters have one backend-authoritative Action / Reaction
        Point pool with a Reaction Time threshold maximum and manual consume, restore, and
        reset controls. Action and reaction consumption share the same persisted balance.
        Assigned players control their player character, while the GM controls all spawned
        player-character and monster pools. Schema 39 upgrades unchanged legacy reaction formulas
        without rewriting customized formulas or fractional legacy balances.
  - [x] Action authoring now supports an **Action points** step with Consume / Restore
        and a positive whole-number amount (default 1). It changes the acting spawned
        character's shared point pool, reuses manual resource bounds checks, and rejects
        insufficient points or restoration above the evaluated maximum. Point changes
        commit with the action and roll back on later-step or Roll20 delivery failure;
        advantage/disadvantage does not repeat the adjustment. Existing actions retain
        their current behavior until a GM explicitly adds a step. Authoring/state schemas,
        generated frontend contracts, editor controls, and checkpoint round-tripping ship
        together without a state migration.
  - [x] Spawned characters and monsters persist cumulative post-resistance damage totals for
        every canonical damage type. Manual typed damage and authored semantic damage increment
        the matching total atomically with health; the GM Characters resistance view displays
        and resets each total beside its resistance control. Player snapshots and patches redact
        the tracker values. Schema 46 backfills zeroed counters without changing existing health
        or resistance state.
  - [x] Character templates and spawned instances now own a persisted structured profile
        for species, background, alignment, pronouns, age, height, weight, eyes, skin, hair,
        appearance, personality traits, ideals, bonds, flaws, allies/organizations, and
        free-form backstory. These values are descriptive strings and never feed formulas,
        inventory weight, or species mechanics. Template profiles seed independent spawned
        copies, evolved profiles copy into GM-created snapshots, and schema 35 safely backfills
        existing records. A dedicated Backstory tab lets the GM or assigned player save the
        complete instance profile through an ownership-checked backend route, while the
        template builder provides an optional Profile step. Notes remain a separate journal.
  - [x] Constrained-display scaling keeps the fixed desktop application shell and
        character-sheet workspaces usable on shorter or zoomed displays. Desktop viewports at
        or below 900 CSS pixels tall compact shell chrome, navigation spacing, sheet context,
        character identity/resources, snapshot controls, and tabs while retaining intentional
        owned scroll regions. Live viewport checks covered 1920x1080, 1600x900, and 1366x768 at
        100% zoom plus the 1536x864 CSS viewport equivalent of 1920x1080 at 125%; navigation,
        headers, controls, and editors remain reachable without clipping, overlap, or whole-page
        horizontal scrolling. Tall desktop and the existing 960px-and-under mobile flow remain
        unchanged.
  - [x] The canonical Level Attribute is now required first-class character-sheet
        information. Template validation, spawning, instance updates, snapshots, persistence,
        and patches preserve one backend-authoritative bridge; load synchronization and schema
        36 add Level 1 only where an existing template or instance lacks it. Existing values
        survive unchanged, and accepted values must resolve to positive whole numbers. GM and
        player character views render Level beside XP; players receive a read-only display and
        GMs use the existing DM-only instance-Attribute mutation through an explicit editor.
        XP does not automatically change Level or distribute stats.
  - [x] Proficiency training is a first-class action-authoring choice. Actions own
        any number of proficiency bindings; each exposes its character modifier to
        formulas and independently enables growth on successful use. Missing
        growth-enabled bridges attach transactionally before formula evaluation;
        growth-disabled bindings resolve as zero without creating a character record.
        Enabled bindings grow after successful evaluation, and failed execution or
        Roll20 delivery rolls attachment and growth back.
        Explicit `gain_proficiency_use` steps remain available for separate authored
        gains. Schema v53 migrates action-only, item-only, combined, empty, and shared
        legacy definitions, splitting shared item-granted actions when their former
        item proficiency differs and removing the retired item/action Attributes.
  - [x] Tag-targeted temporary proficiency growth effects (2026-09-28): proficiency
        definitions now own managed tags, while schema v56 preserves existing
        progression as accumulated growth points independent of the current base
        rate. The new `proficiency_growth_modifier` Effect applies existing numeric
        operations and required/excluded tag selectors to action-bound, explicit-step,
        and player-recorded qualifying uses. Active condition, equipment, and
        standalone stacks can therefore change points earned while active without
        retroactively changing prior progress; removal restores the base rate for
        future uses. Backend tests cover matching, exclusions, caps, migration, and
        all gain paths; generated contracts and authoring UI expose the new fields.
  - [x] Effect authoring usability pass (2026-09-28): the standalone Effect editor
        now uses four plain-language behavior choices, hides meaningless state-target
        fields for selector-only effects, provides inline number/formula authoring
        with `@` variable search alongside shared formulas. Evaluation and roll effects use
        a typed virtual formula-evaluation target; tag matching stays prominent while
        specialized matching, notes, lifecycle, and stacking remain progressively
        disclosed. Existing saved Effects and legacy concrete selector targets remain
        compatible.
- [x] Action completion correlation follow-up (2026-07-20): every successful
      `perform_action` now ends with one correlated `action_executed` event after
      delivery, mutation commit, and history recording, even when state patches were
      emitted. Frontend pending intents therefore resolve from a terminal lifecycle
      signal rather than inferring completion from state synchronization.
- [x] Empty action-point recovery prompt (2026-09-28): clicking an action whose
      ordered point steps would consume from an empty pool now offers to refill the
      actor to the evaluated maximum and continue, or cancel without submitting the
      action. Point-free actions remain immediately usable, and refill continues
      through the existing backend-authoritative reset and action requests.
      The deterministic Example Player 1 seed includes a one-point test action
      with no Roll20 dependency for manual coverage of this flow.
- [x] Template deletion cleanup follow-up (2026-09-06): deleting a character
      template now removes its entries from encounter presets and deletes presets
      left empty. Spawned instances still require explicit despawning because their
      runtime behavior and access controls depend on the parent template.

## 6. Explicit Non-Blockers

These are not required for the app to be usable as the MVP character sheet and authored-action dice roller:

- A custom one-off dice-only roller inside the app. One-off rolls can happen directly in Roll20.
- Automated initiative, turn order, action-point reset, or round lifecycle.
- App-side targeting, token reads, intersheet attack execution, or cross-sheet damage automation.
- Automatic hit-vs-defense comparison, Dodge/Block/Parry contest resolution, counterattacks, or critical consequence automation.
- Automatic level-up stat distribution or mastery/rank unlock enforcement.
- Equipment capacity rules such as slots, hands, one-handed/two-handed restrictions, or weapon-combination validation.
- Overload automation.
- Multi-campaign/account support.
- Syncing data back into Roll20 character sheets.

## 7. Later Roadmap

Future work should be prioritized only after the table-readiness pass proves the MVP workflow.

- [ ] Effects & conditions system conceptual cleanup — phased plan tracked in
      `plan/active/effects_conditions_review.md`. Phase 1 complete: current pipeline documentation
      (`backend/features/augmentations/ARCHITECTURE.md`) and gap tests are in place. Phase 2
      complete: `equipment_effect_projections` renamed to `direct_effect_projections`
      (`EquipmentEffectProjection` → `DirectEffectProjection`) with schema migration v17→v18; this
      is private/redacted state so no protocol/frontend change was needed. Phase 3 complete:
      regenerated stale protocol codegen (a prerequisite unrelated to effects — prior commits had
      drifted the checked-in frontend types), decided to keep `Augmentation` as the internal model
      name, made `ConditionPreset` a pure definition by removing the dead `augmentation_ids` field
      (schema v19), and added source/timing metadata to `ActiveCondition` (`source`, `applied_at`,
      `applied_by_role`, `applied_at_state_version`; schema v20) so the GM can see why/who/when a
      condition was applied. Phase 4 (part): restructured the augmentation lifecycle into a
      declarative `mode`/`remaining`/`expires_at`/`remove_when_source_inactive`/`notes` shape
      (schema v21) — GM-tracked, not an auto-tick engine (turn/round automation stays a non-goal).
      Standalone effect stacking (schema v22): `StandaloneEffectDefinition.stacking` (`unique`
      default / `stack` with `max_stacks`); stacked applications accumulate through the existing
      projection path and removal clears the whole stack. Canonical effect ownership (schema v47):
      items, item templates, conditions, and actions now reference the shared Effect catalog by
      stable ID; legacy embedded item/condition effects migrate into definitions with catalog
      placements, and deletion/update validation covers every referring source. Remaining:
      `refresh`/`replace` modes, condition stacking (need per-application lifecycle state / condition
      multi-application), GM refresh/expire controls, and the stacking/lifecycle authoring UI refresh
      incl. the Active Effects inspector (Phase 5 — paused pending a UI-capable environment).
  - [x] Canonical formula ownership (schema v48): action-step formulas,
        formula-backed sheet/item/action Attributes, and numeric Effect definitions now reference the
        shared Formula catalog by stable ID. Legacy inline consumers migrate into deterministic
        definitions with catalog placements; compatible inline action/Effect submissions are promoted
        on mutation; formula edit/delete validation covers actions, Attributes, and Effects. Core sheet
        stat/maximum formulas remain sheet-owned rules configuration, and materialized runtime
        augmentations retain snapshots.
- [ ] Combat/turn tracking.
- [ ] Overload selected mode and alternative handling.
- [ ] Mastery unlock enforcement and visibility for disabled/hidden content.
- [ ] App-side physical/spell attack resolvers, including defense-derived reductions and critical side effects.
- [ ] Weapon resolver inputs and augmentation-derived attack modifiers beyond independently authored hit/damage actions.
- [ ] Equipment capacity and slot/hand rules.
- [ ] Multi-campaign support and durable player identity/account binding.
- [ ] If the player-client threat model changes, audit websocket state redaction so
      raw DM-only template, instance, encounter, and referenced-definition metadata
      cannot reveal untoggled encounter content to a client inspecting network state.
- [ ] Frontend previews for formulas that remain Roll20-resolved, clearly marked as non-authoritative previews.

## 8. Rule Decisions Captured

Expanded answered rules and future-automation handoff: `reference-docs/rule-decisions-needed-answered.md`.

Answered rulings currently reflected in the implementation plan:

- HP max is `Health * Racial HP Multiplier`; the multiplier is authored by race or creature template.
- Carry weight is `FLOOR(Strength)`.
- Resistance is additive, clamped to `0.00..1.00`, capped at 100 percent, and applied as `FLOOR(Damage * (1 - Resistance))`.
- Heavy armor imposes disadvantage on Dodge; shields normally grant advantage on Block.
- Critical behavior is defined for physical attacks, spell to-hit, Dodge, Block, Parry, skill checks, grapple checks, and overload checks.
- Overload has defined tiers, mana costs, check formula, and failure outline; only the DC remains GM-assigned rather than formula-derived.

If a rule is unclear, do not invent behavior. Add a TODO here or in the relevant reference/rule-decision document with the exact source section/page when available.

## Derived XP Goals Extension (2026-09-06)

- [x] Requirements and investigation: replace manual template XP caps and the manual threshold route with campaign-wide tuning/equation modes; retain lifetime registry-derived XP and manual Level changes. Rule decisions are recorded under “Derived XP Goals” in `reference-docs/rule-decisions-needed-answered.md`, applying active rules §8 (Leveling and Stat Points).
- [x] Implementation plan and review: reuse sheet Attribute bridges for required per-template/instance XP Growth Rate, existing numeric formula runtime for deterministic equations, state-sync transactions for DM settings, and the XP tracker projection for private settings/read-only player goals. Keep equation text in the campaign's progression configuration, analogous to owned rules formulas. Bound expressions and results; report unavailable goals safely; avoid historical XP resets or invented automatic advancement.
- [x] Implement two curve modes with defaults 100 / 2 / 25 / 1 / 10. Apply growth before rounding. Retire the manual route, field, template control, and XP workspace control together; generate the matching protocol.
- [x] Schema v49 introduces progression settings and required growth bridges while preserving XP registries and Levels. Seed examples exercise normal and easier growth.
- [x] XP subscribers receive fresh projections after authoritative mutations, undo, and import. Players receive only their authorized progress and no campaign equation/settings.
- [x] Verification: 606 backend tests and 497 frontend tests pass, along with frontend lint and production build. Progression coverage includes arithmetic, milestone boundaries, instance independence, migration, authorization, retirement of the old route, live manual-Level updates, undo, invalid equations, UI mode submission, and reconciliation to authoritative settings.

- [x] XP curve preview and editor cleanup (2026-09-06): compact responsive controls,
  collapsed scaling guidance, and an interactive client-side graph for unsaved
  tuning/equation settings. Preview XP per level or lifetime targets through level
  250, adjust sample growth and formula Attributes, and inspect individual levels
  by pointer or keyboard. Preview inputs/results remain local; saved character
  goals remain backend-authoritative. Focused tests cover milestone/rounding math,
  safe equation parsing, missing inputs, and live draft updates without requests.

- [x] Corrected XP tuning (2026-09-06): defaults 100 / 1.35 / 25 / 1.08 / 0.02 / 10.
  Costs are per level; milestone multipliers affect only the step into a milestone,
  and the exponent increases after each milestone reached. The server sums rounded
  costs into lifetime targets, while the client preview shows those same costs.
  Added Growth Increase / Milestone and Rounding Increment labels, validation,
  protocol generation, schema v50 migration, and milestone boundary regression tests.
  Formula-mode semantics and manual Level changes are preserved.
  Verified: 610 backend tests, 502 frontend tests, frontend lint, and production build pass.

- [x] Spreadsheet XP alignment: confirmed additive exponent growth (recommended
  +0.02 per milestone), updated tuning to nearest-increment rounding with halfway
  values rounded up, and kept formula-mode round-down semantics. Backend and local
  preview now match the supplied spreadsheet through the first milestone and beyond.
  Added a local “Use recommended settings” action without overwriting saved choices.

- [x] Consistent XP milestone controls: both are multipliers with 1.00 neutral.
  Entry multiplier affects milestone-entry cost, and Growth Multiplier / Milestone
  compounds the exponent after each milestone (recommended 1.02). Schema v51 maps
  legacy additive d to 1+d. Updated backend, preview, help, and regression coverage.
  Graphs preserve valid points and bound inspection when later levels exceed the
  supported XP range instead of disappearing.

- [x] Default missing Growth Multiplier / Milestone to 1 in backend settings, the
  editor, and local previews. Preserve authored values and the optional recommended preset.

- [x] Kill quantities: DM/player record forms and the historical editor support
  batches (e.g. 5× Zombie), defaulting to 1. Backend validates integer bounds and
  multiplies the existing rounded single-kill party award; records preserve
  per-enemy XP and participant snapshots. Schema v52 backfills legacy records.
  Request/schema generation, history labels, edit/undo behavior, permission and
  validation tests, and frontend quantity submission are updated together.
- [x] Canonical monster-XP propagation (2026-09-28): changing a monster template's
  XP through either template authoring or the XP workspace rebuilds every linked
  historical kill award and immediately rederives affected character totals.
  Participant/name snapshots, party shares, quantities, occurrence data, and
  custom unlinked kill XP remain unchanged.

- [x] Player inventory quantity editing: assigned players can set quantities on
  entries in their claimed character inventory through a narrow authoritative
  request. The backend preserves item, equipment, and containment identity,
  validates the resulting inventory, rejects other characters' relationship
  IDs, and treats zero as removal with nonempty-container protection. Player
  sheets now expose the same quantity stepper used by the GM.

- [x] Kill screen QoL (2026-09-09): preserve registry/character-history layouts and
  cards while adding shared text, participating-player, enemy-type, and inclusive
  local-date filters, matching-record counts, clear/reset, and empty/invalid-date
  feedback. Historical identities and custom enemies remain selectable; pushed
  tracker changes retain filters, while switching characters resets them. Batch
  buttons show the quantity, and DM registry submissions retain drafts on error
  and prevent duplicate pending submissions. Refreshed generated protocol output.
  Resolved the existing XP preview component/helper filename collision by renaming
  the calculation helper to `xpCurvePreviewMath.ts` without changing its logic.
  Verified focused frontend/backend tests, TypeScript/production build, changed-file
  lint/format checks, and desktop/mobile browser checks with sample data.

- [x] Stat growth health synchronization: stat-point allocation and direct GM
  instance base-stat editing raise current HP by the same delta when maximum HP
  increases, capped at the new maximum. Backend regression coverage includes
  the damaged-character transitions from 8/10 to 9/11 and 9/12 to 10/13.

- [x] Sigil creation UI alignment (2026-10-16): reuse the Item creator's shared
  catalog/editor workspace, styled fields/buttons, section dividers, and disclosures.
  Keep hierarchy, Action configuration, charge controls, and GM access settings
  organized within the existing permission and authoritative request flows.
  Verified all 14 Sigil frontend tests, production build, and changed-file lint.
