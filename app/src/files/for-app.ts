import { invoke } from "@tauri-apps/api/core";
import type { Content, Files, Opened, Saved } from "./types.ts";

/** The commands are in src-tauri/src/files.rs. The page never learns a path. */
export const files: Files = {
  keepsFile: true,
  asksOnce: !/Android|iPhone|iPad/.test(navigator.userAgent),
  save: (name, files) => invoke<Saved | null>("save_files", { name, files: files.map(({ ending, content }) => ({ ending, data: encode(content) })) }),
  saveProject: (document, name, content, again) => invoke<string | null>("save_project", { document, name, data: encode(content), again }),
  open: (ending) => invoke<Opened | null>("open_file", { ending }),
  accept: (document) => invoke<void>("accept_file", { document }),
  forget() {
    invoke("forget_files").catch(() => {});
  },
};

function encode(content: Content): string {
  const bytes = typeof content === "string" ? new TextEncoder().encode(content) : content;
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}
