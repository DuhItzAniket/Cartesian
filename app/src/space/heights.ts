// Which part of space is shown, if the user leaves it to the application: the heights of the box, its cells and its scale.
import type { Box, Formula, SurfaceRequest, SurfaceResult } from "../engine/types.ts";
import { stepFor } from "./camera.ts";
import { number } from "./words.ts";

/** Half the height of the box in which the application looks for a surface z = f(x, y) first. */
export const PROBE = 10_000;
/** Cells per side of a normal grid: triangles far smaller than the picture, in about a tenth of a second. */
const HEIGHT_CELLS = 120;
const SURFACE_CELLS = 72;

export const normalCells = (form: Formula["form"]) => (form === "height" ? HEIGHT_CELLS : SURFACE_CELLS);

/** Nearly cubic cells, so many along the longest side. */
export function cellsFor(form: Formula["form"], box: Box, wanted: number | null): [number, number, number] {
  const sides = [box.xMax - box.xMin, box.yMax - box.yMin, box.zMax - box.zMin];
  const longest = Math.max(...sides.slice(0, form === "height" ? 2 : 3));
  const n = wanted ?? normalCells(form);
  const [x, y, z] = sides.map((s) => Math.max(4, Math.min(n, Math.round((n * s) / longest))));
  // The heights of a surface z = f(x, y) are computed and not looked for on a grid.
  return [x, y, form === "height" ? 2 : z];
}

export const probeRequest = (request: SurfaceRequest): SurfaceRequest => ({ ...request, box: { ...request.box, zMin: -PROBE, zMax: PROBE }, cells: [60, 60, 2], measure: false });

/** Lowest and highest value, or the range that holds most of them if a few are far away, as beside a pole. */
export function rangeOfHeights({ facts, positions, settings }: SurfaceResult, probe: number): [number, number] | null {
  if (!facts.bounds) return null;
  const { zMin, zMax } = facts.bounds;
  const heights: number[] = [];
  for (let i = 2; i < positions.length; i += 3) heights.push(settings.box.zMin + positions[i] * (settings.box.zMax - settings.box.zMin));
  heights.sort((a, b) => a - b);
  const at = (share: number) => heights[Math.floor(share * (heights.length - 1))];
  const [low, high] = [at(0.05), at(0.95)];
  const cut = zMin <= -probe || zMax >= probe;
  if (cut || zMax - zMin > 8 * (high - low)) {
    const more = 0.5 * (high - low);
    if (more > 1e-3) return [Math.max(zMin, low - more), Math.min(zMax, high + more)];
  }
  return [zMin, zMax];
}

/** Ends at round numbers. With other surfaces in the picture, the box is at least as high as it is wide. */
export function boxOnHeights(box: Box, ranges: readonly (readonly [number, number])[], onlyHeights: boolean): Pick<Box, "zMin" | "zMax"> {
  const half = (box.xMax - box.xMin) / 2;
  if (ranges.length === 0) return { zMin: -half, zMax: half };
  let [low, high] = [Math.min(...ranges.map((r) => r[0])), Math.max(...ranges.map((r) => r[1]))];
  if (high - low < 1e-9 * Math.max(1, Math.abs(high))) [low, high] = [low - 1, high + 1];
  const step = stepFor(high - low, 5);
  const round = (v: number) => Number(v.toPrecision(12)) + 0;
  // A value just above a round number, by rounding, needs no further step.
  const ends = { zMin: round(Math.floor(low / step + 1e-6) * step), zMax: round(Math.ceil(high / step - 1e-6) * step) };
  return onlyHeights ? ends : { zMin: Math.min(ends.zMin, -half), zMax: Math.max(ends.zMax, half) };
}

const sidesOf = (box: Box) => [box.xMax - box.xMin, box.yMax - box.yMin, box.zMax - box.zMin] as const;

/**
 * Equal lengths on all axes, unless the box would become a needle or a sheet: more than three times as high as it is wide,
 * or more than ten times as wide in one direction as in another. `scaleNote` then says so beside the picture.
 */
export function isFitted(scale: "true" | "fit" | null, box: Box): boolean {
  if (scale) return scale === "fit";
  const [x, y, z] = sidesOf(box);
  return z > 3 * Math.max(x, y) || Math.max(x, y, z) > 10.001 * Math.min(x, y, z);
}

/** What the picture does to lengths, or null if they are equal on all axes. */
export function scaleNote(scale: "true" | "fit" | null, box: Box): string | null {
  if (!isFitted(scale, box)) return null;
  const [x, y, z] = sidesOf(box);
  const same = (a: number, b: number) => Math.abs(a / b - 1) < 0.005;
  if (same(x, y) && same(y, z)) return null;
  if (!same(x, y)) return "x, y and z drawn at different scales";
  return z < x ? `z drawn ${number(x / z, 2)} times as high` : `z drawn at 1/${number(z / x, 2)} of its height`;
}

/** Memory that the engine takes without asking, in megabytes. As in bridge/src/limits.rs. */
export const ALLOWED = 1024;

/**
 * About how many megabytes a surface needs: one number per point of the grid, and the triangles of a surface with twice the
 * area of a side of the box. The engine computes the exact number after it has seen all points.
 */
export function megabytesFor(form: Formula["form"], [x, y, z]: readonly [number, number, number]): number {
  const points = (x + 1) * (y + 1) * (form === "height" ? 1 : z + 1);
  const mesh = form === "height" ? 200 * x * y : 520 * (x * y + y * z + z * x);
  return (8 * points + mesh) / 2 ** 20;
}

/** A box with round ends around several ones. */
export function roundBox(boxes: readonly Box[]): Box {
  const side = (low: "xMin" | "yMin" | "zMin", high: "xMax" | "yMax" | "zMax") => {
    const [from, to] = [Math.min(...boxes.map((b) => b[low])), Math.max(...boxes.map((b) => b[high]))];
    // A little room, so that a closed surface does not touch the box.
    const width = Math.max(to - from, 1e-6);
    const step = stepFor(width, 10);
    const round = (v: number) => Number(v.toPrecision(12)) + 0;
    return { [low]: round(Math.floor((from - 0.02 * width) / step) * step), [high]: round(Math.ceil((to + 0.02 * width) / step) * step) };
  };
  return { ...side("xMin", "xMax"), ...side("yMin", "yMax"), ...side("zMin", "zMax") } as unknown as Box;
}
