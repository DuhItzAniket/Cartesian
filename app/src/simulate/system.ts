// A system of differential equations as a project holds it: its text and how it is run.
import type { RunMethod, RunRequest } from "../engine/types.ts";
import { oneLine, type Section } from "../files/lines.ts";
import { each, numbers, oneOf, within } from "../project/values.ts";

export interface SystemEntry {
  /** Equations, start values, definitions and conditions, one per line, as typed. */
  readonly lines: readonly string[];
  /** The run begins at the time of the start values. */
  readonly end: number;
  readonly rows: number;
  readonly method: RunMethod;
  /** Relative. */
  readonly tolerance: number;
  /** Null: chosen by the application, like the next one. */
  readonly absolute: number | null;
  readonly longest: number | null;
}

/** As in bridge/src/system.rs and bridge/src/run.rs, where the limits are enforced. Of all lines together, in characters. */
export const MOST_TEXT = 16_000;
export const [LEAST_ROWS, MOST_ROWS] = [2, 20_000];
export const [LEAST_TOLERANCE, MOST_TOLERANCE] = [1e-11, 1e-2];

export const newSystem = (lines: readonly string[] = []): SystemEntry => ({
  lines, end: 20, rows: 2000, method: "explicit", tolerance: 1e-8, absolute: null, longest: null,
});

/** What the engine is asked for. `parameters` has a value for every name in `parameters` of the reading. */
export const requestOf = (s: SystemEntry, parameters: Readonly<Record<string, number>>): RunRequest => ({
  system: s.lines.join("\n"),
  parameters,
  end: s.end,
  rows: s.rows,
  method: s.method,
  tolerance: s.tolerance,
  absoluteTolerance: s.absolute ?? undefined,
  longestStep: s.longest ?? undefined,
});

/** The part `[system]` of a project file. */
export const writeSystem = (s: SystemEntry): string[] => [
  "[system]",
  ...s.lines.map(oneLine).filter((line) => line !== "").map((line) => `formula = ${line}`),
  `end = ${s.end}`,
  `rows = ${s.rows}`,
  `method = ${s.method}`,
  `tolerance = ${s.tolerance}`,
  `absolute-tolerance = ${s.absolute ?? "auto"}`,
  `longest-step = ${s.longest ?? "auto"}`,
];

/** Null if it has no line. Whatever makes no sense is left out and named in `notes`. */
export function readSystem(section: Section, notes: string[]): SystemEntry | null {
  let system = newSystem();
  const lines: string[] = [];
  let length = 0;
  const positive = (key: "absolute" | "longest") => (v: string) => {
    const number = within(v, Number.MIN_VALUE, Number.MAX_VALUE);
    system = { ...system, [key]: number };
    return number !== null || v === "auto";
  };
  each(section, notes, {
    formula: (v) => {
      const whole = length + [...v].length + (length > 0 ? 1 : 0);
      if (v === "" || whole > MOST_TEXT) return false;
      length = whole;
      return lines.push(v) > 0;
    },
    end: (v) => {
      const end = numbers(v, 1)?.[0];
      if (end !== undefined) system = { ...system, end };
      return end !== undefined;
    },
    rows: (v) => {
      const rows = /^\d+$/.test(v) ? within(v, LEAST_ROWS, MOST_ROWS) : null;
      if (rows !== null) system = { ...system, rows };
      return rows !== null;
    },
    method: (v) => {
      const method = oneOf(v, ["explicit", "implicit"]);
      if (method) system = { ...system, method };
      return method !== null;
    },
    tolerance: (v) => {
      const tolerance = within(v, LEAST_TOLERANCE, MOST_TOLERANCE);
      if (tolerance !== null) system = { ...system, tolerance };
      return tolerance !== null;
    },
    "absolute-tolerance": positive("absolute"),
    "longest-step": positive("longest"),
  });
  if (lines.length > 0) return { ...system, lines };
  notes.push(`Line ${section.line}: the system has no formula and was skipped.`);
  return null;
}

/** For steps that were kept on the device and may be damaged. */
export function isSystem({ lines, end, rows, method, tolerance, absolute, longest }: SystemEntry): boolean {
  const isPositive = (v: number | null) => v === null || (Number.isFinite(v) && v > 0);
  return (
    Array.isArray(lines) &&
    lines.every((line) => typeof line === "string" && line.length <= 2 * MOST_TEXT) &&
    Number.isFinite(end) &&
    Number.isInteger(rows) && rows >= LEAST_ROWS && rows <= MOST_ROWS &&
    ["explicit", "implicit"].includes(method) &&
    Number.isFinite(tolerance) && tolerance >= LEAST_TOLERANCE && tolerance <= MOST_TOLERANCE &&
    isPositive(absolute) &&
    isPositive(longest)
  );
}
