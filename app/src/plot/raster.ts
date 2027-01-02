import { signOf, type PlotResult, type View } from "../engine/types.ts";
import type { Size } from "./view.ts";

/** Overlap in pixels below which a pixel does not belong to a cell. It absorbs rounding, not cells. */
const SLIVER = 1e-6;

/**
 * Sets `bit` in every pixel that a marked cell touches. Rounding goes outward and every cell in the view
 * gets at least one pixel, so the picture may show more than the engine marked, but never less.
 *
 * `view` is what the canvas shows. It may differ from the view of the result while a new result is
 * being computed. `certain` leaves out the cells in which the formula may have no value.
 */
export function mark(mask: Uint8Array, size: Size, result: PlotResult, view: View, bit: number, certain = false): void {
  const { width, height } = size;
  const n = 2 ** result.settings.depth;
  const from = result.settings.view;
  const columns = spans(n, from.xMin, from.xMax, view.xMin, view.xMax, width);
  // Pixel rows count from above.
  const rows = spans(n, -from.yMax, -from.yMin, -view.yMax, -view.yMin, height);
  const { cells } = result;
  const end = cells.length - (certain ? 2 * result.uncertainCells : 0);
  for (let i = 0; i < end; i += 2) {
    const c = 2 * cells[i];
    const r = 2 * (n - 1 - cells[i + 1]);
    const left = columns[c];
    const right = columns[c + 1];
    for (let y = rows[r]; y < rows[r + 1]; y++) {
      for (let p = y * width + left; p < y * width + right; p++) mask[p] |= bit;
    }
  }
}

/** First pixel and the pixel after the last one for each of `n` equal parts of `lo` to `hi`. */
function spans(n: number, lo: number, hi: number, viewLo: number, viewHi: number, length: number): Int32Array {
  const scale = length / (viewHi - viewLo);
  const start = (lo - viewLo) * scale;
  const part = ((hi - lo) * scale) / n;
  const out = new Int32Array(2 * n);
  const clip = (v: number) => Math.min(length, Math.max(0, v));
  for (let k = 0; k < n; k++) {
    const first = Math.floor(start + k * part + SLIVER);
    const end = Math.max(first + 1, Math.ceil(start + (k + 1) * part - SLIVER));
    out[2 * k] = clip(first);
    out[2 * k + 1] = clip(end);
  }
  return out;
}

/** Pixel at which each of the `n + 1` borders of `n` equal parts lies, rounded to the nearest one. */
export function borders(n: number, lo: number, hi: number, viewLo: number, viewHi: number, length: number): Int32Array {
  const scale = length / (viewHi - viewLo);
  const start = (lo - viewLo) * scale;
  const part = ((hi - lo) * scale) / n;
  const out = new Int32Array(n + 1);
  for (let k = 0; k <= n; k++) out[k] = Math.min(length, Math.max(0, Math.round(start + k * part)));
  return out;
}

export interface Tints {
  readonly positive: number;
  readonly negative: number;
  /** Lines and ground of tiles on which the formula has no value. */
  readonly hatch: number;
  readonly ground: number;
  /** Distance and width of these lines in pixels. */
  readonly apart: number;
  readonly thick: number;
}

/** Fills the empty tiles with the colour of their sign, or with hatching. Neighbours leave no gap. */
export function fillTiles(
  pixels: Uint32Array,
  { width, height }: Size,
  result: PlotResult,
  view: View,
  tints: Tints,
): void {
  const { depth, view: from } = result.settings;
  const n = 2 ** depth;
  const columns = borders(n, from.xMin, from.xMax, view.xMin, view.xMax, width);
  const rows = borders(n, -from.yMax, -from.yMin, -view.yMax, -view.yMin, height);
  const { tiles } = result;
  for (let i = 0; i < tiles.length; i += 3) {
    const size = 1 << (depth - (tiles[i + 2] & 255));
    const [left, right] = [columns[tiles[i] * size], columns[(tiles[i] + 1) * size]];
    const top = rows[n - (tiles[i + 1] + 1) * size];
    const bottom = rows[n - tiles[i + 1] * size];
    if (left >= right) continue;
    const sign = signOf(tiles[i + 2]);
    if (sign !== 0) {
      const colour = sign > 0 ? tints.positive : tints.negative;
      for (let y = top; y < bottom; y++) pixels.fill(colour, y * width + left, y * width + right);
      continue;
    }
    for (let y = top; y < bottom; y++) {
      for (let x = left; x < right; x++) pixels[y * width + x] = (x + y) % tints.apart < tints.thick ? tints.hatch : tints.ground;
    }
  }
}

