# Persistence, Migrations, and Backups

## Purpose and ownership

The backend owns one canonical in-memory `State`. `state_dumpy.json` is a
recovery checkpoint for that state, not a database and not a client-facing
query surface. Ordinary gameplay reads and writes operate on the in-memory
object through state sync.

## Checkpoint format and writes

[`backend/state/store.py`](../../backend/state/store.py) serializes a versioned
envelope containing `schema_version` and the full private state document.
Writes go to a temporary sibling file, flush and synchronize it, copy a valid
primary to `state_dumpy.json.bak`, and atomically replace the primary. The
primary is copied rather than renamed so an interrupted write leaves both the
previous primary and its backup readable. An invalid primary is not promoted
over a recoverable backup. The directory synchronization that follows the
replace is best effort, because some platforms (notably Windows) refuse to open
a directory handle for `fsync`.

Persistence runs inside the mutation transaction. A checkpoint write that fails
rolls the in-memory state back and raises, so the backend never keeps a mutation
that no client was told about.

The application loads the primary at startup, falls back to the backup when the
primary is corrupt, unsupported, or cannot reconstruct a valid state, and
otherwise creates fresh default state. The FastAPI lifespan periodically dumps
state and writes once more during orderly shutdown. State-sync mutations also
persist committed results.

## Schema migrations

[`backend/state/migrations.py`](../../backend/state/migrations.py) owns a
sequential migration registry. Legacy unversioned files are treated as schema
version 0 and upgraded one version at a time to the current schema, presently
version 60. Future-version checkpoints are rejected rather than guessed at.

Migrations transform persisted JSON envelopes before `State.from_dict`
constructs current models. New state-shape changes must add a sequential
migration, advance the current version, and include focused tests for legacy
and current round trips. A migration must preserve authored campaign choices;
guarded migrations update known defaults without overwriting customized data.

Schema version 32 adds safe defaults for persisted fractional reaction state,
contribution-point balances and transaction records, and per-instance action
pins. Existing instances begin with zero reactions and contribution points and
no pins; normal runtime synchronization establishes any authored reaction
maximum after load.

Schema version 33 upgrades only unchanged canonical weapon actions with the
backend-owned proficiency-growth step. Campaign-customized actions remain
unchanged.

Schema version 34 adds the backend-owned `catalog_folder` field to item
definitions. Existing items migrate to an empty folder and appear under
Unfiled; already authored folder metadata is preserved.

Schema version 40 replaces that item-owned field with reusable top-level
catalog folders and entry placements. Legacy item `catalog_folder` and
free-form `category` text is converted into nested item folders before those
fields are removed. Unfiled items remain at the catalog root.

Schema version 41 replaces the global item `player_visible` boolean with
structured player-catalog access. Visible items migrate to `all`, hidden items
migrate to `none`, and both receive an empty stable instance-ID selection.

Schema version 42 introduces managed `TagDefinition` records and independent
tag/item-template catalog scopes. Existing formula, inline action-formula,
augmentation-selector, and item tag strings are normalized into stable IDs and
receive definitions.

Schema version 43 removes item attribute profiles. Legacy weapon type and
damage-type values become managed item tags; their bespoke Attribute
definitions are removed. The item proficiency-growth Attribute is also removed,
while base damage, governing stat, reach, and proficiency remain optional
standard Attributes.

Schema version 44 adds the separate DM-only `item_templates` registry.

Schema version 45 adds optional storage weight limits to item and item-template
definitions. Existing containers migrate as unlimited so no valid inventory is
silently rejected.

Schema version 46 adds a zeroed cumulative damage tracker for every canonical
damage type to each spawned instance. Existing health and resistance values are
preserved unchanged.

Schema version 35 adds structured, non-mechanical character profiles to sheet
templates and spawned instances. Existing records migrate with empty profile
fields, preserving Notes as a separate session-journal field.

Schema version 36 makes the canonical Level Attribute required on templates
and spawned instances. Records without a Level bridge receive Level 1, while
existing authored Level values are left intact.

Schema version 37 adds a default growth rate to proficiency definitions.
Existing definitions receive `0.01`; already-authored values are preserved.

Schema version 38 removes persisted `gain_proficiency_use` steps whose target
was the action's own Proficiency Attribute. Action Proficiency inclusion now
grants that use automatically after successful execution; explicit and source
weapon proficiency-gain steps are preserved.

Schema version 53 retires item and action Proficiency Attributes and moves
their definitions into action-owned proficiency bindings. It rewrites legacy
formula aliases, removes source-weapon gain steps now represented by binding
growth, and splits a shared item-granted action when different source items
previously supplied different proficiencies. Item-only and empty records lose
only the retired Attribute data; explicit named gain steps remain.

Schema version 39 updates only unchanged canonical Amount of Reactions
definitions and bridges to the shared Action / Reaction Point terminology and
Reaction Time threshold formula. Customized formulas and existing current
balances, including fractional legacy balances, remain unchanged.

Schema version 29 adds explicit visibility to authored Roll20 message steps and
backfills existing steps as `public`, preserving all pre-feature behavior.

