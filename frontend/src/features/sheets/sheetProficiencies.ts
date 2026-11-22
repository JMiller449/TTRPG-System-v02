import type { ProficiencyBridge, ProficiencyDefinition } from "@/domain/models";
import type { SheetProficiencyBridgePayload } from "@/infrastructure/ws/requestBuilders";

export interface SheetProficiencyEntry {
  bridge: ProficiencyBridge;
  proficiency: ProficiencyDefinition | null;
  label: string;
}

export function getSheetProficiencyPercentage(bridge: ProficiencyBridge, capPercent = 100): number {
  const progress = bridge.growth_points ?? Math.min(1, bridge.growth_rate * bridge.use_count);
  return Math.min(capPercent, Math.max(0, progress * 100));
}

export function formatSheetProficiencyPercentage(bridge: ProficiencyBridge, capPercent = 100): string {
  const percentage = getSheetProficiencyPercentage(bridge, capPercent);
  return Number.isInteger(percentage) ? String(percentage) : percentage.toFixed(2);
}

export function selectSheetProficiencyEntries(
  bridges: ProficiencyBridge[],
  definitions: Record<string, ProficiencyDefinition>
): SheetProficiencyEntry[] {
  return bridges.map((bridge) => {
    const proficiency = definitions[bridge.prof_id] ?? null;
    return {
      bridge,
      proficiency,
      label: proficiency?.name ?? bridge.prof_id
    };
  });
}

export function selectAvailableSheetProficiencies(
  definitions: Record<string, ProficiencyDefinition>,
  order: string[],
  bridges: ProficiencyBridge[]
): ProficiencyDefinition[] {
  const assignedProficiencyIds = new Set(bridges.map((bridge) => bridge.prof_id));
  return order
    .map((proficiencyId) => definitions[proficiencyId])
    .filter(
      (proficiency): proficiency is ProficiencyDefinition =>
        Boolean(proficiency) && !assignedProficiencyIds.has(proficiency.id)
    );
}

export function parseSheetProficiencyUseCount(raw: string): number | null {
  const parsed = Number(raw);
  return Number.isInteger(parsed) && parsed >= 0 ? parsed : null;
}

export function parseSheetProficiencyUseQuantity(raw: string): number | null {
  const parsed = Number(raw);
  return Number.isInteger(parsed) && parsed >= 1 && parsed <= 10000 ? parsed : null;
}

export function parseSheetProficiencyGrowthRate(raw: string): number | null {
  const parsed = Number(raw);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : null;
}

export function toSheetProficiencyBridgePayload({
  relationshipId,
  proficiencyId,
  useCount,
  growthRate
}: {
  relationshipId: string;
  proficiencyId: string;
  useCount: number;
  growthRate: number;
}): SheetProficiencyBridgePayload {
  return {
    relationship_id: relationshipId,
    prof_id: proficiencyId,
    use_count: useCount,
    growth_rate: growthRate
  };
}
