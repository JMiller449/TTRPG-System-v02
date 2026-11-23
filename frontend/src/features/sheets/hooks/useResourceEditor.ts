import { useEffect, useState } from "react";
import type { KeyboardEvent } from "react";
import type { HealthDamageType, ResourceKey } from "@/features/sheets/sheetDisplay";
import {
  buildResourceEditorSubmission,
  type ResourceEditorAction
} from "@/features/sheets/resourceEditorRequests";
import type { GameClient } from "@/hooks/useGameClient";

interface UseResourceEditorOptions {
  resetToken: string | undefined;
  instanceId: string | undefined;
  baseHealth: number;
  baseMana: number;
  client: Pick<GameClient, "sendProtocolRequest">;
}

interface UseResourceEditorResult {
  resources: Record<ResourceKey, number>;
  editingResource: ResourceKey | null;
  resourceDraftModifier: string;
  resourceEditorError: string | null;
  healthDamageType: HealthDamageType;
  setResourceDraftModifier: (value: string) => void;
  setHealthDamageType: (value: HealthDamageType) => void;
  beginResourceEdit: (key: ResourceKey) => void;
  cancelResourceEdit: () => void;
  submitResourceEdit: (action: ResourceEditorAction) => void;
  onResourceEditorKeyDown: (event: KeyboardEvent<HTMLInputElement>, key: ResourceKey) => void;
}

export function useResourceEditor({
  resetToken,
  instanceId,
  baseHealth,
  baseMana,
  client
}: UseResourceEditorOptions): UseResourceEditorResult {
  const [editingResource, setEditingResource] = useState<ResourceKey | null>(null);
  const [resourceDraftModifier, setResourceDraftModifier] = useState("");
  const [resourceEditorError, setResourceEditorError] = useState<string | null>(null);
  const [healthDamageType, setHealthDamageType] = useState<HealthDamageType>("");

  useEffect(() => {
    setEditingResource(null);
    setResourceDraftModifier("");
    setResourceEditorError(null);
    setHealthDamageType("");
  }, [baseHealth, baseMana, resetToken]);

  const beginResourceEdit = (key: ResourceKey): void => {
    setEditingResource(key);
    setResourceDraftModifier("");
    setResourceEditorError(null);
  };

  const cancelResourceEdit = (): void => {
    setEditingResource(null);
    setResourceDraftModifier("");
    setResourceEditorError(null);
  };

  const submitResourceEdit = (action: ResourceEditorAction): void => {
    if (!instanceId) {
      setResourceEditorError("No active sheet instance selected.");
      return;
    }

    const submission = buildResourceEditorSubmission({
      instanceId,
      action,
      input: resourceDraftModifier,
      damageType: healthDamageType
    });
    if ("error" in submission) {
      setResourceEditorError(submission.error);
      return;
    }
    client.sendProtocolRequest(submission.request, submission.label);

    cancelResourceEdit();
  };

  const onResourceEditorKeyDown = (
    event: KeyboardEvent<HTMLInputElement>,
    key: ResourceKey
  ): void => {
    if (event.key === "Enter" && key === "mana") {
      event.preventDefault();
      submitResourceEdit("adjustMana");
      return;
    }

    if (event.key === "Escape") {
      event.preventDefault();
      cancelResourceEdit();
    }
  };

  return {
    resources: {
      health: baseHealth,
      mana: baseMana
    },
    editingResource,
    resourceDraftModifier,
    resourceEditorError,
    healthDamageType,
    setResourceDraftModifier,
    setHealthDamageType,
    beginResourceEdit,
    cancelResourceEdit,
    submitResourceEdit,
    onResourceEditorKeyDown
  };
}