/** A curve in the layer: its colour as a packed opaque pixel and the width of its line in pixels. */
export interface Stroke {
  readonly colour: number;
  readonly width: number;
}

/**
 * Colours the marked pixels and widens every curve to the width of its line. `strokes[i]` belongs to
 * bit `i` of the mask; `pixels` is transparent before.
 *
 * Every marked pixel gets the full colour of a curve that marks it. The widening of a curve never covers
 * a marked pixel of another one, and pixels marked by several curves show their colours in turn, as
 * diagonal stripes of `stripe` pixels. Only what `wide` marks is widened; it is a part of the mask.
 */
export function paintCurves(
  pixels: Uint32Array,
  mask: Uint8Array,
  { width, height }: Size,
  strokes: readonly (Stroke | null)[],
  order: readonly number[],
  stripe: number,
  wide = mask,
): void {
  const edges: number[][] = strokes.map(() => []);
  const last = width * height - width;
  eachMarked(wide, width * height, (p, here) => {
    const x = p % width;
    const all =
      (x > 0 ? wide[p - 1] : here) &
      (x < width - 1 ? wide[p + 1] : here) &
      (p >= width ? wide[p - width] : here) &
      (p < last ? wide[p + width] : here);
    const open = here & ~all;
    if (open === 0) return;
    for (let i = 0; i < strokes.length; i++) if (open & (1 << i)) edges[i].push(p);
  });
  const cover = new Uint8Array(width * height);
  for (const i of order) {
    const stroke = strokes[i];
    if (!stroke || stroke.width <= 1) continue;
    const touched = widen(cover, edges[i], width, height, (stroke.width - 1) / 2);
    for (const p of touched) {
      pixels[p] = over(stroke.colour, cover[p], pixels[p]);
      cover[p] = 0;
    }
  }
  eachMarked(mask, width * height, (p, here) => {
    let index = 31 - Math.clz32(here);
    if ((here & (here - 1)) !== 0) {
      const all: number[] = [];
      for (let i = 0; i < strokes.length; i++) if (here & (1 << i)) all.push(i);
      const x = p % width;
      index = all[Math.floor((x + (p - x) / width) / stripe) % all.length];
    }
    pixels[p] = strokes[index]!.colour;
  });
}

/** Calls `visit` for every pixel with a mark. Most pixels have none, so four are looked at in one step. */
function eachMarked(mask: Uint8Array, length: number, visit: (pixel: number, marks: number) => void): void {
  const whole = mask.byteOffset % 4 === 0 ? length >> 2 : 0;
  const fours = new Uint32Array(mask.buffer, whole ? mask.byteOffset : 0, whole);
  for (let i = 0; i < whole; i++) {
    if (fours[i] === 0) continue;
    for (let p = 4 * i; p < 4 * i + 4; p++) if (mask[p] !== 0) visit(p, mask[p]);
  }
  for (let p = 4 * whole; p < length; p++) if (mask[p] !== 0) visit(p, mask[p]);
}

/** Puts discs with soft edges around the pixels of `edges` into `cover` and returns the touched pixels. */
function widen(cover: Uint8Array, edges: number[], width: number, height: number, radius: number): number[] {
  const reach = Math.ceil(radius);
  const disc: [number, number, number][] = [];
  for (let dy = -reach; dy <= reach; dy++) {
    for (let dx = -reach; dx <= reach; dx++) {
      const share = Math.min(1, radius + 1 - Math.hypot(dx, dy));
      if (share > 0) disc.push([dx, dy, Math.round(255 * share)]);
    }
  }
  const touched: number[] = [];
  for (const p of edges) {
    const x0 = p % width;
    const y0 = (p - x0) / width;
    for (const [dx, dy, share] of disc) {
      const x = x0 + dx;
      const y = y0 + dy;
      if (x < 0 || x >= width || y < 0 || y >= height) continue;
      const q = y * width + x;
      const before = cover[q];
      if (before === 0) touched.push(q);
      if (share > before) cover[q] = share;
    }
  }
  return touched;
}

