import { buildAssignedActionInvocation } from "@/features/sigils/sigilItemActions";
import { SheetStatPointHistory } from "@/features/sheets/components/SheetStatPointHistory";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAppStore } from "@/app/state/useAppStore";
import type { AssignedSheetAction } from "@/app/state/selectors";
import { actionNeedsPointRefill } from "@/features/actions/actionPointRecovery";
import { ActionPointRefillDialog } from "@/features/sheets/components/ActionPointRefillDialog";
import { SheetActionsSection } from "@/features/sheets/components/SheetActionsSection";
import { SheetConditionsSection } from "@/features/sheets/components/SheetConditionsSection";
import { SheetDenseOverview } from "@/features/sheets/components/SheetDenseOverview";
import { SheetEquipmentSection } from "@/features/sheets/components/SheetEquipmentSection";
import { SheetFormulaStatEditorDialog } from "@/features/sheets/components/SheetFormulaStatEditorDialog";
import { TemplateContextualCreateDialog } from "@/features/sheets/components/TemplateContextualCreateDialog";
import { SheetLevelControl } from "@/features/sheets/components/SheetLevelControl";
import { SheetAttributesSection } from "@/features/sheets/components/SheetAttributesSection";
import { SheetNotesSection } from "@/features/sheets/components/SheetNotesSection";
import { SheetProfileSection } from "@/features/sheets/components/SheetProfileSection";
import { SheetProficienciesSection } from "@/features/sheets/components/SheetProficienciesSection";
import { SheetResourceHeader } from "@/features/sheets/components/SheetResourceHeader";
import { SheetManagementSection } from "@/features/sheets/components/SheetManagementSection";
import {
  ActiveSheetNamePicker,
  SpawnedSheetOrganizer
} from "@/features/sheets/components/SpawnedSheetNavigation";
import {
  SheetContributionPoints,
  SheetMobilitySummary,
  SheetReactionResource
} from "@/features/sheets/components/SheetRuntimeResources";
import { SheetResistancesEditor } from "@/features/sheets/components/SheetResistancesEditor";
import { SheetStatPointAllocator } from "@/features/sheets/components/SheetStatPointAllocator";
import { SheetStatsSection } from "@/features/sheets/components/SheetStatsSection";
import {
  SheetCoreStatPointDialog,
  SheetUnspentPointAdjustmentDialog
} from "@/features/sheets/components/SheetCoreStatPointDialog";
import { SheetStandaloneEffectsSection } from "@/features/sheets/components/SheetStandaloneEffectsSection";
import { RollLog } from "@/features/rolls/RollLog";
import { SheetKillsSection } from "@/features/xp/SheetKillsSection";
import { SheetXpProgressBar } from "@/features/xp/SheetXpProgressBar";
import { PlayerItemProposalForm } from "@/features/items/PlayerItemProposalForm";
import { useResourceEditor } from "@/features/sheets/hooks/useResourceEditor";
import { useSheetDetailState } from "@/features/sheets/hooks/useSheetDetailState";
import { buildEquipmentQuantitySubmission } from "@/features/sheets/equipmentQuantity";
import type { SheetFormulaStatName } from "@/features/sheets/sheetDefinitionEditing";
import type { CoreStatKey } from "@/domain/stats";
import { canManageActionReactionPoints, type PlayerSheetTab } from "@/features/sheets/sheetDisplay";
import type { GameClient } from "@/hooks/useGameClient";
import type {
  ActionExecutionVisibility,
  ActionRollMode
} from "@/infrastructure/ws/requestBuilders";
import {
  buildAttachInstancedSheetActionRequest,
  buildAttachInstancedSheetAttributeRequest,
  buildAttachInstancedSheetItemRequest,
  buildAddPlayerInventoryItemRequest,
  buildAddInstancedSheetProficiencyUsesRequest,
  buildDetachInstancedSheetActionRequest,
  buildDetachInstancedSheetAttributeRequest,
  buildDetachInstancedSheetItemRequest,
  buildGetActionFormulaAuthoringMetadataRequest,
  buildLinkInstancedSheetProficiencyRequest,
  buildMoveInstancedSheetItemRequest,
  buildSigilNodeRequest,
  buildAllocateInstancedSheetStatPointsRequest,
  buildAdjustContributionPointsRequest,
  buildAdjustInstancedSheetBaseStatRequest,
  buildAdjustInstancedSheetUnassignedStatPointsRequest,
  buildAdjustInstancedSheetReactionsRequest,
  buildApplyActiveConditionRequest,
  buildResetInstancedSheetAttributeValueRequest,
  buildResetInstancedSheetDamageTrackerRequest,
  buildRelinkInstancedSheetActionRequest,
  buildRemoveActiveConditionRequest,
  buildRemoveActiveStandaloneEffectRequest,
  buildRemovePlayerInventoryItemRequest,
  buildSetPlayerInventoryItemQuantityRequest,
  buildSetInstancedSheetNotesRequest,
  buildSetInstancedSheetProfileRequest,
  buildSetInstancedSheetItemEquippedRequest,
  buildSetInstancedSheetAttributeValueRequest,
  buildSetInstancedSheetFormulaStatRequest,
  buildSetInstancedSheetResistancesRequest,
  buildSetContributionPointsRequest,
  buildSetPinnedInstanceActionsRequest,
  buildResetInstancedSheetReactionsRequest,
  buildSubmitPlayerItemRequest,
  buildUnlinkInstancedSheetProficiencyRequest,
  buildUpdateLinkedInstancedSheetProficiencyRequest
} from "@/infrastructure/ws/requestBuilders";
import { EmptyState } from "@/shared/ui/EmptyState";
import { ModalDialog } from "@/shared/ui/ModalDialog";
import { Panel } from "@/shared/ui/Panel";
import { makeId } from "@/shared/utils/id";

function sheetInitials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) {
    return "--";
  }
  return words
    .slice(0, 2)
    .map((word) => word[0]?.toUpperCase() ?? "")
    .join("");
}