Schema version 30 upgrades only exact built-in baseline and canonical action
definitions from free-form Roll20 messages to structured roll cards. Any
campaign-customized action remains untouched.

Schema version 31 removes persisted visibility from Roll20 message and roll
steps. Visibility is now invocation-local input on `perform_action`, so existing
action definitions retain their mechanics while no longer carrying a competing
authored destination.

## Sigil authoring permission migration

Schema version 61 keeps v60 sigil nodes as separate spell bindings, preserves
paid charges and prepared casts, recalculates individual power and clears old
invitations. The creator or GM must supply any missing spell before imbuement.
Pre-v60 legacy records retain their manual recovery path.

Schema version 60 retains old inscriptions for review, initializes creator
identity from the old owner and removes sharing lists. If multiple creators
were selected the GM must select one again. Legacy charges lack historical
casting values and require discard and re-imbuement. New private checkpoints
retain prepared casts and outstanding invitations.


Schema version 59 adds `can_inscribe_sigils` to spawned instances, defaulting to
false for existing characters. The GM explicitly selects authoring players;
existing sigils and charge state are preserved. New instances default to false,
and the permission is not copied into character templates.

## Export and import

Schema version 58 adds the independent `sigils` registry. Existing checkpoints
receive an empty registry; hierarchy, inventory-copy references, and per-node
charge/imbuer records round-trip with private backups. See
[Sigil inscriptions](../features/sigil-inscriptions.md).

The DM-only state-backup routes in
[`backend/features/state_backup/`](../../backend/features/state_backup/) export
the complete private persisted envelope as JSON. This includes data omitted
from player/DM application snapshots, such as access codes and derived private
projection bookkeeping.

Import parses and migrates the supplied envelope, rebuilds the current model,
reconciles equipment-derived effects, writes the replacement checkpoint, and
broadcasts new full snapshots. Import is intentionally a whole-state
replacement. It clears runtime patch replay, request-deduplication, and undo
history.

The frontend backup workspace is
[`frontend/src/features/stateBackup/StateBackupPage.tsx`](../../frontend/src/features/stateBackup/StateBackupPage.tsx),
with state-safety/undo controls in
[`frontend/src/features/stateSync/StateSafetyPanel.tsx`](../../frontend/src/features/stateSync/StateSafetyPanel.tsx).
The frontend never edits the exported document into its local state directly.

## Operational boundaries

- Routine production deployment preserves the server checkpoint and backup.
- Deployment archives intentionally exclude local checkpoint files.
- A first deployment without a checkpoint starts from fresh default state.
- `just seed` is a development replacement workflow and must not run against
  production or while a backend process can overwrite it from memory.
- Campaign backup exports are the recoverable long-term safety mechanism; the
  in-memory undo stack is intentionally bounded.

## Principal tests

- [`backend/tests/test_state_store.py`](../../backend/tests/test_state_store.py)
  covers atomic writes, backup fallback, envelope validation, migrations, and
  private-state preservation.
- [`backend/tests/test_state_sync.py`](../../backend/tests/test_state_sync.py)
  covers state replacement interactions.
- [`backend/tests/test_ws.py`](../../backend/tests/test_ws.py) covers DM-only
  export/import contracts and full-snapshot broadcasts.

## Limitations

There is no transactional database, multi-campaign storage, query index, or
cross-process state coordination. Running multiple backend processes against
the same checkpoint would violate the singleton authority model.

Schema version 49 retires manual `xp_cap` fields and adds private campaign XP
progression settings plus missing required XP Growth Rate bridges (default 1).
Existing Levels, kill records, XP adjustments, and authored growth values survive.

Schema version 50 adds XP growth increase per milestone (0.02) and upgrades exact
old tuning defaults to 100 / 1.35 / 25 / 1.08 / 0.02 / 10. Customized settings and
XP history are preserved; tuning targets use the corrected sum of individual costs.

Schema version 51 replaces `growth_increase_per_milestone` with
`growth_multiplier_per_milestone`, converting legacy d to 1+d (0 becomes 1;
0.02 becomes 1.02). Existing values explicitly using the new field are preserved.
The curve adopts multiplicative exponent growth; awards and Level are untouched.

Schema version 52 adds quantity 1 to historical kill records. Batched records
retain a per-enemy base XP value; reload reproduces the rounded single-kill
participant share multiplied by quantity.

Schema version 54 adds private `stat_point_history`. State reconstruction observes
existing balances as Legacy / Unknown without inventing past sources or dates.
The ledger survives normal mutations, despawn, undo, and checkpoint reload; full
backup import restores the supplied ledger. See
[Skill point provenance](../features/stat-point-provenance.md).

Schema version 55 reclassifies version-54 Legacy / Unknown baseline entries as
Starter points. It still does not invent historical actors, dates, or level-up
awards; it applies the campaign accounting convention that every pre-ledger core
stat and unspent balance belongs to the character's starting allocation.

Schema version 57 retires item-template authoring. Existing item-template
definitions become private ordinary Items with collision-safe IDs/names and
fresh Attribute relationship IDs. Their folder hierarchy moves beneath a
Former Templates folder in the Items catalog, and the legacy registry and
placements are cleared.
