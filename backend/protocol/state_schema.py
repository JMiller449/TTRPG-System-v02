from __future__ import annotations

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from backend.state.models.formula import normalize_formula_tags
from backend.state.models.damage import DamageType
from backend.state.models.proficiency import DEFAULT_PROFICIENCY_CAP_PERCENT
from backend.state.models.stat_points import StatPointEntry, StatPointSummary
from backend.features.attributes.value_schema import (
    AttributeBridgePayload,
    AttributeDefinitionPayload,
    AttributeValuePayload,
)


class ProtocolModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ActionHistoryEntryPayload(ProtocolModel):
    id: str
    request_id: str | None = None
    action_id: str
    action_name: str
    actor_role: Literal["player", "dm"]
    actor_sheet_id: str
    actor_instance_id: str | None = None
    target_sheet_id: str | None = None
    created_at: str
    state_version: int
    status: Literal["success", "failed"]
    summary: str
    emitted_messages: list[str] = Field(default_factory=list)
    mutation_summaries: list[str] = Field(default_factory=list)
    formula_summaries: list[str] = Field(default_factory=list)
    error: str | None = None
    redacted: bool = False


class BridgePayload(ProtocolModel):
    relationship_id: str
    entry_id: str


class FormulaAliasPayload(ProtocolModel):
    name: str
    path: list[str]


class FormulaPayload(ProtocolModel):
    aliases: list[FormulaAliasPayload] | None
    text: str
    tags: list[str] = Field(default_factory=list)


class ProficiencyBridgePayload(ProtocolModel):
    relationship_id: str
    prof_id: str
    use_count: int
    growth_rate: float
    growth_points: float | None = None


class InventoryItemBridgePayload(ProtocolModel):
    relationship_id: str
    count: int
    equipped: bool
    item_id: str
    parent_container_id: str | None = None
    current_contents_weight: float = 0


class StatsPayload(ProtocolModel):
    strength: int
    dexterity: int
    constitution: int
    perception: int
    arcane: int
    will: int
    lifting: FormulaPayload
    carry_weight: FormulaPayload
    acrobatics: FormulaPayload
    stamina: FormulaPayload
    reaction_time: FormulaPayload
    health: FormulaPayload
    endurance: FormulaPayload
    pain_tolerance: FormulaPayload
    sight_distance: FormulaPayload
    intuition: FormulaPayload
    registration: FormulaPayload
    mana: FormulaPayload
    control: FormulaPayload
    sensitivity: FormulaPayload
    charisma: FormulaPayload
    mental_fortitude: FormulaPayload
    courage: FormulaPayload


class ResistancesPayload(ProtocolModel):
    resistance: float = 0.0
    physical: float = 0.0
    magical: float = 0.0
    slashing: float = 0.0
    bludgeoning: float = 0.0
    piercing: float = 0.0
    arcane: float = 0.0
    fire: float = 0.0
    water: float = 0.0
    earth: float = 0.0
    wind: float = 0.0
    light: float = 0.0
    dark: float = 0.0
    lightning: float = 0.0
    ice: float = 0.0
    time: float = 0.0
    gravity: float = 0.0
    psychic: float = 0.0


class CharacterProfilePayload(ProtocolModel):
    species: str = ""
    background: str = ""
    alignment: str = ""
    pronouns: str = ""
    age: str = ""
    height: str = ""
    weight: str = ""
    eyes: str = ""
    skin: str = ""
    hair: str = ""
    appearance: str = ""
    personality_traits: str = ""
    ideals: str = ""
    bonds: str = ""
    flaws: str = ""
    allies_and_organizations: str = ""
    backstory: str = ""

    @field_validator("*")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        return value.strip()


