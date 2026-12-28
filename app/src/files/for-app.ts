import { invoke } from "@tauri-apps/api/core";
import type { Files, Opened } from "./types.ts";

/** The commands are in src-tauri/src/files.rs. The page never learns a path. */
export const files: Files = {
  keepsFile: true,
  save(name, ending, content, again = false) {
    const bytes = typeof content === "string" ? new TextEncoder().encode(content) : content;
    return invoke<string | null>("save_file", { name, ending, data: toBase64(bytes), again });
  },
  open: (ending) => invoke<Opened | null>("open_file", { ending }),
  accept: () => invoke<void>("accept_file"),
  forget() {
    void invoke("new_file");
  },
  setLogo(colour) {
    invoke("set_logo", { light: colour === "light" }).catch(() => {});
  },
};

function toBase64(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}
