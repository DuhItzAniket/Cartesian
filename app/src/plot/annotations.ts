// Places of numbers, signs and marks in the plot. Lengths are in the units of the page. The screen and the
// exported figures use the same functions.
import { signOf, type PlotResult, type View } from "../engine/types.ts";
import { gridLines, gridStep, label, type Size } from "./view.ts";

/** True if nothing that is marked lies in the rectangle: left, top, right, bottom. */
export type Free = (left: number, top: number, right: number, bottom: number) => boolean;

export interface Transform {
  x(value: number): number;
  y(value: number): number;
}

export function transform(view: View, size: Size): Transform {
  return {
    x: (v) => ((v - view.xMin) / (view.xMax - view.xMin)) * size.width,
    y: (v) => ((view.yMax - v) / (view.yMax - view.yMin)) * size.height,
  };
}

export interface AxisNumber {
  readonly text: string;
  /** End of the tick at the border of the plot. */
  readonly tick: number;
  /** The tick stands at the upper or right border, because the curves leave no room at the usual one. */
  readonly far: boolean;
  readonly x: number;
  readonly y: number;
  readonly anchor: "start" | "middle" | "end";
}

export interface Axes {
  readonly step: number;
  /** Values of the grid lines without the axes. */
  readonly gridX: readonly number[];
  readonly gridY: readonly number[];
  /** Numbers of the horizontal axis; `y` is the middle of the text. */
  readonly bottom: readonly AxisNumber[];
  /** Numbers of the vertical axis. */
  readonly left: readonly AxisNumber[];
}

/** Distances from the border at which a number is tried, if a curve runs along it. */
const INWARD = [0, 12, 24, 36, 48, 60] as const;

/**
 * Numbers at the lower and left border. One that a curve would cross moves beside its tick, then away from the
 * border, then to the opposite border. If a curve is everywhere, it is left out: no number lies under a curve.
 *
 * With large text or a small plot the usual distance of the numbers can leave fewer than two on an axis,
 * which would then have no scale. They stand closer together in that case.
 */
export function axes(view: View, size: Size, fontSize: number, measure: (text: string) => number, free: Free): Axes {
  const usual = gridStep((view.xMax - view.xMin) / size.width, 3.4 * fontSize);
  const first = axesWith(usual, view, size, fontSize, measure, free);
  const values = (list: readonly AxisNumber[]) => list.length;
  if (values(first.bottom) >= 2 && values(first.left) >= 2) return first;
  const closer = axesWith(gridStep(0.4 * usual, 1), view, size, fontSize, measure, free);
  return {
    ...first,
    bottom: values(first.bottom) >= 2 ? first.bottom : closer.bottom,
    left: values(first.left) >= 2 ? first.left : closer.left,
  };
}

function axesWith(step: number, view: View, size: Size, fontSize: number, measure: (text: string) => number, free: Free): Axes {
  const { width, height } = size;
  const to = transform(view, size);
  const xs = gridLines(view.xMin, view.xMax, step);
  const ys = gridLines(view.yMin, view.yMax, step);
  const isAxis = (v: number) => Math.abs(v) < step / 2;
  const half = 0.62 * fontSize;
  const taken: [number, number, number, number][] = [];
  const clear = (l: number, t: number, r: number, b: number) =>
    free(l, t, r, b) && !taken.some(([l2, t2, r2, b2]) => l < r2 + 5 && r + 5 > l2 && t < b2 && b > t2);

  const bottom: AxisNumber[] = [];
  const low = height - 10 - half * 0.7;
  const high = 10 + half * 0.7;
  for (const value of xs) {
    const tick = to.x(value);
    const text = label(value, step);
    const wide = measure(text);
    if (tick < 2 * fontSize || tick > width - fontSize) continue;
    const at = [...INWARD.map((d) => low - d), high].flatMap((y) =>
      ([["middle", tick - wide / 2], ["end", tick - 5 - wide], ["start", tick + 5]] as const).map(([anchor, l]) => ({ anchor, l, y })),
    ).find(({ l, y }) => l > 4 && l + wide < width - 2 && clear(l - 2, y - half, l + wide + 2, y + half));
    if (!at) continue;
    taken.push([at.l, at.y - half, at.l + wide, at.y + half]);
    const x = at.anchor === "middle" ? tick : at.anchor === "end" ? at.l + wide : at.l;
    bottom.push({ text, tick, x, y: at.y, anchor: at.anchor, far: at.y === high });
  }

  const left: AxisNumber[] = [];
  for (const value of ys) {
    const tick = to.y(value);
    const text = label(value, step);
    if (tick < fontSize || tick > height - 2 * fontSize) continue;
    const wide = measure(text);
    const beside = [tick - half - 5, tick + half + 5];
    const at = [
      ...INWARD.map((d) => ({ x: 10 + d, y: tick })),
      ...INWARD.flatMap((d) => beside.map((y) => ({ x: 10 + d, y }))),
      ...[tick, ...beside].map((y) => ({ x: width - 10 - wide, y })),
    ].find(({ x, y }) => clear(x - 2, y - half, x + wide + 2, y + half));
    if (!at) continue;
    taken.push([at.x, at.y - half, at.x + wide, at.y + half]);
    left.push({ text, tick, x: at.x, y: at.y, anchor: "start", far: at.x === width - 10 - wide });
  }
  return { step, gridX: xs.filter((v) => !isAxis(v)), gridY: ys.filter((v) => !isAxis(v)), bottom, left };
}