class SheetPayload(ProtocolModel):
    id: str
    name: str
    notes: str = ""
    profile: CharacterProfilePayload = Field(default_factory=CharacterProfilePayload)
    dm_only: bool
    xp_given_when_slayed: float
    proficiencies: dict[str, ProficiencyBridgePayload]
    items: dict[str, InventoryItemBridgePayload]
    stats: StatsPayload
    evaluated_stats: dict[str, float | int] = Field(default_factory=dict)
    evaluated_movement_speed: int | None = 10
    current_carried_weight: float = 0
    racial_hp_multiplier: float = 1.0
    max_health: FormulaPayload
    max_mana: FormulaPayload
    evaluated_max_health: int = 0
    evaluated_max_mana: int = 0
    stat_bonuses: dict[str, int] = Field(default_factory=dict)
    resistances: ResistancesPayload = Field(default_factory=ResistancesPayload)
    actions: dict[str, BridgePayload]
    attributes: dict[str, AttributeBridgePayload] = Field(default_factory=dict)


class InstancedSheetPayload(ProtocolModel):
    can_inscribe_sigils: bool = False
    proficiency_cap_percent: int = DEFAULT_PROFICIENCY_CAP_PERCENT
    parent_id: str
    notes: str = ""
    profile: CharacterProfilePayload = Field(default_factory=CharacterProfilePayload)
    health: float
    mana: int
    reactions: float = 0
    evaluated_max_reactions: float = 0
    contribution_points: int = 0
    damage_taken_by_type: dict[DamageType, int] | None = None
    pinned_action_ids: list[str] = Field(default_factory=list)
    unassigned_stat_points: int = 0
    stat_point_summary: StatPointSummary | None = None
    stat_point_audit: list[StatPointEntry] | None = None
    stats: StatsPayload | None = None
    evaluated_stats: dict[str, float | int] = Field(default_factory=dict)
    evaluated_movement_speed: int | None = 10
    current_carried_weight: float = 0
    racial_hp_multiplier: float = 1.0
    max_health: FormulaPayload
    max_mana: FormulaPayload
    evaluated_max_health: int = 0
    evaluated_max_mana: int = 0
    stat_bonuses: dict[str, int] = Field(default_factory=dict)
    items: dict[str, InventoryItemBridgePayload] = Field(default_factory=dict)
    proficiencies: dict[str, ProficiencyBridgePayload] = Field(default_factory=dict)
    actions: dict[str, BridgePayload] = Field(default_factory=dict)
    attributes: dict[str, AttributeBridgePayload] = Field(default_factory=dict)
    resistances: ResistancesPayload = Field(default_factory=ResistancesPayload)
    augments: dict[str, BridgePayload]


class FormulaDefinitionPayload(ProtocolModel):
    id: str
    formula: FormulaPayload


class FormulaReferencePayload(ProtocolModel):
    formula_id: str
    type: Literal["formula_reference"]


FormulaValuePayload = FormulaPayload | FormulaReferencePayload


DamageTypePayload = Literal[
    "Arcane",
    "Slashing",
    "Bludgeoning",
    "Piercing",
    "Fire",
    "Water",
    "Earth",
    "Wind",
    "Light",
    "Dark",
    "Lightning",
    "Ice",
    "Time",
    "Gravity",
    "Psychic",
]


class SendMessageStepPayload(ProtocolModel):
    step_id: str
    message: FormulaValuePayload
    type: Literal["send_message"]


class RollResultPayload(ProtocolModel):
    label: str
    value: FormulaValuePayload


class SendRollStepPayload(ProtocolModel):
    step_id: str
    title: str
    presentation: Literal["simple", "damage", "default"] = "default"
    rolls: list[RollResultPayload]
    type: Literal["send_roll"]


class CalculateValueStepPayload(ProtocolModel):
    step_id: str
    variable_id: str
    value: FormulaValuePayload
    type: Literal["calculate_value"]


class CalculatedValueReferencePayload(ProtocolModel):
    variable_id: str
    type: Literal["calculated_value"]


NumericValuePayload = FormulaValuePayload | CalculatedValueReferencePayload


class NumericBoundsPayload(ProtocolModel):
    min_value: NumericValuePayload | None = None
    max_value: NumericValuePayload | None = None
    on_min_violation: Literal["clamp", "reject"] = "clamp"
    on_max_violation: Literal["clamp", "reject"] = "clamp"


