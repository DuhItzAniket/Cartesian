// Project files. docs/PROJECT_FORMAT.md is the description; the tests compare its example.
import type { View } from "../engine/types.ts";
import { FileError, oneLine, readSections, type Section } from "../files/lines.ts";
import {
  changeParameter,
  LEAST_DEPTH,
  lineWidths,
  LONGEST_FORMULA,
  MOST_DEPTH,
  MOST_EQUATIONS,
  newEquation,
  newProject,
  type Equation,
  type Project,
} from "./project.ts";

export const PROJECT_VERSION = 1;
const MOST_PARAMETERS = 200;

export interface Versions {
  readonly application: string;
  readonly engine: string;
}

/** `view` is what the plot shows; `project.camera` alone does not say how wide the plot is. */
export function writeProject(project: Project, view: View | null, versions: Versions): string {
  const chosen = project.equations.findIndex((e) => e.id === project.tilesOf);
  const tiles = project.tilesOf === null ? "off" : chosen < 0 ? "selected" : chosen + 1;
  const lines = [
    `cartesian-project ${PROJECT_VERSION}`,
    `title = ${oneLine(project.title)}`,
    `application = ${versions.application}`,
    `engine = ${versions.engine}`,
    "",
    "[view]",
  ];
  if (view) lines.push(`x = ${view.xMin} to ${view.xMax}`, `y = ${view.yMin} to ${view.yMax}`);
  lines.push(`grid = ${project.grid ? "on" : "off"}`, `tiles = ${tiles}`);
  project.equations.forEach((e, i) => {
    lines.push(
      "",
      `[equation ${i + 1}]`,
      `formula = ${oneLine(e.text)}`,
      `colour = ${e.colour}`,
      `line = ${e.width ?? "auto"}`,
      `shown = ${e.shown ? "yes" : "no"}`,
      `method = ${e.method}`,
      `depth = ${e.depth ?? "auto"}`,
    );
  });
  for (const p of project.parameters) {
    lines.push("", `[parameter ${p.name}]`, `value = ${p.value}`, `range = ${p.min} to ${p.max}`);
  }
  return `${lines.join("\n")}\n`;
}

const NUMBER = "[-+]?(?:\\d+\\.?\\d*|\\.\\d+)(?:[eE][-+]?\\d+)?";
const oneNumber = new RegExp(`^${NUMBER}$`);
const twoNumbers = new RegExp(`^(${NUMBER})\\s+to\\s+(${NUMBER})$`);

function range(value: string): [number, number] | null {
  const match = twoNumbers.exec(value);
  if (!match) return null;
  const [low, high] = [Number(match[1]), Number(match[2])];
  return Number.isFinite(low) && Number.isFinite(high) && low < high && Number.isFinite(high - low) ? [low, high] : null;
}

const either = (value: string, yes: string, no: string) => (value === yes ? true : value === no ? false : null);

/**
 * Reads a project file that may be foreign or damaged. Whatever makes no sense is left out and named in
 * `notes` with its line; the file never changes what is not described. Throws a `FileError` if
 * nothing can be used.
 */
