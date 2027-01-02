// Numbers and sentences about results. Bounds are rounded outward, so that they stay true.
import type { Formula, LibraryFunction, PlotResult } from "../engine/types.ts";

const minus = (text: string) => text.replaceAll("-", "\u2212");

/** Both ends of a range with about `digits` digits of its width, the lower one rounded down, the other up. */
export function outward(low: number, high: number, digits = 4): [string, string] {
  const width = Math.max(high - low, 4e-16 * Math.max(Math.abs(low), Math.abs(high)), Number.MIN_VALUE);
  const largest = Math.max(Math.abs(low), Math.abs(high));
  if (!Number.isFinite(low) || !Number.isFinite(high)) {
    const [l, h] = [Number.isFinite(low) ? low : 0, Number.isFinite(high) ? high : 0];
    const ends = outward(Math.min(l, h), Math.max(l, h), digits);
    return [Number.isFinite(low) ? ends[0] : "\u2212\u221e", Number.isFinite(high) ? ends[1] : "\u221e"];
  }
  if (largest >= 1e7 || (largest < 1e-4 && largest > 0)) return [scientific(low, -1), scientific(high, 1)];
  const decimals = Math.min(12, Math.max(0, digits - 1 - Math.floor(Math.log10(width))));
  return [fixed(low, decimals, -1), fixed(high, decimals, 1)];
}

function fixed(value: number, decimals: number, side: -1 | 1): string {
  let text = value.toFixed(decimals);
  const off = (t: string) => (side < 0 ? Number(t) > value : Number(t) < value);
  if (off(text)) text = (Number(text) + side * 10 ** -decimals).toFixed(decimals);
  return minus(/^-0(\.0*)?$/.test(text) ? text.slice(1) : text);
}

function scientific(value: number, side: -1 | 1): string {
  if (value === 0) return "0";
  const power = 10 ** Math.floor(Math.log10(Math.abs(value)));
  let text = value.toExponential(3);
  if (side < 0 ? Number(text) > value : Number(text) < value) text = (Number(text) + side * 0.001 * power).toExponential(3);
  return text.replace(/-/g, "\u2212").replace("e+", "e");
}

/** Share of the view without a point of the curve, rounded down. */
export function emptyShare({ markedShare }: PlotResult): string {
  const percent = 100 * (1 - markedShare);
  if (markedShare > 0 && percent > 99.99) return "more than 99.99 %";
  return `${(Math.floor(percent * 100) / 100).toFixed(2)} %`;
}

export const count = (n: number, one = "", more = `${one}s`) => String(n).replace(/\B(?=(\d{3})+$)/g, ",") + (one && ` ${n === 1 ? one : more}`);

export function cellSize({ settings: { view, depth } }: PlotResult): string {
  const n = 2 ** depth;
  const text = (length: number) => {
    const size = length / n;
    return size >= 1e-4 && size < 1000 ? String(Number(size.toPrecision(2))) : size.toExponential(1).replaceAll("-", "\u2212").replace("e+", "e");
  };
  return `${text(view.xMax - view.xMin)} \u00d7 ${text(view.yMax - view.yMin)}`;
}

/** In a text that goes on in the next line, a number with a power of ten stays in one. */
export const unbroken = (text: string) => text.replaceAll(" \u00d7 ", "\u00a0\u00d7\u00a0");

export const milliseconds = (ms: number) => (ms < 9.95 ? `${ms.toFixed(1)} ms` : ms < 9950 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`);

const names: Record<LibraryFunction, string> = { sin: "sin", cos: "cos", exp: "the exponential function", ln: "ln", powers: "general powers" };

/** On what the word Enclosed rests, for this equation. */
export function basis(formula: Formula, method: "interval" | "affine"): string[] {
  const list = formula.library.map((f) => names[f]);
  const all = list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : list[0];
  return [
    method === "affine" ? "Interval and affine arithmetic rounded outward (IEEE 754)." : "Interval arithmetic rounded outward (IEEE 754).",
    list.length === 0
      ? "No function of the system library occurs, so no error bound of one is needed."
      : `For ${all}, the error of the system\u2019s function is taken to be at most 2 units in the last place. This was tested on samples under Linux, not proved.`,
    "An undecided cell may contain no point of the curve.",
    ...formula.rewrites.map((r) => `${r.function} is computed as ${r.formula}, defined for ${r.domain}.`),
  ];
}