/** `colour` with the opacity `share` (0 to 255) over a pixel that may be transparent. */
function over(colour: number, share: number, below: number): number {
  const under = below >>> 24;
  if (under === 0 || share === 255) return ((share << 24) | (colour & 0xffffff)) >>> 0;
  const kept = (under * (255 - share)) / 255;
  const alpha = share + kept;
  const mix = (shift: number) => Math.round((((colour >> shift) & 255) * share + ((below >> shift) & 255) * kept) / alpha);
  return ((Math.round(alpha) << 24) | (mix(16) << 16) | (mix(8) << 8) | mix(0)) >>> 0;
}

/** Centres of dots along the marked cells, at least `gap` pixels apart, for a curve that is out of date. */
export function dots(size: Size, result: PlotResult, view: View, gap: number): [number, number][] {
  const { width, height } = size;
  const { depth, view: from } = result.settings;
  const n = 2 ** depth;
  const toX = (c: number) => ((from.xMin + ((c + 0.5) / n) * (from.xMax - from.xMin) - view.xMin) / (view.xMax - view.xMin)) * width;
  const toY = (r: number) => ((view.yMax - from.yMin - ((r + 0.5) / n) * (from.yMax - from.yMin)) / (view.yMax - view.yMin)) * height;
  const across = Math.ceil(width / gap) + 2;
  const fields = new Map<number, [number, number]>();
  for (let i = 0; i < result.cells.length; i += 2) {
    const x = toX(result.cells[i]);
    const y = toY(result.cells[i + 1]);
    if (x < 0 || y < 0 || x > width || y > height) continue;
    const field = (Math.floor(y / gap) + 1) * across + Math.floor(x / gap) + 1;
    let free = !fields.has(field);
    for (const down of [-across, 0, across]) {
      for (const right of [-1, 0, 1]) {
        const other = free ? fields.get(field + down + right) : undefined;
        if (other && Math.hypot(other[0] - x, other[1] - y) < gap) free = false;
      }
    }
    if (free) fields.set(field, [x, y]);
  }
  return [...fields.values()];
}

/** Fast answer to the question whether a rectangle is free of marked pixels. */
export class Occupancy {
  static readonly FIELD = 4;
  readonly #across: number;
  readonly #down: number;
  /** Number of fields with a mark above and to the left of each corner, so that every question takes four steps. */
  readonly #sums: Uint32Array;

  /** `ratio` is the number of pixels of the mask per unit of the questions. */
  constructor(mask: Uint8Array, { width, height }: Size, ratio: number) {
    const field = Occupancy.FIELD * ratio;
    this.#across = Math.ceil(width / field);
    this.#down = Math.ceil(height / field);
    const row = this.#across + 1;
    const sums = new Uint32Array(row * (this.#down + 1));
    eachMarked(mask, width * height, (p) => {
      const x = p % width;
      sums[(Math.floor((p - x) / width / field) + 1) * row + Math.floor(x / field) + 1] = 1;
    });
    for (let i = row + 1; i < sums.length; i++) if (i % row !== 0) sums[i] += sums[i - 1] + sums[i - row] - sums[i - row - 1];
    this.#sums = sums;
  }

  /** True if no marked pixel lies in the rectangle. It may also say no if one is close by. */
  free(left: number, top: number, right: number, bottom: number): boolean {
    const clip = (v: number, end: number) => Math.min(end, Math.max(0, v));
    const at = (v: number) => Math.floor(v / Occupancy.FIELD);
    const [x0, x1] = [clip(at(left), this.#across), clip(at(right) + 1, this.#across)];
    const [y0, y1] = [clip(at(top), this.#down), clip(at(bottom) + 1, this.#down)];
    if (x0 >= x1 || y0 >= y1) return true;
    const row = this.#across + 1;
    const s = this.#sums;
    return s[y1 * row + x1] - s[y0 * row + x1] - s[y1 * row + x0] + s[y0 * row + x0] === 0;
  }
}
