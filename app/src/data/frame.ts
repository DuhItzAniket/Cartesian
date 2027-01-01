// What the picture of the data shows of the plane. Each axis has a scale of its own, so the rectangle alone is kept and
// not a camera as in the plane.
import type { View } from "../engine/types.ts";
import type { Size } from "../plot/view.ts";

/** Lengths beside the points, in units of the page. */
export interface Room {
  readonly left: number;
  readonly right: number;
  readonly top: number;
  readonly bottom: number;
}

/** Narrower ranges than this share of their largest number are not plotted: the cells would be as fine as the numbers. */
const NARROWEST = 2e-9;
const WIDEST = 1e300;

/** A range with a length, also around a single number. */
function spread(lo: number, hi: number): [number, number] {
  const least = NARROWEST * Math.max(Math.abs(lo), Math.abs(hi));
  if (hi - lo > least) return [lo, hi];
  const by = Math.abs(lo) / 10 || 1;
  return [lo - by, hi + by];
}

/** Everything in `extent`, with room for the numbers of the axes, but never more than half of the picture for them. */
export function viewOn(extent: View, size: Size, room: Room): View {
  const fit = (lo: number, hi: number, before: number, after: number, length: number): [number, number] => {
    const [from, to] = spread(lo, hi);
    const share = Math.min(1, length / 2 / (before + after));
    const units = (to - from) / (length - share * (before + after));
    return [from - share * before * units, to + share * after * units];
  };
  const [xMin, xMax] = fit(extent.xMin, extent.xMax, room.left, room.right, size.width);
  const [yMin, yMax] = fit(extent.yMin, extent.yMax, room.bottom, room.top, size.height);
  return { xMin, xMax, yMin, yMax };
}

const isUsable = (lo: number, hi: number) => Math.abs(lo) < WIDEST && Math.abs(hi) < WIDEST && hi - lo > NARROWEST * Math.max(Math.abs(lo), Math.abs(hi));
/** The new view, or the former one if the engine could not plot in it. */
const usable = (next: View, former: View): View => (isUsable(next.xMin, next.xMax) && isUsable(next.yMin, next.yMax) ? next : former);

/** The point of the plane under a place of the picture. */
export const pointAt = ({ xMin, xMax, yMin, yMax }: View, { width, height }: Size, px: number, py: number): [number, number] => [
  xMin + (px / width) * (xMax - xMin),
  yMax - (py / height) * (yMax - yMin),
];

/** Moves the picture by a distance in units of the page. */
export function panned(view: View, size: Size, dx: number, dy: number): View {
  const x = (dx / size.width) * (view.xMax - view.xMin);
  const y = (dy / size.height) * (view.yMax - view.yMin);
  return usable({ xMin: view.xMin - x, xMax: view.xMax - x, yMin: view.yMin + y, yMax: view.yMax + y }, view);
}

/** Enlarges both axes by `factor` and keeps the point under the place (`px`, `py`) where it is. */
export function zoomed(view: View, size: Size, factor: number, px = size.width / 2, py = size.height / 2): View {
  const [x, y] = pointAt(view, size, px, py);
  const near = (v: number, fixed: number) => fixed + (v - fixed) / factor;
  return usable({ xMin: near(view.xMin, x), xMax: near(view.xMax, x), yMin: near(view.yMin, y), yMax: near(view.yMax, y) }, view);
}

/** The view that shows what lies between two corners in the picture. */
export function between(view: View, size: Size, x0: number, y0: number, x1: number, y1: number): View {
  const [left, top] = pointAt(view, size, Math.min(x0, x1), Math.min(y0, y1));
  const [right, bottom] = pointAt(view, size, Math.max(x0, x1), Math.max(y0, y1));
  return usable({ xMin: left, xMax: right, yMin: bottom, yMax: top }, view);
}
