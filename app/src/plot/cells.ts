import { signOf, type PlotResult, type Tile, type View } from "../engine/types.ts";

/** Bounds of a field of the grid of 2^level by 2^level in the view of a result, for display and drawing. */
export function boundsOf(view: View, { level, column, row }: Tile): View {
  const n = 2 ** level;
  const at = (lo: number, hi: number, k: number) => lo + (k / n) * (hi - lo);
  return {
    xMin: at(view.xMin, view.xMax, column),
    xMax: at(view.xMin, view.xMax, column + 1),
    yMin: at(view.yMin, view.yMax, row),
    yMax: at(view.yMin, view.yMax, row + 1),
  };
}

/** The empty tile that contains a point, or null if the point lies in a marked cell or outside. */
export function tileAt(result: PlotResult, x: number, y: number): (Tile & { sign: 1 | 0 | -1 }) | null {
  const { view, depth } = result.settings;
  const n = 2 ** depth;
  const column = Math.floor(((x - view.xMin) / (view.xMax - view.xMin)) * n);
  const row = Math.floor(((y - view.yMin) / (view.yMax - view.yMin)) * n);
  if (column < 0 || row < 0 || column >= n || row >= n) return null;
  const { tiles } = result;
  for (let i = 0; i < tiles.length; i += 3) {
    const level = tiles[i + 2] & 255;
    const shift = depth - level;
    if (column >> shift === tiles[i] && row >> shift === tiles[i + 1]) {
      return { level, column: tiles[i], row: tiles[i + 1], sign: signOf(tiles[i + 2]) };
    }
  }
  return null;
}

/** The marked cell nearest to a point, measured in the picture, or null if there is none. */
export function nearestCell(result: PlotResult, x: number, y: number): Tile | null {
  const { view, depth } = result.settings;
  const n = 2 ** depth;
  // Cells of a view that is wider than high are wider than high as well.
  const [w, h] = [(view.xMax - view.xMin) / n, (view.yMax - view.yMin) / n];
  const [cx, cy] = [(x - view.xMin) / w - 0.5, (y - view.yMin) / h - 0.5];
  let best = -1;
  let least = Infinity;
  for (let i = 0; i < result.cells.length; i += 2) {
    const away = ((result.cells[i] - cx) * w) ** 2 + ((result.cells[i + 1] - cy) * h) ** 2;
    if (away < least) [best, least] = [i, away];
  }
  return best < 0 ? null : { level: depth, column: result.cells[best], row: result.cells[best + 1] };
}

/**
 * The next marked cell in a direction, for tracing with the arrow keys: at least `by` columns (or rows)
 * further, and there the one nearest to the present row (or column).
 */
export function nextCell(result: PlotResult, from: Tile, dx: number, dy: number, by: number): Tile {
  const { cells } = result;
  let best = -1;
  let least = Infinity;
  for (let i = 0; i < cells.length; i += 2) {
    const [c, r] = [cells[i] - from.column, cells[i + 1] - from.row];
    const along = c * dx + r * dy;
    if (along < by) continue;
    const across = Math.abs(c * dy + r * dx);
    const cost = (along - by) * 4 + across;
    if (cost < least) [best, least] = [i, cost];
  }
  return best < 0 ? from : { level: from.level, column: cells[best], row: cells[best + 1] };
}
