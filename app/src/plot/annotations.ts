// Places of numbers, signs and marks in the plot. Lengths are in the units of the page. The screen and the
// exported figures use the same functions.
import { signOf, type PlotResult, type View } from "../engine/types.ts";
import { gridLines, gridStep, label, type Size } from "./view.ts";

/** True if nothing that is marked lies in the rectangle: left, top, right, bottom. */
export type Free = (left: number, top: number, right: number, bottom: number) => boolean;

/** A rectangle of the plot in units of the page. */
export interface Covered {
  readonly left: number;
  readonly top: number;
  readonly width: number;
  readonly height: number;
}

/** Free places that none of the rectangles covers either. */
export const without =
  (free: Free, covered: readonly Covered[] = []): Free =>
  (left, top, right, bottom) =>
    free(left, top, right, bottom) &&
    !covered.some((c) => left < c.left + c.width && right > c.left && top < c.top + c.height && bottom > c.top);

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
  /** The number stands inside the plot, and its tick reaches from the border to it. */
  readonly inside: boolean;
  /** Length of the tick. */
  readonly length: number;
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
  /** Numbers that are left out on the screen. Their ticks stay, so that the steps stay even. */
  readonly without?: { readonly bottom: readonly AxisNumber[]; readonly left: readonly AxisNumber[] };
}

/**
 * Distances for text of 13 units or more. They shrink with smaller text, so that the small preview of a figure shows the
 * same places as the figure itself.
 */
export const unitOf = (fontSize: number) => Math.min(1, fontSize / 13);
const BORDER = 10;
const BESIDE = 5;
/** A number in line with its tick may stand this much further from the border, if a curve runs along it. */
const FURTHER = 12;
/** Length of the marks at the border that belong to the numbers. */
const TICK = 6;
/** Steps in which a place inside the plot is looked for. */
const SEARCH = 4;

/**
 * Numbers at the lower and left border. One that a curve would cross moves a little: beside its tick, or a little
 * further from the border in line with it, and never so far that it could belong to something else. If there is no such
 * place, it is left out: no number lies under a curve, and none away from its tick.
 *
 * An axis with fewer than two numbers has no scale. Then its numbers stand closer together, which gives more of them a
 * chance. If that does not help, all of them stand at the opposite border, with their ticks, and otherwise inside the
 * plot, each at the end of its tick, which then reaches from the border to it. A view that is full of curves has no
 * place for a number at all; see `hasScale`.
 */
export const axes = (view: View, size: Size, fontSize: number, measure: (text: string) => number, free: Free): Axes =>
  placed({ view, size, fontSize, measure, fixed: false }, gridStep(unitsOf(view, size), APART * fontSize), free);

/** Least distance of the numbers in a figure and on the screen, as a multiple of the size of the text. */
const APART = 3.4;
const APART_ON_SCREEN = 4.7;
const unitsOf = (view: View, size: Size) => (view.xMax - view.xMin) / size.width;

/** Distance of the numbers on an axis: as close as their texts allow. */
export function stepFor(lo: number, hi: number, length: number, least: number, wide: ((text: string) => number) | null, apart: number): number {
  const units = (hi - lo) / length;
  let step = gridStep(units, least);
  for (let i = 0; wide && i < 6; i++) {
    const widest = Math.max(0, ...gridLines(lo, hi, step).map((v) => wide(label(v, step))));
    if (step / units >= widest + apart) break;
    step = gridStep(units, widest + apart);
  }
  return step;
}

/** What was decided about the numbers of an axis when the picture was at rest. */
interface KeptAxis {
  readonly step: number;
  readonly place: Place;
  /** Where the numbers stand across the axis, and those that were left out, because a curve covers them. */
  readonly at: ReadonlyMap<string, number>;
  readonly hidden: ReadonlySet<string>;
}
export interface KeptAxes {
  readonly usual: number;
  readonly size: Size;
  readonly fontSize: number;
  readonly bottom: KeptAxis;
  readonly left: KeptAxis;
}

/**
 * The numbers on the screen. Every one stands exactly at its tick, all of an axis in one line, and one that a curve would
 * cross is left out as a whole. With `kept` something moves: the numbers go with the plane, and which of them are there is
 * not decided again before the picture is at rest. Otherwise they would jump and blink with every step of a slider.
 *
 * An axis that would have no scale this way takes the other places of `axes`, also in line with the ticks. So does one that
 * would keep less than the share `least` of its numbers.
 */
