import * as requestBuilders from "@/infrastructure/ws/requestBuilders";
import { describe, expect, it } from "vitest";
import {
  protocolRouteContracts,
  type ProtocolApplicationRequest
} from "@/generated/backendProtocol";
import {
  buildAuthenticateRequest,
  buildAddPlayerInventoryItemRequest,
  buildAddInstancedSheetProficiencyUsesRequest,
  buildApplyInstancedSheetDamageRequest,
  buildApplyActiveConditionRequest,
  buildAttachInstancedSheetAttributeRequest,
  buildAttachSheetAttributeRequest,
  buildAttachSubjectAttributeRequest,
  buildCreateActionRequest,
  buildCreateCatalogFolderRequest,
  buildCreateConditionPresetRequest,
  buildCreateFormulaRequest,
  buildCreateAttributeRequest,
  buildAdjustInstancedSheetResourceRequest,
  buildAdjustInstancedSheetBaseStatRequest,
  buildAdjustInstancedSheetUnassignedStatPointsRequest,
  buildAdjustInstancedSheetReactionsRequest,
  buildAdjustContributionPointsRequest,
  buildClaimSheetAccessCodeRequest,
  buildCreateInstancedSheetRequest,
  buildCreateInstancedSheetActionBridgeRequest,
  buildAttachInstancedSheetItemRequest,
  buildAllocateInstancedSheetStatPointsRequest,
  buildCreateInstancedSheetProficiencyBridgeRequest,
  buildCreateItemRequest,
  buildCreateItemTemplateRequest,
  buildCreateProficiencyRequest,
  buildCreateSheetRequest,
  buildCreateSheetFromInstanceRequest,
  buildCreateSheetActionBridgeRequest,
  buildCreateSheetItemBridgeRequest,
  buildCreateSheetProficiencyBridgeRequest,
  buildCreateStandaloneEffectRequest,
  buildCreateTagRequest,
  buildDeleteActionRequest,
  buildDeleteCatalogFolderRequest,
  buildDeleteConditionPresetRequest,
  buildDeleteEncounterPresetRequest,
  buildDeleteFormulaRequest,
  buildDeleteAttributeRequest,
  buildDeleteKillRequest,
  buildDeletePartyRequest,
  buildDeleteXpAdjustmentRequest,
  buildDeleteInstancedSheetRequest,
  buildDeleteItemRequest,
  buildDeleteItemTemplateRequest,
  buildDeleteInstancedSheetActionBridgeRequest,
  buildDetachInstancedSheetItemRequest,
  buildDeleteInstancedSheetProficiencyBridgeRequest,
  buildDeleteProficiencyRequest,
  buildExportStateBackupRequest,
  buildRemoveActiveConditionRequest,
  buildRemoveActiveStandaloneEffectRequest,
  buildRemoveItemAugmentationTemplateRequest,
  buildRemovePlayerInventoryItemRequest,
  buildSetPlayerInventoryItemQuantityRequest,
  buildGetActionFormulaAuthoringMetadataRequest,
  buildGetAugmentationTargetMetadataRequest,
  buildGetRoll20BridgeStatusRequest,
  buildGetRoll20BridgeSyncConfigRequest,
  buildGetSheetAccessCodesRequest,
  buildGetVariableRegistryRequest,
  buildGetXpTrackerRequest,
  buildCreateWeaponWithActionsRequest,
  buildImportStateBackupRequest,
  buildMoveInstancedSheetItemRequest,
  buildMoveCatalogNodeRequest,
  buildSaveEncounterPresetRequest,
  buildSavePartyRequest,
  buildSaveXpAdjustmentRequest,
  buildDeleteSheetRequest,
  buildDetachSheetAttributeRequest,
  buildDetachSubjectAttributeRequest,
  buildDeleteSheetActionBridgeRequest,
  buildDeleteSheetItemBridgeRequest,
  buildDeleteSheetProficiencyBridgeRequest,
  buildDeleteStandaloneEffectRequest,
  buildDeleteTagRequest,
  buildDetachInstancedSheetAttributeRequest,
  buildPerformActionRequest,
  buildGenerateSheetAccessCodeRequest,
  buildResyncStateRequest,
  buildResetInstancedSheetAttributeValueRequest,
  buildResetInstancedSheetDamageTrackerRequest,
  buildResetSheetAttributeValueRequest,
  buildResetSubjectAttributeValueRequest,
  buildResetInstancedSheetReactionsRequest,
  buildSendRoll20ChatMessageRequest,
  buildSetInstancedSheetNotesRequest,
  buildSetInstancedSheetProfileRequest,
  buildSetInstancedSheetBaseStatRequest,
  buildSetInstancedSheetAttributeValueRequest,
  buildSetInstancedSheetFormulaStatRequest,
  buildSetInstancedSheetItemEquippedRequest,
  buildSetInstancedSheetResistancesRequest,
  buildSetInstancedSheetUnassignedStatPointsRequest,
  buildSetInstancedSheetResourceRequest,
  buildSetContributionPointsRequest,
  buildSetPinnedInstanceActionsRequest,
  buildSetSheetBaseStatRequest,
  buildSetSheetAttributeValueRequest,
  buildSetSubjectAttributeValueRequest,
  buildSetSheetFormulaStatRequest,
  buildSetSheetResistancesRequest,
  buildSetSheetNotesRequest,
  buildSetMobXpValueRequest,
  buildSetMobKillVisibilityRequest,
  buildSetXpProgressionRequest,
  buildRecordKillRequest,
  buildRecordPlayerKillRequest,
  buildSpawnEncounterPresetRequest,
  buildSubmitPlayerItemRequest,
  buildUndoLastStateChangeRequest,
  buildUpdateActionRequest,
  buildUpdateConditionPresetRequest,
  buildUpdateFormulaRequest,
  buildUpdateAttributeRequest,
  buildUpdateItemRequest,
  buildUpdateItemTemplateRequest,
  buildUpdateKillRequest,
  buildUpdateInstancedSheetActionBridgeRequest,
  buildUpdateInstancedSheetItemRequest,
  buildUpdateInstancedSheetProficiencyBridgeRequest,
  buildUpdateProficiencyRequest,
  buildUpdateSheetActionBridgeRequest,
  buildUpdateSheetItemBridgeRequest,
  buildUpdateSheetProficiencyBridgeRequest,
  buildUpdateSheetRequest,
  buildUpdateStandaloneEffectRequest,
  buildUpdateTagRequest,
  buildReviewPlayerItemRequest,
  buildRenameCatalogFolderRequest,
  buildUpsertItemAugmentationTemplateRequest,
  type AugmentationPayload,
  type ActionDefinitionPayload,
  type FormulaDefinitionPayload,
  type ItemDefinitionPayload,
  type ProficiencyDefinitionPayload,
  type EncounterPresetPayload,
  type SheetDefinitionPayload,
  type StandaloneEffectDefinitionPayload
} from "@/infrastructure/ws/requestBuilders";

