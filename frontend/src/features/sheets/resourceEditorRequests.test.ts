import { describe, expect, it } from "vitest";
import { buildResourceEditorSubmission } from "@/features/sheets/resourceEditorRequests";

describe("resourceEditorRequests", () => {
  it("sends the positive amount through typed backend damage", () => {
    expect(
      buildResourceEditorSubmission({
        instanceId: "instance_1",
        action: "damage",
        input: "12",
        damageType: "Fire"
      })
    ).toEqual({
      request: {
        type: "apply_instanced_sheet_damage",
        instance_id: "instance_1",
        amount: 12,
        damage_type: "Fire"
      },
      label: "Apply Fire damage"
    });
  });

  it("requires a damage type only for damage", () => {
    expect(
      buildResourceEditorSubmission({
        instanceId: "instance_1",
        action: "damage",
        input: "12",
        damageType: ""
      })
    ).toEqual({ error: "Select a damage type before applying damage." });
  });

  it("keeps healing and mana changes on direct resource adjustment", () => {
    expect(
      buildResourceEditorSubmission({
        instanceId: "instance_1",
        action: "heal",
        input: "5",
        damageType: ""
      })
    ).toMatchObject({
      request: {
        type: "adjust_instanced_sheet_resource",
        resource: "health",
        delta: 5
      }
    });
    expect(
      buildResourceEditorSubmission({
        instanceId: "instance_1",
        action: "adjustMana",
        input: "-3",
        damageType: ""
      })
    ).toMatchObject({
      request: {
        type: "adjust_instanced_sheet_resource",
        resource: "mana",
        delta: -3
      }
    });
  });

  it.each(["", "0", "-10", "+10", "1.5", "9007199254740992"])(
    "rejects invalid health amounts (%j)",
    (input) => {
      for (const action of ["heal", "damage"] as const) {
        expect(
          buildResourceEditorSubmission({
            instanceId: "instance_1",
            action,
            input,
            damageType: "Fire"
          })
        ).toEqual({ error: "Enter a positive whole number, such as 10." });
      }
    }
  );
});
