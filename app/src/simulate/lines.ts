// The lines of a system in the sheet: what the engine has read in each of them, and the marks of an error.
import type { System, SystemProblem, SystemStatement } from "../engine/types.ts";

export interface Row {
  readonly text: string;
  /** Place of its first character in the whole text. */
  readonly offset: number;
  /** What it says, or null if this text was not read yet. */
  readonly statements: readonly SystemStatement[] | null;
  /** Of an equation, counted from 1. Definitions, start values and conditions have none. */
  readonly number: number | null;
}

/** While a line is being typed it keeps its number, and so do the lines after it. */
const isLikeEquation = (text: string) => /^[^=]*(['\u2019\u2032-\u2034]|\\d?d?dot|\bd\w*\s*\/\s*d)[^=(]*(\(\w\))?[^=]*=/.test(text);

/**
 * `known` was read from `readLines`. While a line is being typed the whole text often cannot be read; the others keep their
 * printed form then, because their own text is the same.
 */
export function rowsOf(lines: readonly string[], known: System | null, readLines: readonly string[]): Row[] {
  const read = new Map<string, SystemStatement[]>();
  known?.statements.forEach((s) => {
    const text = readLines[s.line];
    if (text === undefined) return;
    const own = read.get(text);
    if (own) own.push(s);
    else read.set(text, [s]);
  });
  let [offset, number] = [0, 0];
  return lines.map((text) => {
    const statements = read.get(text) ?? null;
    const row = { text, offset, statements, number: (statements ? statements.some((s) => s.role === "derivative") : isLikeEquation(text)) ? ++number : null };
    offset += text.length + 1;
    return row;
  });
}

/** The text in pieces, with the places of the error. One at the end of the text has no character; the place after it is marked. */
export function piecesOf(text: string, problem: Pick<SystemProblem, "opening" | "position">, offset: number): { readonly text: string; readonly marked: boolean }[] {
  const places = [problem.opening, problem.position].flatMap((p) => (p === null || p < offset || p > offset + text.length ? [] : [p - offset]));
  const out: { text: string; marked: boolean }[] = [];
  let from = 0;
  for (const at of [...new Set(places)].sort((a, b) => a - b)) {
    out.push({ text: text.slice(from, at), marked: false });
    const length = (text.codePointAt(at) ?? 0) > 0xffff ? 2 : 1;
    out.push({ text: text.slice(at, at + length) || "\u2002", marked: true });
    from = at + length;
  }
  return [...out, { text: text.slice(from), marked: false }];
}
