import { useEffect, useRef, type CSSProperties, type KeyboardEvent } from "react";
import { Field } from "@/shared/ui/Field";
import type { ResourceEditorAction } from "@/features/sheets/resourceEditorRequests";
import {
  DISPLAY_NAMES,
  PLAYER_HEALTH_DAMAGE_TYPES,
  type HealthDamageType,
  type ResourceKey,
  RESOURCE_KEYS
} from "@/features/sheets/sheetDisplay";

export function SheetResourceHeader({
  maximums,
  resources,
  editingResource,
  resourceDraftModifier,
  healthDamageType,
  resourceEditorError,
  onBeginResourceEdit,
  onResourceDraftModifierChange,
  onHealthDamageTypeChange,
  onSubmitResourceEdit,
  onCancelResourceEdit,
  onResourceEditorKeyDown
}: {
  maximums: Record<ResourceKey, number>;
  resources: Record<ResourceKey, number>;
  editingResource: ResourceKey | null;
  resourceDraftModifier: string;
  healthDamageType: HealthDamageType;
  resourceEditorError: string | null;
  onBeginResourceEdit: (key: ResourceKey) => void;
  onResourceDraftModifierChange: (value: string) => void;
  onHealthDamageTypeChange: (value: HealthDamageType) => void;
  onSubmitResourceEdit: (action: ResourceEditorAction) => void;
  onCancelResourceEdit: () => void;
  onResourceEditorKeyDown: (event: KeyboardEvent<HTMLInputElement>, key: ResourceKey) => void;
}): JSX.Element {
  const resourceGridRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!editingResource) {
      return;
    }

    const handlePointerDown = (event: PointerEvent): void => {
      const activeCard = resourceGridRef.current?.querySelector(
        `.resource-card--${editingResource}`
      );
      if (event.target instanceof Node && activeCard?.contains(event.target)) {
        return;
      }
      onCancelResourceEdit();
    };

    document.addEventListener("pointerdown", handlePointerDown);
    return () => document.removeEventListener("pointerdown", handlePointerDown);
  }, [editingResource, onCancelResourceEdit]);

  return (
    <div className="resource-grid resource-grid--header" ref={resourceGridRef}>
      {RESOURCE_KEYS.map((key) => {
        const baseValue = maximums[key];
        const currentValue = resources[key];
        const isHealth = key === "health";
        const editorId = `resource-editor-${key}`;
        const errorId = `${editorId}-error`;
        const hintId = `${editorId}-hint`;
        const fillPercent =
          baseValue > 0 ? Math.max(0, Math.min(100, (currentValue / baseValue) * 100)) : 0;
        const remainingRatio = fillPercent / 100;
        const identityPercent = baseValue > 0 ? (1 - (1 - remainingRatio) ** 2) * 100 : 100;
        return (
          <article
            key={key}
            className={`resource-card resource-card--${key}`}
            style={
              {
                "--resource-fill": `${fillPercent}%`,
                "--resource-identity-weight": `${identityPercent}%`
              } as CSSProperties
            }
          >
            <button
              type="button"
              className="resource-card__trigger"
              onClick={() => onBeginResourceEdit(key)}
              aria-label={`Edit ${DISPLAY_NAMES[key]}. Current ${currentValue} of ${baseValue}.`}
              aria-expanded={editingResource === key}
              aria-controls={editorId}
            >
              <span className="resource-card__top">
                <span className="resource-card__label">{DISPLAY_NAMES[key]}</span>
                <strong className="resource-card__value">
                  {currentValue} / {baseValue}
                </strong>
              </span>
              <span className="resource-card__meter" aria-hidden="true">
                <span className="resource-card__meter-fill" />
              </span>
            </button>

            {editingResource === key ? (
              <div
                className={`stat-editor stat-editor--resource-popover stat-editor--resource-popover-${key}`}
                id={editorId}
                role="group"
                aria-label={`Edit ${DISPLAY_NAMES[key]}`}
              >
                <Field label={isHealth ? "Health Amount" : "Mana Modifier"}>
                  <input
                    value={resourceDraftModifier}
                    onChange={(event) => onResourceDraftModifierChange(event.target.value)}
                    onKeyDown={(event) => onResourceEditorKeyDown(event, key)}
                    inputMode="numeric"
                    placeholder={isHealth ? "10" : "+10 or -10"}
                    aria-describedby={resourceEditorError ? errorId : hintId}
                    aria-invalid={Boolean(resourceEditorError)}
                    autoFocus
                  />
                </Field>
                {isHealth ? (
                  <Field label="Damage Type">
                    <select
                      value={healthDamageType}
                      onChange={(event) =>
                        onHealthDamageTypeChange(event.target.value as HealthDamageType)
                      }
                      aria-label="Health adjustment damage type"
                    >
                      <option value="">Select damage type</option>
                      {PLAYER_HEALTH_DAMAGE_TYPES.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                  </Field>
                ) : null}
                {isHealth ? (
                  <div className="stat-editor__health-actions">
                    <button
                      type="button"
                      className="button button--danger"
                      onClick={() => onSubmitResourceEdit("damage")}
                    >
                      Damage
                    </button>
                    <button
                      type="button"
                      className="button"
                      onClick={() => onSubmitResourceEdit("heal")}
                    >
                      Heal
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    className="button"
                    onClick={() => onSubmitResourceEdit("adjustMana")}
                  >
                    Apply
                  </button>
                )}
                {resourceEditorError ? (
                  <p className="error-text stat-editor__error" id={errorId} role="alert">
                    {resourceEditorError}
                  </p>
                ) : isHealth ? (
                  <p className="muted stat-editor__hint" id={hintId}>
                    Damage requires a type and accounts for resistance.
                  </p>
                ) : (
                  <p className="muted stat-editor__hint" id={hintId}>
                    Updates active value only.
                  </p>
                )}
              </div>
            ) : null}
          </article>
        );
      })}
    </div>
  );
}