class SetValueStepPayload(NumericBoundsPayload):
    step_id: str
    path: list[str]
    value: NumericValuePayload
    target: Literal["caster", "target"] = "caster"
    type: Literal["set_value"]


class IncrementValueStepPayload(NumericBoundsPayload):
    step_id: str
    path: list[str]
    amount: NumericValuePayload
    target: Literal["caster", "target"] = "caster"
    type: Literal["increment_value"]


class DecrementValueStepPayload(NumericBoundsPayload):
    step_id: str
    path: list[str]
    amount: NumericValuePayload
    target: Literal["caster", "target"] = "caster"
    type: Literal["decrement_value"]


class AdjustActionPointsStepPayload(ProtocolModel):
    step_id: str = Field(min_length=1)
    type: Literal["adjust_action_points"]
    target: Literal["caster"] = "caster"
    operation: Literal["consume", "restore"] = "consume"
    amount: int = Field(default=1, gt=0, strict=True)


class ResolveDamageStepPayload(ProtocolModel):
    step_id: str
    damage_type: DamageTypePayload
    amount: NumericValuePayload
    target: Literal["caster", "target"] = "caster"
    type: Literal["resolve_damage"]


class GainProficiencyUseStepPayload(ProtocolModel):
    step_id: str
    proficiency_id: str
    amount: NumericValuePayload
    target: Literal["caster", "target"] = "caster"
    type: Literal["gain_proficiency_use"]


class ApplyAugmentationStepPayload(ProtocolModel):
    step_id: str
    augmentation_id: str
    operation: Literal["apply", "remove"] = "apply"
    target: Literal["caster", "target"] = "caster"
    type: Literal["apply_augmentation"]


class ApplyConditionPresetStepPayload(ProtocolModel):
    step_id: str
    condition_id: str
    operation: Literal["apply", "remove"] = "apply"
    target: Literal["caster", "target"] = "caster"
    type: Literal["apply_condition_preset"]


ActionStepPayload = Annotated[
    SendMessageStepPayload
    | SendRollStepPayload
    | CalculateValueStepPayload
    | SetValueStepPayload
    | IncrementValueStepPayload
    | DecrementValueStepPayload
    | AdjustActionPointsStepPayload
    | ResolveDamageStepPayload
    | GainProficiencyUseStepPayload
    | ApplyAugmentationStepPayload
    | ApplyConditionPresetStepPayload,
    Field(discriminator="type"),
]


class ActionProficiencyBindingPayload(ProtocolModel):
    proficiency_id: str
    gain_on_use: bool = True


class ActionPayload(ProtocolModel):
    id: str
    name: str
    roll_mode_kind: Literal["none", "check", "damage"] = "none"
    notes: str = ""
    steps: list[ActionStepPayload] = Field(default_factory=list)
    attributes: dict[str, AttributeBridgePayload] = Field(default_factory=dict)
    proficiencies: list[ActionProficiencyBindingPayload] = Field(default_factory=list)


class ProficiencyPayload(ProtocolModel):
    id: str
    name: str
    description: str
    category: Literal["custom", "weapon_family"] = "custom"
    default_growth_rate: float = 0.01
    tags: list[str] = Field(default_factory=list)


class AugmentationSourcePayload(ProtocolModel):
    type: Literal[
        "item",
        "action",
        "spell",
        "condition",
        "ally_effect",
        "manual",
        "other",
    ]
    id: str | None = None
    label: str | None = None
    relationship_id: str | None = None
    application_id: str | None = None


class AugmentationTargetPayload(ProtocolModel):
    root: Literal["state", "sheet", "instance"]
    path: list[str]