export function readProject(text: string): { project: Project; notes: string[]; versions: Partial<Versions> } {
  const notes: string[] = [];
  const sections = readSections(text, "cartesian-project", PROJECT_VERSION, notes);
  let project = newProject();
  const versions: { application?: string; engine?: string } = {};
  let tiles = "selected";
  const equations: Equation[] = [];
  let parameters = 0;

  for (const section of sections) {
    const { heading, line } = section;
    const equation = /^equation \d{1,3}$/.test(heading);
    const parameter = /^parameter (\p{L}[\p{L}\p{N}_]{0,40})$/u.exec(heading);
    if (heading === "") {
      each(section, notes, {
        title: (v) => ((project = { ...project, title: v.slice(0, 120) || "Untitled" }), true),
        application: (v) => ((versions.application = v.slice(0, 40)), true),
        engine: (v) => ((versions.engine = v.slice(0, 40)), true),
      });
    } else if (heading === "view") {
      let [x, y]: (([number, number] | null) | undefined)[] = [];
      each(section, notes, {
        x: (v) => (x = range(v)) !== null,
        y: (v) => (y = range(v)) !== null,
        grid: (v) => {
          const grid = either(v, "on", "off");
          if (grid !== null) project = { ...project, grid };
          return grid !== null;
        },
        tiles: (v) => {
          if (!/^(?:off|selected|[1-6])$/.test(v)) return false;
          tiles = v;
          return true;
        },
      });
      if (x && y) project = { ...project, range: { xMin: x[0], xMax: x[1], yMin: y[0], yMax: y[1] } };
    } else if (equation) {
      if (equations.length === MOST_EQUATIONS) {
        notes.push(`Line ${line}: only ${MOST_EQUATIONS} equations fit into a project. This one was skipped.`);
        continue;
      }
      let e = newEquation("", equations);
      each(section, notes, {
        formula: (v) => {
          if ([...v].length > LONGEST_FORMULA) return false;
          e = { ...e, text: v };
          return true;
        },
        colour: (v) => {
          if (/^[1-6]$/.test(v)) e = { ...e, colour: Number(v) };
          return /^[1-6]$/.test(v);
        },
        line: (v) => {
          const width = lineWidths.find((w) => String(w) === v) ?? null;
          e = { ...e, width };
          return width !== null || v === "auto";
        },
        shown: (v) => {
          const shown = either(v, "yes", "no");
          if (shown !== null) e = { ...e, shown };
          return shown !== null;
        },
        method: (v) => {
          if (v !== "interval" && v !== "affine") return false;
          e = { ...e, method: v };
          return true;
        },
        depth: (v) => {
          if (v === "auto") return true;
          const depth = /^\d{1,2}$/.test(v) ? Number(v) : 0;
          if (depth < LEAST_DEPTH || depth > MOST_DEPTH) return false;
          e = { ...e, depth };
          return true;
        },
      });
      if (e.text === "") notes.push(`Line ${line}: the equation has no formula and was skipped.`);
      else equations.push(e);
    } else if (parameter && ++parameters <= MOST_PARAMETERS) {
      const name = parameter[1];
      let bounds: [number, number] | null = null;
      let value: number | null = null;
      each(section, notes, {
        value: (v) => {
          const number = oneNumber.test(v) ? Number(v) : Number.NaN;
          if (Number.isFinite(number)) value = number;
          return Number.isFinite(number);
        },
        range: (v) => (bounds = range(v)) !== null,
      });
      if (bounds) project = changeParameter(project, name, { min: bounds[0], max: bounds[1] });
      if (value !== null) project = changeParameter(project, name, { value });
    } else {
      notes.push(`Line ${line}: the part "${heading.slice(0, 40)}" is not known and was skipped.`);
    }
  }
  if (equations.length === 0) throw new FileError("The file contains no equation.");
  // Versions before `selected` wrote a number also if nobody had chosen one. With one equation both say the same, and
  // the tiles shall go on to the next one that is added.
  const chosen = equations.length > 1 ? equations[Number(tiles) - 1] : undefined;
  const tilesOf = tiles === "off" ? null : (chosen?.id ?? "selected");
  return { project: { ...project, equations, tilesOf }, notes: shorten(notes), versions };
}

function each(section: Section, notes: string[], keys: Record<string, (value: string) => boolean>): void {
  for (const { key, value, line } of section.entries) {
    const take = Object.hasOwn(keys, key) ? keys[key] : null;
    if (!take) notes.push(`Line ${line} was skipped: "${key.slice(0, 40)}" is not known here.`);
    else if (!take(value)) notes.push(`Line ${line} was skipped: "${key}" cannot be "${value.slice(0, 40)}".`);
  }
}

/** In the order of the lines. A file full of errors must not fill the window. */
function shorten(notes: string[]): string[] {
  const most = 8;
  const line = (note: string) => Number(/\d+/.exec(note)?.[0]);
  notes.sort((a, b) => line(a) - line(b));
  return notes.length <= most ? notes : [...notes.slice(0, most), `${notes.length - most} more lines were skipped.`];
}