export interface Sign {
  readonly x: number;
  readonly y: number;
  readonly positive: boolean;
}

/** + and − in the large tiles, so that the two tints are not told apart by colour alone. */
export function signs(result: PlotResult, view: View, size: Size, free: Free, numbers = true): Sign[] {
  const to = transform(view, size);
  const { view: from } = result.settings;
  const { tiles } = result;
  const [w, h] = [from.xMax - from.xMin, from.yMax - from.yMin];
  const unit = Math.max(size.width, 360);
  const apart = size.width < 500 ? 70 : 84;
  const large: [number, number][] = [];
  const pixelsPerUnit = size.width / (view.xMax - view.xMin);
  for (let i = 0; i < tiles.length; i += 3) {
    const sign = signOf(tiles[i + 2]);
    const length = (w / 2 ** (tiles[i + 2] & 255)) * pixelsPerUnit;
    if (sign !== 0 && length >= (sign > 0 ? 0.11 : 0.055) * unit) large.push([length, i]);
  }
  // Large tiles first; the order of the plotter breaks ties, so the picture does not flicker.
  large.sort((a, b) => b[0] - a[0] || a[1] - b[1]);
  const put: Sign[] = [];
  for (const [, i] of large.slice(0, 400)) {
    const positive = signOf(tiles[i + 2]) > 0;
    const n = 2 ** (tiles[i + 2] & 255);
    const x = Math.max(0, to.x(from.xMin + (tiles[i] / n) * w)) + 11;
    const y = Math.max(0, to.y(from.yMin + ((tiles[i + 1] + 1) / n) * h)) + 11;
    const right = to.x(from.xMin + ((tiles[i] + 1) / n) * w);
    const bottom = to.y(from.yMin + (tiles[i + 1] / n) * h);
    if (x + 7 > Math.min(right, size.width) || y + 7 > Math.min(bottom, size.height - (numbers ? 26 : 0)) || (numbers && x < 38)) continue;
    if (!free(x - 7, y - 7, x + 7, y + 7)) continue;
    if (put.some((s) => s.positive === positive && Math.hypot(s.x - x, s.y - y) < apart)) continue;
    put.push({ x, y, positive });
  }
  return put;
}

export interface Tag {
  readonly number: number;
  readonly x: number;
  readonly y: number;
}

export const TAG_RADIUS = 10;

/**
 * Places for the numbers of the curves: beside the curve, where nothing is marked. A curve without such a
 * place gets none; its number is in the list.
 */
