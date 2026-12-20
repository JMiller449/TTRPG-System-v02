import { useEffect, useState, type ReactNode } from "react";
import { useAppStore } from "@/app/state/useAppStore";
import type { GameClient } from "@/hooks/useGameClient";
import type { SigilNodePayload, SigilPayload, SigilPreview } from "@/generated/backendProtocol";
import { buildSigilNodeRequest } from "@/infrastructure/ws/requestBuilders";
import { makeId } from "@/shared/utils/id";
import { ModalDialog } from "@/shared/ui/ModalDialog";
import { Field } from "@/shared/ui/Field";
import "./sigils.css";

import { OpenSigilDialog, type Mode, type Selection } from "./sigilDialogContext";
export function SigilRequests({ client, children }: { client: GameClient; children: ReactNode }) {
  const {
    state: { serverState: server, uiState }
  } = useAppStore();
  const [selection, open] = useState<Selection | null>(null);
  const [hidden, hide] = useState<string[]>([]);
  const requests = Object.values(server.sigils).flatMap((s) =>
    s.nodes
      .filter(
        (n) =>
          n.invitation &&
          (server.role === "gm"
            ? n.recipient_id === "gm:npc" ||
              server.sheets[server.persistentSheets[n.recipient_id ?? ""]?.parent_id]?.dm_only
            : n.recipient_id === uiState.activeSheetId)
      )
      .map((n) => ({
        sigilId: s.id,
        nodeId: n.id,
        invitation: n.invitation!,
        mode: "respond" as const
      }))
  );
  const selectedItem = selection && server.sigils[selection.sigilId];
  useEffect(() => {
    if (
      selection &&
      (!selectedItem?.item_relationship_id ||
        !selectedItem.nodes.some((n) => n.id === selection.nodeId))
    )
      open(null);
  }, [selection, selectedItem]);
  const active =
    selection && selectedItem?.item_relationship_id
      ? selection
      : requests.find((r) => !hidden.includes(r.invitation));
  const sigil = active && server.sigils[active.sigilId];
  const node = sigil?.nodes.find((n) => n.id === active?.nodeId);
  return (
    <OpenSigilDialog.Provider value={open}>
      {children}
      {requests.length > 0 && (
        <button
          className="button button--primary sigil-inbox"
          onClick={() => {
            hide([]);
            open(null);
          }}
        >
          Imbuement requests ({requests.length})
        </button>
      )}
      {active && sigil && node && (
        <RequestDialog
          key={[active.mode, sigil.id, node.id, node.invitation].join("/")}
          client={client}
          sigil={sigil}
          node={node}
          mode={active.mode}
          close={() => {
            if (active.mode === "respond" && node.invitation)
              hide((list) => [...list, node.invitation!]);
            open(null);
          }}
        />
      )}
    </OpenSigilDialog.Provider>
  );
}

