import { Field } from "@/shared/ui/Field";
import { useAppStore } from "@/app/state/useAppStore";
import type { SigilPayload } from "@/generated/backendProtocol";

export function SigilItemBinding({
  sigil,
  disabled,
  onChange
}: {
  sigil: SigilPayload;
  disabled: boolean;
  onChange: (relationshipId: string | null) => void;
}): JSX.Element {
  const { state } = useAppStore();
  const inventory = state.serverState.persistentSheets[sigil.owner_instance_id]?.items ?? {};
  const occupied = new Set(
    Object.values(state.serverState.sigils)
      .filter(
        (s) => s.id !== sigil.id && s.owner_instance_id === sigil.owner_instance_id && !s.legacy
      )
      .map((s) => s.item_relationship_id)
  );
  return (
    <Field label="Inscribed item">
      <select
        value={sigil.item_relationship_id ?? ""}
        disabled={disabled || sigil.nodes.some((node) => node.charge)}
        onChange={(event) => onChange(event.target.value || null)}
      >
        <option value="">Select an inventory copy</option>
        {sigil.item_relationship_id && !inventory[sigil.item_relationship_id] && (
          <option value={sigil.item_relationship_id} disabled>
            Unavailable item · {sigil.item_relationship_id}
          </option>
        )}
        {Object.entries(inventory).map(([id, bridge]) => (
          <option
            key={id}
            value={id}
            disabled={
              occupied.has(id) || bridge.count !== 1 || !state.serverState.items[bridge.item_id]
            }
          >
            {state.serverState.items[bridge.item_id]?.name ?? bridge.item_id} · {id}
            {occupied.has(id) ? " (already inscribed)" : ""}
            {bridge.count !== 1 ? " · requires one item copy" : ""}
          </option>
        ))}
      </select>
      <span className="muted">
        Use one inventory copy. For a floor or wall, select the item representing that surface.
        Duplicate the arrangement to inscribe another item.
      </span>
    </Field>
  );
}
