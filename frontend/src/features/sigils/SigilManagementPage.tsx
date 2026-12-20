import { useContext, useEffect, useState } from "react";
import { useAppStore } from "@/app/state/useAppStore";
import type { SigilPayload, SigilPreview } from "@/generated/backendProtocol";
import type { GameClient } from "@/hooks/useGameClient";
import {
  buildDeleteSigilRequest,
  buildSaveSigilRequest,
  buildSigilNodeRequest
} from "@/infrastructure/ws/requestBuilders";
import { CatalogEditorLayout } from "@/shared/ui/CatalogEditorLayout";
import { Field } from "@/shared/ui/Field";
import { Panel } from "@/shared/ui/Panel";
import { confirmDestructiveAction } from "@/shared/ui/confirmDestructiveAction";
import { makeId } from "@/shared/utils/id";
import { canAuthorSigils } from "./sigilAccess";
import { drawingError } from "./sigilPlacement";
import { newNode } from "./sigilTree";
import { SigilItemBinding } from "./SigilItemBinding";
import { SigilNodeEditor } from "./SigilNodeEditor";
import { SigilPlayerAccess } from "./SigilPlayerAccess";
import { OpenSigilDialog } from "./sigilDialogContext";
import { SigilInteraction } from "./SigilInteraction";
import "./sigils.css";

function positions(draft: SigilPayload) {
  return draft.nodes.map(({ id, name, diameter, x, y, rim, action_id }) => ({
    id,
    name,
    diameter,
    x,
    y,
    rim,
    action_id
  }));
}

