import type { AppState } from "@/app/state/types";
import type { AssignedSheetAction } from "@/app/state/selectors";
import type { SigilNodePayload, SigilPayload } from "@/generated/backendProtocol";
import type {
  ActionExecutionVisibility,
  ActionRollMode
} from "@/infrastructure/ws/requestBuilders";
import {
  buildPerformActionRequest,
  buildSigilNodeRequest
} from "@/infrastructure/ws/requestBuilders";
import { makeId } from "@/shared/utils/id";

export interface ItemSigilNode {
  sigilId: string;
  sigilName: string;
  node: SigilNodePayload;
  circles?: SigilNodePayload[];
  location?: string;
  customActionId?: string;
}

export function itemSigilNodes(
  sigils: Record<string, SigilPayload>,
  instanceId: string,
  relationshipId: string
): ItemSigilNode[] {
  return Object.values(sigils)
    .filter(
      (sigil) =>
        sigil.owner_instance_id === instanceId && sigil.item_relationship_id === relationshipId
    )
    .flatMap((sigil) =>
      sigil.nodes
        .filter((node) => !sigil.legacy && (!node.group_id || node.group_id === node.id))
        .map((node) => ({
          sigilId: sigil.id,
          circles: sigil.nodes.filter((n) => (n.group_id || n.id) === node.id),
          location: sigil.location,
          customActionId: sigil.custom_actions?.[node.id],
          sigilName: sigil.nodes.find((entry) => !entry.parent_id)?.name ?? sigil.id,
          node
        }))
    );
}

export function selectChargedItemSigilActions(
  state: AppState,
  instanceId: string
): AssignedSheetAction[] {
  const inventory = state.serverState.persistentSheets[instanceId]?.items ?? {};
  return Object.entries(inventory).flatMap(([key, bridge]) => {
    const item = state.serverState.items[bridge.item_id];
    if (!item || bridge.count !== 1) return [];
    return itemSigilNodes(state.serverState.sigils, instanceId, key).flatMap(
      ({ sigilId, node, circles, customActionId }) => {
        const custom = customActionId ? state.serverState.actions[customActionId] : undefined;
        if (!node.charge || circles?.some((circle) => !circle.charge)) return [];
        const stored = new Map<string, number>();
        for (const circle of circles ?? []) {
          const name = circle.charge?.spell_name;
          if (name) stored.set(name, (stored.get(name) ?? 0) + 1);
        }
        const action = {
          id: custom?.id ?? node.charge.action_id,
          name: custom?.name ?? node.name,
          notes: [
            "1 AP · 0 mana",
            ...Array.from(stored, ([name, count]) => (count === 1 ? name : count + " × " + name))
          ].join(" · "),
          roll_mode_kind: custom
            ? (custom.roll_mode_kind ?? "none")
            : circles?.every(
                  (circle) => circle.charge?.roll_mode_kind === node.charge?.roll_mode_kind
                )
              ? node.charge.roll_mode_kind
              : ("none" as const),
          steps: []
        };
        return [
          {
            relationshipId: `sigil:${sigilId}:${node.id}`,
            actionId: action.id,
            action,
            sourceItemRelationshipId: key,
            sourceItemName: item.name,
            sourceItemAvailability: "carried" as const,
            sigilId,
            sigilNodeId: node.id,
            sigilName: item.name
          }
        ];
      }
    );
  });
}

export function buildAssignedActionInvocation(
  entry: AssignedSheetAction,
  instanceId: string,
  rollMode: ActionRollMode,
  visibility: ActionExecutionVisibility
) {
  if (entry.sigilId && entry.sigilNodeId) {
    return buildSigilNodeRequest(
      "activate_sigil",
      {
        sigil_id: entry.sigilId,
        node_id: entry.sigilNodeId,
        instance_id: instanceId,
        roll_mode: rollMode,
        visibility
      },
      makeId("request")
    );
  }
  return buildPerformActionRequest({
    sheetId: instanceId,
    actionId: entry.actionId,
    sourceItemRelationshipId: entry.sourceItemRelationshipId,
    rollMode,
    visibility
  });
}