export function PlayerCharacterSheet({
  mode = "player",
  client,
  activeSection,
  onSectionChange
}: {
  mode?: "player" | "gm";
  client: GameClient;
  activeSection: PlayerSheetTab;
  onSectionChange: (section: PlayerSheetTab) => void;
}): JSX.Element {
  const {
    state: {
      serverState,
      uiState: { intentFeedback, pendingIntentIds }
    }
  } = useAppStore();
  const {
    detail,
    actionDefinitions,
    actionOrder,
    augmentations,
    attributeDefinitions,
    actionFormulaAuthoringMetadata,
    items,
    itemOrder,
    proficiencyDefinitions,
    proficiencyOrder,
    runtimeNote,
    equipment,
    sheetProficiencies,
    assignedActions,
    activeConditions,
    activeStandaloneEffects,
    selectedItemId,
    setSelectedItemId
  } = useSheetDetailState();
  const conditionPresets = serverState.conditionPresetOrder.flatMap((conditionId) => {
    const condition = serverState.conditionPresets[conditionId];
    return condition ? [condition] : [];
  });

  const [editingFormulaStatName, setEditingFormulaStatName] = useState<SheetFormulaStatName | null>(
    null
  );
  const [adjustingCoreStat, setAdjustingCoreStat] = useState<CoreStatKey | null>(null);
  const [adjustingUnspentPoints, setAdjustingUnspentPoints] = useState<"add" | "remove" | null>(
    null
  );
  const [attributeCreatorOpen, setAttributeCreatorOpen] = useState(false);
  const [proficiencyCreatorOpen, setProficiencyCreatorOpen] = useState(false);
  const [actionCreatorOpen, setActionCreatorOpen] = useState(false);
  const [itemCreatorOpen, setItemCreatorOpen] = useState(false);
  const [playerItemProposalOpen, setPlayerItemProposalOpen] = useState(false);
  const [pendingActionPointRefill, setPendingActionPointRefill] = useState<{
    action: AssignedSheetAction;
    rollMode: ActionRollMode;
    visibility: ActionExecutionVisibility;
  } | null>(null);
  const [pendingAttributeCreate, setPendingAttributeCreate] = useState<{
    entityId: string;
    requestId: string;
  } | null>(null);
  const [pendingProficiencyCreate, setPendingProficiencyCreate] = useState<{
    entityId: string;
    requestId: string;
  } | null>(null);
  const [pendingActionCreate, setPendingActionCreate] = useState<{
    entityId: string;
    requestId: string;
  } | null>(null);
  const [pendingItemCreate, setPendingItemCreate] = useState<{
    entityId: string;
    requestId: string;
  } | null>(null);
  const requestedFormulaMetadataRef = useRef(false);
  const attachedCreatedAttributeRequestRef = useRef<string | null>(null);
  const attachedCreatedProficiencyRequestRef = useRef<string | null>(null);
  const attachedCreatedActionRequestRef = useRef<string | null>(null);
  const attachedCreatedItemRequestRef = useRef<string | null>(null);
  const closeFormulaStatEditor = useCallback(() => setEditingFormulaStatName(null), []);

  const resourceEditor = useResourceEditor({
    resetToken: detail?.instance.id,
    instanceId: detail?.instance.id,
    baseHealth: detail?.resources.health ?? 0,
    baseMana: detail?.resources.mana ?? 0,
    client
  });
  const visibleResistances = detail?.persistentSheet.resistances ?? detail?.sheet?.resistances;

  useEffect(() => {
    onSectionChange("dense");
    setEditingFormulaStatName(null);
    setAdjustingCoreStat(null);
    setAdjustingUnspentPoints(null);
    setAttributeCreatorOpen(false);
    setProficiencyCreatorOpen(false);
    setActionCreatorOpen(false);
    setItemCreatorOpen(false);
    setPlayerItemProposalOpen(false);
    setPendingActionPointRefill(null);
    setPendingAttributeCreate(null);
    setPendingProficiencyCreate(null);
    setPendingActionCreate(null);
    setPendingItemCreate(null);
    attachedCreatedAttributeRequestRef.current = null;
    attachedCreatedProficiencyRequestRef.current = null;
    attachedCreatedActionRequestRef.current = null;
    attachedCreatedItemRequestRef.current = null;
  }, [detail?.instance.id, onSectionChange]);

  useEffect(() => {
    if (mode !== "gm" || actionFormulaAuthoringMetadata || requestedFormulaMetadataRef.current) {
      return;
    }
    requestedFormulaMetadataRef.current = true;
    client.sendProtocolRequest(
      buildGetActionFormulaAuthoringMetadataRequest(),
      "Load sheet formula metadata"
    );
  }, [actionFormulaAuthoringMetadata, client, mode]);

  useEffect(() => {
    if (!pendingAttributeCreate || !detail) {
      return;
    }
    const feedback = intentFeedback.find(
      (entry) => entry.intentId === pendingAttributeCreate.requestId
    );
    if (feedback?.status === "error") {
      setPendingAttributeCreate(null);
      return;
    }
    const createdAttribute = serverState.attributes[pendingAttributeCreate.entityId];
    if (feedback?.status !== "success" || !createdAttribute) {
      return;
    }
    if (attachedCreatedAttributeRequestRef.current === pendingAttributeCreate.requestId) {
      return;
    }
    attachedCreatedAttributeRequestRef.current = pendingAttributeCreate.requestId;
    client.sendProtocolRequest(
      buildAttachInstancedSheetAttributeRequest({
        instanceId: detail.instance.id,
        attributeId: createdAttribute.id,
        relationshipId: makeId("sheet_attribute")
      }),
      `Attach Attribute: ${createdAttribute.name}`
    );
    setPendingAttributeCreate(null);
    setAttributeCreatorOpen(false);
  }, [client, detail, intentFeedback, pendingAttributeCreate, serverState.attributes]);

  useEffect(() => {
    if (!pendingProficiencyCreate || !detail) {
      return;
    }
    const feedback = intentFeedback.find(
      (entry) => entry.intentId === pendingProficiencyCreate.requestId
    );
    if (feedback?.status === "error") {
      setPendingProficiencyCreate(null);
      return;
    }
    const createdProficiency = serverState.proficiencies[pendingProficiencyCreate.entityId];
    if (feedback?.status !== "success" || !createdProficiency) {
      return;
    }
    if (attachedCreatedProficiencyRequestRef.current === pendingProficiencyCreate.requestId) {
      return;
    }
    attachedCreatedProficiencyRequestRef.current = pendingProficiencyCreate.requestId;
    client.sendProtocolRequest(
      buildLinkInstancedSheetProficiencyRequest({
        instanceId: detail.instance.id,
        bridge: {
          relationship_id: makeId("sheet_proficiency"),
          prof_id: createdProficiency.id,
          use_count: 0,
          growth_rate: createdProficiency.default_growth_rate ?? 0.01
        }
      }),
      `Assign proficiency: ${createdProficiency.name}`
    );
    setPendingProficiencyCreate(null);
    setProficiencyCreatorOpen(false);
  }, [client, detail, intentFeedback, pendingProficiencyCreate, serverState.proficiencies]);

  useEffect(() => {
    if (!pendingActionCreate || !detail) {
      return;
    }
    const feedback = intentFeedback.find(
      (entry) => entry.intentId === pendingActionCreate.requestId
    );
    if (feedback?.status === "error") {
      setPendingActionCreate(null);
      return;
    }
    const createdAction = serverState.actions[pendingActionCreate.entityId];
    if (feedback?.status !== "success" || !createdAction) {
      return;
    }
    if (attachedCreatedActionRequestRef.current === pendingActionCreate.requestId) {
      return;
    }
    attachedCreatedActionRequestRef.current = pendingActionCreate.requestId;
    client.sendProtocolRequest(
      buildAttachInstancedSheetActionRequest({
        instanceId: detail.instance.id,
        bridge: {
          relationship_id: makeId("action_bridge"),
          action_id: createdAction.id
        }
      }),
      `Assign action: ${createdAction.name}`
    );
    setPendingActionCreate(null);
    setActionCreatorOpen(false);
  }, [client, detail, intentFeedback, pendingActionCreate, serverState.actions]);

  useEffect(() => {
    if (!pendingItemCreate || !detail) {
      return;
    }
    const feedback = intentFeedback.find((entry) => entry.intentId === pendingItemCreate.requestId);
    if (feedback?.status === "error") {
      setPendingItemCreate(null);
      return;
    }
    const createdItem = serverState.items[pendingItemCreate.entityId];
    if (feedback?.status !== "success" || !createdItem) {
      return;
    }
    if (attachedCreatedItemRequestRef.current === pendingItemCreate.requestId) {
      return;
    }
    attachedCreatedItemRequestRef.current = pendingItemCreate.requestId;
    client.sendProtocolRequest(
      buildAttachInstancedSheetItemRequest({
        instanceId: detail.instance.id,
        bridge: {
          relationship_id: makeId("item_bridge"),
          item_id: createdItem.id,
          count: 1,
          equipped: false,
          parent_container_id: null
        }
      }),
      `Add equipment: ${createdItem.name}`
    );
    setPendingItemCreate(null);
    setItemCreatorOpen(false);
  }, [client, detail, intentFeedback, pendingItemCreate, serverState.items]);

  if (!detail) {
    if (mode === "gm" && activeSection === "organize_sheets") {
      return (
        <Panel title="Organize Spawned Sheets" className="sheet-panel" variant="frameless">
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail"
            role="region"
            id="sheet-panel-organize_sheets"
            aria-labelledby="sheet-tab-organize_sheets"
            tabIndex={0}
          >
            <SpawnedSheetOrganizer client={client} />
          </div>
        </Panel>
      );
    }
    return (
      <Panel title="Character Sheet" className="sheet-panel" variant="frameless">
        <EmptyState message="No active sheet selected." />
      </Panel>
    );
  }

  const showDenseSection = activeSection === "dense";
  const showStatsSection = activeSection === "stats";
  const showStatusesSection = activeSection === "statuses";
  const showActionsSection = activeSection === "actions";
  const showInventorySection = activeSection === "inventory";
  const showAttributesSection = activeSection === "attributes";
  const showProficienciesSection = activeSection === "proficiencies";
  const showKillsSection = activeSection === "kills";
  const showBackstorySection = activeSection === "backstory";
  const showNotesSection = activeSection === "notes";
  const showActionHistorySection = mode === "gm" && activeSection === "action_history";
  const showManagementSection = mode === "gm" && activeSection === "management";
  const showOrganizerSection = mode === "gm" && activeSection === "organize_sheets";
  const showResistancesSection = activeSection === "resistances";
  const canEditStats = mode === "gm";
  const canEditActions = mode === "gm";
  const canManageEquipment = true;
  const canEditEquipment = true;
  const canEditProficiencies = mode === "gm";
  const canEditResistances = mode === "gm";
  const sheetId = detail.sheet?.id;
  const instanceAttributeBridges =
    detail.persistentSheet.attributes ?? detail.sheet?.attributes ?? {};
  const levelBridge = instanceAttributeBridges.level;
  const evaluatedLevel = levelBridge?.evaluated_value;
  const literalLevel = levelBridge?.value.type === "number" ? levelBridge.value.value : null;
  const level =
    typeof evaluatedLevel === "number" && Number.isFinite(evaluatedLevel)
      ? evaluatedLevel
      : typeof literalLevel === "number" && Number.isFinite(literalLevel)
        ? literalLevel
        : null;
  const instanceFormulaStats = detail.persistentSheet.stats ?? detail.sheet?.stats ?? null;
  const unassignedStatPoints = detail.persistentSheet.unassigned_stat_points ?? 0;
  const inventoryCatalogOrder = itemOrder.filter((itemId) => {
    const item = items[itemId];
    return item?.approval_status !== "pending";
  });
  const inventorySelectedItemId = inventoryCatalogOrder.includes(selectedItemId)
    ? selectedItemId
    : (inventoryCatalogOrder[0] ?? "");
  const inventorySelectedItem = inventorySelectedItemId
    ? (items[inventorySelectedItemId] ?? null)
    : null;
  const pendingPlayerItems = Object.values(items).filter(
    (item) => item.approval_status === "pending"
  );
  const pinnedActionIds = detail.persistentSheet.pinned_action_ids ?? [];

  const sendActionRequest = (
    action: AssignedSheetAction,
    rollMode: ActionRollMode,
    visibility: ActionExecutionVisibility
  ): void => {
    client.sendProtocolRequest(
      buildAssignedActionInvocation(action, detail.instance.id, rollMode, visibility),
      `Perform action: ${action.action.name}`
    );
  };

  const requestActionExecution = (
    action: AssignedSheetAction,
    rollMode: ActionRollMode,
    visibility: ActionExecutionVisibility
  ): void => {
    if (
      detail.reactions.current <= 0 &&
      detail.reactions.maximum > 0 &&
      actionNeedsPointRefill(action.action, detail.reactions.current, detail.reactions.maximum)
    ) {
      setPendingActionPointRefill({ action, rollMode, visibility });
      return;
    }
    sendActionRequest(action, rollMode, visibility);
  };

  const updatePinnedActions = (actionRelationshipIds: string[]): void => {
    client.sendProtocolRequest(
      buildSetPinnedInstanceActionsRequest({
        instanceId: detail.instance.id,
        actionRelationshipIds
      }),
      "Update pinned actions"
    );
  };

  const updateEquipmentBridgeEquipped = (relationshipId: string, equipped: boolean): void => {
    client.sendProtocolRequest(
      buildSetInstancedSheetItemEquippedRequest({
        instanceId: detail.instance.id,
        relationshipId,
        equipped
      }),
      equipped ? "Equip item" : "Unequip item"
    );
  };

  return (
    <Panel
      title={mode === "gm" ? "Spawned Sheet" : "Character Sheet"}
      className="sheet-panel"
      variant="frameless"
    >
      <article className="character-sheet">
        <header className="character-sheet__header">
          <div className="character-sheet__identity">
            <div className="character-sheet__identity-mark" aria-hidden="true">
              {sheetInitials(detail.instance.name)}
            </div>
            <div className="character-sheet__header-main">
              {mode === "gm" ? <ActiveSheetNamePicker /> : <h3>{detail.instance.name}</h3>}
            </div>
          </div>
          <div className="character-sheet__header-resources">
            <SheetResourceHeader
              maximums={detail.resourceMaximums}
              resources={resourceEditor.resources}
              editingResource={resourceEditor.editingResource}
              resourceDraftModifier={resourceEditor.resourceDraftModifier}
              healthDamageType={resourceEditor.healthDamageType}
              resourceEditorError={resourceEditor.resourceEditorError}
              onBeginResourceEdit={resourceEditor.beginResourceEdit}
              onResourceDraftModifierChange={resourceEditor.setResourceDraftModifier}
              onHealthDamageTypeChange={resourceEditor.setHealthDamageType}
              onApplyResourceModifier={resourceEditor.applyResourceModifier}
              onCancelResourceEdit={resourceEditor.cancelResourceEdit}
              onResourceEditorKeyDown={resourceEditor.onResourceEditorKeyDown}
            />
          </div>
          <div className="character-sheet__advancement">
            <div className="character-sheet__advancement-metrics">
              <SheetLevelControl
                level={level}
                canEdit={mode === "gm"}
                onSave={(nextLevel) => {
                  client.sendProtocolRequest(
                    buildSetInstancedSheetAttributeValueRequest({
                      instanceId: detail.instance.id,
                      attributeId: "level",
                      value: { type: "number", value: nextLevel }
                    }),
                    "Update character level"
                  );
                }}
              />
              <SheetMobilitySummary
                compact
                dodgeChance={detail.stats.dexterity ?? 0}
                movementSpeed={
                  detail.persistentSheet.evaluated_movement_speed !== undefined
                    ? detail.persistentSheet.evaluated_movement_speed
                    : (detail.sheet?.evaluated_movement_speed ?? 10)
                }
              />
              <SheetContributionPoints
                compact
                value={detail.contributionPoints}
                canManage
                onSet={(value) =>
                  client.sendProtocolRequest(
                    buildSetContributionPointsRequest({
                      instanceId: detail.instance.id,
                      value
                    }),
                    "Set contribution points"
                  )
                }
                onAdjust={(delta) =>
                  client.sendProtocolRequest(
                    buildAdjustContributionPointsRequest({
                      instanceId: detail.instance.id,
                      delta
                    }),
                    delta < 0 ? "Subtract contribution points" : "Add contribution points"
                  )
                }
              />
            </div>
            {sheetId ? (
              <SheetXpProgressBar
                client={client}
                instanceId={detail.instance.id}
                sheetId={sheetId}
              />
            ) : null}
          </div>
        </header>

        {showDenseSection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail character-sheet__tab-panel--dense"
            role="region"
            id="sheet-panel-dense"
            aria-labelledby="sheet-tab-dense"
            tabIndex={0}
          >
            <SheetDenseOverview
              mode={mode}
              instanceId={detail.instance.id}
              stats={detail.stats}
              unassignedPoints={unassignedStatPoints}
              resistances={visibleResistances}
              onAllocateStatPoints={(allocations) =>
                client.sendProtocolRequest(
                  buildAllocateInstancedSheetStatPointsRequest({
                    instanceId: detail.instance.id,
                    allocations
                  }),
                  "Allocate stat points"
                )
              }
              onAdjustCoreStatPoints={(statName) => setAdjustingCoreStat(statName)}
              actions={
                <>
                  <SheetReactionResource
                    current={detail.reactions.current}
                    maximum={detail.reactions.maximum}
                    canManage={canManageActionReactionPoints(mode, detail.instance.kind)}
                    onSpend={() =>
                      client.sendProtocolRequest(
                        buildAdjustInstancedSheetReactionsRequest({
                          instanceId: detail.instance.id,
                          delta: -1
                        }),
                        "Spend action/reaction point"
                      )
                    }
                    onRestore={() =>
                      client.sendProtocolRequest(
                        buildAdjustInstancedSheetReactionsRequest({
                          instanceId: detail.instance.id,
                          delta: 1
                        }),
                        "Restore action/reaction point"
                      )
                    }
                    onReset={() =>
                      client.sendProtocolRequest(
                        buildResetInstancedSheetReactionsRequest({
                          instanceId: detail.instance.id
                        }),
                        "Reset action/reaction points"
                      )
                    }
                  />
                  <SheetActionsSection
                    dense
                    assignedActions={assignedActions}
                    actionDefinitions={actionDefinitions}
                    attributeDefinitions={attributeDefinitions}
                    actionOrder={actionOrder}
                    canEdit={canEditActions}
                    pinnedActionIds={pinnedActionIds}
                    onPinnedActionIdsChange={updatePinnedActions}
                    onCreate={() => undefined}
                    onUpdate={() => undefined}
                    onDelete={() => undefined}
                    onPerformAction={requestActionExecution}
                  />
                </>
              }
              kills={
                sheetId ? (
                  <SheetKillsSection
                    client={client}
                    instanceId={detail.instance.id}
                    sheetId={sheetId}
                    dense
                  />
                ) : (
                  <EmptyState message="No kill history is available for this character." />
                )
              }
              statuses={
                <>
                  <SheetConditionsSection
                    conditions={activeConditions}
                    augmentations={augmentations}
                    mode={mode}
                    canRemove={mode === "gm"}
                    conditionPresets={conditionPresets}
                    canAdd={mode === "gm"}
                    onAdd={(conditionId) =>
                      client.sendProtocolRequest(
                        buildApplyActiveConditionRequest({
                          instanceId: detail.instance.id,
                          conditionId
                        }),
                        "Apply active condition"
                      )
                    }
                    onRemove={(applicationId) =>
                      client.sendProtocolRequest(
                        buildRemoveActiveConditionRequest({
                          instanceId: detail.instance.id,
                          applicationId
                        }),
                        "Remove active condition"
                      )
                    }
                  />
                  <SheetStandaloneEffectsSection
                    effects={activeStandaloneEffects}
                    canRemove={mode === "gm"}
                    onRemove={(applicationId) =>
                      client.sendProtocolRequest(
                        buildRemoveActiveStandaloneEffectRequest({
                          instanceId: detail.instance.id,
                          applicationId
                        }),
                        "Remove active effect"
                      )
                    }
                  />
                </>
              }
              attributes={
                <SheetAttributesSection
                  definitions={attributeDefinitions}
                  bridges={instanceAttributeBridges}
                  canEdit={canEditStats}
                  compactCards
                  onSaveFormula={(attributeId, formula) => {
                    client.sendProtocolRequest(
                      buildSetInstancedSheetAttributeValueRequest({
                        instanceId: detail.instance.id,
                        attributeId,
                        value: { type: "formula", formula }
                      }),
                      `Update Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                    );
                  }}
                  onSaveValue={(attributeId, value) => {
                    client.sendProtocolRequest(
                      buildSetInstancedSheetAttributeValueRequest({
                        instanceId: detail.instance.id,
                        attributeId,
                        value
                      }),
                      `Update Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                    );
                  }}
                  onReset={(attributeId) => {
                    client.sendProtocolRequest(
                      buildResetInstancedSheetAttributeValueRequest({
                        instanceId: detail.instance.id,
                        attributeId
                      }),
                      `Reset Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                    );
                  }}
                  onAttach={(attributeId) => {
                    client.sendProtocolRequest(
                      buildAttachInstancedSheetAttributeRequest({
                        instanceId: detail.instance.id,
                        attributeId,
                        relationshipId: makeId("sheet_attribute")
                      }),
                      `Attach Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                    );
                  }}
                  onCreateNew={() => {
                    attachedCreatedAttributeRequestRef.current = null;
                    setAttributeCreatorOpen(true);
                  }}
                  onDetach={(attributeId) => {
                    client.sendProtocolRequest(
                      buildDetachInstancedSheetAttributeRequest({
                        instanceId: detail.instance.id,
                        attributeId
                      }),
                      `Detach Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                    );
                  }}
                />
              }
              proficiencies={
                <SheetProficienciesSection
                  dense
                  proficiencyDefinitions={proficiencyDefinitions}
                  proficiencyOrder={proficiencyOrder}
                  sheetProficiencies={sheetProficiencies}
                  capPercent={detail.persistentSheet.proficiency_cap_percent}
                  canEdit={canEditProficiencies}
                  canAddUses={mode === "player"}
                  onCreate={(bridge) => {
                    client.sendProtocolRequest(
                      buildLinkInstancedSheetProficiencyRequest({
                        instanceId: detail.instance.id,
                        bridge
                      }),
                      `Assign proficiency: ${proficiencyDefinitions[bridge.prof_id]?.name ?? bridge.prof_id}`
                    );
                  }}
                  onOpenCreateProficiency={() => {
                    attachedCreatedProficiencyRequestRef.current = null;
                    setProficiencyCreatorOpen(true);
                  }}
                  onUpdate={(relationshipId, bridge) => {
                    client.sendProtocolRequest(
                      buildUpdateLinkedInstancedSheetProficiencyRequest({
                        instanceId: detail.instance.id,
                        relationshipId,
                        bridge
                      }),
                      `Update proficiency: ${proficiencyDefinitions[bridge.prof_id]?.name ?? bridge.prof_id}`
                    );
                  }}
                  onDelete={(relationshipId) => {
                    client.sendProtocolRequest(
                      buildUnlinkInstancedSheetProficiencyRequest({
                        instanceId: detail.instance.id,
                        relationshipId
                      }),
                      "Remove proficiency"
                    );
                  }}
                  onAddUses={(relationshipId, quantity) => {
                    client.sendProtocolRequest(
                      buildAddInstancedSheetProficiencyUsesRequest({
                        instanceId: detail.instance.id,
                        relationshipId,
                        quantity
                      }),
                      `Add ${quantity} proficiency use${quantity === 1 ? "" : "s"}`
                    );
                  }}
                />
              }
              inventory={
                <SheetEquipmentSection
                  sigils={serverState.sigils}
                  instanceId={detail.instance.id}
                  sigilPending={pendingIntentIds.length > 0}
                  onActivateSigil={(sigilId, nodeId) => {
                    const action = assignedActions.find(
                      (entry) => entry.sigilId === sigilId && entry.sigilNodeId === nodeId
                    );
                    if (action) requestActionExecution(action, "normal", "public");
                  }}
                  onRechargeSigil={(sigilId, nodeId) =>
                    client.sendProtocolRequest(
                      buildSigilNodeRequest(
                        "imbue_sigil",
                        { sigil_id: sigilId, node_id: nodeId, instance_id: detail.instance.id },
                        makeId("request")
                      ),
                      "Recharge item sigil"
                    )
                  }
                  dense
                  items={items}
                  actionDefinitions={actionDefinitions}
                  attributeDefinitions={attributeDefinitions}
                  proficiencyDefinitions={proficiencyDefinitions}
                  augmentations={augmentations}
                  effectDefinitions={serverState.standaloneEffects}
                  itemOrder={inventoryCatalogOrder}
                  selectedItemId={inventorySelectedItemId}
                  selectedItem={inventorySelectedItem}
                  equipment={equipment}
                  currentCarriedWeight={detail.persistentSheet.current_carried_weight ?? 0}
                  carryWeightLimit={detail.stats.carry_weight ?? 0}
                  canManageInventory={canManageEquipment}
                  canEditInventory={canEditEquipment}
                  canMoveInventory
                  canToggleEquipped
                  createItemLabel={mode === "gm" ? "Create Item" : "Propose Item"}
                  onOpenCreateItem={() => {
                    if (mode === "gm") {
                      attachedCreatedItemRequestRef.current = null;
                      setItemCreatorOpen(true);
                      return;
                    }
                    setPlayerItemProposalOpen(true);
                  }}
                  onSelectedItemIdChange={setSelectedItemId}
                  onAddSelectedItem={() => {
                    if (!inventorySelectedItem) return;
                    client.sendProtocolRequest(
                      mode === "gm"
                        ? buildAttachInstancedSheetItemRequest({
                            instanceId: detail.instance.id,
                            bridge: {
                              relationship_id: makeId("item_bridge"),
                              item_id: inventorySelectedItem.id,
                              count: 1,
                              equipped: false,
                              parent_container_id: null
                            }
                          })
                        : buildAddPlayerInventoryItemRequest({ itemId: inventorySelectedItem.id }),
                      "Add equipment"
                    );
                  }}
                  onQuantityChange={(relationshipId, count) => {
                    const bridge = equipment.find(
                      (entry) => entry.relationship_id === relationshipId
                    );
                    const item = bridge ? items[bridge.item_id] : undefined;
                    if (!bridge || !item) return;
                    if (mode === "player") {
                      if (!Number.isSafeInteger(count) || count < 0) return;
                      client.sendProtocolRequest(
                        buildSetPlayerInventoryItemQuantityRequest({ relationshipId, count }),
                        `Update quantity: ${item.name}`
                      );
                      return;
                    }
                    const submission = buildEquipmentQuantitySubmission({
                      instanceId: detail.instance.id,
                      bridge,
                      count,
                      itemName: item.name
                    });
                    if (submission) {
                      client.sendProtocolRequest(submission.request, submission.label);
                    }
                  }}
                  onToggleEquipped={(relationshipId) => {
                    const bridge = equipment.find(
                      (entry) => entry.relationship_id === relationshipId
                    );
                    if (bridge) updateEquipmentBridgeEquipped(relationshipId, !bridge.equipped);
                  }}
                  onMoveInventoryItem={(relationshipId, parentContainerId) => {
                    client.sendProtocolRequest(
                      buildMoveInstancedSheetItemRequest({
                        instanceId: detail.instance.id,
                        relationshipId,
                        parentContainerId
                      }),
                      parentContainerId ? "Move item into storage" : "Move item to root inventory"
                    );
                  }}
                  onRemoveInventoryItem={(relationshipId) => {
                    client.sendProtocolRequest(
                      mode === "gm"
                        ? buildDetachInstancedSheetItemRequest({
                            instanceId: detail.instance.id,
                            relationshipId
                          })
                        : buildRemovePlayerInventoryItemRequest({ relationshipId }),
                      "Remove equipment"
                    );
                  }}
                />
              }
            />
          </div>
        ) : null}

        {showStatsSection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail"
            role="region"
            id="sheet-panel-stats"
            aria-labelledby="sheet-tab-stats"
            tabIndex={0}
          >
            <header className="sheet-detail-page__header">
              <div>
                <span>Character mechanics</span>
                <h3>Stats</h3>
              </div>
              <p>
                {mode === "gm"
                  ? "Review effective values and formulas, adjust stat points, and inspect their provenance."
                  : "Review effective values and formulas, allocate available points, and inspect their provenance."}
              </p>
            </header>
            <div className="sheet-stats-page">
              <SheetStatsSection
                canEditStats={canEditStats}
                stats={detail.stats}
                formulaStats={instanceFormulaStats ?? undefined}
                statPointSummary={detail.persistentSheet.stat_point_summary}
                augmentations={augmentations}
                instanceId={detail.instance.id}
                onAdjustCoreStatPoints={(statName) => setAdjustingCoreStat(statName as CoreStatKey)}
                onEditFormulaStat={
                  mode === "gm" ? (statName) => setEditingFormulaStatName(statName) : undefined
                }
              />
              {mode === "player" ? (
                <SheetStatPointAllocator
                  instanceId={detail.instance.id}
                  stats={detail.stats}
                  unassignedPoints={unassignedStatPoints}
                  onCommit={(allocations) =>
                    client.sendProtocolRequest(
                      buildAllocateInstancedSheetStatPointsRequest({
                        instanceId: detail.instance.id,
                        allocations
                      }),
                      "Allocate stat points"
                    )
                  }
                />
              ) : null}
              <SheetStatPointHistory
                instanceId={detail.instance.id}
                summary={detail.persistentSheet.stat_point_summary}
                audit={detail.persistentSheet.stat_point_audit}
                canManage={mode === "gm"}
                onGrantUnspent={() => setAdjustingUnspentPoints("add")}
                onRemoveUnspent={() => setAdjustingUnspentPoints("remove")}
              />
            </div>
          </div>
        ) : null}

        {showStatusesSection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail"
            role="region"
            id="sheet-panel-statuses"
            aria-labelledby="sheet-tab-statuses"
            tabIndex={0}
          >
            <header className="sheet-detail-page__header">
              <div>
                <span>Runtime state</span>
                <h3>Statuses</h3>
              </div>
              <p>
                {mode === "gm"
                  ? "Review active conditions and standalone effects, including their sources and timing, or remove a condition."
                  : "Review every active condition and standalone effect currently changing this character."}
              </p>
            </header>
            <div className="sheet-statuses-page">
              <SheetConditionsSection
                conditions={activeConditions}
                augmentations={augmentations}
                mode={mode}
                canRemove={mode === "gm"}
                conditionPresets={conditionPresets}
                canAdd={mode === "gm"}
                onAdd={(conditionId) =>
                  client.sendProtocolRequest(
                    buildApplyActiveConditionRequest({
                      instanceId: detail.instance.id,
                      conditionId
                    }),
                    "Apply active condition"
                  )
                }
                onRemove={(applicationId) =>
                  client.sendProtocolRequest(
                    buildRemoveActiveConditionRequest({
                      instanceId: detail.instance.id,
                      applicationId
                    }),
                    "Remove active condition"
                  )
                }
              />
              <SheetStandaloneEffectsSection
                effects={activeStandaloneEffects}
                canRemove={mode === "gm"}
                onRemove={(applicationId) =>
                  client.sendProtocolRequest(
                    buildRemoveActiveStandaloneEffectRequest({
                      instanceId: detail.instance.id,
                      applicationId
                    }),
                    "Remove active effect"
                  )
                }
              />
            </div>
          </div>
        ) : null}

        {showActionsSection ? (
          <div
            className="character-sheet__tab-panel"
            role="region"
            id="sheet-panel-actions"
            aria-labelledby="sheet-tab-actions"
            tabIndex={0}
          >
            <SheetReactionResource
              current={detail.reactions.current}
              maximum={detail.reactions.maximum}
              canManage={canManageActionReactionPoints(mode, detail.instance.kind)}
              onSpend={() =>
                client.sendProtocolRequest(
                  buildAdjustInstancedSheetReactionsRequest({
                    instanceId: detail.instance.id,
                    delta: -1
                  }),
                  "Spend action/reaction point"
                )
              }
              onRestore={() =>
                client.sendProtocolRequest(
                  buildAdjustInstancedSheetReactionsRequest({
                    instanceId: detail.instance.id,
                    delta: 1
                  }),
                  "Restore action/reaction point"
                )
              }
              onReset={() =>
                client.sendProtocolRequest(
                  buildResetInstancedSheetReactionsRequest({
                    instanceId: detail.instance.id
                  }),
                  "Reset action/reaction points"
                )
              }
            />
            <SheetActionsSection
              assignedActions={assignedActions}
              actionDefinitions={actionDefinitions}
              attributeDefinitions={attributeDefinitions}
              actionOrder={actionOrder}
              canEdit={canEditActions}
              commandLayout={mode === "gm"}
              pinnedActionIds={pinnedActionIds}
              onPinnedActionIdsChange={updatePinnedActions}
              onCreate={(bridge) => {
                client.sendProtocolRequest(
                  buildAttachInstancedSheetActionRequest({
                    instanceId: detail.instance.id,
                    bridge
                  }),
                  `Assign action: ${actionDefinitions[bridge.action_id]?.name ?? bridge.action_id}`
                );
              }}
              onOpenCreateAction={() => {
                attachedCreatedActionRequestRef.current = null;
                setActionCreatorOpen(true);
              }}
              onUpdate={(relationshipId, bridge) => {
                client.sendProtocolRequest(
                  buildRelinkInstancedSheetActionRequest({
                    instanceId: detail.instance.id,
                    relationshipId,
                    bridge
                  }),
                  `Replace action: ${actionDefinitions[bridge.action_id]?.name ?? bridge.action_id}`
                );
              }}
              onDelete={(relationshipId) => {
                client.sendProtocolRequest(
                  buildDetachInstancedSheetActionRequest({
                    instanceId: detail.instance.id,
                    relationshipId
                  }),
                  "Remove action assignment"
                );
              }}
              onPerformAction={requestActionExecution}
            />
          </div>
        ) : null}

        {showAttributesSection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail"
            role="region"
            id="sheet-panel-attributes"
            aria-labelledby="sheet-tab-attributes"
            tabIndex={0}
          >
            <header className="sheet-detail-page__header">
              <div>
                <span>Character configuration</span>
                <h3>Attributes</h3>
              </div>
              <p className="muted">
                {canEditStats
                  ? "Hover over formula-backed values for details, or click a card to edit it."
                  : "Hover over formula-backed values to inspect how they are calculated."}
              </p>
            </header>
            <SheetAttributesSection
              definitions={attributeDefinitions}
              bridges={instanceAttributeBridges}
              canEdit={canEditStats}
              pageLayout
              onSaveFormula={(attributeId, formula) => {
                client.sendProtocolRequest(
                  buildSetInstancedSheetAttributeValueRequest({
                    instanceId: detail.instance.id,
                    attributeId,
                    value: { type: "formula", formula }
                  }),
                  `Update Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                );
              }}
              onSaveValue={(attributeId, value) => {
                client.sendProtocolRequest(
                  buildSetInstancedSheetAttributeValueRequest({
                    instanceId: detail.instance.id,
                    attributeId,
                    value
                  }),
                  `Update Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                );
              }}
              onReset={(attributeId) => {
                client.sendProtocolRequest(
                  buildResetInstancedSheetAttributeValueRequest({
                    instanceId: detail.instance.id,
                    attributeId
                  }),
                  `Reset Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                );
              }}
              onAttach={(attributeId) => {
                client.sendProtocolRequest(
                  buildAttachInstancedSheetAttributeRequest({
                    instanceId: detail.instance.id,
                    attributeId,
                    relationshipId: makeId("sheet_attribute")
                  }),
                  `Attach Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                );
              }}
              onCreateNew={() => {
                attachedCreatedAttributeRequestRef.current = null;
                setAttributeCreatorOpen(true);
              }}
              onDetach={(attributeId) => {
                client.sendProtocolRequest(
                  buildDetachInstancedSheetAttributeRequest({
                    instanceId: detail.instance.id,
                    attributeId
                  }),
                  `Detach Attribute: ${attributeDefinitions[attributeId]?.name ?? attributeId}`
                );
              }}
            />
          </div>
        ) : null}

        {showProficienciesSection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail"
            role="region"
            id="sheet-panel-proficiencies"
            aria-labelledby="sheet-tab-proficiencies"
            tabIndex={0}
          >
            <header className="sheet-detail-page__header">
              <div>
                <span>Character progression</span>
                <h3>Proficiencies</h3>
              </div>
              <p className="muted">
                {canEditProficiencies
                  ? "Review progression or click an assigned Proficiency to edit it."
                  : "Review assigned Proficiencies or record one or more qualifying uses."}
              </p>
            </header>
            <SheetProficienciesSection
              proficiencyDefinitions={proficiencyDefinitions}
              proficiencyOrder={proficiencyOrder}
              sheetProficiencies={sheetProficiencies}
              capPercent={detail.persistentSheet.proficiency_cap_percent}
              canEdit={canEditProficiencies}
              canAddUses={mode === "player"}
              onCreate={(bridge) => {
                client.sendProtocolRequest(
                  buildLinkInstancedSheetProficiencyRequest({
                    instanceId: detail.instance.id,
                    bridge
                  }),
                  `Assign proficiency: ${proficiencyDefinitions[bridge.prof_id]?.name ?? bridge.prof_id}`
                );
              }}
              onOpenCreateProficiency={() => {
                attachedCreatedProficiencyRequestRef.current = null;
                setProficiencyCreatorOpen(true);
              }}
              onUpdate={(relationshipId, bridge) => {
                client.sendProtocolRequest(
                  buildUpdateLinkedInstancedSheetProficiencyRequest({
                    instanceId: detail.instance.id,
                    relationshipId,
                    bridge
                  }),
                  `Update proficiency: ${proficiencyDefinitions[bridge.prof_id]?.name ?? bridge.prof_id}`
                );
              }}
              onDelete={(relationshipId) => {
                client.sendProtocolRequest(
                  buildUnlinkInstancedSheetProficiencyRequest({
                    instanceId: detail.instance.id,
                    relationshipId
                  }),
                  "Remove proficiency"
                );
              }}
              onAddUses={(relationshipId, quantity) => {
                client.sendProtocolRequest(
                  buildAddInstancedSheetProficiencyUsesRequest({
                    instanceId: detail.instance.id,
                    relationshipId,
                    quantity
                  }),
                  `Add ${quantity} proficiency use${quantity === 1 ? "" : "s"}`
                );
              }}
            />
          </div>
        ) : null}

        {showKillsSection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail"
            role="region"
            id="sheet-panel-kills"
            aria-labelledby="sheet-tab-kills"
            tabIndex={0}
          >
            <header className="sheet-detail-page__header">
              <div>
                <span>Experience history</span>
                <h3>Tracked Kills</h3>
              </div>
              <p className="muted">Record eligible enemies and review awarded experience.</p>
            </header>
            {sheetId ? (
              <SheetKillsSection
                client={client}
                instanceId={detail.instance.id}
                sheetId={sheetId}
              />
            ) : (
              <EmptyState message="No kill history is available for this character." />
            )}
          </div>
        ) : null}

        {showNotesSection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail character-sheet__tab-panel--notes"
            role="region"
            id="sheet-panel-notes"
            aria-labelledby="sheet-tab-notes"
            tabIndex={0}
          >
            <header className="sheet-detail-page__header">
              <div>
                <span>Character journal</span>
                <h3>Notes</h3>
              </div>
              <p className="muted">
                Keep character-specific reminders and session notes in one place.
              </p>
            </header>
            <SheetNotesSection
              sheetId={detail.instance.id}
              note={runtimeNote}
              onSave={(note) =>
                client.sendProtocolRequest(
                  buildSetInstancedSheetNotesRequest({
                    instanceId: detail.instance.id,
                    notes: note
                  }),
                  "Update instance notes"
                )
              }
            />
          </div>
        ) : null}

        {showBackstorySection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail character-sheet__tab-panel--profile"
            role="region"
            id="sheet-panel-backstory"
            aria-labelledby="sheet-tab-backstory"
            tabIndex={0}
          >
            <header className="sheet-detail-page__header">
              <div>
                <span>Identity and history</span>
                <h3>Backstory</h3>
              </div>
              <p className="muted">
                Record appearance, personality, relationships, and character history.
              </p>
            </header>
            <SheetProfileSection
              sheetId={detail.instance.id}
              profile={detail.persistentSheet.profile ?? detail.sheet?.profile}
              onSave={(profile) =>
                client.sendProtocolRequest(
                  buildSetInstancedSheetProfileRequest({
                    instanceId: detail.instance.id,
                    profile
                  }),
                  "Update character profile"
                )
              }
            />
          </div>
        ) : null}

        {showInventorySection ? (
          <div
            className="character-sheet__tab-panel"
            role="region"
            id="sheet-panel-inventory"
            aria-labelledby="sheet-tab-inventory"
            tabIndex={0}
          >
            <SheetEquipmentSection
              sigils={serverState.sigils}
              instanceId={detail.instance.id}
              sigilPending={pendingIntentIds.length > 0}
              onActivateSigil={(sigilId, nodeId) => {
                const action = assignedActions.find(
                  (entry) => entry.sigilId === sigilId && entry.sigilNodeId === nodeId
                );
                if (action) requestActionExecution(action, "normal", "public");
              }}
              onRechargeSigil={(sigilId, nodeId) =>
                client.sendProtocolRequest(
                  buildSigilNodeRequest(
                    "imbue_sigil",
                    { sigil_id: sigilId, node_id: nodeId, instance_id: detail.instance.id },
                    makeId("request")
                  ),
                  "Recharge item sigil"
                )
              }
              items={items}
              actionDefinitions={actionDefinitions}
              attributeDefinitions={attributeDefinitions}
              proficiencyDefinitions={proficiencyDefinitions}
              augmentations={augmentations}
              effectDefinitions={serverState.standaloneEffects}
              itemOrder={inventoryCatalogOrder}
              selectedItemId={inventorySelectedItemId}
              selectedItem={inventorySelectedItem}
              equipment={equipment}
              currentCarriedWeight={detail.persistentSheet.current_carried_weight ?? 0}
              carryWeightLimit={detail.stats.carry_weight ?? 0}
              canManageInventory={canManageEquipment}
              canEditInventory={canEditEquipment}
              canMoveInventory
              canToggleEquipped
              createItemLabel={mode === "gm" ? "Create Item" : "Propose Item"}
              onOpenCreateItem={() => {
                if (mode === "gm") {
                  attachedCreatedItemRequestRef.current = null;
                  setItemCreatorOpen(true);
                  return;
                }
                setPlayerItemProposalOpen(true);
              }}
              onSelectedItemIdChange={setSelectedItemId}
              onAddSelectedItem={() => {
                if (!inventorySelectedItem) {
                  return;
                }

                client.sendProtocolRequest(
                  mode === "gm"
                    ? buildAttachInstancedSheetItemRequest({
                        instanceId: detail.instance.id,
                        bridge: {
                          relationship_id: makeId("item_bridge"),
                          item_id: inventorySelectedItem.id,
                          count: 1,
                          equipped: false,
                          parent_container_id: null
                        }
                      })
                    : buildAddPlayerInventoryItemRequest({
                        itemId: inventorySelectedItem.id
                      }),
                  "Add equipment"
                );
              }}
              onQuantityChange={(relationshipId, count) => {
                const bridge = equipment.find((entry) => entry.relationship_id === relationshipId);
                const item = bridge ? items[bridge.item_id] : undefined;
                if (!bridge || !item) {
                  return;
                }
                if (mode === "player") {
                  if (!Number.isSafeInteger(count) || count < 0) {
                    return;
                  }
                  client.sendProtocolRequest(
                    buildSetPlayerInventoryItemQuantityRequest({ relationshipId, count }),
                    `Update quantity: ${item.name}`
                  );
                  return;
                }
                const submission = buildEquipmentQuantitySubmission({
                  instanceId: detail.instance.id,
                  bridge,
                  count,
                  itemName: item.name
                });
                if (!submission) {
                  return;
                }
                client.sendProtocolRequest(submission.request, submission.label);
              }}
              onToggleEquipped={(relationshipId) => {
                const bridge = equipment.find((entry) => entry.relationship_id === relationshipId);
                if (!bridge) {
                  return;
                }
                updateEquipmentBridgeEquipped(relationshipId, !bridge.equipped);
              }}
              onMoveInventoryItem={(relationshipId, parentContainerId) => {
                client.sendProtocolRequest(
                  buildMoveInstancedSheetItemRequest({
                    instanceId: detail.instance.id,
                    relationshipId,
                    parentContainerId
                  }),
                  parentContainerId ? "Move item into storage" : "Move item to root inventory"
                );
              }}
              onRemoveInventoryItem={(relationshipId) => {
                client.sendProtocolRequest(
                  mode === "gm"
                    ? buildDetachInstancedSheetItemRequest({
                        instanceId: detail.instance.id,
                        relationshipId
                      })
                    : buildRemovePlayerInventoryItemRequest({ relationshipId }),
                  "Remove equipment"
                );
              }}
            />
          </div>
        ) : null}

        {showActionHistorySection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--tool"
            role="region"
            id="sheet-panel-action_history"
            aria-labelledby="sheet-tab-action_history"
            tabIndex={0}
          >
            <RollLog sheetId={detail.sheet?.id} instanceId={detail.instance.id} />
          </div>
        ) : null}

        {showManagementSection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail"
            role="region"
            id="sheet-panel-management"
            aria-labelledby="sheet-tab-management"
            tabIndex={0}
          >
            {sheetId ? (
              <SheetManagementSection
                client={client}
                instanceId={detail.instance.id}
                instanceName={detail.instance.name}
                parentSheetId={sheetId}
                kind={detail.instance.kind}
              />
            ) : (
              <EmptyState message="This character cannot be managed without its parent template." />
            )}
          </div>
        ) : null}

        {showOrganizerSection ? (
          <div
            className="character-sheet__tab-panel character-sheet__tab-panel--detail"
            role="region"
            id="sheet-panel-organize_sheets"
            aria-labelledby="sheet-tab-organize_sheets"
            tabIndex={0}
          >
            <SpawnedSheetOrganizer client={client} />
          </div>
        ) : null}

        {showResistancesSection ? (
          <div
            className="character-sheet__tab-panel"
            role="region"
            id="sheet-panel-resistances"
            aria-labelledby="sheet-tab-resistances"
            tabIndex={0}
          >
            {visibleResistances ? (
              <SheetResistancesEditor
                resistances={visibleResistances}
                damageTakenByType={
                  mode === "gm" ? detail.persistentSheet.damage_taken_by_type : undefined
                }
                readOnly={!canEditResistances}
                title={canEditResistances ? "Instance Resistances" : "Current Resistances"}
                onResetDamageTracker={(damageType) =>
                  client.sendProtocolRequest(
                    buildResetInstancedSheetDamageTrackerRequest({
                      instanceId: detail.instance.id,
                      damageType
                    }),
                    `Reset ${damageType} damage tracker`
                  )
                }
                onSave={(resistances) =>
                  client.sendProtocolRequest(
                    buildSetInstancedSheetResistancesRequest({
                      instanceId: detail.instance.id,
                      resistances
                    }),
                    "Update instance resistances"
                  )
                }
              />
            ) : (
              <EmptyState message="No character resistances available." />
            )}
          </div>
        ) : null}
      </article>
      {editingFormulaStatName && instanceFormulaStats ? (
        <SheetFormulaStatEditorDialog
          statName={editingFormulaStatName}
          formula={instanceFormulaStats[editingFormulaStatName]}
          metadata={actionFormulaAuthoringMetadata}
          onSave={(statName, formula) =>
            client.sendProtocolRequest(
              buildSetInstancedSheetFormulaStatRequest({
                instanceId: detail.instance.id,
                statName,
                formula
              }),
              `Update formula stat: ${statName}`
            )
          }
          onClose={closeFormulaStatEditor}
        />
      ) : null}
      {adjustingCoreStat ? (
        <SheetCoreStatPointDialog
          key={`${detail.instance.id}:${adjustingCoreStat}`}
          statName={adjustingCoreStat}
          currentBase={
            detail.persistentSheet.stat_point_summary?.allocated?.[adjustingCoreStat] ??
            detail.stats[adjustingCoreStat] ??
            0
          }
          onSubmit={({ quantity, operation, source, reason }) => {
            const delta = operation === "remove" ? -quantity : quantity;
            client.sendProtocolRequest(
              buildAdjustInstancedSheetBaseStatRequest({
                instanceId: detail.instance.id,
                statName: adjustingCoreStat,
                delta,
                pointSource: source,
                reason
              }),
              `${operation === "remove" ? "Remove" : "Add"} points ${
                operation === "remove" ? "from" : "to"
              } ${adjustingCoreStat}`
            );
            setAdjustingCoreStat(null);
          }}
          onClose={() => setAdjustingCoreStat(null)}
        />
      ) : null}
      {adjustingUnspentPoints ? (
        <SheetUnspentPointAdjustmentDialog
          key={`unspent:${detail.instance.id}`}
          currentUnspent={detail.persistentSheet.stat_point_summary?.unspent ?? 0}
          operation={adjustingUnspentPoints}
          onSubmit={({ quantity, operation, source, reason }) => {
            client.sendProtocolRequest(
              buildAdjustInstancedSheetUnassignedStatPointsRequest({
                instanceId: detail.instance.id,
                delta: operation === "remove" ? -quantity : quantity,
                pointSource: source,
                reason
              }),
              operation === "remove" ? "Remove unspent points" : "Grant unspent points"
            );
            setAdjustingUnspentPoints(null);
          }}
          onClose={() => setAdjustingUnspentPoints(null)}
        />
      ) : null}
      {mode === "gm" && attributeCreatorOpen ? (
        <TemplateContextualCreateDialog
          key={`attribute:${detail.instance.id}`}
          kind="attribute"
          pending={Boolean(pendingAttributeCreate)}
          serverState={serverState}
          formulaMetadata={actionFormulaAuthoringMetadata}
          augmentationTargetMetadata={null}
          attachmentTarget={detail.instance.name}
          onSubmit={(submission) => {
            attachedCreatedAttributeRequestRef.current = null;
            setPendingAttributeCreate({
              entityId: submission.entityId,
              requestId: submission.requestId
            });
            client.sendProtocolRequest(submission.request, submission.label);
          }}
          onClose={() => setAttributeCreatorOpen(false)}
        />
      ) : null}
      {mode === "gm" && proficiencyCreatorOpen ? (
        <TemplateContextualCreateDialog
          key={`proficiency:${detail.instance.id}`}
          kind="proficiency"
          pending={Boolean(pendingProficiencyCreate)}
          serverState={serverState}
          formulaMetadata={actionFormulaAuthoringMetadata}
          augmentationTargetMetadata={null}
          attachmentTarget={detail.instance.name}
          onSubmit={(submission) => {
            attachedCreatedProficiencyRequestRef.current = null;
            setPendingProficiencyCreate({
              entityId: submission.entityId,
              requestId: submission.requestId
            });
            client.sendProtocolRequest(submission.request, submission.label);
          }}
          onClose={() => setProficiencyCreatorOpen(false)}
        />
      ) : null}
      {mode === "gm" && actionCreatorOpen ? (
        <TemplateContextualCreateDialog
          key={`action:${detail.instance.id}`}
          kind="action"
          pending={Boolean(pendingActionCreate)}
          serverState={serverState}
          formulaMetadata={actionFormulaAuthoringMetadata}
          augmentationTargetMetadata={null}
          attachmentTarget={detail.instance.name}
          onSubmit={(submission) => {
            attachedCreatedActionRequestRef.current = null;
            setPendingActionCreate({
              entityId: submission.entityId,
              requestId: submission.requestId
            });
            client.sendProtocolRequest(submission.request, submission.label);
          }}
          onClose={() => setActionCreatorOpen(false)}
        />
      ) : null}
      {mode === "gm" && itemCreatorOpen ? (
        <TemplateContextualCreateDialog
          key={`item:${detail.instance.id}`}
          kind="item"
          pending={Boolean(pendingItemCreate)}
          serverState={serverState}
          formulaMetadata={actionFormulaAuthoringMetadata}
          augmentationTargetMetadata={null}
          attachmentTarget={detail.instance.name}
          onSubmit={(submission) => {
            attachedCreatedItemRequestRef.current = null;
            setPendingItemCreate({
              entityId: submission.entityId,
              requestId: submission.requestId
            });
            client.sendProtocolRequest(submission.request, submission.label);
          }}
          onClose={() => setItemCreatorOpen(false)}
        />
      ) : null}
      {mode === "player" && playerItemProposalOpen ? (
        <ModalDialog
          title="Propose Item"
          description="Submit a non-mechanical item for GM approval before it is added to this inventory."
          onClose={() => setPlayerItemProposalOpen(false)}
        >
          <PlayerItemProposalForm
            embedded
            pendingItems={pendingPlayerItems}
            onSubmit={(item) => {
              client.sendProtocolRequest(
                buildSubmitPlayerItemRequest({ item }),
                `Propose item: ${item.name}`
              );
              setPlayerItemProposalOpen(false);
            }}
          />
        </ModalDialog>
      ) : null}
      {pendingActionPointRefill ? (
        <ActionPointRefillDialog
          actionName={pendingActionPointRefill.action.action.name}
          characterName={detail.instance.name}
          maximumPoints={detail.reactions.maximum}
          onConfirm={() => {
            const pending = pendingActionPointRefill;
            setPendingActionPointRefill(null);
            client.sendProtocolRequest(
              buildResetInstancedSheetReactionsRequest({
                instanceId: detail.instance.id
              }),
              "Refill action/reaction points"
            );
            sendActionRequest(pending.action, pending.rollMode, pending.visibility);
          }}
          onClose={() => setPendingActionPointRefill(null)}
        />
      ) : null}
    </Panel>
  );
}
