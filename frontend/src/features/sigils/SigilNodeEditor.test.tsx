// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SigilNodePayload as Circle, SigilPreview } from "@/generated/backendProtocol";
import { SigilNodeEditor } from "./SigilNodeEditor";
import { newNode } from "./sigilTree";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const first = { ...newNode(null), id: "one", name: "First", x: 0, y: 0 };
const second = { ...first, id: "two", name: "Second", x: 3 };
const container = document.createElement("div");
let root: ReturnType<typeof createRoot>;
function render(initial: Circle[], preview?: SigilPreview, locked = false) {
  function Editor() {
    const [nodes, change] = useState(initial);
    const [id, select] = useState(initial[0].id);
    return (
      <SigilNodeEditor
        nodes={nodes}
        node={nodes.find((n) => n.id === id)!}
        select={select}
        change={change}
        locked={locked}
        disabled={false}
        preview={preview}
      />
    );
  }
  root = createRoot(container);
  act(() => root.render(<Editor />));
}
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});
const button = (name: string) =>
  Array.from(container.querySelectorAll("button")).find((el) => el.textContent === name);
const click = (name: string) => act(() => button(name)!.click());
const circle = () => container.querySelector("circle.selected")!;
const position = () => ["cx", "cy", "r"].map((key) => Number(circle().getAttribute(key)));

describe("Sigil arrangement", () => {
  it("shares one binding between satellites and preserves the spell on removal", () => {
    render([{ ...first, action_id: "fire" }]);
    click("Add satellite");
    const rim = container.querySelector("circle.rim")!;
    expect(rim.getAttribute("data-id")).toEqual(first.id);
    expect(Number(rim.getAttribute("cx"))).toBe(first.diameter / 2);
    expect(container.querySelectorAll("option[value=fire]")).toHaveLength(1);
    click("Remove satellite");
    expect(container.querySelector("circle.rim")).toBeNull();
    expect(container.querySelector("option[value=fire]")).toBeTruthy();
  });
  it("only offers siblings inside a parent with clearance from each other and the parent", () => {
    render([first]);
    expect(button("Add sibling")?.disabled).toBe(true);
    click("Add child");
    expect(position()).toEqual([0, 0, 0.15]);
    expect(button("Add sibling")?.disabled).toBe(false);
    expect(button("Place as sibling")?.disabled).toBe(true);
    click("Add sibling");
    const [cx, cy, r] = position();
    expect(Math.hypot(cx, cy)).toBeGreaterThan(0.15 + r);
    expect(Math.hypot(cx, cy) + r).toBeLessThan(0.5);
    click("Add root sigil");
    expect(button("Add sibling")?.disabled).toBe(true);
    expect(position()[0]).toBeGreaterThan(1);
  });
  it("finds clearance for the seven circles in Image C without moving the siblings", () => {
    render([first]);
    click("Add satellite");
    click("Add satellite");
    click("Add child");
    click("Add sibling");
    const before = position();
    click("Add satellite");
    click("Add satellite");
    expect(container.querySelectorAll("svg circle")).toHaveLength(7);
    expect(container.querySelectorAll("svg circle.rim")).toHaveLength(4);
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(position()).toEqual(before);
  });
  it("evenly distributes satellites on addition and removal", () => {
    render([first]);
    for (let i = 0; i < 3; i++) click("Add satellite");
    expect(container.textContent).toContain("Satellite 3 · 240°");
    expect(container.textContent).toContain("Spell for all satellites");
    expect(container.querySelectorAll("circle.rim")).toHaveLength(3);
    click("Remove satellite");
    const [a, b] = Array.from(container.querySelectorAll("circle.rim"));
    expect(Number(a.getAttribute("cx"))).toBeCloseTo(-Number(b.getAttribute("cx")));
    expect(Number(a.getAttribute("cy"))).toBeCloseTo(-Number(b.getAttribute("cy")));
  });
  it("uses the release position, keeps the view steady until Fit and cancels lost drags", () => {
    render([
      first,
      second,
      { ...first, id: "child", diameter: 0.4, x: 0.1 },
      { ...first, id: "grandchild", diameter: 0.1, x: 0.12 }
    ]);
    const svg = container.querySelector("svg")!;
    const box = () => svg.getAttribute("viewBox");
    const before = box();
    vi.stubGlobal(
      "DOMPoint",
      class {
        constructor(
          public x: number,
          public y: number
        ) {}
        matrixTransform() {
          return this;
        }
      }
    );
    Object.assign(svg, {
      getScreenCTM: () => ({ inverse: () => ({}) }),
      setPointerCapture: vi.fn()
    });
    function pointer(type: string, clientX: number) {
      const el = type === "pointerdown" ? circle() : svg;
      act(() => {
        el.dispatchEvent(new MouseEvent(type, { bubbles: true, clientX }));
      });
    }
    pointer("pointerdown", 0);
    pointer("pointermove", 0.2);
    pointer("pointerup", 1.72);
    expect(position()).toEqual([1.72, 0, 0.5]);
    expect(box()).toBe(before);
    const center = (id: string) =>
      Number(container.querySelector('circle[data-id="' + id + '"]')!.getAttribute("cx"));
    expect(center("child")).toBeCloseTo(1.82);
    expect(center("grandchild")).toBeCloseTo(1.84);
    pointer("pointerdown", 1.72);
    pointer("pointermove", 2.1);
    expect(svg.classList.contains("invalid")).toBe(true);
    pointer("pointerup", 2.1);
    expect(position()[0]).toBe(1.72);
    expect(center("child")).toBeCloseTo(1.82);
    expect(container.textContent).toContain("Move cancelled");
    pointer("pointerdown", 1.72);
    pointer("pointermove", 2);
    pointer("lostpointercapture", 2);
    expect(position()).toEqual([1.72, 0, 0.5]);
    click("Fit");
    expect(box()).not.toBe(before);
  });
  it("shows only shared-parent siblings and respects charge locks", () => {
    const nodes = [
      first,
      second,
      { ...first, id: "three", name: "Third", x: 5 },
      { ...first, id: "child", name: "Inner", diameter: 0.5 }
    ];
    render(
      nodes,
      {
        type: "sigil_preview",
        sigil_id: "s",
        node_id: first.id,
        multiplier: 1,
        mana_cost: 0,
        circles: nodes.map((n) => ({
          id: n.id,
          parent_id: n.id === "child" ? first.id : null,
          group_id: n.id === "child" ? first.id : n.id,
          area: 2,
          multiplier: 1
        }))
      },
      true
    );
    const status = container.querySelector('[role="status"]')!.textContent;
    expect(status).toContain("Parent of 4. Inner");
    expect(status).not.toContain("Sibling");
    expect(status).not.toContain("Third");
    expect(status).toContain("2 in array");
    expect(button("Add child")).toBeUndefined();
    expect(button("Place as sibling")).toBeUndefined();
  });
});
