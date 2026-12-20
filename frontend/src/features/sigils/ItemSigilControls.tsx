import { useContext } from "react";
import { OpenSigilDialog } from "./sigilDialogContext";
import type { ActionDefinition } from "@/domain/models";
import type { ItemSigilNode } from "./sigilItemActions";

export function ItemSigilControls({
  entries,
  actions,
  pending = false,
  available,
  onActivate,
  onRecharge
}: {
  entries: ItemSigilNode[];
  actions: Record<string, ActionDefinition>;
  pending?: boolean;
  available: boolean;
  onActivate?: (sigilId: string, nodeId: string) => void;
  onRecharge?: (sigilId: string, nodeId: string) => void;
}): JSX.Element | null {
  const open = useContext(OpenSigilDialog);
  if (!entries.length) return null;
  return (
    <div className="equipment-sigil-controls" aria-label="Item sigils">
      {entries.map(({ sigilId, node, circles, location, customActionId }, index) => {
        const action = node.action_id ? actions[node.action_id] : undefined;
        const group = circles ?? [node];
        const count = group.filter((n) => n.charge).length;
        const charged = count === group.length;
        const name = node.charge?.spell_name || action?.name || node.name;
        const title =
          (customActionId && actions[customActionId]?.name) ||
          (group.length > 1 ? node.name : name);
        return (
          <div key={`${sigilId}:${node.id}`} className="equipment-sigil-controls__node">
            <strong>{title}</strong>
            {location && <small>{location}</small>}
            {group.length === 1 && name !== node.name && <span>{node.name}</span>}
            <span role="status">
              {charged ? "Charged" : count ? "Incomplete" : "Uncharged"} · {count}/{group.length} ·
              1 AP · 0 mana
            </span>
            {onActivate && (
              <button
                type="button"
                className="button button--secondary"
                disabled={!charged || !available || pending}
                onClick={() => onActivate(sigilId, node.id)}
              >
                Activate {title}
              </button>
            )}
            {circles && index === 0 && (
              <button
                type="button"
                className="button button--secondary"
                disabled={pending || !available}
                onClick={() => open({ sigilId, nodeId: node.id, mode: "give" })}
              >
                Give item
              </button>
            )}
            {circles &&
              circles.map((circle) => (
                <div
                  key={circle.id}
                  className="sigil-controls"
                  role="group"
                  aria-label={circle.name}
                >
                  {(group.length > 1 || !circle.action_id) && (
                    <span>
                      {circle.name} ·{" "}
                      {circle.charge?.spell_name ||
                        (circle.invitation
                          ? "Pending"
                          : (circle.action_id && actions[circle.action_id]?.name) ||
                            "Needs review")}
                    </span>
                  )}
                  {!circle.charge && (
                    <button
                      type="button"
                      className="button button--secondary"
                      disabled={!circle.action_id || pending || !available}
                      onClick={() => open({ sigilId, nodeId: circle.id, mode: "invite" })}
                    >
                      {circle.invitation ? "View request" : "Request imbuement"}
                    </button>
                  )}
                </div>
              ))}
            {onRecharge && (
              <button
                type="button"
                className="button button--secondary"
                disabled={charged || !action || !available || pending}
                onClick={() => onRecharge(sigilId, node.id)}
              >
                {node.last_imbuer_instance_id ? "Recharge sigil" : "Imbue sigil"}
              </button>
            )}
          </div>
        );
      })}
    </div>
  );
}
