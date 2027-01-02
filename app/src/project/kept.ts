// The steps for Undo, kept on the device while the application is not in front. Android can end it there at any time.
import { isData, type Data } from "../data/data.ts";
import { polytopeKinds } from "../engine/types.ts";
import { isRunView, isSystem } from "../simulate/system.ts";
import type { History } from "./history.ts";
import { entriesOf, LEAST_DEPTH, lineWidths, LONGEST_FORMULA, MOST_DEPTH, MOST_EQUATIONS, pictures, reserveIds, type Project } from "./project.ts";
import { LEAST_CELLS, LEAST_DIMENSION, LEAST_ZOOM, MOST_CELLS, MOST_DIMENSION, MOST_ZOOM, onlyInFour, opacities, planesOf, type Look, type Shape, type Space } from "./space.ts";

/** Version 2 added space, version 3 systems and data. */
const VERSION = 3;
/** Steps in each direction. */
const STEPS = 50;

type Columns = Data["columns"];
/** A project whose data have the number of a table in place of their columns. */
type Step = Omit<Project, "data"> & { readonly data: (Omit<Data, "columns"> & { readonly columns: number }) | null };

interface Kept {
  readonly version: number;
  /** The text of the project that was kept with the steps. Steps of another one are of no use. */
  readonly project: string;
  /** The columns of all data, each once. Written in every step they would fill the store at once. */
  readonly tables: readonly Columns[];
  readonly present: Step;
  /** Nothing in the present state waited for saving. */
  readonly saved: boolean;
  readonly past: readonly Step[];
  readonly future: readonly Step[];
}

/** The steps as they were. */
interface Steps {
  readonly present: Project;
  readonly saved: boolean;
  readonly past: readonly Project[];
  readonly future: readonly Project[];
}

export function keepHistory(history: History<Project>, project: string, saved: boolean): string {
  const tables: Columns[] = [];
  const numberOf = (columns: Columns) => (tables.includes(columns) ? tables.indexOf(columns) : tables.push(columns) - 1);
  const step = (p: Project): Step => ({ ...p, data: p.data && { ...p.data, columns: numberOf(p.data.columns) } });
  const { past, future } = history.around(STEPS);
  const kept: Kept = { version: VERSION, project, saved, present: step(history.present), past: past.map(step), future: future.map(step), tables };
  return JSON.stringify(kept);
}

/** Returns `null` if the text belongs to another project or version, or is damaged; there is nothing to undo then. */
export function readHistory(text: string | null, project: string): Steps | null {
  try {
    const kept: Kept = JSON.parse(text ?? "null");
    if (kept?.version !== VERSION || kept.project !== project) return null;
    const { saved, tables } = kept;
    const whole = (step: Step): Project => ({ ...step, data: step.data && { ...step.data, columns: tables[step.data.columns] } });
    const [present, past, future] = [whole(kept.present), kept.past.map(whole), kept.future.map(whole)];
    const all = [present, ...past, ...future];
    if (past.length > STEPS || future.length > STEPS || !all.every(isProject)) return null;
    reserveIds(Math.max(...all.flatMap((p) => [p.document, ...p.equations.map((e) => e.id)])));
    return { present, saved: saved === true, past, future };
  } catch {
    return null;
  }
}

const isText = (v: unknown, longest: number) => typeof v === "string" && v.length <= longest;
const isId = (v: unknown) => Number.isSafeInteger(v) && (v as number) > 0;
const areNumbers = (...all: unknown[]) => all.every(Number.isFinite);
const isWithin = (v: unknown, least: number, most: number) => areNumbers(v) && (v as number) >= least && (v as number) <= most;
const isColour = (v: unknown) => Number.isInteger(v) && isWithin(v, 1, 6);
const areFlags = (...all: unknown[]) => all.every((v) => typeof v === "boolean");

const isView = (v: Project["range"]) => v === null || (areNumbers(v.xMin, v.xMax, v.yMin, v.yMax) && v.xMin < v.xMax && v.yMin < v.yMax);

