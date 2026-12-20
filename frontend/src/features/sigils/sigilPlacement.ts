import { descendants } from "./sigilTree";
import type { SigilNodePayload as Circle } from "@/generated/backendProtocol";

export const x = (n: Circle) => n.x ?? 0;
export const y = (n: Circle) => n.y ?? 0;
export const radius = (n: Circle) => Math.max(0, n.diameter / 2);

// Local hit testing and placement hints only. The server validates the drawing
// and supplies array membership, area and power for the saved inscription.
export function rimCenter(owner: Circle, angle: number) {
  const radians = (angle * Math.PI) / 180;
  return {
    x: x(owner) + radius(owner) * Math.cos(radians),
    y: y(owner) + radius(owner) * Math.sin(radians)
  };
}

export function fitCircles(owners: Circle[]) {
  const nodes = owners.flatMap((owner) => [
    owner,
    ...(owner.rim ?? []).map((r) => ({
      ...owner,
      ...rimCenter(owner, r.angle),
      diameter: r.diameter
    }))
  ]);
  const left = Math.min(...nodes.map((n) => x(n) - radius(n)));
  const right = Math.max(...nodes.map((n) => x(n) + radius(n)));
  const top = Math.min(...nodes.map((n) => y(n) - radius(n)));
  const bottom = Math.max(...nodes.map((n) => y(n) + radius(n)));
  return {
    cx: (right + left) / 2,
    cy: (bottom + top) / 2,
    span: Math.max(right - left, bottom - top, 0.01) * 1.35
  };
}

type Satellites = NonNullable<Circle["rim"]>;
export function distribute(rim: Satellites, rotation = rim[0]?.angle ?? 0) {
  return rim.map((r, i) => ({
    ...r,
    angle: (((rotation + (i * 360) / rim.length) % 360) + 360) % 360
  }));
}

// Prefer the current rotation, then try nearby orientations. Preserve all
// existing diameters and only rotate the set as a unit.
export function clearRotation(nodes: Circle[], node: Circle, rim: Satellites) {
  const start = rim[0]?.angle ?? 0;
  for (let step = 0; step < 72; step++) {
    const offset = Math.ceil(step / 2) * (step % 2 === 1 ? 5 : -5);
    const rotated = distribute(rim, start + offset);
    if (!drawingError(nodes.map((n) => (n.id === node.id ? { ...n, rim: rotated } : n))))
      return rotated;
  }
}

// Round only proposed coordinates. Keep user-entered positions intact.
function proposed(value: number) {
  return Number(value.toFixed(6)) || Number(value.toPrecision(6));
}

function disks(n: Circle) {
  return [
    n,
    ...(n.rim ?? []).map((r) => ({ ...n, ...rimCenter(n, r.angle), diameter: r.diameter }))
  ];
}
function apart(a: Circle, b: Circle) {
  return Math.hypot(x(a) - x(b), y(a) - y(b)) > (radius(a) + radius(b)) * (1 + 1e-14);
}
function contains(core: Circle, shape: Circle[]) {
  return shape.every(
    (c) => Math.hypot(x(core) - x(c), y(core) - y(c)) + radius(c) < radius(core) * (1 - 1e-14)
  );
}

export function hierarchy(nodes: Circle[]) {
  return nodes.map((n) => {
    const shape = disks(n);
    let parent: Circle | undefined;
    for (const other of nodes) {
      if (
        other.diameter > n.diameter &&
        (!parent || other.diameter < parent.diameter) &&
        contains(other, shape)
      )
        parent = other;
    }
    return { ...n, parent_id: parent?.id ?? null };
  });
}

export function drawingError(nodes: Circle[]) {
  const shapes = nodes.map(disks);
  for (const [i, shape] of shapes.entries()) {
    const [core, ...satellites] = shape;
    if (shape.some((c) => c.diameter <= 0)) return "Every circle needs a positive diameter.";
    if (satellites.some((c) => c.diameter >= core.diameter))
      return "Satellites must be smaller than their core.";
    const angles = (core.rim ?? []).map((r) => ((r.angle % 360) + 360) % 360).sort((a, b) => a - b);
    if (
      angles.some(
        (angle, j) =>
          Math.abs((angles[j + 1] ?? angles[0] + 360) - angle - 360 / angles.length) > 1e-7
      )
    )
      return "Rotate the satellites to distribute them evenly.";
    if (satellites.some((a, j) => satellites.slice(0, j).some((b) => !apart(a, b))))
      return "Leave a gap between satellites.";
    for (const other of shapes.slice(0, i)) {
      const left = contains(core, other) ? satellites : shape;
      const right = contains(other[0], shape) ? other.slice(1) : other;
      if (left.some((a) => right.some((b) => !apart(a, b))))
        return "Leave a gap between " + core.name + " and " + other[0].name + ".";
    }
  }
  return "";
}

export function translate(nodes: Circle[], moving: Circle, to: { x: number; y: number }) {
  const ids = descendants(hierarchy(nodes), moving.id);
  return nodes.map((n) =>
    n.id === moving.id
      ? { ...n, ...to }
      : ids.has(n.id)
        ? { ...n, x: x(n) + (to.x - x(moving)), y: y(n) + (to.y - y(moving)) }
        : n
  );
}

export function newRoot(nodes: Circle[], extra: Circle) {
  const right = Math.max(...nodes.flatMap(disks).map((n) => x(n) + radius(n)));
  const extent = Math.max(...disks(extra).map((n) => x(extra) - x(n) + radius(n)));
  return { ...extra, x: right + extent + extra.diameter * 0.1, y: 0 };
}

// Search from the center toward the parent's rim. Existing sigils keep
// their diameters and descendants. Only brand new children can shrink to fit.
export function placeInside(
  nodes: Circle[],
  moving: Circle,
  parent: Circle,
  adding: boolean
): Circle[] | undefined {
  const tree = hierarchy(nodes);
  const ids = descendants(tree, moving.id);
  if (ids.has(parent.id)) return;
  for (const scale of adding ? [1, 0.75, 0.5, 0.25] : [1]) {
    const candidate = { ...moving, diameter: proposed(moving.diameter * scale) };
    const space = radius(parent) - radius(candidate);
    if (space <= 0) continue;
    for (const fraction of [0, 0.6, 0.8, 0.95, 0.4, 0.999999, 0.2]) {
      for (let k = 0; k < (fraction === 0 ? 1 : 24); k++) {
        const theta = (k * Math.PI) / 12;
        const to = {
          x: proposed(x(parent) + space * fraction * Math.cos(theta)),
          y: proposed(y(parent) + space * fraction * Math.sin(theta))
        };
        const moved = { ...candidate, ...to };
        const shape = disks(moved);
        if (!contains(parent, shape)) continue;
        const result = adding ? [...nodes, moved] : translate(nodes, moving, to);
        if (drawingError(result)) continue;
        const after = hierarchy(result);
        if (after.find((n) => n.id === moving.id)?.parent_id !== parent.id) continue;
        // Do not accidentally adopt an existing sigil when placing a peer.
        if (after.some((n, i) => !ids.has(n.id) && n.parent_id !== tree[i].parent_id)) continue;
        return result;
      }
    }
  }
}
