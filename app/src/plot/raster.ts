import type { PlotResult, View } from "../engine/types.ts";
import type { Size } from "./view.ts";

/** Overlap in pixels below which a pixel is not coloured. It absorbs rounding, not cells. */
const SLIVER = 1e-6;

/**
 * Colours every pixel that a marked cell touches. Rounding goes outward and every cell in the view
 * gets at least one pixel, so the picture may show more than the engine marked, but never less.
 *
 * `view` is what the canvas shows. It may differ from the view of the result while a new result is
 * being computed.
 */
export function rasterise(pixels: Uint32Array, size: Size, result: PlotResult, view: View, colour: number): void {
  const { width, height } = size;
  const n = 2 ** result.settings.depth;
  const from = result.settings.view;
  const columns = spans(n, from.xMin, from.xMax, view.xMin, view.xMax, width);
  // Pixel rows count from above.
  const rows = spans(n, -from.yMax, -from.yMin, -view.yMax, -view.yMin, height);
  const { cells } = result;
  for (let i = 0; i < cells.length; i += 2) {
    const c = 2 * cells[i];
    const r = 2 * (n - 1 - cells[i + 1]);
    const left = columns[c];
    const right = columns[c + 1];
    if (left >= right) continue;
    for (let y = rows[r]; y < rows[r + 1]; y++) pixels.fill(colour, y * width + left, y * width + right);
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
