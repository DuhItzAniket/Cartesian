import type { Notice } from "../session.svelte.ts";
import type { Files, Saved } from "./types.ts";

/** The message after files were saved together. */
export function savedFiles({ keepsFile }: Files, { written, left }: Saved): Notice {
  return {
    text: `${keepsFile ? "Saved" : "Handed to the browser as downloads"}: ${written.join(", ")}.`,
    lines: left.length > 0 ? [`Not written: ${left.join(", ")}.`] : [],
  };
}

/** Below the choice of further files. */
export const placeOfFiles = ({ asksOnce }: Files, first: string) =>
  asksOnce ? `The further files get the name of the ${first} and lie beside it.` : "On this device the system asks for the place of every file.";
