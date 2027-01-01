import type { Notice } from "../session.svelte.ts";
import type { Files, Saved } from "./types.ts";

/** The message after files were saved together. */
export function savedFiles({ keepsFile }: Files, { written, left }: Saved): Notice {
  return {
    text: `${keepsFile ? "Saved" : "Handed to the browser as downloads"}: ${written.join(", ")}.`,
    lines: left.length > 0 ? [`Not written: ${left.join(", ")}.`] : [],
  };
}
