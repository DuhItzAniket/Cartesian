// A system of differential equations as a project holds it: its text and how it is run.
import type { RunMethod, RunRequest, View } from "../engine/types.ts";
import { oneLine, type Section } from "../files/lines.ts";
import { each, either, numbers, oneOf, range, within } from "../project/values.ts";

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

/** How the picture shows a run. Looking around is no change of the system, so it stands beside it. */
export interface RunView {
  /** Names of the columns on both axes. Null: chosen by the picture. */
  readonly across: string | null;
  readonly upwards: readonly string[] | null;
  /** The part of the plane that somebody has chosen. Null: the whole path. */
  readonly range: View | null;
  readonly path: boolean;
  /** Arrows of direction, where every place has one. */
  readonly directions: boolean;
}
export const firstRunView: RunView = { across: null, upwards: null, range: null, path: true, directions: true };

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
export const writeSystem = (s: SystemEntry, view: RunView = firstRunView): string[] => [
  "[system]",
  ...s.lines.map(oneLine).filter((line) => line !== "").map((line) => `formula = ${line}`),
  `end = ${s.end}`,
  `rows = ${s.rows}`,
  `method = ${s.method}`,
  `tolerance = ${s.tolerance}`,
  `absolute-tolerance = ${s.absolute ?? "auto"}`,
  `longest-step = ${s.longest ?? "auto"}`,
  ...(view.across ? [`across = ${view.across}`] : []),
  ...(view.upwards ? [`upwards = ${view.upwards.join("; ")}`] : []),
  ...(view.range ? [`x = ${view.range.xMin} to ${view.range.xMax}`, `y = ${view.range.yMin} to ${view.range.yMax}`] : []),
  ...(view.path ? [] : ["path = off"]),
  ...(view.directions ? [] : ["directions = off"]),
];

/** A column of a run has the name of an unknown or a quantity, such as x' or v_1. */
const isColumn = (name: unknown): name is string => typeof name === "string" && /^[^\s;=]{1,60}$/u.test(name);
const MOST_COLUMNS = 100;

/** No system if it has no line. Whatever makes no sense is left out and named in `notes`. */
export function readSystem(section: Section, notes: string[]): { system: SystemEntry | null; runView: RunView } {
  let system = newSystem();
  let view = firstRunView;
  let [x, y]: ([number, number] | null)[] = [null, null];
  const flag = (key: "path" | "directions") => (v: string) => {
    const on = either(v, "on", "off");
    if (on !== null) view = { ...view, [key]: on };
    return on !== null;
  };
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
    across: (v) => {
      if (isColumn(v)) view = { ...view, across: v };
      return isColumn(v);
    },
    upwards: (v) => {
      const names = v.split(";").map((name) => name.trim());
      if (names.length > MOST_COLUMNS || !names.every(isColumn)) return false;
      view = { ...view, upwards: names };
      return true;
    },
    x: (v) => (x = range(v)) !== null,
    y: (v) => (y = range(v)) !== null,
    path: flag("path"),
    directions: flag("directions"),
  });
  if (x && y) view = { ...view, range: { xMin: x[0], xMax: x[1], yMin: y[0], yMax: y[1] } };
  if (lines.length > 0) return { system: { ...system, lines }, runView: view };
  notes.push(`Line ${section.line}: the system has no formula and was skipped.`);
  return { system: null, runView: firstRunView };
}

/** For steps that were kept on the device. The range is checked with the others. */
export const isRunView = ({ across, upwards, path, directions }: RunView): boolean =>
  (across === null || isColumn(across)) && (upwards === null || (Array.isArray(upwards) && upwards.length <= MOST_COLUMNS && upwards.every(isColumn))) && [path, directions].every((v) => typeof v === "boolean");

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