const testFormula = { aliases: null, text: "0" };

const testItem: ItemDefinitionPayload = {
  id: "item_1",
  name: "Sword of Mana",
  interaction_type: "equippable",
  rank: "S",
  description: "A mana-conducting rank S sword.",
  world_anvil_url: "https://worldanvil.example/items/sword-of-mana",
  gm_notes: "Award only after the mana trial.",
  gm_special_properties: "Conducts mana at 100% efficiency.",
  price: "NA",
  weight: 3,
  effect_ids: []
};

const testProficiency: ProficiencyDefinitionPayload = {
  id: "longsword",
  name: "Longsword",
  description: "Tracks approved longsword use.",
  category: "weapon_family",
  default_growth_rate: 0.01
};

const testAugmentation: AugmentationPayload = {
  id: "aug_1",
  name: "Arcane Guard",
  description: "Adds arcane defense while equipped.",
  source: {
    type: "item",
    id: "item_1",
    label: "Sword of Mana"
  },
  scope: "instance",
  target: {
    root: "instance",
    path: ["resistances", "arcane", "resistance"]
  },
  effect: {
    operation: "add",
    value: {
      aliases: null,
      text: "2"
    },
    type: "formula_modifier"
  },
  active: true,
  applied: false,
  applied_target_id: null,
  lifecycle: {
    mode: "manual",
    remaining: null,
    expires_at: null,
    remove_when_source_inactive: false,
    notes: null
  }
};

const testStandaloneEffect: StandaloneEffectDefinitionPayload = {
  id: "effect_1",
  name: "Arcane Focus",
  description: "Action-controlled arcane focus.",
  scope: "instance",
  target: { root: "instance", path: ["health"] },
  effect: {
    type: "formula_modifier",
    operation: "add",
    value: { aliases: null, text: "5" }
  },
  active: true
};

const testFormulaDefinition: FormulaDefinitionPayload = {
  id: "formula_1",
  formula: {
    aliases: [
      {
        name: "arcane",
        path: ["sheet", "stats", "arcane"]
      }
    ],
    text: "@arcane * 8"
  }
};

const testAction: ActionDefinitionPayload = {
  id: "action_1",
  name: "Mana Burst",
  notes: "Roll20 output only.",
  steps: [
    {
      step_id: "step_1",
      type: "send_message",
      message: {
        aliases: null,
        text: "/em releases a mana burst."
      }
    }
  ]
};

const testEncounter: EncounterPresetPayload = {
  id: "encounter_1",
  name: "Two Mages",
  entries: [
    {
      template_id: "sheet_1",
      count: 2
    }
  ],
  updated_at: "2026-06-19T00:00:00+00:00"
};

const testSheet: SheetDefinitionPayload = {
  id: "sheet_1",
  name: "Mage",
  notes: "GM-only template notes",
  dm_only: false,
  xp_given_when_slayed: 0,
  racial_hp_multiplier: 50,
  proficiencies: {},
  items: {},
  stats: {
    strength: 1,
    dexterity: 2,
    constitution: 3,
    perception: 4,
    arcane: 5,
    will: 6,
    lifting: testFormula,
    carry_weight: testFormula,
    acrobatics: testFormula,
    stamina: testFormula,
    reaction_time: testFormula,
    health: { aliases: null, text: "30" },
    endurance: testFormula,
    pain_tolerance: testFormula,
    sight_distance: testFormula,
    intuition: testFormula,
    registration: testFormula,
    mana: { aliases: null, text: "12" },
    control: testFormula,
    sensitivity: testFormula,
    charisma: testFormula,
    mental_fortitude: testFormula,
    courage: testFormula
  },
  actions: {}
};