export function screenAxes(view: View, size: Size, fontSize: number, measure: (text: string) => number, free: Free, kept: KeptAxes | null = null, least = 0): { axes: Axes; kept: KeptAxes } {
  const on: Plot = { view, size, fontSize, measure, fixed: true };
  const usual = gridStep(unitsOf(view, size), APART_ON_SCREEN * fontSize);
  const everywhere = { at: new Map<string, number>(), hidden: new Set<string>() };
  /** All numbers of an axis at its border, whatever covers them. */
  const every = (numbers: typeof lowerNumbers, step: number, place: Place) => numbers(on, step, place === "far" ? "far" : "near", () => true, everywhere);
  const without = ({ bottom, left }: Pick<KeptAxes, "bottom" | "left">) => ({
    bottom: every(lowerNumbers, bottom.step, bottom.place).filter((n) => bottom.hidden.has(n.text)),
    left: every(leftNumbers, left.step, left.place).filter((n) => left.hidden.has(n.text)),
  });
  if (kept?.usual === usual && kept.size.width === size.width && kept.size.height === size.height && kept.fontSize === fontSize) {
    const all = (): boolean => true;
    return { axes: { ...grid(view, usual), bottom: lowerNumbers(on, kept.bottom.step, kept.bottom.place, all, kept.bottom), left: leftNumbers(on, kept.left.step, kept.left.place, all, kept.left), without: without(kept) }, kept };
  }
  const found = placed(on, usual, free, least);
  const keep = (axis: Found, across: (n: AxisNumber) => number, numbers: typeof lowerNumbers): KeptAxis => {
    const at = new Map(axis.numbers.map((n) => [n.text, across(n)]));
    return { step: axis.step, place: axis.place, at, hidden: new Set(every(numbers, axis.step, axis.place).flatMap((n) => (at.has(n.text) ? [] : [n.text]))) };
  };
  const next = { usual, size, fontSize, bottom: keep(found.lower, (n) => n.y, lowerNumbers), left: keep(found.upright, (n) => n.x, leftNumbers) };
  return { axes: { ...found, without: without(next) }, kept: next };
}

export interface KeptScales {
  readonly lower: KeptAxes;
  readonly upright: KeptAxes;
}
/**
 * The same for a picture in which each axis has a scale of its own, such as that of a run or of data, and so a step of its
 * own. `least`: share of the upright numbers below which they stand elsewhere. Only beside a curve that runs along the
 * border, such as 1/x, and not beside a path that crosses it here and there.
 */
export function axesOfScales(view: View, size: Size, fontSize: number, measure: (text: string) => number, free: Free, kept: KeptScales | null = null, least = 0): { axes: Axes; kept: KeptScales } {
  const lower = screenAxes(view, size, fontSize, measure, free, kept?.lower);
  const half = 0.62 * fontSize;
  const taken = lower.axes.bottom.map(({ text, x, y }) => ({ left: x - measure(text) / 2 - 5, top: y - half, width: measure(text) + 10, height: 2 * half }));
  // The step follows from the scale across, so the upright axis is asked for in a view that has its own scale on both.
  const own = { ...view, xMin: 0, xMax: ((view.yMax - view.yMin) / size.height) * size.width };
  const upright = screenAxes(own, size, fontSize, measure, without(free, taken), kept?.upright, least);
  const { step, gridX, bottom } = lower.axes;
  const { gridY, left } = upright.axes;
  return {
    axes: { step, gridX, gridY, bottom, left, without: { bottom: lower.axes.without!.bottom, left: upright.axes.without!.left } },
    kept: { lower: lower.kept, upright: upright.kept },
  };
}

interface Plot {
  readonly view: View;
  readonly size: Size;
  readonly fontSize: number;
  readonly measure: (text: string) => number;
  /** A number stands at its tick or not at all. */
  readonly fixed: boolean;
}
interface Found {
  readonly step: number;
  readonly place: Place;
  readonly numbers: readonly AxisNumber[];
}

function grid(view: View, step: number): Pick<Axes, "step" | "gridX" | "gridY"> {
  const isAxis = (v: number) => Math.abs(v) < step / 2;
  return { step, gridX: gridLines(view.xMin, view.xMax, step).filter((v) => !isAxis(v)), gridY: gridLines(view.yMin, view.yMax, step).filter((v) => !isAxis(v)) };
}

function placed(on: Plot, usual: number, free: Free, least = 0): Axes & { readonly lower: Found; readonly upright: Found } {
  const { view, fontSize, measure } = on;
  const closer = gridStep(0.4 * usual, 1);
  const half = 0.62 * fontSize;
  const taken: [number, number, number, number][] = [];
  const clear: Free = (l, t, r, b) => free(l, t, r, b) && !taken.some(([l2, t2, r2, b2]) => l < r2 + 5 && r + 5 > l2 && t < b2 && b > t2);
  const box = (n: AxisNumber): [number, number, number, number] => {
    const wide = measure(n.text);
    const left = n.anchor === "middle" ? n.x - wide / 2 : n.anchor === "end" ? n.x - wide : n.x;
    return [left, n.y - half, left + wide, n.y + half];
  };
  const best = (numbers: typeof lowerNumbers): Found => {
    let most: Found = { step: usual, place: "near", numbers: [] };
    let highest = 0;
    for (const place of ["near", "far", "inside"] as const) {
      for (const step of [usual, closer]) {
        const found = numbers(on, step, place, clear);
        const share = least > 0 ? found.length / Math.max(1, numbers(on, step, "near", () => true).length) : 0;
        if (found.length >= 2 && share > highest ? true : most.numbers.length < 2 && found.length > most.numbers.length) {
          most = { step, place, numbers: found };
          highest = share;
        }
        if (most.numbers.length >= 2 && highest >= least) return most;
      }
    }
    return most;
  };
  const lower = best(lowerNumbers);
  taken.push(...lower.numbers.map(box));
  const upright = best(leftNumbers);
  return { ...grid(view, usual), bottom: lower.numbers, left: upright.numbers, lower, upright };
}

