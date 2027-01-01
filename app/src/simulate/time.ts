// The clock of a run and the numbers on it.
import type { Path } from "./paint.ts";

/** Time of the run per second of the clock. Usually one second is one unit; a run that is much shorter or longer takes about 20 s. */
export function usualSpeed(span: number): number {
  const length = Math.abs(span);
  return length === 0 || (length >= 2 && length <= 120) ? 1 : 10 ** Math.round(Math.log10(length / 20));
}
export const speedsFor = (span: number): number[] => [0.1, 0.25, 0.5, 1, 2, 5, 10].map((f) => Number((f * usualSpeed(span)).toPrecision(3)));
export const speedText = (speed: number) => `${speed >= 1e5 || speed < 1e-3 ? speed.toExponential().replace("-", "\u2212").replace("e+", "e") : speed}\u00d7`;

/** The row whose time is nearest. Nothing between two rows is ever made up. */
export function rowAt({ rows, count, width }: Path, time: number | null): number {
  if (count === 0) return 0;
  if (time === null) return count - 1;
  const ahead = rows[(count - 1) * width] >= rows[0] ? 1 : -1;
  let [low, high] = [0, count - 1];
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (ahead * (rows[middle * width] - time) <= 0) low = middle;
    else high = middle;
  }
  return Math.abs(rows[high * width] - time) < Math.abs(rows[low * width] - time) ? high : low;
}

/** The first row that is later than `time`, for the part of a path on which both runs disagree. */
export function rowAfter(path: Path, time: number): number {
  const row = rowAt(path, time);
  const ahead = path.count > 1 && path.rows[(path.count - 1) * path.width] < path.rows[0] ? -1 : 1;
  return ahead * (path.rows[row * path.width] - time) > 0 ? row : row + 1;
}

/** Digits after the point, so that about 2000 moments of the run can be told apart. */
export const timeDecimals = (span: number) => Math.min(12, Math.max(0, 3 - Math.floor(Math.log10(Math.abs(span) || 1) + 1e-9)));
export const timeText = (time: number, decimals: number) => time.toFixed(decimals).replace("-", "\u2212").replace(/^\u2212(0(\.0*)?)$/, "$1");
