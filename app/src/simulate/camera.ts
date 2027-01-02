// What the picture of a run shows. Unlike in the plane, each axis has a scale of its own.
import type { RunPart, View } from "../engine/types.ts";
import type { Size } from "../plot/view.ts";

export interface RunCamera {
  /** The middle of the picture. */
  readonly x: number;
  readonly y: number;
  /** Units per pixel on both axes. */
  readonly across: number;
  readonly upwards: number;
}
export type Range = readonly [low: number, high: number];

const [FINEST, COARSEST] = [1e-300, 1e300];
/** Free borders in pixels, for the numbers and for the names of the axes. */
const BORDER = { left: 56, right: 32, top: 40, bottom: 52 };
const ROOF = 58;

export const sameCamera = (a: RunCamera, b: RunCamera) => a.x === b.x && a.y === b.y && a.across === b.across && a.upwards === b.upwards;

export const viewOf = ({ x, y, across, upwards }: RunCamera, { width, height }: Size): View => ({
  xMin: x - (width / 2) * across,
  xMax: x + (width / 2) * across,
  yMin: y - (height / 2) * upwards,
  yMax: y + (height / 2) * upwards,
});

/** The camera that shows this part of the plane, and with equal scales a little more of it on one of the axes. */
export function cameraIn({ xMin, xMax, yMin, yMax }: View, { width, height }: Size, equal: boolean): RunCamera {
  const [across, upwards] = [(xMax - xMin) / width, (yMax - yMin) / height];
  const both = Math.max(across, upwards);
  return { x: (xMin + xMax) / 2, y: (yMin + yMax) / 2, ...(equal ? { across: both, upwards: both } : { across, upwards }) };
}

/** A range that is a single value, or none, gets a width. */
const widened = ([low, high]: Range): Range => {
  const room = high - low > 1e-9 * Math.max(Math.abs(low), Math.abs(high)) ? 0 : Math.abs(low) / 2 || 1;
  return [low - room, high + room];
};

/** The camera that shows both ranges with a border. `equal`: a circle stays a circle. `roof`: nothing lies beside the name of the upright axis. */
export function cameraOn(x: Range, y: Range, { width, height }: Size, equal: boolean, roof = false): RunCamera {
  const [[x0, x1], [y0, y1]] = [widened(x), widened(y)];
  const less = Math.min(1, width / 560, height / 420);
  const { left, right, bottom } = BORDER;
  const top = roof ? ROOF / less : BORDER.top;
  const scale = (length: number, place: number) => Math.min(COARSEST, Math.max(FINEST, length / Math.max(20, place)));
  let across = scale(x1 - x0, width - less * (left + right));
  let upwards = scale(y1 - y0, height - less * (top + bottom));
  if (equal) across = upwards = Math.max(across, upwards);
  return { x: (x0 + x1) / 2 - (across * less * (left - right)) / 2, y: (y0 + y1) / 2 - (upwards * less * (bottom - top)) / 2, across, upwards };
}

export const firstCamera = (size: Size): RunCamera => cameraOn([-4, 4], [-3, 3], size, true);

export const panned = (c: RunCamera, dx: number, dy: number): RunCamera => ({ ...c, x: c.x - dx * c.across, y: c.y + dy * c.upwards });

/** Enlarges by `factor` and keeps the place under the pixel (`px`, `py`) where it is. */
export function zoomed(c: RunCamera, { width, height }: Size, factor: number, px = width / 2, py = height / 2): RunCamera {
  const [across, upwards] = [c.across / factor, c.upwards / factor];
  if (![across, upwards].every((u) => u > FINEST && u < COARSEST)) return c;
  return { x: c.x + (px - width / 2) * (c.across - across), y: c.y - (py - height / 2) * (c.upwards - upwards), across, upwards };
}

/** The same ranges in a picture of another size. */
export const resized = (c: RunCamera, from: Size, to: Size, equal: boolean): RunCamera => {
  const [across, upwards] = [(c.across * from.width) / to.width, (c.upwards * from.height) / to.height];
  const both = Math.max(across, upwards);
  return { ...c, ...(equal ? { across: both, upwards: both } : { across, upwards }) };
};

export const contains = ({ xMin, xMax, yMin, yMax }: View, [x0, x1]: Range, [y0, y1]: Range) => xMin <= x0 && x1 <= xMax && yMin <= y0 && y1 <= yMax;

interface Rows {
  readonly rows: Float64Array;
  readonly count: number;
  readonly width: number;
}
const SAMPLES = 400;

/**
 * Lowest and highest value of a column as the engine reports them. Where the values grow without bound, the picture would
 * show nothing but the end; then it is the range in which nearly all rows lie. This chooses a view and is no result.
 */
export function rangeOf({ facts, ended }: Pick<RunPart, "facts" | "ended">, { rows, count, width }: Rows, column: number): Range | null {
  const fact = facts[column - 1];
  const wild = ended === "blow-up" || ended === "overflow";
  if (fact && !wild && Number.isFinite(fact.low) && Number.isFinite(fact.high)) return [fact.low, fact.high];
  const step = Math.max(1, Math.floor(count / SAMPLES));
  const values: number[] = [];
  for (let r = 0; r < count; r += step) values.push(rows[r * width + column]);
  const known = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (known.length === 0) return null;
  const at = (share: number) => known[Math.round(share * (known.length - 1))];
  return [at(0.04), at(0.96)];
}