function RequestDialog({
  client,
  sigil,
  node,
  mode,
  close
}: {
  client: GameClient;
  sigil: SigilPayload;
  node: SigilNodePayload;
  mode: Mode;
  close: () => void;
}) {
  const {
    state: { serverState: server }
  } = useAppStore();
  const respond = mode === "respond";
  const npc = respond && node.recipient_id === "gm:npc";
  const [target, setTarget] = useState("");
  const spell = node.action_id ?? node.requested_spell ?? "";
  const [preview, setPreview] = useState<SigilPreview>();
  const [error, setError] = useState("");
  const [refresh, reload] = useState(0);
  const [pending, setPending] = useState("");
  const actor = respond ? (npc ? target : node.recipient_id!) : sigil.owner_instance_id;
  const base = { sigil_id: sigil.id, node_id: node.id, instance_id: actor };
  useEffect(() => {
    setPreview(undefined);
    setError("");
    if (!actor) return;
    const id = makeId("request");
    const unsubscribe = client.onEvent((event) => {
      if (!("requestId" in event) || event.requestId !== id) return;
      if (event.type === "sigil_preview") setPreview(event.preview);
      if (event.type === "error") setError(event.message);
    });
    client.sendProtocolRequest(
      buildSigilNodeRequest(
        "preview_sigil",
        {
          sigil_id: sigil.id,
          node_id: node.id,
          instance_id: actor,
          mode: respond ? "quote" : "directory",
          invitation: node.invitation,
          spell_id: respond ? spell || null : null
        },
        id
      ),
      "Preview inscription"
    );
    return unsubscribe;
  }, [client, actor, respond, spell, node.invitation, node.id, sigil.id, refresh]);
  useEffect(
    () =>
      client.onEvent((event) => {
        if (!pending || !("requestId" in event) || event.requestId !== pending) return;
        if (event.type === "error") {
          setError(event.message);
          setPending("");
        }
        if (event.type === "snapshot" || event.type === "ack") close();
      }),
    [client, pending, close]
  );
  function submit(operation: "invite" | "give" | "cancel" | "decline" | "accept") {
    const id = makeId("request");
    setPending(id);
    const request =
      operation === "accept"
        ? buildSigilNodeRequest(
            "imbue_sigil",
            {
              ...base,
              invitation: node.invitation!,
              spell_id: spell,
              quote: preview!.quote!
            },
            id
          )
        : buildSigilNodeRequest(
            "sigil_command",
            {
              ...base,
              instance_id: actor || sigil.owner_instance_id,
              operation,
              recipient_id: target || null,
              spell_id: operation === "invite" ? spell || null : null,
              invitation: node.invitation,
              expected_revision: sigil.revision ?? 0
            },
            id
          );
    client.sendProtocolRequest(
      request,
      operation === "give" ? "Give inscribed item" : "Imbuement request"
    );
  }
  const waiting = mode === "invite" && node.invitation;
  const recipients = npc
    ? (Object.fromEntries(
        Object.entries(server.persistentSheets).flatMap(([id, s]) => {
          const sheet = server.sheets[s.parent_id];
          return sheet?.dm_only ? [[id, sheet.name]] : [];
        })
      ) as Record<string, string>)
    : (preview?.recipients ?? {});
  return (
    <ModalDialog
      title={
        mode === "give"
          ? "Give inscribed item"
          : respond
            ? "Imbuement request"
            : "Request imbuement"
      }
      description={sigil.item_name + " · " + node.name}
      pending={!!pending}
      onClose={close}
    >
      <div className="stack">
        {respond && sigil.holder_name && <p>Requested by {sigil.holder_name}</p>}
        {mode === "give" ? (
          <p>All sigils and charges travel with this item. Pending requests will be cancelled.</p>
        ) : (
          <p>
            {node.diameter} m{" "}
            {node.rim?.length
              ? "core · " + node.rim.length + " satellites sharing one spell"
              : "diameter"}{" "}
            · Imbuement takes one minute.
          </p>
        )}
        {waiting ? (
          <p>Waiting for {node.recipient_name}.</p>
        ) : (
          <>
            {(!respond || npc) && (
              <Field label={npc ? "Acting NPC" : mode === "give" ? "New holder" : "Imbuer"}>
                <select
                  value={target}
                  onChange={(e) => {
                    setTarget(e.target.value);
                    if (npc) {
                      setPreview(undefined);
                    }
                  }}
                >
                  <option value="">Select character</option>
                  {Object.entries(recipients)
                    .filter(([id]) => mode !== "give" || (id !== actor && id !== "gm:npc"))
                    .map(([id, name]) => (
                      <option key={id} value={id}>
                        {name} · {id}
                      </option>
                    ))}
                </select>
              </Field>
            )}
            {respond && !npc && <p>Imbuing as {node.recipient_name}</p>}
            {mode !== "give" && (
              <p>
                Required spell ·{" "}
                {preview?.spells?.[spell] ??
                  server.actions[spell]?.name ??
                  (spell || "Needs creator review")}
              </p>
            )}
            {respond && preview && !Object.keys(preview.spells ?? {}).length && (
              <p>No matching known spell. Check the Action assignment and spell formula tag.</p>
            )}
            {respond && preview?.quote && (
              <p>
                Cost {preview.mana_cost} mana · {preview.available} available · ×
                {preview.multiplier.toFixed(3)} power
              </p>
            )}
          </>
        )}
        {respond && preview?.quote && preview.mana_cost > (preview.available ?? 0) && (
          <p role="status">Insufficient mana. Decline or refresh after restoring mana.</p>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="sigil-controls">
          {respond && (
            <>
              <button
                className="button"
                disabled={!!pending || (!actor && !npc)}
                onClick={() => submit("decline")}
              >
                Decline
              </button>
              <button className="button" onClick={() => reload(refresh + 1)}>
                Refresh
              </button>
            </>
          )}
          <button
            className="button button--primary"
            disabled={
              !!pending ||
              (respond
                ? !preview?.quote || preview.mana_cost > (preview.available ?? 0)
                : !waiting && !target)
            }
            onClick={() =>
              submit(respond ? "accept" : waiting ? "cancel" : mode === "give" ? "give" : "invite")
            }
          >
            {respond
              ? "Imbue"
              : waiting
                ? "Cancel request"
                : mode === "give"
                  ? "Give item"
                  : "Send request"}
          </button>
        </div>
      </div>
    </ModalDialog>
  );
}
