import type { ProtocolApplicationRequest } from "@/infrastructure/ws/protocol";
import { parseModifierInput, type HealthDamageType } from "@/features/sheets/sheetDisplay";
import {
  buildAdjustInstancedSheetResourceRequest,
  buildApplyInstancedSheetDamageRequest
} from "@/infrastructure/ws/requestBuilders";

export type ResourceEditorAction = "damage" | "heal" | "adjustMana";

type ResourceEditorSubmission =
  | { request: ProtocolApplicationRequest; label: string }
  | { error: string };

export function buildResourceEditorSubmission({
  instanceId,
  action,
  input,
  damageType
}: {
  instanceId: string;
  action: ResourceEditorAction;
  input: string;
  damageType: HealthDamageType;
}): ResourceEditorSubmission {
  if (action === "adjustMana") {
    const delta = parseModifierInput(input);
    if (delta === null) {
      return { error: "Enter a whole-number modifier like +10, -10, or 0." };
    }
    return {
      request: buildAdjustInstancedSheetResourceRequest({
        instanceId,
        resource: "mana",
        delta
      }),
      label: "Adjust mana"
    };
  }

  const trimmed = input.trim();
  const amount = Number(trimmed);
  if (!/^\d+$/.test(trimmed) || !Number.isSafeInteger(amount) || amount <= 0) {
    return { error: "Enter a positive whole number, such as 10." };
  }

  if (action === "damage") {
    if (!damageType) {
      return { error: "Select a damage type before applying damage." };
    }
    return {
      request: buildApplyInstancedSheetDamageRequest({
        instanceId,
        amount,
        damageType
      }),
      label: `Apply ${damageType} damage`
    };
  }

  return {
    request: buildAdjustInstancedSheetResourceRequest({
      instanceId,
      resource: "health",
      delta: amount
    }),
    label: "Restore health"
  };
}
