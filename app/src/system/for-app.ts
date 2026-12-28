import { onBackButtonPress } from "@tauri-apps/api/app";
import { invoke } from "@tauri-apps/api/core";
import type { System } from "./types.ts";

const android = /Android/.test(navigator.userAgent);
let told = "";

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
  // The page listens all the time. It once listened only while something was open, so that the system could show its
  // gesture; in the emulator Back then sometimes left the application although a menu, the keys or the settings were open.
  takeBack(close) {
    if (!android) return;
    onBackButtonPress(() => {
      if (!close()) invoke("leave").catch(() => {});
    }).catch(() => {});
  },
};
