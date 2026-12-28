// The steps for Undo, kept on the device while the application is not in front. Android can end it there at any time.
import type { History } from "./history.ts";
import { LEAST_DEPTH, lineWidths, LONGEST_FORMULA, MOST_DEPTH, MOST_EQUATIONS, reserveIds, type Project } from "./project.ts";

const VERSION = 1;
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

function isProject(p: Project): boolean {
  const { camera, range, tilesOf, equations, parameters } = p;
  return (
    isId(p.document) &&
    isText(p.title, 1000) &&
    typeof p.grid === "boolean" &&
    (tilesOf === null || tilesOf === "selected" || isId(tilesOf)) &&
    (camera === null || (areNumbers(camera.x, camera.y, camera.unitsPerPixel) && camera.unitsPerPixel > 0)) &&
    (range === null || (areNumbers(range.xMin, range.xMax, range.yMin, range.yMax) && range.xMin < range.xMax && range.yMin < range.yMax)) &&
    equations.length <= MOST_EQUATIONS &&
    new Set(equations.map((e) => e.id)).size === equations.length &&
    equations.every(
      (e) =>
        isId(e.id) &&
        isText(e.text, 2 * LONGEST_FORMULA) &&
        [1, 2, 3, 4, 5, 6].includes(e.colour) &&
        typeof e.shown === "boolean" &&
        (e.width === null || lineWidths.some((w) => w === e.width)) &&
        ["interval", "affine"].includes(e.method) &&
        (e.depth === null || (Number.isInteger(e.depth) && e.depth >= LEAST_DEPTH && e.depth <= MOST_DEPTH)),
    ) &&
    parameters.every((q) => isText(q.name, 100) && areNumbers(q.value, q.min, q.max) && q.min < q.max && q.min <= q.value && q.value <= q.max)
  );
}