function isProject(p: Project): boolean {
  const { camera, tilesOf, equations, parameters, picture, space } = p;
  return (
    isId(p.document) &&
    isText(p.title, 1000) &&
    typeof p.grid === "boolean" &&
    (tilesOf === null || tilesOf === "selected" || isId(tilesOf)) &&
    (camera === null || (areNumbers(camera.x, camera.y, camera.unitsPerPixel) && camera.unitsPerPixel > 0)) &&
    isView(p.range) &&
    isView(p.dataView) &&
    isView(p.runView.range) &&
    isRunView(p.runView) &&
    pictures.includes(picture) &&
    (p.began === undefined || pictures.includes(p.began)) &&
    isSpace(space) &&
    (p.system === null || isSystem(p.system)) &&
    (p.data === null || isData(p.data)) &&
    entriesOf(p, "plane").length <= MOST_EQUATIONS &&
    entriesOf(p, "space").length <= MOST_EQUATIONS &&
    new Set(equations.map((e) => e.id)).size === equations.length &&
    equations.every(
      (e) =>
        isId(e.id) &&
        isText(e.text, 2 * LONGEST_FORMULA) &&
        isColour(e.colour) &&
        typeof e.shown === "boolean" &&
        (e.width === null || lineWidths.some((w) => w === e.width)) &&
        ["interval", "affine"].includes(e.method) &&
        (e.depth === null || (Number.isInteger(e.depth) && e.depth >= LEAST_DEPTH && e.depth <= MOST_DEPTH)) &&
        ["plane", "space"].includes(e.place) &&
        isLook(e.look) &&
        (e.shape === null || (e.place === "space" && isShape(e.shape))),
    ) &&
    parameters.every((q) => isText(q.name, 100) && areNumbers(q.value, q.min, q.max) && q.min < q.max && q.min <= q.value && q.value <= q.max)
  );
}

function isSpace({ box, autoZ, camera, axes, scale, section }: Space): boolean {
  return (
    areNumbers(box.xMin, box.xMax, box.yMin, box.yMax, box.zMin, box.zMax) &&
    box.xMin < box.xMax &&
    box.yMin < box.yMax &&
    box.zMin < box.zMax &&
    areFlags(autoZ, camera.perspective) &&
    areNumbers(camera.direction, camera.right, camera.down) &&
    isWithin(camera.elevation, -90, 90) &&
    isWithin(camera.zoom, LEAST_ZOOM, MOST_ZOOM) &&
    ["box", "cross", "none"].includes(axes) &&
    [null, "true", "fit"].includes(scale) &&
    (section === null ||
      (section.normal.length === 3 &&
        areNumbers(...section.normal, section.offset) &&
        section.normal.some((n) => n !== 0) &&
        ["above", "below", "nothing"].includes(section.hide) &&
        areFlags(section.hatch) &&
        isColour(section.colour)))
  );
}

function isLook({ colouring, opacity, lines, contourStep, cells }: Look): boolean {
  return (
    [null, "height", "plain"].includes(colouring) &&
    opacities.some((o) => o === opacity) &&
    [null, "contours", "grid", "triangles", "none"].includes(lines) &&
    (contourStep === null || (areNumbers(contourStep) && contourStep > 0)) &&
    (cells === null || (Number.isInteger(cells) && isWithin(cells, LEAST_CELLS, MOST_CELLS)))
  );
}

function isShape({ kind, dimension, size, turns, chosen, slices, eye }: Shape): boolean {
  if (!Object.hasOwn(polytopeKinds, kind) || !Number.isInteger(dimension) || !isWithin(dimension, LEAST_DIMENSION, MOST_DIMENSION)) return false;
  const planes = planesOf(dimension);
  const isPlane = (from: number, to: number) => planes.some(([a, b]) => a === from && b === to);
  return (
    (dimension === 4 || !onlyInFour(kind)) &&
    areNumbers(size, eye) &&
    size > 0 &&
    (eye === 0 || eye > size) &&
    turns.every((t) => isPlane(t.from, t.to) && areNumbers(t.angle)) &&
    chosen.every(([a, b]) => isPlane(a, b)) &&
    slices.length === dimension - 3 &&
    areNumbers(...slices)
  );
}
