// Measured pairs as a project holds them.
import type { View } from "../engine/types.ts";
import { oneLine, type Section } from "../files/lines.ts";
import type { Project } from "../project/project.ts";
import { each, either, numbers, range } from "../project/values.ts";

export interface Data {
  /** Of the file, or "Data". */
  readonly name: string;
  /** One per column, empty if there is none. A unit belongs to the name, as in "V (ml)". */
  readonly labels: readonly string[];
  /** x, y and perhaps the standard uncertainties of y, all of one length. Never changed, always replaced. */
  readonly columns: readonly (readonly number[])[];
  /** The points are drawn in the plane as well. */
  readonly shown: boolean;
}

/** As in bridge/src/laws.rs, where the limit is enforced. */
export const MOST_PAIRS = 10_000;
const LONGEST_NAME = 120;
const LONGEST_LABEL = 60;

export const newData = (columns: Data["columns"], name = "Data", labels = columns.map(() => "")): Data => ({ name, labels, columns, shown: true });

/** Puts data into a project, or takes them out. Another table is shown with all its points; a new name keeps the view. */
export function changeData(project: Project, data: Data | null): Project {
  const same = data !== null && data.columns === project.data?.columns;
  return { ...project, data, dataView: same ? project.dataView : null };
}

/** Smallest rectangle around all points with their uncertainties. It can be a line or a point. */
export function extentOf({ columns: [x, y, sigma] }: Data): View {
  const view = { xMin: x[0], xMax: x[0], yMin: y[0], yMax: y[0] };
  x.forEach((v, i) => {
    const around = sigma?.[i] ?? 0;
    view.xMin = Math.min(view.xMin, v);
    view.xMax = Math.max(view.xMax, v);
    view.yMin = Math.min(view.yMin, y[i] - around);
    view.yMax = Math.max(view.yMax, y[i] + around);
  });
  return view;
}

const shortened = (text: string, most: number) => [...oneLine(text)].slice(0, most).join("").trim();

/** The part `[data]` of a project file. */
export function writeData({ name, labels, columns, shown }: Data, view: View | null): string[] {
  const names = labels.map((l) => shortened(l.replaceAll(";", ","), LONGEST_LABEL));
  const lines = ["[data]", `name = ${shortened(name, LONGEST_NAME) || "Data"}`, "kind = pairs"];
  if (names.some((l) => l !== "")) lines.push(`labels = ${names.join("; ")}`);
  lines.push(`shown = ${shown ? "yes" : "no"}`);
  if (view) lines.push(`x = ${view.xMin} to ${view.xMax}`, `y = ${view.yMin} to ${view.yMax}`);
  columns[0].forEach((_, i) => lines.push(`row = ${columns.map((c) => c[i]).join(" ")}`));
  return lines;
}

/** No data if there is no row, or if they are of a kind that this application does not know. */
export function readData(section: Section, notes: string[]): { data: Data | null; dataView: View | null } {
  let [name, labels, shown] = ["Data", [] as string[], true];
  let known = true;
  const ends: { x?: [number, number] | null; y?: [number, number] | null } = {};
  const rows: number[][] = [];
  let tooMany = 0;
  each(section, notes, {
    name: (v) => ((name = shortened(v, LONGEST_NAME) || "Data"), true),
    // Three columns of another kind would otherwise be taken for x, y and uncertainties.
    kind: (v) => (known = v === "pairs"),
    labels: (v) => ((labels = v.split(";").map((l) => shortened(l, LONGEST_LABEL))), true),
    shown: (v) => {
      const answer = either(v, "yes", "no");
      if (answer !== null) shown = answer;
      return answer !== null;
    },
    x: (v) => (ends.x = range(v)) !== null,
    y: (v) => (ends.y = range(v)) !== null,
    row: (v) => {
      const row = rows.length > 0 ? numbers(v, rows[0].length) : (numbers(v, 2) ?? numbers(v, 3));
      if (row && rows.length === MOST_PAIRS) tooMany++;
      else if (row) rows.push(row);
      return row !== null;
    },
  });
  if (tooMany > 0) notes.push(`Line ${section.line}: only ${MOST_PAIRS} rows of data fit. ${tooMany} were skipped.`);
  if (!known || rows.length === 0) {
    notes.push(`Line ${section.line}: the data ${known ? "have no row" : "are of an unknown kind"} and were skipped.`);
    return { data: null, dataView: null };
  }
  const columns = rows[0].map((_, c) => rows.map((row) => row[c]));
  const { x, y } = ends;
  return {
    data: { name, labels: columns.map((_, c) => labels[c] ?? ""), columns, shown },
    dataView: x && y ? { xMin: x[0], xMax: x[1], yMin: y[0], yMax: y[1] } : null,
  };
}

/** For steps that were kept on the device and may be damaged. */
export function isData({ name, labels, columns, shown }: Data): boolean {
  const rows = columns[0].length;
  return (
    typeof name === "string" &&
    typeof shown === "boolean" &&
    (columns.length === 2 || columns.length === 3) &&
    rows > 0 &&
    rows <= MOST_PAIRS &&
    columns.every((c) => c.length === rows && c.every(Number.isFinite)) &&
    labels.length === columns.length &&
    labels.every((l) => typeof l === "string")
  );
}