/** Both axes have at least two numbers. Otherwise the page has to say in words what the plot shows. */
export const hasScale = ({ bottom, left }: Axes) => bottom.length >= 2 && left.length >= 2;

/** At the lower or left border, at the opposite one, or anywhere between them. */
type Place = "near" | "far" | "inside";

type Decided = Pick<KeptAxis, "at" | "hidden">;

/** Numbers of the horizontal axis. */
function lowerNumbers({ view, size, fontSize, measure, fixed }: Plot, step: number, place: Place, clear: Free, decided?: Decided): AxisNumber[] {
  const { width, height } = size;
  const half = 0.62 * fontSize;
  const far = place === "far";
  const inward = far ? 1 : -1;
  const unit = unitOf(fontSize);
  const line = far ? BORDER * unit + 0.7 * half : height - BORDER * unit - 0.7 * half;
  const out: AxisNumber[] = [];
  let end = Number.NEGATIVE_INFINITY;
  for (const value of gridLines(view.xMin, view.xMax, step)) {
    const tick = transform(view, size).x(value);
    if (tick < 2 * fontSize || tick > width - fontSize) continue;
    const text = label(value, step);
    if (decided?.hidden.has(text)) continue;
    const before = decided?.at.get(text);
    const wide = measure(text);
    const inLine = (y: number) => ({ anchor: "middle", left: tick - wide / 2, x: tick, y }) as const;
    const places = place === "inside"
      ? decided ? before === undefined ? [] : [inLine(before)] : lengths(FURTHER * unit, line - half, SEARCH * unit).map((by) => inLine(line - by))
      : fixed ? [inLine(line)] : [
          inLine(line),
          { anchor: "end", left: tick - BESIDE * unit - wide, x: tick - BESIDE * unit, y: line } as const,
          { anchor: "start", left: tick + BESIDE * unit, x: tick + BESIDE * unit, y: line } as const,
          inLine(line + inward * FURTHER * unit),
        ];
    const at = places.find(({ left: l, y }) => l > 4 * unit && l > end + 5 * unit && l + wide < width - 2 && clear(l - 2, y - half, l + wide + 2, y + half));
    if (!at) continue;
    end = at.left + wide;
    out.push({ text, tick, x: at.x, y: at.y, anchor: at.anchor, far, inside: place === "inside", length: place === "inside" ? height - at.y - half : TICK * unit });
  }
  return out;
}

/** Numbers of the vertical axis. */
function leftNumbers({ view, size, fontSize, measure, fixed }: Plot, step: number, place: Place, clear: Free, decided?: Decided): AxisNumber[] {
  const { width, height } = size;
  const unit = unitOf(fontSize);
  const half = 0.62 * fontSize;
  const far = place === "far";
  const out: AxisNumber[] = [];
  let last = Number.POSITIVE_INFINITY;
  for (const value of gridLines(view.yMin, view.yMax, step)) {
    const tick = transform(view, size).y(value);
    if (tick < fontSize || tick > height - 2 * fontSize) continue;
    const text = label(value, step);
    if (decided?.hidden.has(text)) continue;
    const before = decided?.at.get(text);
    const wide = measure(text);
    const x = far ? width - BORDER * unit - wide : BORDER * unit;
    const aside = half + BESIDE * unit;
    const places = place === "inside"
      ? decided ? before === undefined ? [] : [[before, tick] as const] : lengths(FURTHER * unit, width - x - wide - 4 * unit, SEARCH * unit).map((by) => [x + by, tick] as const)
      : fixed ? [[x, tick] as const] : ([[x, tick], [x, tick - aside], [x, tick + aside], [x + (far ? -1 : 1) * FURTHER * unit, tick]] as const);
    const at = places.find(([l, y]) => y + half < last && clear(l - 2, y - half, l + wide + 2, y + half));
    if (!at) continue;
    last = at[1] - half;
    out.push({ text, tick, x: at[0], y: at[1], anchor: "start", far, inside: place === "inside", length: place === "inside" ? at[0] - 3 * unit : TICK * unit });
  }
  return out;
}

/** From `least` to `most` in equal steps. */
const lengths = (least: number, most: number, step: number) =>
  Array.from({ length: Math.max(0, Math.floor((most - least) / step) + 1) }, (_, i) => least + i * step);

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

/** The rectangles of signs and numbers of curves. The numbers of the axes, which come after them, keep away from them. */
export const placesOf = (signs: readonly Sign[], tags: readonly Tag[], fontSize: number): Covered[] => [
  ...signs.map(({ x, y }) => ({ left: x - 7, top: y - 7, width: 14, height: 14 })),
  ...tags.map(({ x, y }) => {
    const radius = (TAG_RADIUS * fontSize) / 13;
    return { left: x - radius, top: y - radius, width: 2 * radius, height: 2 * radius };
  }),
];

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
