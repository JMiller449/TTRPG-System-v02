import { useEffect, useState } from "react";
import { useAppStore } from "@/app/state/useAppStore";
import { ActionEditorForm } from "@/features/actions/components/ActionEditorForm";
import { buildLoadActionFormulaAuthoringMetadataSubmission } from "@/features/actions/actionAuthoringRequests";
import {
  getActionEditorValidationError,
  toActionDefinitionPayload,
  toActionEditorValues,
  type ActionEditorValues
} from "@/features/actions/actionEditorValues";
import type {
  SigilPayload,
  SigilPreview,
  ActionDefinitionPayload
} from "@/generated/backendProtocol";
import type { GameClient } from "@/hooks/useGameClient";
import { buildSigilNodeRequest } from "@/infrastructure/ws/requestBuilders";
import { makeId } from "@/shared/utils/id";
import { Field } from "@/shared/ui/Field";

type Props = {
  client: GameClient;
  sigil: SigilPayload;
  group: string;
  pending: boolean;
  submit: (request: Parameters<GameClient["sendProtocolRequest"]>[0], label: string) => void;
};

function editorValues(draft: ActionDefinitionPayload): ActionEditorValues {
  return {
    name: draft.name,
    notes: draft.notes ?? "",
    rollModeKind: draft.roll_mode_kind ?? "none",
    steps: structuredClone(draft.steps ?? []),
    attributes: {},
    proficiencies: []
  };
}

export function SigilInteraction({ client, sigil, group, submit, pending }: Props) {
  const {
    state: { serverState: server, uiState }
  } = useAppStore();
  const gm = server.role === "gm";
  const [preview, setPreview] = useState<SigilPreview>();
  const [values, setValues] = useState<ActionEditorValues>();
  const [error, setError] = useState("");
  const [attempted, attempt] = useState(false);
  const proposal = sigil.proposals?.[group];
  const customId = sigil.custom_actions?.[group];
  const base = {
    sigil_id: sigil.id,
    node_id: group,
    instance_id: sigil.owner_instance_id,
    expected_revision: sigil.revision ?? 0
  };
  const [requestId, request] = useState("");
  useEffect(() => {
    if (!requestId) return;
    const unsubscribe = client.onEvent((event) => {
      if (!("requestId" in event) || event.requestId !== requestId) return;
      if (event.type === "error") setError(event.message);
      if (event.type === "sigil_preview" && event.preview.draft_action) {
        setPreview(event.preview);
        setValues(editorValues(event.preview.draft_action));
      }
    });
    client.sendProtocolRequest(
      buildSigilNodeRequest(
        "preview_sigil",
        {
          sigil_id: sigil.id,
          node_id: group,
          instance_id: sigil.owner_instance_id,
          mode: "interaction"
        },
        requestId
      ),
      "Load activation inputs"
    );
    return unsubscribe;
  }, [client, requestId, sigil.id, group, sigil.owner_instance_id]);
  function start() {
    if (!uiState.actionFormulaAuthoringMetadata) {
      const metadata = buildLoadActionFormulaAuthoringMetadataSubmission();
      client.sendProtocolRequest(metadata.request, metadata.label);
    }
    setError("");
    request(makeId("request"));
  }
  function review(decision: "approve" | "reject" | "standard") {
    submit(
      buildSigilNodeRequest("review_sigil_action", { ...base, decision }, makeId("request")),
      "Review sigil Action"
    );
  }
  const validationError = values ? getActionEditorValidationError(values) : null;
  function describeInput(id: string) {
    const parts = /^input_circle_(\d+)_(.+)$/.exec(id);
    if (!parts) return "Stored result";
    const slot = Number(parts[1]);
    const node = sigil.nodes.filter((n) => n.group_id === group)[slot];
    const spell = node?.action_id && server.actions[node.action_id]?.name;
    return [node?.name, spell, parts[2]].filter(Boolean).join(" · ");
  }
  function describe(source: { text: string } | { formula_id: string }) {
    return "text" in source
      ? source.text
      : (server.formulas[source.formula_id]?.formula.text ?? "Missing formula");
  }
  return (
    <section className="sigil-details-section stack" aria-label="Activation">
      <h3>
        Activation · {customId ? (server.actions[customId]?.name ?? "Missing Action") : "Standard"}
      </h3>
      {error && <p role="alert">{error}</p>}
      {proposal ? (
        <div className="stack">
          <strong>Pending GM approval · {proposal.name}</strong>
          <p>{proposal.notes}</p>
          <ol>
            {proposal.steps?.map((step) => (
              <li key={step.step_id}>
                {step.type === "calculate_value"
                  ? "@" +
                    step.variable_id +
                    " = " +
                    (step.step_id.startsWith("input_")
                      ? describeInput(step.step_id)
                      : describe(step.value))
                  : step.type === "send_roll"
                    ? step.title +
                      " · " +
                      step.rolls.map((r) => r.label + " = " + describe(r.value)).join(", ")
                    : step.type === "send_message"
                      ? (step.step_id.startsWith("keep_") ? "Keep " : "Message · ") +
                        describe(step.message)
                      : step.type === "apply_augmentation"
                        ? "Apply effect · " + step.augmentation_id
                        : step.type === "apply_condition_preset"
                          ? "Apply condition · " + step.condition_id
                          : step.type}
              </li>
            ))}
          </ol>
          {gm && (
            <div className="sigil-controls">
              <button className="button" disabled={pending} onClick={() => review("approve")}>
                Approve and create Action
              </button>
              <button
                className="button button--secondary"
                disabled={pending}
                onClick={() => review("reject")}
              >
                Reject proposal
              </button>
            </div>
          )}
        </div>
      ) : values && preview ? (
        <div className="stack">
          <p>
            Remove effects you want to replace. Move the others into order. Type @ in a formula to
            use a stored result. Each result includes its power multiplier.
          </p>
          {!!preview.templates?.length && (
            <Field label="Start from approved Action">
              <select
                value=""
                onChange={(e) => {
                  const template = server.actions[e.target.value];
                  if (template) setValues(toActionEditorValues(template));
                }}
              >
                <option value="">Choose a compatible template</option>
                {preview.templates.map((id) => (
                  <option value={id} key={id}>
                    {server.actions[id]?.name ?? id}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <ActionEditorForm
            editingActionId={null}
            values={values}
            onChange={setValues}
            sigilInputs={preview.inputs ?? {}}
            metadata={uiState.actionFormulaAuthoringMetadata}
            proficiencies={[]}
            formulas={Object.values(server.formulas)}
            conditions={Object.values(server.conditionPresets)}
            standaloneEffects={Object.values(server.standaloneEffects)}
            attributesEditor={null}
            validationError={validationError}
            validationAttempted={attempted}
            pending={pending}
            onCancel={() => {
              setValues(undefined);
              request("");
            }}
            onSubmit={() => {
              attempt(true);
              if (!validationError)
                submit(
                  buildSigilNodeRequest(
                    "propose_sigil_action",
                    {
                      ...base,
                      action: toActionDefinitionPayload(values, "draft")
                    },
                    makeId("request")
                  ),
                  "Propose sigil Action"
                );
            }}
          />
        </div>
      ) : (
        <div className="sigil-controls">
          <button className="button button--secondary" disabled={pending} onClick={start}>
            Configure custom activation
          </button>
          {gm && customId && (
            <button
              className="button button--secondary"
              disabled={pending}
              onClick={() => review("standard")}
            >
              Restore standard activation
            </button>
          )}
        </div>
      )}
    </section>
  );
}