const requestBuilderByType = {
  add_instanced_sheet_proficiency_uses: buildAddInstancedSheetProficiencyUsesRequest,
  add_player_inventory_item: buildAddPlayerInventoryItemRequest,
  adjust_contribution_points: buildAdjustContributionPointsRequest,
  adjust_instanced_sheet_base_stat: buildAdjustInstancedSheetBaseStatRequest,
  adjust_instanced_sheet_unassigned_stat_points:
    buildAdjustInstancedSheetUnassignedStatPointsRequest,
  adjust_instanced_sheet_reactions: buildAdjustInstancedSheetReactionsRequest,
  adjust_instanced_sheet_resource: buildAdjustInstancedSheetResourceRequest,
  allocate_instanced_sheet_stat_points: buildAllocateInstancedSheetStatPointsRequest,
  apply_instanced_sheet_damage: buildApplyInstancedSheetDamageRequest,
  apply_active_condition: buildApplyActiveConditionRequest,
  attach_instanced_sheet_attribute: buildAttachInstancedSheetAttributeRequest,
  attach_sheet_attribute: buildAttachSheetAttributeRequest,
  attach_subject_attribute: buildAttachSubjectAttributeRequest,
  authenticate: buildAuthenticateRequest,
  claim_sheet_access_code: buildClaimSheetAccessCodeRequest,
  create_action: buildCreateActionRequest,
  create_catalog_folder: buildCreateCatalogFolderRequest,
  create_condition_preset: buildCreateConditionPresetRequest,
  create_formula: buildCreateFormulaRequest,
  create_attribute: buildCreateAttributeRequest,
  create_instanced_sheet: buildCreateInstancedSheetRequest,
  create_instanced_sheet_action_bridge: buildCreateInstancedSheetActionBridgeRequest,
  create_instanced_sheet_item_bridge: buildAttachInstancedSheetItemRequest,
  create_instanced_sheet_proficiency_bridge: buildCreateInstancedSheetProficiencyBridgeRequest,
  create_item: buildCreateItemRequest,
  create_item_template: buildCreateItemTemplateRequest,
  create_proficiency: buildCreateProficiencyRequest,
  create_sheet: buildCreateSheetRequest,
  create_sheet_action_bridge: buildCreateSheetActionBridgeRequest,
  create_sheet_from_instance: buildCreateSheetFromInstanceRequest,
  create_sheet_item_bridge: buildCreateSheetItemBridgeRequest,
  create_sheet_proficiency_bridge: buildCreateSheetProficiencyBridgeRequest,
  create_standalone_effect: buildCreateStandaloneEffectRequest,
  create_tag: buildCreateTagRequest,
  delete_action: buildDeleteActionRequest,
  delete_catalog_folder: buildDeleteCatalogFolderRequest,
  delete_condition_preset: buildDeleteConditionPresetRequest,
  delete_encounter_preset: buildDeleteEncounterPresetRequest,
  delete_formula: buildDeleteFormulaRequest,
  delete_attribute: buildDeleteAttributeRequest,
  delete_instanced_sheet: buildDeleteInstancedSheetRequest,
  delete_item: buildDeleteItemRequest,
  delete_item_template: buildDeleteItemTemplateRequest,
  delete_instanced_sheet_action_bridge: buildDeleteInstancedSheetActionBridgeRequest,
  delete_instanced_sheet_item_bridge: buildDetachInstancedSheetItemRequest,
  delete_instanced_sheet_proficiency_bridge: buildDeleteInstancedSheetProficiencyBridgeRequest,
  delete_proficiency: buildDeleteProficiencyRequest,
  delete_sheet: buildDeleteSheetRequest,
  detach_instanced_sheet_attribute: buildDetachInstancedSheetAttributeRequest,
  detach_sheet_attribute: buildDetachSheetAttributeRequest,
  detach_subject_attribute: buildDetachSubjectAttributeRequest,
  delete_sheet_action_bridge: buildDeleteSheetActionBridgeRequest,
  delete_sheet_item_bridge: buildDeleteSheetItemBridgeRequest,
  delete_sheet_proficiency_bridge: buildDeleteSheetProficiencyBridgeRequest,
  delete_standalone_effect: buildDeleteStandaloneEffectRequest,
  delete_tag: buildDeleteTagRequest,
  delete_kill: buildDeleteKillRequest,
  delete_party: buildDeletePartyRequest,
  delete_xp_adjustment: buildDeleteXpAdjustmentRequest,
  export_state_backup: buildExportStateBackupRequest,
  generate_sheet_access_code: buildGenerateSheetAccessCodeRequest,
  get_action_formula_authoring_metadata: buildGetActionFormulaAuthoringMetadataRequest,
  get_augmentation_target_metadata: buildGetAugmentationTargetMetadataRequest,
  get_roll20_bridge_status: buildGetRoll20BridgeStatusRequest,
  get_roll20_bridge_sync_config: buildGetRoll20BridgeSyncConfigRequest,
  get_sheet_access_codes: buildGetSheetAccessCodesRequest,
  get_variable_registry: buildGetVariableRegistryRequest,
  get_xp_tracker: buildGetXpTrackerRequest,
  create_weapon_with_actions: buildCreateWeaponWithActionsRequest,
  import_state_backup: buildImportStateBackupRequest,
  move_instanced_sheet_item: buildMoveInstancedSheetItemRequest,
  move_catalog_node: buildMoveCatalogNodeRequest,
  perform_action: buildPerformActionRequest,
  record_kill: buildRecordKillRequest,
  record_player_kill: buildRecordPlayerKillRequest,
  remove_active_condition: buildRemoveActiveConditionRequest,
  remove_active_standalone_effect: buildRemoveActiveStandaloneEffectRequest,
  remove_item_augmentation_template: buildRemoveItemAugmentationTemplateRequest,
  remove_player_inventory_item: buildRemovePlayerInventoryItemRequest,
  set_player_inventory_item_quantity: buildSetPlayerInventoryItemQuantityRequest,
  review_player_item: buildReviewPlayerItemRequest,
  rename_catalog_folder: buildRenameCatalogFolderRequest,
  reset_instanced_sheet_attribute_value: buildResetInstancedSheetAttributeValueRequest,
  reset_instanced_sheet_damage_tracker: buildResetInstancedSheetDamageTrackerRequest,
  reset_instanced_sheet_reactions: buildResetInstancedSheetReactionsRequest,
  reset_sheet_attribute_value: buildResetSheetAttributeValueRequest,
  reset_subject_attribute_value: buildResetSubjectAttributeValueRequest,
  resync_state: buildResyncStateRequest,
  save_encounter_preset: buildSaveEncounterPresetRequest,
  save_party: buildSavePartyRequest,
  save_xp_adjustment: buildSaveXpAdjustmentRequest,
  send_roll20_chat_message: buildSendRoll20ChatMessageRequest,
  set_instanced_sheet_notes: buildSetInstancedSheetNotesRequest,
  set_instanced_sheet_profile: buildSetInstancedSheetProfileRequest,
  set_instanced_sheet_proficiency_cap: requestBuilders.buildSetInstancedSheetProficiencyCapRequest,
  set_instanced_sheet_base_stat: buildSetInstancedSheetBaseStatRequest,
  set_instanced_sheet_attribute_value: buildSetInstancedSheetAttributeValueRequest,
  set_instanced_sheet_formula_stat: buildSetInstancedSheetFormulaStatRequest,
  set_instanced_sheet_item_equipped: buildSetInstancedSheetItemEquippedRequest,
  set_instanced_sheet_resistances: buildSetInstancedSheetResistancesRequest,
  set_instanced_sheet_unassigned_stat_points: buildSetInstancedSheetUnassignedStatPointsRequest,
  set_instanced_sheet_resource: buildSetInstancedSheetResourceRequest,
  set_contribution_points: buildSetContributionPointsRequest,
  set_pinned_instance_actions: buildSetPinnedInstanceActionsRequest,
  set_mob_xp_value: buildSetMobXpValueRequest,
  set_mob_kill_visibility: buildSetMobKillVisibilityRequest,
  set_sheet_base_stat: buildSetSheetBaseStatRequest,
  set_sheet_attribute_value: buildSetSheetAttributeValueRequest,
  set_subject_attribute_value: buildSetSubjectAttributeValueRequest,
  set_sheet_formula_stat: buildSetSheetFormulaStatRequest,
  set_sheet_resistances: buildSetSheetResistancesRequest,
  set_sheet_notes: buildSetSheetNotesRequest,
  set_xp_progression: buildSetXpProgressionRequest,
  spawn_encounter_preset: buildSpawnEncounterPresetRequest,
  submit_player_item: buildSubmitPlayerItemRequest,
  undo_last_state_change: buildUndoLastStateChangeRequest,
  update_action: buildUpdateActionRequest,
  update_condition_preset: buildUpdateConditionPresetRequest,
  update_formula: buildUpdateFormulaRequest,
  update_attribute: buildUpdateAttributeRequest,
  update_item: buildUpdateItemRequest,
  update_item_template: buildUpdateItemTemplateRequest,
  update_kill: buildUpdateKillRequest,
  update_instanced_sheet_action_bridge: buildUpdateInstancedSheetActionBridgeRequest,
  update_instanced_sheet_item_bridge: buildUpdateInstancedSheetItemRequest,
  update_instanced_sheet_proficiency_bridge: buildUpdateInstancedSheetProficiencyBridgeRequest,
  update_proficiency: buildUpdateProficiencyRequest,
  update_sheet: buildUpdateSheetRequest,
  update_sheet_action_bridge: buildUpdateSheetActionBridgeRequest,
  update_sheet_item_bridge: buildUpdateSheetItemBridgeRequest,
  update_sheet_proficiency_bridge: buildUpdateSheetProficiencyBridgeRequest,
  update_standalone_effect: buildUpdateStandaloneEffectRequest,
  update_tag: buildUpdateTagRequest,
  upsert_item_augmentation_template: buildUpsertItemAugmentationTemplateRequest,
  set_sigil_authoring_access: requestBuilders.buildSetSigilAuthoringAccessRequest,
  save_sigil: requestBuilders.buildSaveSigilRequest,
  delete_sigil: requestBuilders.buildDeleteSigilRequest,
  duplicate_sigil: requestBuilders.buildDuplicateSigilRequest,
  imbue_sigil: requestBuilders.buildSigilNodeRequest,
  activate_sigil: requestBuilders.buildSigilNodeRequest,
  discharge_sigil: requestBuilders.buildSigilNodeRequest,
  propose_sigil_action: requestBuilders.buildSigilNodeRequest,
  review_sigil_action: requestBuilders.buildSigilNodeRequest,
  sigil_command: requestBuilders.buildSigilNodeRequest,
  preview_sigil: requestBuilders.buildSigilNodeRequest
} satisfies Record<ProtocolApplicationRequest["type"], unknown>;

