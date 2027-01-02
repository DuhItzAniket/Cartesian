import { invoke } from "@tauri-apps/api/core";
import type { System } from "./types.ts";

const android = /Android/.test(navigator.userAgent);
let told = "";

export const system: System = {
  setLook(look) {
    const now = JSON.stringify(look);
    if (now === told) return;
    told = now;
    invoke("set_look", { ...look }).catch(() => {});
  },
  // MainActivity.kt calls this at every Back and leaves the application if it returns false.
  takeBack(close) {
    if (android) Object.assign(window, { cartesianBack: close });
  },
};
