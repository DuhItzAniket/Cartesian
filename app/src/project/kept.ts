// The steps for Undo, kept on the device while the application is not in front. Android can end it there at any time.
import { polytopeKinds } from "../engine/types.ts";
import type { History } from "./history.ts";
import { entriesOf, LEAST_DEPTH, lineWidths, LONGEST_FORMULA, MOST_DEPTH, MOST_EQUATIONS, reserveIds, type Project } from "./project.ts";
import { LEAST_CELLS, LEAST_DIMENSION, LEAST_ZOOM, MOST_CELLS, MOST_DIMENSION, MOST_ZOOM, onlyInFour, opacities, planesOf, type Look, type Shape, type Space } from "./space.ts";

/** Version 2 added space. */
const VERSION = 2;
/** Steps in each direction. */
const STEPS = 50;

interface Kept {
  readonly version: number;
  /** The text of the project that was kept with the steps. Steps of another one are of no use. */
  readonly project: string;
  readonly present: Project;
  /** Nothing in the present state waited for saving. */
  readonly saved: boolean;
  readonly past: readonly Project[];
  readonly future: readonly Project[];
}

export function keepHistory(history: History<Project>, project: string, saved: boolean): string {
  const kept: Kept = { version: VERSION, project, saved, present: history.present, ...history.around(STEPS) };
  return JSON.stringify(kept);
}

/** Returns `null` if the text belongs to another project or version, or is damaged; there is nothing to undo then. */
export function readHistory(text: string | null, project: string): Pick<Kept, "present" | "saved" | "past" | "future"> | null {
  try {
    const kept: Kept = JSON.parse(text ?? "null");
    if (kept?.version !== VERSION || kept.project !== project) return null;
    const { present, saved, past, future } = kept;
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

function isProject(p: Project): boolean {
  const { camera, range, tilesOf, equations, parameters, place, space } = p;
  return (
    isId(p.document) &&
    isText(p.title, 1000) &&
    typeof p.grid === "boolean" &&
    (tilesOf === null || tilesOf === "selected" || isId(tilesOf)) &&
    (camera === null || (areNumbers(camera.x, camera.y, camera.unitsPerPixel) && camera.unitsPerPixel > 0)) &&
    (range === null || (areNumbers(range.xMin, range.xMax, range.yMin, range.yMax) && range.xMin < range.xMax && range.yMin < range.yMax)) &&
    ["plane", "space"].includes(place) &&
    isSpace(space) &&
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