class FormulaModifierSelectorPayload(ProtocolModel):
    required_tags: list[str] = Field(default_factory=list)
    excluded_tags: list[str] = Field(default_factory=list)
    action_id: str | None = None
    formula_id: str | None = None
    step_id: str | None = None
    same_source_item: bool = False

    @field_validator("required_tags", "excluded_tags")
    @classmethod
    def normalize_tags(cls, value: list[str]) -> list[str]:
        return normalize_formula_tags(value)

    @field_validator("action_id", "formula_id", "step_id")
    @classmethod
    def normalize_id(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError(f"{info.field_name} must not be empty.")
        return normalized

    @model_validator(mode="after")
    def reject_conflicting_tags(self) -> "FormulaModifierSelectorPayload":
        overlap = set(self.required_tags) & set(self.excluded_tags)
        if overlap:
            tags = ", ".join(sorted(overlap))
            raise ValueError(
                "Formula modifier selector tags cannot be both required and "
                f"excluded: {tags}."
            )
        return self


class FormulaModifierEffectPayload(ProtocolModel):
    operation: Literal["add", "subtract", "multiply", "divide", "set"]
    value: FormulaValuePayload
    selector: FormulaModifierSelectorPayload = Field(
        default_factory=FormulaModifierSelectorPayload
    )
    type: Literal["formula_modifier"] = "formula_modifier"


class EvaluationFormulaModifierEffectPayload(ProtocolModel):
    operation: Literal["add", "subtract", "multiply", "divide", "set"]
    value: FormulaValuePayload
    selector: FormulaModifierSelectorPayload = Field(
        default_factory=FormulaModifierSelectorPayload
    )
    type: Literal["evaluation_formula_modifier"] = "evaluation_formula_modifier"


class ProficiencyGrowthModifierEffectPayload(ProtocolModel):
    operation: Literal["add", "subtract", "multiply", "divide", "set"]
    value: FormulaValuePayload
    selector: FormulaModifierSelectorPayload = Field(
        default_factory=FormulaModifierSelectorPayload
    )
    type: Literal["proficiency_growth_modifier"] = "proficiency_growth_modifier"


class RollModeModifierEffectPayload(ProtocolModel):
    roll_mode: Literal["advantage", "disadvantage"]
    selector: FormulaModifierSelectorPayload = Field(
        default_factory=FormulaModifierSelectorPayload
    )
    type: Literal["roll_mode_modifier"] = "roll_mode_modifier"


AugmentationEffectPayload = Annotated[
    FormulaModifierEffectPayload
    | EvaluationFormulaModifierEffectPayload
    | ProficiencyGrowthModifierEffectPayload
    | RollModeModifierEffectPayload,
    Field(discriminator="type"),
]


class AugmentationLifecyclePayload(ProtocolModel):
    mode: Literal[
        "manual",
        "rounds",
        "turns",
        "until_rest",
        "until_source_removed",
        "scene",
    ] = "manual"
    remaining: int | None = None
    expires_at: str | None = None
    remove_when_source_inactive: bool = False
    notes: str | None = None


class AugmentationPayload(ProtocolModel):
    id: str
    name: str
    description: str = ""
    source: AugmentationSourcePayload
    scope: Literal["sheet", "instance"]
    target: AugmentationTargetPayload
    effect: AugmentationEffectPayload
    active: bool = True
    applied: bool = False
    applied_target_id: str | None = None
    lifecycle_owner: Literal["manual", "equipment", "condition", "action"] = "manual"
    lifecycle: AugmentationLifecyclePayload = Field(
        default_factory=AugmentationLifecyclePayload
    )


class StackingConfigPayload(ProtocolModel):
    mode: Literal["unique", "stack"] = "unique"
    max_stacks: int | None = None


class StandaloneEffectDefinitionPayload(ProtocolModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    scope: Literal["sheet", "instance"] = "instance"
    target: AugmentationTargetPayload
    effect: AugmentationEffectPayload
    active: bool = True
    lifecycle: AugmentationLifecyclePayload = Field(
        default_factory=AugmentationLifecyclePayload
    )
    stacking: StackingConfigPayload = Field(default_factory=StackingConfigPayload)


class StandaloneEffectApplicationPayload(ProtocolModel):
    application_id: str
    definition_id: str
    instance_id: str
    source: AugmentationSourcePayload
    active: bool = True
    stack_index: int = 0


class ItemActionGrantPayload(ProtocolModel):
    action_id: str
    availability: Literal["carried", "equipped"]
    consume_quantity: int = 0


class ItemPlayerCatalogAccessPayload(ProtocolModel):
    mode: Literal["none", "all", "selected"]
    instance_ids: list[str] = Field(default_factory=list)


class ItemPayload(ProtocolModel):
    id: str
    name: str
    interaction_type: Literal["equippable", "consumable", "inventory_only"]
    rank: str = ""
    description: str
    world_anvil_url: str = ""
    gm_notes: str = ""
    gm_special_properties: str = ""
    price: str
    weight: float
    player_catalog_access: ItemPlayerCatalogAccessPayload | None = None
    approval_status: Literal["approved", "pending"] = "approved"
    submitted_by_instance_id: str | None = None
    submitted_by_name: str | None = None
    can_contain_items: bool = False
    storage_capacity_weight: float | None = None
    contents_weight_behavior: Literal["normal", "ignored"] = "normal"
    tags: list[str] = Field(default_factory=list)
    effect_ids: list[str] = Field(default_factory=list)
    action_grants: list[ItemActionGrantPayload] = Field(default_factory=list)
    attributes: dict[str, AttributeBridgePayload] = Field(default_factory=dict)


class TagDefinitionPayload(ProtocolModel):
    id: str
    name: str
    description: str = ""


class ConditionPresetPayload(ProtocolModel):
    id: str
    name: str
    description: str = ""
    visibility: Literal["public", "gm_only"] = "public"
    effect_ids: list[str] = Field(default_factory=list)


class ConditionSourcePayload(ProtocolModel):
    type: Literal["action", "manual", "item", "condition", "other"] = "other"
    id: str | None = None
    label: str | None = None


class ActiveConditionPayload(ProtocolModel):
    application_id: str
    condition_id: str
    condition_name: str
    description: str = ""
    visibility: Literal["public", "gm_only"] = "public"
    instance_id: str
    augmentation_ids: list[str] = Field(default_factory=list)
    source: ConditionSourcePayload = Field(default_factory=ConditionSourcePayload)
    applied_at: str | None = None
    applied_by_role: Literal["dm", "player"] | None = None
    applied_at_state_version: int | None = None


class EncounterEntryPayload(ProtocolModel):
    template_id: str
    count: int


class EncounterPresetPayload(ProtocolModel):
    id: str
    name: str
    entries: list[EncounterEntryPayload] = Field(default_factory=list)
    updated_at: str


class PartyPayload(ProtocolModel):
    id: str
    name: str
    member_instance_ids: list[str] = Field(default_factory=list)


class KillParticipantPayload(ProtocolModel):
    instance_id: str
    name: str


class KillRecordPayload(ProtocolModel):
    quantity: int = 1
    id: str
    monster_name: str
    base_xp: float
    participants: list[KillParticipantPayload]
    participant_count: int
    xp_percentage: float
    xp_per_participant: float
    occurred_at: str
    monster_sheet_id: str | None = None
    notes: str = ""
    submitted_by_role: Literal["player", "dm"] = "dm"
    submitted_by_instance_id: str | None = None
    submitted_by_name: str | None = None


class XpAdjustmentPayload(ProtocolModel):
    id: str
    instance_id: str
    instance_name: str
    amount: float
    reason: str
    occurred_at: str


class ContributionPointTransactionPayload(ProtocolModel):
    id: str
    instance_id: str
    amount: int
    balance_after: int
    reason: str
    occurred_at: str
    actor_role: Literal["dm"] = "dm"


class CatalogFolderPayload(ProtocolModel):
    id: str
    catalog: Literal[
        "actions",
        "attributes",
        "conditions",
        "effects",
        "formulas",
        "item_templates",
        "items",
        "proficiencies",
        "sheet_instances",
        "sheet_templates",
        "tags",
    ]
    name: str
    parent_id: str | None = None
    position: int = 0


class CatalogEntryPayload(ProtocolModel):
    id: str
    catalog: Literal[
        "actions",
        "attributes",
        "conditions",
        "effects",
        "formulas",
        "item_templates",
        "items",
        "proficiencies",
        "sheet_instances",
        "sheet_templates",
        "tags",
    ]
    entry_id: str
    folder_id: str | None = None
    position: int = 0


class SigilChargePayload(ProtocolModel):
    action_id: str
    imbuer_instance_id: str
    action_signature: str
    mana_paid: int
    roll_mode_kind: Literal["none", "check", "damage"] = "none"
    spell_name: str = ""


class RimCirclePayload(ProtocolModel):
    diameter: float
    angle: float


class SigilNodePayload(ProtocolModel):
    rim: list[RimCirclePayload] = Field(default_factory=list)
    x: float = 0
    y: float = 0
    group_id: str = ""
    area: float = 0
    multiplier: float = 1
    invitation: str | None = None
    recipient_id: str | None = None
    requested_spell: str | None = None
    recipient_name: str = ""
    id: str
    name: str
    diameter: float
    parent_id: str | None = None
    action_id: str | None = None
    mana_cost_step_ids: list[str] = Field(default_factory=list)
    power_step_ids: list[str] = Field(default_factory=list)
    charge: SigilChargePayload | None = None
    last_imbuer_instance_id: str | None = None


class SigilPayload(ProtocolModel):
    custom_actions: dict[str, str] = Field(default_factory=dict)
    proposals: dict[str, ActionPayload] = Field(default_factory=dict)
    holder_name: str = ""
    creator_id: str = ""
    location: str = ""
    legacy: bool = False
    item_name: str = ""
    id: str
    owner_instance_id: str
    nodes: list[SigilNodePayload]
    access_instance_ids: list[str] = Field(default_factory=list)
    item_relationship_id: str | None = None
    revision: int = 0


class BackendStateSnapshotPayload(ProtocolModel):
    sigils: dict[str, SigilPayload] = Field(default_factory=dict)
    action_history: dict[str, ActionHistoryEntryPayload] = Field(default_factory=dict)
    parties: dict[str, PartyPayload] = Field(default_factory=dict)
    kill_registry: dict[str, KillRecordPayload] = Field(default_factory=dict)
    xp_adjustments: dict[str, XpAdjustmentPayload] = Field(default_factory=dict)
    contribution_point_transactions: dict[
        str, ContributionPointTransactionPayload
    ] = Field(default_factory=dict)
    player_kill_visibility: dict[str, bool] = Field(default_factory=dict)
    catalog_folders: dict[str, CatalogFolderPayload] = Field(default_factory=dict)
    catalog_entries: dict[str, CatalogEntryPayload] = Field(default_factory=dict)
    sheets: dict[str, SheetPayload] = Field(default_factory=dict)
    instanced_sheets: dict[str, InstancedSheetPayload] = Field(default_factory=dict)
    formulas: dict[str, FormulaDefinitionPayload] = Field(default_factory=dict)
    attributes: dict[str, AttributeDefinitionPayload] = Field(default_factory=dict)
    actions: dict[str, ActionPayload] = Field(default_factory=dict)
    item_templates: dict[str, ItemPayload] = Field(default_factory=dict)
    items: dict[str, ItemPayload] = Field(default_factory=dict)
    proficiencies: dict[str, ProficiencyPayload] = Field(default_factory=dict)
    tags: dict[str, TagDefinitionPayload] = Field(default_factory=dict)
    augmentations: dict[str, AugmentationPayload] = Field(default_factory=dict)
    standalone_effects: dict[str, StandaloneEffectDefinitionPayload] = Field(
        default_factory=dict
    )
    standalone_effect_applications: dict[
        str, StandaloneEffectApplicationPayload
    ] = Field(default_factory=dict)
    condition_presets: dict[str, ConditionPresetPayload] = Field(default_factory=dict)
    active_conditions: dict[str, ActiveConditionPayload] = Field(default_factory=dict)
    encounter_presets: dict[str, EncounterPresetPayload] = Field(default_factory=dict)
