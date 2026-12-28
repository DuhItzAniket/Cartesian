import { onBackButtonPress } from "@tauri-apps/api/app";
import { invoke, type PluginListener } from "@tauri-apps/api/core";
import type { System } from "./types.ts";

const android = /Android/.test(navigator.userAgent);
let told = "";
let turn: Promise<unknown> = Promise.resolve();
let listener: PluginListener | null = null;

export const system: System = {
  setLogo(colour) {
    invoke("set_logo", { light: colour === "light" }).catch(() => {});
  },
  setLook(look) {
    const now = JSON.stringify(look);
    if (now === told) return;
    told = now;
    invoke("set_look", { ...look }).catch(() => {});
  },
  // While nobody listens, the system handles Back by itself and can show the gesture. Hence the page listens only
  // while something is open. The calls wait for each other, so that the last wish counts.
  takeBack(handler) {
    if (!android) return;
    turn = turn
      .then(async () => {
        const before = listener;
        listener = handler && (await onBackButtonPress(handler));
        await before?.unregister();
      })
      .catch(() => {});
  },
};
