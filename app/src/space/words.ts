// Sentences and numbers about pictures in space.
import type { DrawnPolytope, SurfaceResult } from "../engine/types.ts";
import { count } from "../plot/words.ts";

export const number = (v: number, digits = 6) => {
  const rounded = Number(v.toPrecision(digits));
  const text = Math.abs(rounded) >= 1e7 || (rounded !== 0 && Math.abs(rounded) < 1e-4) ? rounded.toExponential().replace("e+", "e") : String(rounded);
  return text.replaceAll("-", "\u2212");
};
export const degrees = (v: number) => `${number(v, 4)}\u00b0`;

/** Two significant digits, rounded up, because "at most" or "within" stands before the number. */
export function atMost(value: number): string {
  if (!(value > 0)) return "0";
  const power = 10 ** (Math.floor(Math.log10(value)) - 1);
  const digits = Math.ceil(value / power - 1e-9);
  return number(digits * power, 3);
}

/** Longest side of a cell of the grid on which a surface was computed. */
export function cellOf({ settings: { box, cells }, form }: SurfaceResult): string {
  const sides = [(box.xMax - box.xMin) / cells[0], (box.yMax - box.yMin) / cells[1], (box.zMax - box.zMin) / cells[2]];
  return number(Math.max(...sides.slice(0, form === "height" ? 2 : 3)), 2);
}

/** One line below the picture. What was measured, and what the grid can miss. */
export function inShort(result: SurfaceResult): string {
  const { facts } = result;
  const missing = `Parts smaller than ${cellOf(result)} can be missing.`;
  if (facts.bounds === null) return `No part of the surface was found in the box. ${missing}`;
  if (result.evidence === "Measured") return `Drawn within ${atMost(facts.largestDeviation!)} of the formula. ${missing}`;
  if (facts.testPoints > 0) return `The distance to the formula is not known at ${count(facts.unresolvedPoints, "test point")}. ${missing}`;
  return missing;
}

const sided = ["", "", "", "triangle", "quadrilateral", "pentagon", "hexagon", "heptagon", "octagon", "nonagon", "decagon"];

/** "4 triangles, 4 hexagons" */
export function facesOf({ polygonLengths }: DrawnPolytope): string {
  const kinds = new Map<number, number>();
  for (const n of polygonLengths) kinds.set(n, (kinds.get(n) ?? 0) + 1);
  return [...kinds]
    .sort((a, b) => a[0] - b[0])
    .map(([n, k]) => count(k, sided[n] ?? `${n}-sided face`))
    .join(", ");
}

const parts = ["corner", "edge", "face", "cell"];
export const partName = (dimension: number) => parts[dimension] ?? `face of dimension ${dimension}`;
export const partsName = (dimension: number) => (parts[dimension] ? `${parts[dimension]}s` : `faces of dimension ${dimension}`);
export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
