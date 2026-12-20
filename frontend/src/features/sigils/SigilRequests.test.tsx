// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { it, expect, vi } from "vitest";
import { StoreContext } from "@/app/state/storeContext";
import { initialState } from "@/app/state/initialState";
import type { GameClient } from "@/hooks/useGameClient";
import type { ServerEvent } from "@/domain/ipc";
import { SigilRequests } from "./SigilRequests";
import { ItemSigilControls } from "./ItemSigilControls";
import { itemSigilNodes, selectChargedItemSigilActions } from "./sigilItemActions";

it("opens imbuement from inventory, reviews a server quote and submits acceptance without management", async () => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  const state = structuredClone(initialState);
  state.serverState.role = "player";
  state.uiState.activeSheetId = "holder";
  const sigil = (state.serverState.sigils.inscription = {
    id: "inscription",
    item_name: "Silver sword",
    owner_instance_id: "holder",
    item_relationship_id: "copy",
    revision: 1,
    nodes: [{ id: "circle", name: "Flame", action_id: "fire", group_id: "circle", diameter: 1 }]
  });
  const listeners = new Set<(e: ServerEvent) => void>();
  const send = vi.fn();
  const client = {
    sendProtocolRequest: send,
    onEvent: (listener: (e: ServerEvent) => void) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    }
  } as unknown as GameClient;
  const container = document.createElement("div");
  document.body.appendChild(container);
  const root = createRoot(container);
  const render = () =>
    act(async () =>
      root.render(
        <StoreContext.Provider value={{ state, dispatch: vi.fn() }}>
          <SigilRequests client={client}>
            <ItemSigilControls
              entries={itemSigilNodes(state.serverState.sigils, "holder", "copy")}
              available
              actions={{}}
            />
          </SigilRequests>
        </StoreContext.Provider>
      )
    );
  const button = (text: string) =>
    [...document.querySelectorAll("button")].find((b) => b.textContent === text)!;
  const reply = async () => {
    const requestId = send.mock.calls.at(-1)![0].request_id;
    await act(async () =>
      listeners.forEach((listener) =>
        listener({
          type: "sigil_preview",
          requestId,
          preview: {
            type: "sigil_preview",
            sigil_id: sigil.id,
            node_id: "circle",
            mana_cost: 10,
            available: 15,
            multiplier: 1,
            recipients: { mage: "Mage" },
            spells: { fire: "Firebolt" },
            quote: "signed"
          }
        })
      )
    );
  };
  try {
    await render();
    await act(async () => button("Request imbuement").click());
    await reply();
    const select = document.querySelector("select")!;
    await act(async () => {
      select.value = "mage";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await act(async () => button("Send request").click());
    expect(send.mock.calls.at(-1)![0]).toMatchObject({
      operation: "invite",
      recipient_id: "mage",
      spell_id: "fire"
    });
    const requestId = send.mock.calls.at(-1)![0].request_id;
    await act(async () => listeners.forEach((listener) => listener({ type: "ack", requestId })));
    state.uiState.activeSheetId = "mage";
    state.serverState.sigils.inscription = {
      ...sigil,
      item_relationship_id: null,
      holder_name: "Ara",
      nodes: [
        {
          ...sigil.nodes[0],
          invitation: "token",
          recipient_id: "mage",
          requested_spell: "fire"
        }
      ]
    };
    await render();
    await reply();
    expect(document.body.textContent).toContain("Requested by Ara");
    expect(document.body.textContent).toContain("10 mana");
    await act(async () => button("Imbue").click());
    expect(send.mock.calls.at(-1)![0]).toMatchObject({
      type: "imbue_sigil",
      spell_id: "fire",
      invitation: "token",
      quote: "signed",
      instance_id: "mage"
    });
  } finally {
    await act(async () => root.unmount());
    container.remove();
  }
});

it("projects one action per complete component even after the source Action disappears", () => {
  const state = structuredClone(initialState);
  state.serverState.persistentSheets.holder = {
    parent_id: "person",
    health: 20,
    mana: 0,
    augments: {},
    items: {
      copy: { relationship_id: "copy", count: 1, equipped: false, item_id: "stone" }
    }
  };
  state.serverState.items.stone = {
    id: "stone",
    name: "Stone",
    price: "",
    description: "",
    weight: 0,
    interaction_type: "equippable",
    action_grants: [],
    effect_ids: []
  };
  const charge = {
    action_id: "gone",
    action_signature: "hash",
    imbuer_instance_id: "mage",
    mana_paid: 10
  };
  state.serverState.sigils.s = {
    id: "s",
    owner_instance_id: "holder",
    item_relationship_id: "copy",
    nodes: ["a", "b", "c"].map((id) => ({
      id,
      name: id,
      diameter: 1,
      charge,
      group_id: id === "c" ? id : "a"
    }))
  };
  expect(selectChargedItemSigilActions(state, "holder")).toHaveLength(2);
  state.serverState.sigils.s.nodes[1].charge = null;
  expect(selectChargedItemSigilActions(state, "holder").map((a) => a.sigilNodeId)).toEqual(["c"]);
});
