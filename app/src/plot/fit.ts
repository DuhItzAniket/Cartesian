import type { Engine, PlotRequest, View } from "../engine/types.ts";
import { cameraOn, firstCamera, viewOf, type Camera, type Size } from "./view.ts";

/** A curve that leaves the square from -REACH to REACH counts as unbounded. */
const REACH = 1000;
const DEPTH = 8;

/**
 * A rectangle that contains the whole curve within the square from -REACH to REACH, or null if the curve
 * leaves the square or has no point in it. Everything else in the square is excluded by the plotter.
 */
export async function extent(engine: Engine, request: Omit<PlotRequest, "view" | "depth">, signal?: AbortSignal): Promise<View | null> {
  let view: View = { xMin: -REACH, xMax: REACH, yMin: -REACH, yMax: REACH };
  for (let round = 0; round < 14; round++) {
    const { cells } = await engine.plot({ ...request, tiles: false, view, depth: DEPTH }, signal);
    if (cells.length === 0) return null;
    const n = 2 ** DEPTH;
    let [left, right, low, high] = [n, 0, n, 0];
    for (let i = 0; i < cells.length; i += 2) {
      left = Math.min(left, cells[i]);
      right = Math.max(right, cells[i] + 1);
      low = Math.min(low, cells[i + 1]);
      high = Math.max(high, cells[i + 1] + 1);
    }
    if (round === 0 && (left === 0 || low === 0 || right === n || high === n)) return null;
    const [w, h]: [number, number] = [(view.xMax - view.xMin) / n, (view.yMax - view.yMin) / n];
    const next = { xMin: view.xMin + left * w, xMax: view.xMin + right * w, yMin: view.yMin + low * h, yMax: view.yMin + high * h };
    const shrunk = Math.max(right - left, high - low) / n;
    // A single point would shrink for ever.
    if (Math.max(next.xMax - next.xMin, next.yMax - next.yMin) < 1e-6) return grown(next, 0.5);
    view = next;
    if (shrunk > 0.6) return view;
  }
  return view;
}

const grown = (v: View, by: number): View => ({ xMin: v.xMin - by, xMax: v.xMax + by, yMin: v.yMin - by, yMax: v.yMax + by });

/** The view on all bounded curves. If a curve is unbounded, the first view belongs to it as well. */
export function cameraOnAll(extents: readonly (View | null)[], size: Size): Camera {
  const start = viewOf(firstCamera(size), size);
  const known = extents.filter((e) => e !== null);
  if (known.length === 0) return firstCamera(size);
  const views = known.length < extents.length ? [...known, start] : known;
  const all = views.reduce((a, b) => ({
    xMin: Math.min(a.xMin, b.xMin),
    xMax: Math.max(a.xMax, b.xMax),
    yMin: Math.min(a.yMin, b.yMin),
    yMax: Math.max(a.yMax, b.yMax),
  }));
  return cameraOn(all, size, known.length < extents.length ? 0 : 0.12);
}