describe("requestBuilders", () => {
  it("has request helpers for every generated registered route", () => {
    expect(Object.keys(requestBuilderByType).sort()).toEqual(
      protocolRouteContracts.map((contract) => contract.type).sort()
    );
  });

  it("builds authentication requests", () => {
    expect(buildAuthenticateRequest({ token: "player-code", requestId: "req-auth" })).toEqual({
      request_id: "req-auth",
      type: "authenticate",
      token: "player-code"
    });
  });

  it("builds an atomic weapon action wizard request", () => {
    expect(
      buildCreateWeaponWithActionsRequest({
        item: {
          id: "longsword",
          name: "Longsword",
          interaction_type: "equippable",
          rank: "C",
          description: "",
          world_anvil_url: "",
          gm_notes: "",
          gm_special_properties: "",
          price: "",
          weight: 3,
          player_catalog_access: { mode: "none", instance_ids: [] },
          can_contain_items: false,
          storage_capacity_weight: null,
          contents_weight_behavior: "normal",
          tags: [],
          attributes: {},
          effect_ids: [],
          action_grants: []
        },
        governingStat: "strength",
        baseDamage: 12,
        requestId: "req-weapon",
        entries: [
          {
            action_id: "longsword_attack",
            name: "Longsword — Attack",
            recipe: "attack",
            proficiency_id: "long_swords",
            action_point_cost: 1
          }
        ]
      })
    ).toEqual({
      type: "create_weapon_with_actions",
      request_id: "req-weapon",
      item: {
        id: "longsword",
        name: "Longsword",
        interaction_type: "equippable",
        rank: "C",
        description: "",
        world_anvil_url: "",
        gm_notes: "",
        gm_special_properties: "",
        price: "",
        weight: 3,
        player_catalog_access: { mode: "none", instance_ids: [] },
        can_contain_items: false,
        storage_capacity_weight: null,
        contents_weight_behavior: "normal",
        tags: [],
        attributes: {},
        effect_ids: [],
        action_grants: []
      },
      governing_stat: "strength",
      base_damage: 12,
      entries: [
        {
          action_id: "longsword_attack",
          name: "Longsword — Attack",
          recipe: "attack",
          proficiency_id: "long_swords",
          action_point_cost: 1
        }
      ]
    });
  });

  it("builds Roll20 bridge status requests", () => {
    expect(buildGetRoll20BridgeStatusRequest({ requestId: "req-status" })).toEqual({
      type: "get_roll20_bridge_status",
      request_id: "req-status"
    });
  });

  it("builds Roll20 bridge sync configuration requests", () => {
    expect(buildGetRoll20BridgeSyncConfigRequest({ requestId: "req-sync" })).toEqual({
      type: "get_roll20_bridge_sync_config",
      request_id: "req-sync"
    });
  });

  it("builds XP tracker requests", () => {
    expect(buildGetXpTrackerRequest()).toEqual({ type: "get_xp_tracker" });
    expect(buildSetXpProgressionRequest({ mode: "tuning", base_xp: 100 })).toEqual({
      type: "set_xp_progression",
      progression: { mode: "tuning", base_xp: 100 }
    });
    expect(buildSetMobXpValueRequest({ mobSheetId: "goblin", xpValue: 25 })).toEqual({
      type: "set_mob_xp_value",
      mob_sheet_id: "goblin",
      xp_value: 25
    });
    expect(
      buildRecordKillRequest({
        killId: "kill-batch",
        creditedInstanceId: "hero",
        monsterSheetId: "zombie",
        quantity: 5
      })
    ).toMatchObject({
      type: "record_kill",
      kill_id: "kill-batch",
      credited_instance_id: "hero",
      monster_sheet_id: "zombie",
      quantity: 5
    });
    expect(
      buildRecordPlayerKillRequest({
        killId: "player-kill-batch",
        monsterSheetId: "zombie",
        quantity: 5
      })
    ).toEqual({
      type: "record_player_kill",
      kill_id: "player-kill-batch",
      monster_sheet_id: "zombie",
      quantity: 5
    });
    expect(buildSetMobKillVisibilityRequest({ mobSheetId: "goblin", visible: true })).toEqual({
      type: "set_mob_kill_visibility",
      mob_sheet_id: "goblin",
      visible: true
    });
    expect(
      buildRecordKillRequest({
        killId: "kill_1",
        creditedInstanceId: "hero_instance",
        monsterSheetId: "goblin"
      })
    ).toEqual({
      type: "record_kill",
      kill_id: "kill_1",
      credited_instance_id: "hero_instance",
      monster_sheet_id: "goblin",
      monster_name: null,
      base_xp: null,
      occurred_at: null,
      notes: ""
    });
    expect(
      buildRecordPlayerKillRequest({
        killId: "kill_player",
        monsterSheetId: "goblin",
        requestId: "req-kill"
      })
    ).toEqual({
      type: "record_player_kill",
      kill_id: "kill_player",
      monster_sheet_id: "goblin",
      request_id: "req-kill"
    });
  });

  it("builds sheet access code claim requests", () => {
    expect(buildClaimSheetAccessCodeRequest({ code: "MAGE2026" })).toEqual({
      type: "claim_sheet_access_code",
      code: "MAGE2026"
    });
  });

  it("builds sheet access-code admin requests", () => {
    expect(
      buildGenerateSheetAccessCodeRequest({
        requestId: "req-code",
        sheetId: "sheet_1",
        instanceId: null
      })
    ).toEqual({
      request_id: "req-code",
      type: "generate_sheet_access_code",
      sheet_id: "sheet_1",
      instance_id: null
    });
    expect(buildGetSheetAccessCodesRequest()).toEqual({
      type: "get_sheet_access_codes"
    });
  });

  it("builds registry, chat, and state-sync utility requests", () => {
    expect(buildGetVariableRegistryRequest({ requestId: "req-registry" })).toEqual({
      request_id: "req-registry",
      type: "get_variable_registry"
    });
    expect(buildSendRoll20ChatMessageRequest({ message: "/em checks the door." })).toEqual({
      type: "send_roll20_chat_message",
      message: "/em checks the door."
    });
    expect(buildResyncStateRequest({ requestId: "req-resync", lastSeenVersion: 12 })).toEqual({
      request_id: "req-resync",
      type: "resync_state",
      last_seen_version: 12
    });
    expect(buildUndoLastStateChangeRequest({ requestId: "req-undo" })).toEqual({
      request_id: "req-undo",
      type: "undo_last_state_change"
    });
  });

  it("builds state backup requests", () => {
    expect(buildExportStateBackupRequest({ requestId: "req-export" })).toEqual({
      request_id: "req-export",
      type: "export_state_backup"
    });
    expect(
      buildImportStateBackupRequest({
        requestId: "req-import",
        persistedStateJson: '{"schema_version":1,"state":{}}'
      })
    ).toEqual({
      request_id: "req-import",
      type: "import_state_backup",
      persisted_state_json: '{"schema_version":1,"state":{}}'
    });
  });

  it("builds encounter preset requests", () => {
    expect(
      buildSaveEncounterPresetRequest({
        requestId: "req-encounter-save",
        encounter: testEncounter
      })
    ).toEqual({
      request_id: "req-encounter-save",
      type: "save_encounter_preset",
      encounter: testEncounter
    });
    expect(buildDeleteEncounterPresetRequest({ encounterId: "encounter_1" })).toEqual({
      type: "delete_encounter_preset",
      encounter_id: "encounter_1"
    });
    expect(buildSpawnEncounterPresetRequest({ encounterId: "encounter_1" })).toEqual({
      type: "spawn_encounter_preset",
      encounter_id: "encounter_1"
    });
  });

  it("builds current resource set requests with optional request ids", () => {
    expect(
      buildSetInstancedSheetResourceRequest({
        requestId: "req-resource-set",
        instanceId: "instance_1",
        resource: "health",
        value: 32
      })
    ).toEqual({
      request_id: "req-resource-set",
      type: "set_instanced_sheet_resource",
      instance_id: "instance_1",
      resource: "health",
      value: 32
    });
  });

  it("builds current resource adjustment requests", () => {
    expect(
      buildAdjustInstancedSheetResourceRequest({
        instanceId: "instance_1",
        resource: "mana",
        delta: -5
      })
    ).toEqual({
      type: "adjust_instanced_sheet_resource",
      instance_id: "instance_1",
      resource: "mana",
      delta: -5
    });
  });

  it("builds typed damage requests", () => {
    expect(
      buildApplyInstancedSheetDamageRequest({
        requestId: "req-damage",
        instanceId: "instance_1",
        amount: 12,
        damageType: "Fire"
      })
    ).toEqual({
      request_id: "req-damage",
      type: "apply_instanced_sheet_damage",
      instance_id: "instance_1",
      amount: 12,
      damage_type: "Fire"
    });
    expect(
      buildResetInstancedSheetDamageTrackerRequest({
        instanceId: "instance_1",
        damageType: "Fire"
      })
    ).toEqual({
      type: "reset_instanced_sheet_damage_tracker",
      instance_id: "instance_1",
      damage_type: "Fire"
    });
  });

  it("builds base stat update requests", () => {
    expect(
      buildSetSheetBaseStatRequest({
        sheetId: "sheet_1",
        statName: "strength",
        value: 14
      })
    ).toEqual({
      type: "set_sheet_base_stat",
      sheet_id: "sheet_1",
      stat_name: "strength",
      value: 14
    });
  });

  it("builds instanced stat point pool and allocation requests", () => {
    expect(
      buildSetInstancedSheetUnassignedStatPointsRequest({
        requestId: "req-stat-pool",
        instanceId: "instance_1",
        value: 4
      })
    ).toEqual({
      request_id: "req-stat-pool",
      type: "set_instanced_sheet_unassigned_stat_points",
      instance_id: "instance_1",
      value: 4
    });

    expect(
      buildAllocateInstancedSheetStatPointsRequest({
        requestId: "req-stat-allocation",
        instanceId: "instance_1",
        allocations: {
          strength: 2,
          arcane: 1
        }
      })
    ).toEqual({
      request_id: "req-stat-allocation",
      type: "allocate_instanced_sheet_stat_points",
      instance_id: "instance_1",
      allocations: {
        strength: 2,
        arcane: 1
      }
    });
  });

  it("builds sheet Attribute update and reset requests", () => {
    expect(
      buildSetSheetAttributeValueRequest({
        sheetId: "sheet_1",
        attributeId: "amount_of_reactions",
        value: {
          type: "formula",
          formula: { aliases: null, text: "2" }
        }
      })
    ).toEqual({
      type: "set_sheet_attribute_value",
      sheet_id: "sheet_1",
      attribute_id: "amount_of_reactions",
      value: {
        type: "formula",
        formula: { aliases: null, text: "2" }
      }
    });
    expect(
      buildResetSheetAttributeValueRequest({
        sheetId: "sheet_1",
        attributeId: "amount_of_reactions"
      })
    ).toEqual({
      type: "reset_sheet_attribute_value",
      sheet_id: "sheet_1",
      attribute_id: "amount_of_reactions"
    });
  });

  it("builds notes and formula stat update requests", () => {
    expect(
      buildSetInstancedSheetNotesRequest({
        instanceId: "instance_1",
        notes: "Player-visible note."
      })
    ).toEqual({
      type: "set_instanced_sheet_notes",
      instance_id: "instance_1",
      notes: "Player-visible note."
    });
    expect(
      buildSetInstancedSheetProfileRequest({
        instanceId: "instance_1",
        profile: {
          species: "Elf",
          height: "6 ft",
          weight: "170 lb",
          backstory: "A wandering archivist."
        }
      })
    ).toEqual({
      type: "set_instanced_sheet_profile",
      instance_id: "instance_1",
      profile: {
        species: "Elf",
        height: "6 ft",
        weight: "170 lb",
        backstory: "A wandering archivist."
      }
    });
    expect(
      buildSetSheetNotesRequest({
        sheetId: "sheet_1",
        notes: "GM template note."
      })
    ).toEqual({
      type: "set_sheet_notes",
      sheet_id: "sheet_1",
      notes: "GM template note."
    });
    expect(
      buildSetSheetFormulaStatRequest({
        sheetId: "sheet_1",
        statName: "health",
        formula: {
          aliases: null,
          text: "30 + @constitution"
        }
      })
    ).toEqual({
      type: "set_sheet_formula_stat",
      sheet_id: "sheet_1",
      stat_name: "health",
      formula: {
        aliases: null,
        text: "30 + @constitution"
      }
    });
    expect(
      buildSetSheetResistancesRequest({
        sheetId: "sheet_1",
        resistances: {
          resistance: 0.1,
          physical: 0.2,
          magical: 0.3,
          fire: 0.4
        }
      })
    ).toEqual({
      type: "set_sheet_resistances",
      sheet_id: "sheet_1",
      resistances: {
        resistance: 0.1,
        physical: 0.2,
        magical: 0.3,
        fire: 0.4
      }
    });
  });

  it("builds sheet item bridge create requests", () => {
    expect(
      buildCreateSheetItemBridgeRequest({
        sheetId: "sheet_1",
        bridge: {
          relationship_id: "item_bridge_1",
          item_id: "item_1",
          count: 1,
          equipped: true
        }
      })
    ).toEqual({
      type: "create_sheet_item_bridge",
      sheet_id: "sheet_1",
      bridge: {
        relationship_id: "item_bridge_1",
        item_id: "item_1",
        count: 1,
        equipped: true
      }
    });
  });

  it("builds sheet item bridge update requests", () => {
    expect(
      buildUpdateSheetItemBridgeRequest({
        sheetId: "sheet_1",
        relationshipId: "item_bridge_1",
        bridge: {
          relationship_id: "item_bridge_1",
          item_id: "item_1",
          count: 2,
          equipped: false
        }
      })
    ).toEqual({
      type: "update_sheet_item_bridge",
      sheet_id: "sheet_1",
      relationship_id: "item_bridge_1",
      bridge: {
        relationship_id: "item_bridge_1",
        item_id: "item_1",
        count: 2,
        equipped: false
      }
    });
  });

  it("builds sheet item bridge delete requests", () => {
    expect(
      buildDeleteSheetItemBridgeRequest({
        sheetId: "sheet_1",
        relationshipId: "item_bridge_1"
      })
    ).toEqual({
      type: "delete_sheet_item_bridge",
      sheet_id: "sheet_1",
      relationship_id: "item_bridge_1"
    });
  });

  it("builds sheet action bridge CRUD requests", () => {
    const bridge = {
      relationship_id: "default_attack",
      action_id: "attack"
    };

    expect(buildCreateSheetActionBridgeRequest({ sheetId: "sheet_1", bridge })).toEqual({
      type: "create_sheet_action_bridge",
      sheet_id: "sheet_1",
      bridge
    });
    expect(
      buildUpdateSheetActionBridgeRequest({
        requestId: "req-action-bridge",
        sheetId: "sheet_1",
        relationshipId: "default_attack",
        bridge
      })
    ).toEqual({
      request_id: "req-action-bridge",
      type: "update_sheet_action_bridge",
      sheet_id: "sheet_1",
      relationship_id: "default_attack",
      bridge
    });
    expect(
      buildDeleteSheetActionBridgeRequest({
        sheetId: "sheet_1",
        relationshipId: "default_attack"
      })
    ).toEqual({
      type: "delete_sheet_action_bridge",
      sheet_id: "sheet_1",
      relationship_id: "default_attack"
    });
  });

  it("builds sheet proficiency bridge CRUD requests", () => {
    const bridge = {
      relationship_id: "prof_sword",
      prof_id: "sword",
      use_count: 2,
      growth_rate: 1
    };

    expect(buildCreateSheetProficiencyBridgeRequest({ sheetId: "sheet_1", bridge })).toEqual({
      type: "create_sheet_proficiency_bridge",
      sheet_id: "sheet_1",
      bridge
    });
    expect(
      buildUpdateSheetProficiencyBridgeRequest({
        requestId: "req-prof-bridge",
        sheetId: "sheet_1",
        relationshipId: "prof_sword",
        bridge
      })
    ).toEqual({
      request_id: "req-prof-bridge",
      type: "update_sheet_proficiency_bridge",
      sheet_id: "sheet_1",
      relationship_id: "prof_sword",
      bridge
    });
    expect(
      buildDeleteSheetProficiencyBridgeRequest({
        sheetId: "sheet_1",
        relationshipId: "prof_sword"
      })
    ).toEqual({
      type: "delete_sheet_proficiency_bridge",
      sheet_id: "sheet_1",
      relationship_id: "prof_sword"
    });
    expect(
      buildAddInstancedSheetProficiencyUsesRequest({
        requestId: "req-prof-uses",
        instanceId: "instance_1",
        relationshipId: "prof_sword",
        quantity: 5
      })
    ).toEqual({
      request_id: "req-prof-uses",
      type: "add_instanced_sheet_proficiency_uses",
      instance_id: "instance_1",
      relationship_id: "prof_sword",
      quantity: 5
    });
  });

  it("builds sheet create requests", () => {
    expect(buildCreateSheetRequest({ sheet: testSheet })).toEqual({
      type: "create_sheet",
      sheet: testSheet
    });
  });

  it("builds sheet update requests", () => {
    expect(
      buildUpdateSheetRequest({
        requestId: "req-sheet-update",
        sheetId: "sheet_1",
        sheet: {
          ...testSheet,
          name: "Edited Mage"
        }
      })
    ).toEqual({
      request_id: "req-sheet-update",
      type: "update_sheet",
      sheet_id: "sheet_1",
      sheet: {
        ...testSheet,
        name: "Edited Mage"
      }
    });
  });

  it("builds sheet delete requests", () => {
    expect(buildDeleteSheetRequest({ sheetId: "sheet_1" })).toEqual({
      type: "delete_sheet",
      sheet_id: "sheet_1"
    });
  });

  it("builds instanced sheet create requests", () => {
    expect(
      buildCreateInstancedSheetRequest({
        instanceId: "instance_1",
        parentSheetId: "sheet_1",
        health: 30,
        mana: 12,
        notes: "",
        generateAccessCode: true
      })
    ).toEqual({
      type: "create_instanced_sheet",
      instance_id: "instance_1",
      parent_sheet_id: "sheet_1",
      health: 30,
      mana: 12,
      notes: "",
      generate_access_code: true
    });
  });

  it("builds instanced sheet delete requests", () => {
    expect(
      buildDeleteInstancedSheetRequest({
        instanceId: "instance_1",
        requestId: "req-delete-instance"
      })
    ).toEqual({
      request_id: "req-delete-instance",
      type: "delete_instanced_sheet",
      instance_id: "instance_1"
    });
  });

  it("builds item create requests", () => {
    expect(buildCreateItemRequest({ item: testItem })).toEqual({
      type: "create_item",
      item: testItem
    });
  });

  it("builds item update requests", () => {
    expect(
      buildUpdateItemRequest({
        requestId: "req-item-update",
        itemId: "item_1",
        item: {
          ...testItem,
          name: "Edited Sword of Mana"
        }
      })
    ).toEqual({
      request_id: "req-item-update",
      type: "update_item",
      item_id: "item_1",
      item: {
        ...testItem,
        name: "Edited Sword of Mana"
      }
    });
  });

  it("builds proficiency CRUD requests", () => {
    expect(
      buildCreateProficiencyRequest({
        proficiency: testProficiency
      })
    ).toEqual({
      type: "create_proficiency",
      proficiency: testProficiency
    });
    expect(
      buildUpdateProficiencyRequest({
        requestId: "req-proficiency-update",
        proficiencyId: "longsword",
        proficiency: {
          ...testProficiency,
          name: "Longsword Mastery"
        }
      })
    ).toEqual({
      request_id: "req-proficiency-update",
      type: "update_proficiency",
      proficiency_id: "longsword",
      proficiency: {
        ...testProficiency,
        name: "Longsword Mastery"
      }
    });
    expect(
      buildDeleteProficiencyRequest({
        proficiencyId: "longsword"
      })
    ).toEqual({
      type: "delete_proficiency",
      proficiency_id: "longsword"
    });
  });

  it("builds item delete requests", () => {
    expect(buildDeleteItemRequest({ itemId: "item_1" })).toEqual({
      type: "delete_item",
      item_id: "item_1"
    });
  });

  it("builds player inventory and item review requests", () => {
    expect(buildAddPlayerInventoryItemRequest({ itemId: "rope" })).toEqual({
      type: "add_player_inventory_item",
      item_id: "rope"
    });
    expect(
      buildRemovePlayerInventoryItemRequest({
        relationshipId: "rope-entry",
        requestId: "req-remove"
      })
    ).toEqual({
      type: "remove_player_inventory_item",
      relationship_id: "rope-entry",
      request_id: "req-remove"
    });
    expect(
      buildSetPlayerInventoryItemQuantityRequest({
        relationshipId: "rope-entry",
        count: 2,
        requestId: "req-quantity"
      })
    ).toEqual({
      type: "set_player_inventory_item_quantity",
      relationship_id: "rope-entry",
      count: 2,
      request_id: "req-quantity"
    });
    const proposal = {
      name: "Handmade Rope",
      interaction_type: "inventory_only" as const,
      rank: "",
      description: "Braided during camp.",
      world_anvil_url: "",
      price: "2g",
      weight: 1.5,
      can_contain_items: false
    };
    expect(buildSubmitPlayerItemRequest({ item: proposal })).toEqual({
      type: "submit_player_item",
      item: proposal
    });
    expect(buildReviewPlayerItemRequest({ itemId: "proposal-1", approved: true })).toEqual({
      type: "review_player_item",
      item_id: "proposal-1",
      approved: true
    });
  });

  it("builds item augmentation template upsert requests", () => {
    expect(
      buildUpsertItemAugmentationTemplateRequest({
        requestId: "req-augmentation-upsert",
        itemId: "item_1",
        augmentation: testAugmentation
      })
    ).toEqual({
      request_id: "req-augmentation-upsert",
      type: "upsert_item_augmentation_template",
      item_id: "item_1",
      augmentation: testAugmentation
    });
  });

  it("builds item augmentation template remove requests", () => {
    expect(
      buildRemoveItemAugmentationTemplateRequest({
        itemId: "item_1",
        augmentationId: "aug_1"
      })
    ).toEqual({
      type: "remove_item_augmentation_template",
      item_id: "item_1",
      augmentation_id: "aug_1"
    });
  });

  it("builds formula create requests", () => {
    expect(buildCreateFormulaRequest({ formula: testFormulaDefinition })).toEqual({
      type: "create_formula",
      formula: testFormulaDefinition
    });
  });

  it("builds formula update requests", () => {
    expect(
      buildUpdateFormulaRequest({
        requestId: "req-formula-update",
        formulaId: "formula_1",
        formula: {
          ...testFormulaDefinition,
          formula: {
            aliases: testFormulaDefinition.formula.aliases,
            text: "@arcane * 10"
          }
        }
      })
    ).toEqual({
      request_id: "req-formula-update",
      type: "update_formula",
      formula_id: "formula_1",
      formula: {
        ...testFormulaDefinition,
        formula: {
          aliases: testFormulaDefinition.formula.aliases,
          text: "@arcane * 10"
        }
      }
    });
  });

  it("builds formula delete requests", () => {
    expect(buildDeleteFormulaRequest({ formulaId: "formula_1" })).toEqual({
      type: "delete_formula",
      formula_id: "formula_1"
    });
  });

  it("builds active-condition removal requests", () => {
    expect(
      buildRemoveActiveConditionRequest({
        instanceId: "instance_1",
        applicationId: "condition:poisoned:instance_1",
        requestId: "req-remove-condition"
      })
    ).toEqual({
      type: "remove_active_condition",
      instance_id: "instance_1",
      application_id: "condition:poisoned:instance_1",
      request_id: "req-remove-condition"
    });
  });

  it("builds active-condition application requests", () => {
    expect(
      buildApplyActiveConditionRequest({
        instanceId: "instance_1",
        conditionId: "poisoned",
        requestId: "req-apply-condition"
      })
    ).toEqual({
      type: "apply_active_condition",
      instance_id: "instance_1",
      condition_id: "poisoned",
      request_id: "req-apply-condition"
    });
  });

  it("builds active standalone-effect removal requests", () => {
    expect(
      buildRemoveActiveStandaloneEffectRequest({
        instanceId: "instance_1",
        applicationId: "standalone:instance_1:blessing:s2",
        requestId: "req-remove-effect"
      })
    ).toEqual({
      type: "remove_active_standalone_effect",
      instance_id: "instance_1",
      application_id: "standalone:instance_1:blessing:s2",
      request_id: "req-remove-effect"
    });
  });

  it("builds standalone effect CRUD requests", () => {
    expect(
      buildCreateStandaloneEffectRequest({
        effect: testStandaloneEffect,
        requestId: "req-effect-create"
      })
    ).toEqual({
      type: "create_standalone_effect",
      effect: testStandaloneEffect,
      request_id: "req-effect-create"
    });
    expect(
      buildUpdateStandaloneEffectRequest({
        effectId: "effect_1",
        effect: testStandaloneEffect
      })
    ).toEqual({
      type: "update_standalone_effect",
      effect_id: "effect_1",
      effect: testStandaloneEffect
    });
    expect(buildDeleteStandaloneEffectRequest({ effectId: "effect_1" })).toEqual({
      type: "delete_standalone_effect",
      effect_id: "effect_1"
    });
  });

  it("builds action create requests", () => {
    expect(buildCreateActionRequest({ action: testAction })).toEqual({
      type: "create_action",
      action: testAction
    });
  });

  it("builds action update requests", () => {
    expect(
      buildUpdateActionRequest({
        requestId: "req-action-update",
        actionId: "action_1",
        action: {
          ...testAction,
          name: "Edited Mana Burst"
        }
      })
    ).toEqual({
      request_id: "req-action-update",
      type: "update_action",
      action_id: "action_1",
      action: {
        ...testAction,
        name: "Edited Mana Burst"
      }
    });
  });

  it("builds action delete requests", () => {
    expect(buildDeleteActionRequest({ actionId: "action_1" })).toEqual({
      type: "delete_action",
      action_id: "action_1"
    });
  });

  it("builds authored action execution requests", () => {
    expect(
      buildPerformActionRequest({
        requestId: "req-action-execute",
        sheetId: "instance_1",
        actionId: "attack"
      })
    ).toEqual({
      request_id: "req-action-execute",
      type: "perform_action",
      sheet_id: "instance_1",
      action_id: "attack"
    });
  });

  it("builds authored action execution requests with target ids", () => {
    expect(
      buildPerformActionRequest({
        sheetId: "instance_1",
        actionId: "heal",
        targetSheetId: null
      })
    ).toEqual({
      type: "perform_action",
      sheet_id: "instance_1",
      action_id: "heal",
      target_sheet_id: null
    });
  });

  it("builds authored action execution requests with a roll mode", () => {
    expect(
      buildPerformActionRequest({
        sheetId: "instance_1",
        actionId: "dodge",
        rollMode: "disadvantage"
      })
    ).toEqual({
      type: "perform_action",
      sheet_id: "instance_1",
      action_id: "dodge",
      roll_mode: "disadvantage"
    });
  });

  it("builds authored action execution requests with GM-only Roll20 output", () => {
    expect(
      buildPerformActionRequest({
        sheetId: "instance_1",
        actionId: "secret_check",
        visibility: "gm"
      })
    ).toEqual({
      type: "perform_action",
      sheet_id: "instance_1",
      action_id: "secret_check",
      visibility: "gm"
    });
  });

  it("builds critical damage action execution requests", () => {
    expect(
      buildPerformActionRequest({
        sheetId: "instance_1",
        actionId: "sword_damage",
        rollMode: "critical"
      })
    ).toEqual({
      type: "perform_action",
      sheet_id: "instance_1",
      action_id: "sword_damage",
      roll_mode: "critical"
    });
  });

  it("builds item-granted action execution requests with a source relationship", () => {
    expect(
      buildPerformActionRequest({
        sheetId: "instance_1",
        actionId: "drink_potion",
        sourceItemRelationshipId: "inventory_potion_2"
      })
    ).toEqual({
      type: "perform_action",
      sheet_id: "instance_1",
      action_id: "drink_potion",
      source_item_relationship_id: "inventory_potion_2"
    });
  });

  it("builds action/formula authoring metadata requests", () => {
    expect(buildGetActionFormulaAuthoringMetadataRequest()).toEqual({
      type: "get_action_formula_authoring_metadata"
    });
    expect(buildGetActionFormulaAuthoringMetadataRequest({ requestId: "req-metadata" })).toEqual({
      request_id: "req-metadata",
      type: "get_action_formula_authoring_metadata"
    });
  });

  it("builds augmentation target metadata requests", () => {
    expect(buildGetAugmentationTargetMetadataRequest()).toEqual({
      type: "get_augmentation_target_metadata"
    });
    expect(
      buildGetAugmentationTargetMetadataRequest({
        context: "condition_template",
        requestId: "req-targets"
      })
    ).toEqual({
      context: "condition_template",
      request_id: "req-targets",
      type: "get_augmentation_target_metadata"
    });
  });
});
