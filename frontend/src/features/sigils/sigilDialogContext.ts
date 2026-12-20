import { createContext } from "react";
export type Mode = "invite" | "give" | "respond";
export type Selection = { sigilId: string; nodeId: string; mode: Mode };
export const OpenSigilDialog = createContext<(selection: Selection) => void>(() => {});
