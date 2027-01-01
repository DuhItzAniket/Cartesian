// The part `[run]` of a project file: the state of a run, so that it can go on. It is no part of the project.
import type { Section } from "../files/lines.ts";

/** As in bridge/src/run.rs. */
const MOST_SAVED = 3_000_000;
/** Characters of a line, a multiple of 4. */
const WIDTH = 1000;

export function writeRun(bytes: Uint8Array): string[] {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
  const text = btoa(binary);
  const lines = ["[run]", `bytes = ${bytes.length}`];
  for (let i = 0; i < text.length; i += WIDTH) lines.push(`data = ${text.slice(i, i + WIDTH)}`);
  return lines;
}

/** Null if something is missing or damaged; the run is computed again then. */
export function readRun({ line, entries }: Section, notes: string[]): Uint8Array<ArrayBuffer> | null {
  const text = entries.filter((e) => e.key === "data").map((e) => e.value).join("");
  const length = Number(entries.find((e) => e.key === "bytes")?.value);
  const known = entries.every((e) => e.key === "data" || e.key === "bytes");
  if (known && length > 0 && length <= MOST_SAVED && text.length === 4 * Math.ceil(length / 3) && /^[A-Za-z0-9+/]*={0,2}$/.test(text)) {
    const binary = atob(text);
    if (binary.length === length) return Uint8Array.from(binary, (c) => c.charCodeAt(0));
  }
  notes.push(`Line ${line}: the saved run is damaged and was skipped. It is computed again.`);
  return null;
}