export function SigilManagementPage({ client }: { client: GameClient }): JSX.Element {
  const { state } = useAppStore();
  const { sigils, role, persistentSheets, sheets } = state.serverState;
  const gm = role === "gm";
  const canCreate = canAuthorSigils(state);
  const [holder, setHolder] = useState(state.uiState.activeSheetId ?? "");
  const actor = gm ? holder : (state.uiState.activeSheetId ?? "");
  const [draft, setDraft] = useState<SigilPayload>();
  const [selected, select] = useState("");
  const [dirty, mark] = useState(false);
  const [error, setError] = useState("");
  const [pending, wait] = useState("");
  const [preview, show] = useState<SigilPreview>();
  const open = useContext(OpenSigilDialog);
  const saved = draft ? sigils[draft.id] : undefined;
  const node = draft?.nodes.find((n) => n.id === selected) ?? draft?.nodes[0];
  const reviewing = !!Object.keys(draft?.proposals ?? {}).length;
  const custom = !!Object.keys(draft?.custom_actions ?? {}).length;
  const locked = reviewing || custom || !!draft?.nodes.some((n) => n.charge);
  const conflict = dirty && draft?.revision !== undefined && saved?.revision !== draft.revision;
  const available = Object.values(sigils).filter(
    (s) => gm || (s.creator_id === actor && s.owner_instance_id === actor)
  );
  function load(value?: SigilPayload) {
    setDraft(value);
    select(Object.keys(value?.proposals ?? {})[0] ?? value?.nodes[0]?.id ?? "");
    mark(false);
    setError("");
  }
  function change(value: SigilPayload) {
    setDraft(value);
    mark(true);
    setError("");
  }
  function leave() {
    return !dirty || window.confirm("Discard unsaved changes?");
  }
  useEffect(() => {
    if (
      !canCreate ||
      (!gm &&
        draft &&
        (draft.owner_instance_id !== actor ||
          (draft.revision !== undefined && (!saved || saved.owner_instance_id !== actor))))
    ) {
      load();
      return;
    }
    if (!dirty && !pending && draft !== saved) setDraft(saved);
  }, [saved, dirty, pending, canCreate, gm, actor, draft]);
  useEffect(
    () =>
      client.onEvent((event) => {
        if (!pending || !("requestId" in event) || event.requestId !== pending) return;
        if (event.type === "error") {
          wait("");
          setError(event.message);
        }
        if (event.type === "snapshot" || event.type === "ack") {
          wait("");
          mark(false);
        }
      }),
    [client, pending]
  );
  useEffect(() => {
    show(undefined);
    if (
      !draft ||
      !canCreate ||
      !!drawingError(draft.nodes) ||
      !draft.nodes.every(
        (n) => n.name.trim() && n.diameter > 0 && (n.rim ?? []).every((r) => r.diameter > 0)
      )
    )
      return;
    const id = makeId("request");
    const stop = client.onEvent((event) => {
      if (!("requestId" in event) || event.requestId !== id) return;
      if (event.type === "sigil_preview") show(event.preview);
      if (event.type === "error") setError(event.message);
    });
    const t = setTimeout(
      () =>
        client.sendProtocolRequest(
          buildSigilNodeRequest(
            "preview_sigil",
            {
              mode: "layout",
              sigil_id: draft.id,
              instance_id: draft.owner_instance_id,
              node_id: draft.nodes[0].id,
              nodes: positions(draft)
            },
            id
          ),
          "Preview arrangement"
        ),
      180
    );
    return () => {
      clearTimeout(t);
      stop();
    };
  }, [draft, client, canCreate]);
  if (!canCreate) return <></>;
  function submit(request: Parameters<GameClient["sendProtocolRequest"]>[0], label: string) {
    setError("");
    wait(request.request_id!);
    client.sendProtocolRequest(request, label);
  }
  function save() {
    if (!draft || !draft.item_relationship_id) return setError("Select an inventory copy.");
    if (draft.nodes.some((n) => !n.action_id)) return setError("Choose a spell for every sigil.");
    if (
      !draft.nodes.every(
        (n) => n.name.trim() && n.diameter > 0 && (n.rim ?? []).every((r) => r.diameter > 0)
      )
    )
      return setError("Each sigil needs a name and every circle needs a positive diameter.");
    if (
      draft.nodes.some((n) => n.invitation) &&
      !window.confirm("Saving cancels pending imbuement requests. Continue?")
    )
      return;
    submit(
      buildSaveSigilRequest(
        {
          sigil_id: draft.id,
          owner_instance_id: draft.owner_instance_id,
          expected_revision: draft.revision ?? null,
          item_relationship_id: draft.item_relationship_id,
          location: draft.location,
          nodes: positions(draft)
        },
        makeId("request")
      ),
      "Save sigil"
    );
  }
  function create(source?: SigilPayload) {
    if (!leave()) return;
    const circles = source
      ? source.nodes.map((n) => ({
          ...newNode(null),
          name: n.name,
          x: n.x,
          y: n.y,
          diameter: n.diameter,
          rim: n.rim,
          action_id: n.action_id
        }))
      : [newNode(null)];
    change({
      id: makeId("sigil"),
      owner_instance_id: source?.owner_instance_id ?? actor,
      nodes: circles,
      location: source?.location ?? ""
    });
    select(circles[0].id);
  }
  return (
    <Panel
      title="Sigil Management"
      variant="workspace"
      className="sigil-workspace"
      subtitle="Draw an inscription on an inventory copy."
      actions={
        <button
          className="button button--primary"
          disabled={!actor || !!pending}
          onClick={() => create()}
        >
          Create sigil
        </button>
      }
    >
      {gm && (
        <details className="authoring-disclosure sigil-access-disclosure">
          <summary>Player creation access</summary>
          <SigilPlayerAccess client={client} />
        </details>
      )}
      <CatalogEditorLayout
        catalogLabel="Sigils"
        editorClassName="authoring-workspace__editor--vertical"
        catalog={
          <div className="sigil-list">
            {gm && (
              <Field label="Holder for new inscription">
                <select value={actor} onChange={(e) => setHolder(e.target.value)}>
                  <option value="">Select character</option>
                  {Object.entries(persistentSheets).map(([id, s]) => (
                    <option key={id} value={id}>
                      {sheets[s.parent_id]?.name} · {id}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            {available.map((s) => (
              <button
                className="button button--secondary"
                key={s.id}
                disabled={!!pending}
                aria-pressed={draft?.id === s.id}
                onClick={() => {
                  if (leave()) load(s);
                }}
              >
                {s.nodes[0].name} · {s.item_name} · {s.nodes.filter((n) => n.charge).length}/
                {s.nodes.length} charged{" "}
                {Object.keys(s.proposals ?? {}).length > 0 && " · Pending GM review"}
              </button>
            ))}
            {!available.length && <p>No inscriptions in hand.</p>}
          </div>
        }
      >
        {draft && node ? (
          <div className="sigil-editor stack">
            <h3>{draft.item_name || "New inscription"}</h3>
            {gm && draft.holder_name && <p>Held by {draft.holder_name}</p>}
            {error && <p role="alert">{error}</p>}
            {draft.legacy && (
              <p role="alert">
                Legacy inscription. Historical casting values are unavailable. Discard old charges,
                check positions and save before requesting new spells.
              </p>
            )}
            {conflict && <p role="alert">The item changed. Reload to continue.</p>}
            <SigilItemBinding
              sigil={draft}
              disabled={!!pending || (!!saved && !draft.legacy)}
              onChange={(id) => change({ ...draft, item_relationship_id: id })}
            />
            {reviewing ? (
              <p>Finish GM review before editing the inscription.</p>
            ) : custom ? (
              <p>
                To edit the layout, spells or location, have the GM restore standard activation
                first.
              </p>
            ) : null}
            <Field label="Inscription location">
              <input
                disabled={!!pending || reviewing || custom}
                value={draft.location ?? ""}
                placeholder="Along the blade, on the floor…"
                onChange={(e) => change({ ...draft, location: e.target.value })}
              />
            </Field>
            <SigilNodeEditor
              key={draft.id}
              nodes={draft.nodes}
              node={node}
              locked={locked}
              reviewing={reviewing}
              disabled={!!pending}
              select={select}
              preview={preview}
              change={(nodes) => change({ ...draft, nodes })}
            />
            {dirty ? (
              <p>Save before requesting imbuement.</p>
            ) : node.charge ? (
              <div className="sigil-controls">
                <p>
                  {node.charge.spell_name} · {node.charge.mana_paid} mana paid ·{" "}
                  {node.charge.imbuer_instance_id}
                </p>
                <button
                  className="button"
                  disabled={!!pending}
                  onClick={() => {
                    if (
                      confirmDestructiveAction({
                        action: "Remove",
                        subject: node.name,
                        consequence: "Discard the charge without a mana refund."
                      })
                    )
                      submit(
                        buildSigilNodeRequest(
                          "discharge_sigil",
                          {
                            sigil_id: draft.id,
                            node_id: node.id,
                            instance_id: draft.owner_instance_id
                          },
                          makeId("request")
                        ),
                        "Discard charge"
                      );
                  }}
                >
                  Discard charge
                </button>
              </div>
            ) : (
              !draft.legacy && (
                <button
                  className="button"
                  disabled={!!pending || !node.action_id}
                  onClick={() => open({ sigilId: draft.id, nodeId: node.id, mode: "invite" })}
                >
                  {node.invitation ? "View request" : "Request imbuement"}
                </button>
              )
            )}
            {!dirty && !draft.legacy && node.group_id && (
              <SigilInteraction
                key={draft.id + ":" + node.group_id + ":" + draft.revision}
                client={client}
                sigil={draft}
                group={node.group_id}
                pending={!!pending}
                submit={submit}
              />
            )}
            <div className="sigil-controls sigil-editor__actions">
              <button
                className="button button--primary"
                disabled={
                  !!pending || conflict || !!drawingError(draft.nodes) || (!dirty && !draft.legacy)
                }
                onClick={save}
              >
                Save configuration
              </button>
              <button
                className="button"
                disabled={!!pending}
                onClick={() => {
                  if (leave()) load(saved);
                }}
              >
                Reload
              </button>
              <button className="button" disabled={!!pending} onClick={() => create(draft)}>
                Duplicate to another item
              </button>
              {saved && (
                <button
                  className="button button--danger"
                  disabled={!!pending || dirty}
                  onClick={() => {
                    if (
                      confirmDestructiveAction({
                        action: "Delete",
                        subject: draft.nodes[0].name,
                        consequence: "Remove the inscription and all stored charges."
                      })
                    )
                      submit(
                        buildDeleteSigilRequest(draft.id, draft.revision ?? 0, makeId("request")),
                        "Delete sigil"
                      );
                  }}
                >
                  Delete sigil
                </button>
              )}
            </div>
          </div>
        ) : (
          <p>Select an inscription or create one.</p>
        )}
      </CatalogEditorLayout>
    </Panel>
  );
}
