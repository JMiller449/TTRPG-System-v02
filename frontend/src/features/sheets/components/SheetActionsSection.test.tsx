// @vitest-environment jsdom

import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it, vi } from "vitest";
import type { AssignedSheetAction } from "@/app/state/selectors";
import { SheetActionsSection } from "@/features/sheets/components/SheetActionsSection";

describe("SheetActionsSection", () => {
  it("persists a deliberate pin selection instead of treating the first actions as pinned", async () => {
    (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    const container = document.createElement("div");
    const root = createRoot(container);
    const onPinnedActionIdsChange = vi.fn();
    const action: AssignedSheetAction = {
      relationshipId: "assigned_action",
      actionId: "action",
      action: { id: "action", name: "Action", steps: [] }
    };

    await act(async () => {
      root.render(
        <SheetActionsSection
          assignedActions={[
            action,
            { ...action, relationshipId: "sigil:s:n", sigilId: "s", sigilNodeId: "n" }
          ]}
          actionDefinitions={{ action: action.action }}
          attributeDefinitions={{}}
          actionOrder={["action"]}
          canEdit={false}
          pinnedActionIds={[]}
          onPinnedActionIdsChange={onPinnedActionIdsChange}
          onCreate={() => undefined}
          onUpdate={() => undefined}
          onDelete={() => undefined}
          onPerformAction={() => undefined}
        />
      );
    });

    expect(container.querySelectorAll(".action-command-card")).toHaveLength(2);
    expect(
      [...container.querySelectorAll("button")].filter((b) => b.textContent === "Pin")
    ).toHaveLength(1);
    const pinButton = [...container.querySelectorAll("button")].find(
      (button) => button.textContent === "Pin"
    );
    await act(async () => pinButton?.click());
    expect(onPinnedActionIdsChange).toHaveBeenCalledWith(["assigned_action"]);
    await act(async () => root.unmount());
  });

  it("lets the acting player choose GM-only output for one invocation", async () => {
    (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    const container = document.createElement("div");
    const root = createRoot(container);
    const onPerformAction = vi.fn();
    const assignedAction: AssignedSheetAction = {
      relationshipId: "assigned_arcane_check",
      actionId: "arcane_check",
      action: {
        id: "arcane_check",
        name: "Arcane Check",
        roll_mode_kind: "check",
        steps: []
      }
    };

    await act(async () => {
      root.render(
        <SheetActionsSection
          assignedActions={[assignedAction]}
          actionDefinitions={{ arcane_check: assignedAction.action }}
          attributeDefinitions={{}}
          actionOrder={["arcane_check"]}
          canEdit={false}
          onCreate={() => undefined}
          onUpdate={() => undefined}
          onDelete={() => undefined}
          onPerformAction={onPerformAction}
        />
      );
    });

    expect(container.textContent).toContain("Available Actions");
    expect(container.textContent).toContain("1 action");
    expect(container.textContent).toContain("Type");
    expect(container.textContent).toContain("Roll");
    expect(container.textContent).toContain("Audience");
    expect(container.querySelector('[aria-label="Search assigned actions"]')).not.toBeNull();

    const gmButton = [...container.querySelectorAll("button")].find(
      (button) => button.textContent === "GM Only"
    );
    expect(gmButton).not.toBeUndefined();
    await act(async () => gmButton?.click());

    const actionButton = container.querySelector<HTMLButtonElement>(
      'button[aria-label^="Perform Arcane Check"]'
    );
    expect(actionButton?.getAttribute("aria-label")).toContain("GM-only");
    await act(async () => actionButton?.click());

    expect(onPerformAction).toHaveBeenCalledWith(assignedAction, "normal", "gm");
    await act(async () => root.unmount());
  });

  it("requires confirmation before removing an action assignment", async () => {
    (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    const container = document.createElement("div");
    const root = createRoot(container);
    const onCreate = vi.fn();
    const onDelete = vi.fn();
    const onOpenCreateAction = vi.fn();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const assignedAction: AssignedSheetAction = {
      relationshipId: "assigned_arcane_check",
      actionId: "arcane_check",
      action: { id: "arcane_check", name: "Arcane Check", steps: [] },
      bridge: { relationship_id: "assigned_arcane_check", entry_id: "arcane_check" }
    };

    await act(async () => {
      root.render(
        <SheetActionsSection
          assignedActions={[assignedAction]}
          actionDefinitions={{
            arcane_check: assignedAction.action,
            announce: { id: "announce", name: "Announce", steps: [] }
          }}
          attributeDefinitions={{}}
          actionOrder={["arcane_check", "announce"]}
          canEdit
          commandLayout
          onCreate={onCreate}
          onOpenCreateAction={onOpenCreateAction}
          onUpdate={() => undefined}
          onDelete={onDelete}
          onPerformAction={() => undefined}
        />
      );
    });

    expect(container.textContent).toContain("Assignments");
    expect(container.textContent).toContain("Add Existing");
    expect(container.textContent).toContain("Create Action");
    expect(container.textContent).not.toContain("Replace");

    const createButton = [...container.querySelectorAll("button")].find(
      (button) => button.textContent === "Create Action"
    );
    await act(async () => createButton?.click());
    expect(onOpenCreateAction).toHaveBeenCalledOnce();

    const addExistingButton = [...container.querySelectorAll("button")].find(
      (button) => button.textContent === "Add Existing"
    );
    await act(async () => addExistingButton?.click());
    expect(container.querySelector('[role="dialog"]')?.textContent).toContain(
      "Add existing Action"
    );
    const addActionButton = [...container.querySelectorAll("button")].find(
      (button) => button.textContent === "Add Action"
    );
    await act(async () => addActionButton?.click());
    expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ action_id: "announce" }));
    expect(container.querySelector('[role="dialog"]')).toBeNull();

    const removeButton = [...container.querySelectorAll("button")].find(
      (button) => button.textContent === "Remove"
    );
    await act(async () => removeButton?.click());
    expect(onDelete).not.toHaveBeenCalled();
    expect(confirm).toHaveBeenCalledWith(
      "Remove “Arcane Check”?\n\nThis removes the action assignment from the selected character."
    );

    confirm.mockReturnValue(true);
    await act(async () => removeButton?.click());
    expect(onDelete).toHaveBeenCalledWith("assigned_arcane_check");

    await act(async () => root.unmount());
    confirm.mockRestore();
  });

  it("puts real pins first and executes a dense action with its selected roll mode", async () => {
    (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
    const container = document.createElement("div");
    const root = createRoot(container);
    const onPerformAction = vi.fn();
    const onPinnedActionIdsChange = vi.fn();
    const unpinned: AssignedSheetAction = {
      relationshipId: "check_bridge",
      actionId: "check",
      action: { id: "check", name: "First Check", roll_mode_kind: "check", steps: [] }
    };
    const pinned: AssignedSheetAction = {
      relationshipId: "damage_bridge",
      actionId: "damage",
      action: {
        id: "damage",
        name: "Pinned Damage",
        notes: "A complete damage action explanation",
        roll_mode_kind: "damage",
        steps: []
      }
    };

    await act(async () => {
      root.render(
        <SheetActionsSection
          dense
          assignedActions={[unpinned, pinned]}
          actionDefinitions={{ check: unpinned.action, damage: pinned.action }}
          attributeDefinitions={{}}
          actionOrder={["check", "damage"]}
          canEdit={false}
          pinnedActionIds={["damage_bridge"]}
          onPinnedActionIdsChange={onPinnedActionIdsChange}
          onCreate={() => undefined}
          onUpdate={() => undefined}
          onDelete={() => undefined}
          onPerformAction={onPerformAction}
        />
      );
    });

    const rows = container.querySelectorAll(".dense-action-row");
    expect(rows[0]?.textContent).toContain("Pinned Damage");
    expect(rows[0]?.querySelector(".dense-action-row__copy span")?.getAttribute("title")).toBe(
      "A complete damage action explanation"
    );
    await act(async () =>
      rows[0]?.querySelector<HTMLButtonElement>('button[aria-label*="critical mode"]')?.click()
    );
    expect(onPerformAction).toHaveBeenCalledWith(pinned, "critical", "public");

    await act(async () =>
      rows[1]?.querySelector<HTMLButtonElement>('button[aria-label="Pin First Check"]')?.click()
    );
    expect(onPinnedActionIdsChange).toHaveBeenCalledWith(["damage_bridge", "check_bridge"]);
    await act(async () => root.unmount());
  });
});
