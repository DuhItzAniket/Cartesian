// Sentences and numbers about pictures in space.
import type { DrawnPolytope, SurfaceResult } from "../engine/types.ts";
import { count } from "../plot/words.ts";

const raised: Record<string, string> = { "-": "\u207b", 0: "\u2070", 1: "\u00b9", 2: "\u00b2", 3: "\u00b3", 4: "\u2074", 5: "\u2075", 6: "\u2076", 7: "\u2077", 8: "\u2078", 9: "\u2079" };

export const number = (v: number, digits = 6) => {
  if (!Number.isFinite(v)) return "\u2013";
  const rounded = Number(v.toPrecision(digits));
  const minus = (text: string) => text.replaceAll("-", "\u2212");
  if (Math.abs(rounded) < 1e7 && (rounded === 0 || Math.abs(rounded) >= 1e-4)) return minus(String(rounded));
  const [factor, exponent] = rounded.toExponential().replace("+", "").split("e");
  return `${minus(factor)} \u00d7 10${[...exponent].map((c) => raised[c]).join("")}`;
};
export const degrees = (v: number) => `${number(v, 4)}\u00b0`;
/** "from −37.5°, 30° above" */
export const seenFrom = ({ direction, elevation }: { readonly direction: number; readonly elevation: number }) =>
  `from ${degrees(direction)}, ${elevation === 0 ? "level" : `${degrees(Math.abs(elevation))} ${elevation > 0 ? "above" : "below"}`}`;

/** Two significant digits, rounded up, because "at most" stands before the number. */
export function atMost(value: number): string {
  if (!(value > 0)) return "0";
  if (value === Infinity) return number(value);
  const power = 10 ** (Math.floor(Math.log10(value)) - 1);
  const digits = Math.ceil(value / power - 1e-9);
  return number(digits * power, 3);
}

/** Longest side of a cell of the grid on which a surface was computed. */
export function cellOf({ settings: { box, cells }, form }: SurfaceResult): string {
  const sides = [(box.xMax - box.xMin) / cells[0], (box.yMax - box.yMin) / cells[1], (box.zMax - box.zMin) / cells[2]];
  return number(Math.max(...sides.slice(0, form === "height" ? 2 : 3)), 2);
}

/** The measured distance is no larger than the rounding of the numbers. As in bridge/src/space.rs. */
export function onlyRounding({ facts, settings: { box } }: SurfaceResult): boolean {
  const scale = Math.max(...Object.values(box).map(Math.abs));
  return facts.largestDeviation !== null && facts.largestDeviation <= 1e-13 * scale;
}

/**
 * What the grid can miss. Not only small parts: a surface on which the function does not change its sign is not found at
 * any size, and neither are two sheets closer together than a cell.
 */
export function missing(result: SurfaceResult): string {
  const { facts, form } = result;
  const cell = `a cell of ${cellOf(result)}`;
  if (form === "height") return `Whatever is narrower than ${cell} can be missing.`;
  if (facts.missedCells === null) return `Parts smaller than ${cell} can be missing, and larger ones on which the sign does not change.`;
  if (facts.missedCells > 0) return `Parts of any size can be missing: ${count(facts.missedCells, "cell")} without triangles ${facts.missedCells === 1 ? "is" : "are"} not excluded.`;
  return facts.bounds === null ? "Interval arithmetic excludes every cell." : `Parts can be missing only in cells of ${cellOf(result)} with triangles and in those that touch them.`;
}

/** The same for the line below the picture, which has little room on phones. */
function missingInShort(result: SurfaceResult): string {
  const { facts, form } = result;
  if (form === "height" || facts.missedCells) return missing(result);
  if (facts.missedCells === null) return "Small parts can be missing, and large ones on which the sign does not change.";
  return facts.bounds === null ? missing(result) : "Parts can be missing only in and beside the cells with triangles.";
}

/** One line below the picture. What was measured, and what the grid can miss. */
export function inShort(result: SurfaceResult): string {
  const { facts } = result;
  if (facts.bounds === null) return `No part of the surface was found in the box. ${missingInShort(result)}`;
  const measured =
    result.evidence !== "Measured"
      ? facts.testPoints > 0 ? `The distance to the formula is not known at ${count(facts.unresolvedPoints, "test point")}. ` : ""
      : onlyRounding(result) ? "At the test points the formula holds up to rounding errors. " : `At most ${atMost(facts.largestDeviation!)} from the formula at the test points. `;
  return measured + missingInShort(result);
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
