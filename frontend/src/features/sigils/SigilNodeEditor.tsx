import { useRef, useState, type PointerEvent } from "react";
import type { SigilNodePayload as Circle, SigilPreview } from "@/generated/backendProtocol";
import { Field } from "@/shared/ui/Field";
import {
  fitCircles,
  clearRotation,
  distribute,
  drawingError,
  hierarchy,
  newRoot,
  placeInside,
  translate,
  radius,
  rimCenter,
  x,
  y
} from "./sigilPlacement";
import { descendants, newNode } from "./sigilTree";

interface Props {
  nodes: Circle[];
  node: Circle;
  locked: boolean;
  reviewing?: boolean;
  disabled: boolean;
  preview?: SigilPreview;
  select: (id: string) => void;
  change: (nodes: Circle[]) => void;
}

export function SigilNodeEditor({
  nodes,
  node,
  locked,
  reviewing,
  disabled,
  preview,
  select,
  change
}: Props) {
  const [view, setView] = useState<ReturnType<typeof fitCircles>>();
  const [snap, setSnap] = useState(false);
  const [targetId, setTargetId] = useState("");
  const [moving, setMoving] = useState<Circle[]>();
  const [notice, setNotice] = useState("");
  const tree = hierarchy(nodes);
  const parentOf = (n: Circle) =>
    nodes.find((other) => other.id === tree.find((c) => c.id === n.id)?.parent_id);
  const parent = parentOf(node);
  const drawn = moving ?? nodes;
  const invalid = drawingError(drawn);
  function commit(next: Circle[]) {
    setNotice("");
    change(next);
  }
  const drag = useRef<{
    pointer: number;
    start: DOMPoint;
    rimIndex?: number;
    circle: Circle;
    inverse: DOMMatrix;
  } | null>(null);
  const fit = fitCircles(nodes);
  const frame = view ?? fit;
  const { cx, cy, span } = frame;
  const box = [cx - span / 2, cy - span / 2, span, span].join(" ");
  const zoom = (scale: number) =>
    setView({
      cx: scale < 1 ? x(node) : cx,
      cy: scale < 1 ? y(node) : cy,
      span: Math.min(fit.span * 4, Math.max(fit.span / 20, span * scale))
    });
  function update(patch: Partial<Circle>) {
    if (patch.x !== undefined || patch.y !== undefined) {
      commit(translate(nodes, node, { x: patch.x ?? x(node), y: patch.y ?? y(node) }));
    } else commit(nodes.map((n) => (n.id === node.id ? { ...n, ...patch } : n)));
  }
  function position(e: PointerEvent<SVGSVGElement>) {
    const d = drag.current;
    if (!d || d.pointer !== e.pointerId || disabled || locked) return;
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(d.inverse);
    const grid = (v: number) => (snap ? Math.round(v * 20) / 20 : Number(v.toFixed(6)));
    if (p.x === d.start.x && p.y === d.start.y) return nodes;
    if (d.rimIndex !== undefined) {
      const rim = d.circle.rim!;
      const center = rimCenter(d.circle, rim[d.rimIndex].angle);
      const angle =
        (Math.atan2(
          center.y + p.y - d.start.y - y(d.circle),
          center.x + p.x - d.start.x - x(d.circle)
        ) *
          180) /
        Math.PI;
      const rotation = Math.round((angle - (d.rimIndex * 360) / rim.length) * 100) / 100;
      return nodes.map((n) =>
        n.id === d.circle.id ? { ...n, rim: distribute(rim, rotation) } : n
      );
    }
    return translate(nodes, d.circle, {
      x: grid(x(d.circle) + p.x - d.start.x),
      y: grid(y(d.circle) + p.y - d.start.y)
    });
  }
  function add(kind: "child" | "sibling" | "root" | "copy") {
    const container = kind === "child" ? node : kind === "sibling" ? parent : undefined;
    if (kind === "sibling" && !container) return;
    const extra = {
      ...newNode(null),
      name: kind === "copy" ? node.name + " copy" : "Sigil " + (nodes.length + 1),
      rim: kind === "copy" ? node.rim : [],
      action_id: kind === "copy" ? node.action_id : null,
      diameter: kind === "child" ? node.diameter * 0.3 : kind === "root" ? 1 : node.diameter
    };
    const placed = container
      ? placeInside(nodes, extra, container, true)
      : [...nodes, newRoot(nodes, extra)];
    if (!placed) return setNotice("No space found. Move or shrink the other sigils first.");
    commit(placed);
    setTargetId(node.id);
    select(extra.id);
    setView(undefined);
  }
  function addSatellite() {
    const rim = node.rim ?? [];
    const diameter = Math.min(
      node.diameter * 0.35,
      node.diameter * 0.85 * Math.sin(Math.PI / Math.max(2, rim.length + 1))
    );
    const next = clearRotation(nodes, node, [
      ...rim,
      { angle: 0, diameter: Number(diameter.toPrecision(6)) }
    ]);
    if (!next)
      return setNotice(
        "No clear angle found. Move the sigils or shrink existing satellites first."
      );
    update({ rim: next });
    setView(undefined);
  }
  const selected = preview?.circles?.find((c) => c.id === node.id);
  const connected = preview?.circles?.filter((c) => c.group_id === selected?.group_id) ?? [];
  const branch = descendants(tree, node.id);
  const others = nodes.filter((n) => !branch.has(n.id));
  const target = others.find((n) => n.id === targetId) ?? others[0];
  const label = (id: string) => {
    const i = nodes.findIndex((n) => n.id === id);
    return i < 0 ? "" : i + 1 + ". " + nodes[i].name;
  };
  const siblings = selected?.parent_id
    ? connected.filter((c) => c.id !== node.id && c.parent_id === selected.parent_id)
    : [];
  const children = connected.filter((c) => c.parent_id === node.id);
  function place(kind: "child" | "sibling") {
    const container = kind === "child" ? target : parentOf(target);
    if (!container) return;
    const placed = placeInside(nodes, node, container, false);
    if (!placed) return setNotice("No space found. Move the other sigils or reduce the diameter.");
    commit(placed);
    setView(undefined);
  }
  return (
    <fieldset className="sigil-node-editor stack" disabled={disabled}>
      <legend>Arrangement</legend>
      <div className="sigil-controls">
        <button className="button" onClick={() => zoom(1.5)} aria-label="Zoom out">
          −
        </button>
        <button className="button" onClick={() => setView(undefined)}>
          Fit
        </button>
        <button className="button" onClick={() => zoom(1 / 1.5)} aria-label="Zoom in">
          +
        </button>
        <label>
          <input type="checkbox" checked={snap} onChange={(e) => setSnap(e.target.checked)} />
          Snap to 0.05 m
        </label>
      </div>
      {!locked && (
        <div className="sigil-controls">
          <button className="button" disabled={node.diameter <= 0} onClick={() => add("child")}>
            Add child
          </button>
          <button
            className="button"
            disabled={!parent || node.diameter <= 0}
            onClick={() => add("sibling")}
          >
            Add sibling
          </button>
          <button className="button" disabled={node.diameter <= 0} onClick={addSatellite}>
            Add satellite
          </button>
          <button className="button button--secondary" onClick={() => add("root")}>
            Add root sigil
          </button>
        </div>
      )}
      <svg
        className={moving && invalid ? "sigil-plane invalid" : "sigil-plane"}
        viewBox={box}
        aria-label="Inscription diagram in meters"
        onPointerDown={(e) => {
          if (e.button !== 0 || drag.current || disabled) return;
          const id = (e.target as SVGElement).getAttribute("data-id");
          const picked = nodes.find((n) => n.id === id);
          if (!picked) return;
          e.preventDefault();
          setNotice("");
          select(picked.id);
          const inverse = e.currentTarget.getScreenCTM()?.inverse();
          if (locked || !inverse) return;
          const start = new DOMPoint(e.clientX, e.clientY).matrixTransform(inverse);
          const index = (e.target as SVGElement).getAttribute("data-rim");
          drag.current = {
            pointer: e.pointerId,
            circle: picked,
            start,
            inverse,
            rimIndex: index === null ? undefined : Number(index)
          };
          setView(frame);
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          const next = position(e);
          if (next) setMoving(next);
        }}
        onPointerUp={(e) => {
          const next = position(e);
          if (!next) return;
          const error = drawingError(next);
          if (error) setNotice(error + " Move cancelled.");
          else if (next !== nodes) commit(next);
          drag.current = null;
          setMoving(undefined);
        }}
        onLostPointerCapture={(e) => {
          if (drag.current?.pointer !== e.pointerId) return;
          drag.current = null;
          setMoving(undefined);
        }}
      >
        {drawn
          .slice()
          .sort((a, b) => b.diameter - a.diameter)
          .map((n) => (
            <circle
              key={n.id}
              data-id={n.id}
              cx={x(n)}
              cy={y(n)}
              r={radius(n)}
              className={
                n.id === node.id
                  ? "selected"
                  : !moving && connected.some((c) => c.id === n.id)
                    ? "linked"
                    : ""
              }
              vectorEffect="non-scaling-stroke"
            />
          ))}
        {drawn.flatMap((n) =>
          (n.rim ?? []).map((r, i) => {
            const center = rimCenter(n, r.angle);
            return (
              <circle
                key={n.id + "-rim-" + i}
                data-id={n.id}
                data-rim={i}
                cx={center.x}
                cy={center.y}
                r={Math.max(0, r.diameter / 2)}
                className={n.id === node.id ? "rim selected" : "rim"}
                vectorEffect="non-scaling-stroke"
              />
            );
          })
        )}
        {drawn.map((n, i) => (
          <text
            key={n.id}
            x={x(n)}
            y={y(n) - radius(n) * 0.7}
            textAnchor="middle"
            dominantBaseline="middle"
            pointerEvents="none"
            fill="var(--text)"
            fontSize={Math.min(span * 0.04, radius(n) * 0.3)}
          >
            {i + 1}
          </text>
        ))}
      </svg>
      {(invalid || notice) && <p role="alert">{invalid || notice}</p>}
      <div className="sigil-relationship" role="status">
        <strong>{label(node.id)}</strong>
        {moving ? (
          " · Moving"
        ) : selected ? (
          <>
            {selected.parent_id && " · Child of " + label(selected.parent_id)}
            {!!children.length && " · Parent of " + children.map((c) => label(c.id)).join(", ")}
            {!!siblings.length && " · Sibling of " + siblings.map((c) => label(c.id)).join(", ")}
            {!selected.parent_id && " · Root sigil"}
            <p>
              {connected.length} in array · {selected.area.toFixed(3)} m² · ×
              {selected.multiplier.toFixed(3)} power
            </p>
          </>
        ) : nodes.some((n) => !n.name.trim() || n.diameter <= 0) ? (
          " · Each sigil needs a name and positive diameter."
        ) : (
          " · Awaiting preview"
        )}
      </div>
      <p className="muted">
        Drag a core to move its descendants with it. Leave a gap between sigils. Only a child can
        have siblings.
        {node.rim?.length
          ? " Drag any satellite to rotate the whole set. The core is empty. All satellites share one spell, charge and roll."
          : " Add a satellite to make this sigil composite."}
      </p>
      <Field label={node.rim?.length ? "Spell for all satellites" : "Required spell"}>
        <select
          value={node.action_id ?? ""}
          disabled={locked && !!node.action_id}
          onChange={(e) => update({ action_id: e.target.value || null })}
        >
          <option value="">Choose a spell Action</option>
          {node.action_id && !preview?.spells?.[node.action_id] && (
            <option value={node.action_id}>{node.action_id}</option>
          )}
          {Object.entries(preview?.spells ?? {}).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </Field>
      {!!node.rim?.length && (
        <Field label="Satellite rotation (°)">
          <input
            type="number"
            step="any"
            disabled={locked}
            value={Number(node.rim[0].angle.toFixed(6))}
            onChange={(e) => update({ rim: distribute(node.rim!, Number(e.target.value)) })}
          />
        </Field>
      )}
      {(node.rim ?? []).map((r, i) => (
        <div className="sigil-controls" key={i}>
          <strong>
            Satellite {i + 1} · {Number(r.angle.toFixed(2))}°
          </strong>
          <Field label="Diameter (m)">
            <input
              type="number"
              disabled={locked}
              step="any"
              min={0}
              max={node.diameter}
              value={r.diameter}
              onChange={(e) => {
                update({
                  rim: node.rim?.map((entry, j) =>
                    i === j ? { ...entry, diameter: Number(e.target.value) } : entry
                  )
                });
                setView(undefined);
              }}
            />
          </Field>
          <button
            className="button"
            disabled={locked}
            onClick={() => {
              const remaining = node.rim!.filter((_, j) => j !== i);
              update({ rim: clearRotation(nodes, node, remaining) ?? distribute(remaining) });
              setView(undefined);
            }}
          >
            Remove satellite
          </button>
        </div>
      ))}
      <div className="sigil-tree">
        {nodes.map((n, i) => (
          <button
            key={n.id}
            className="button button--secondary"
            aria-pressed={node.id === n.id}
            onClick={() => {
              setNotice("");
              select(n.id);
            }}
          >
            {i + 1}. {n.name} · {n.diameter} m ·{" "}
            {n.charge?.spell_name ||
              (n.invitation
                ? "Pending"
                : (n.action_id && preview?.spells?.[n.action_id]) || "Empty")}
          </button>
        ))}
      </div>
      <div className="sigil-controls">
        <Field label="Sigil name">
          <input
            disabled={reviewing}
            value={node.name}
            onChange={(e) => update({ name: e.target.value })}
          />
        </Field>
        {(["diameter", "x", "y"] as const).map((k) => (
          <Field key={k} label={k === "diameter" ? "Core diameter (m)" : k.toUpperCase() + " (m)"}>
            <input
              type="number"
              disabled={locked}
              step="any"
              value={node[k] ?? 0}
              onChange={(e) => {
                setView(undefined);
                update({ [k]: Number(e.target.value) });
              }}
            />
          </Field>
        ))}
      </div>
      {!locked && target && (
        <>
          <div className="sigil-controls">
            <Field label="Relative to">
              <select value={target.id} onChange={(e) => setTargetId(e.target.value)}>
                {others.map((n) => (
                  <option key={n.id} value={n.id}>
                    {label(n.id)}
                  </option>
                ))}
              </select>
            </Field>
            <button
              className="button"
              disabled={node.diameter <= 0 || node.diameter >= target.diameter}
              onClick={() => place("child")}
            >
              Place as child
            </button>
            <button
              className="button"
              disabled={node.diameter <= 0 || !parentOf(target)}
              onClick={() => place("sibling")}
            >
              Place as sibling
            </button>
          </div>
          {node.diameter >= target.diameter && (
            <p className="muted">
              To place this sigil inside {target.name}, set its diameter below {target.diameter} m.
            </p>
          )}
        </>
      )}
      {locked ? (
        <p>Discharge all sigils and restore standard activation before changing the drawing.</p>
      ) : (
        <div className="sigil-controls">
          <button className="button" disabled={node.diameter <= 0} onClick={() => add("copy")}>
            Duplicate sigil
          </button>
          <button
            className="button"
            disabled={nodes.length < 2}
            onClick={() => {
              const rest = nodes.filter((n) => n.id !== node.id);
              setView(undefined);
              change(rest);
              select(rest[0].id);
            }}
          >
            Remove sigil
          </button>
        </div>
      )}
    </fieldset>
  );
}