export function tags(
  curves: readonly { readonly number: number; readonly result: PlotResult; readonly width: number }[],
  view: View,
  size: Size,
  free: Free,
  scale = 1,
): Tag[] {
  const to = transform(view, size);
  const radius = TAG_RADIUS * scale;
  const goals = [[0.76, 0.86], [0.27, 0.27], [0.7, 0.2], [0.25, 0.75], [0.5, 0.15], [0.5, 0.85]];
  const placed: Tag[] = [];
  for (const { number, result, width } of curves) {
    const { depth, view: from } = result.settings;
    const n = 2 ** depth;
    const [gx, gy] = goals[(number - 1) % goals.length].map((share, i) => share * (i === 0 ? size.width : size.height));
    // The number stands at the curve and not at a pole, unless there is nothing else.
    const certain = result.markedCells - result.uncertainCells || result.markedCells;
    const stride = 2 * Math.max(1, Math.floor(certain / 600));
    const points: [number, number, number][] = [];
    for (let i = 0; i < 2 * certain; i += stride) {
      const x = to.x(from.xMin + ((result.cells[i] + 0.5) / n) * (from.xMax - from.xMin));
      const y = to.y(from.yMin + ((result.cells[i + 1] + 0.5) / n) * (from.yMax - from.yMin));
      if (x > 0 && y > 0 && x < size.width && y < size.height) points.push([Math.hypot(x - gx, y - gy), x, y]);
    }
    points.sort((a, b) => a[0] - b[0]);
    const away = radius + width / 2 + 5 * scale;
    search: for (const [, px, py] of points) {
      for (const [dx, dy] of [[0.71, 0.71], [-0.71, -0.71], [0.71, -0.71], [-0.71, 0.71], [1, 0], [-1, 0], [0, -1], [0, 1]]) {
        const [x, y] = [px + dx * away, py + dy * away];
        const r = radius + 2 * scale;
        if (x < 34 * scale + r || y < r || x > size.width - r || y > size.height - 24 * scale - r) continue;
        if (placed.some((t) => Math.hypot(t.x - x, t.y - y) < 2.6 * radius) || !free(x - r, y - r, x + r, y + r)) continue;
        placed.push({ number, x, y });
        break search;
      }
    }
  }
  return placed;
}

export interface Box {
  readonly width: number;
  readonly height: number;
}

/** The first of the corners at which a box covers nothing that is marked, or null. */
export function cornerFor(
  box: Box,
  size: Size,
  free: Free,
  corners: readonly ("bottom-left" | "top-left" | "top-right" | "bottom-right")[],
  margin: { readonly left: number; readonly right: number; readonly top: number; readonly bottom: number },
): { left: number; top: number; corner: string } | null {
  for (const corner of corners) {
    const left = corner.endsWith("left") ? margin.left : size.width - margin.right - box.width;
    const top = corner.startsWith("top") ? margin.top : size.height - margin.bottom - box.height;
    if (left < 0 || top < 0) continue;
    if (free(left, top, left + box.width, top + box.height)) return { left, top, corner };
  }
  return null;
}

/**
 * Place for a box near a rectangle. The nearest one at which it covers neither the rectangle nor anything
 * marked, else the nearest one beside the rectangle.
 */
export function placeNear(
  box: Box,
  around: { readonly left: number; readonly top: number; readonly right: number; readonly bottom: number },
  size: Size,
  free: Free,
): { left: number; top: number; clear: boolean } {
  const [cx, cy] = [(around.left + around.right) / 2, (around.top + around.bottom) / 2];
  let best: { left: number; top: number; clear: boolean } | null = null;
  let nearest = Infinity;
  const [mostLeft, mostTop] = [Math.max(8, size.width - box.width - 8), Math.max(8, size.height - box.height - 8)];
  const tops = steps(8, mostTop, [around.top - box.height - 30, around.bottom + 30, around.top]);
  const lefts = steps(8, mostLeft, [around.left, around.right + 12, around.left - box.width - 12]);
  for (const top of tops) {
    for (const left of lefts) {
      const covers = left < around.right + 6 && left + box.width > around.left - 6 && top < around.bottom + 6 && top + box.height > around.top - 6;
      if (covers) continue;
      const away = Math.hypot(left + box.width / 2 - cx, top + box.height / 2 - cy);
      const clear = free(left, top, left + box.width, top + box.height);
      if (best && (best.clear && !clear || best.clear === clear && away >= nearest)) continue;
      best = { left, top, clear };
      nearest = away;
    }
  }
  return best ?? { left: 8, top: 8, clear: false };
}

function steps(from: number, to: number, preferred: readonly number[]): number[] {
  const out = preferred.filter((v) => v >= from && v <= to);
  for (let v = from; v < to; v += 24) out.push(v);
  return [...out, to];
}
