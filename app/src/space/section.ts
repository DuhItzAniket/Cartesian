// The plane of a section: its coordinates, its outline in the box, and lines and tables from the engine's segments.
import type { Box, CutResult, Plane, SectionPlane, Triple, View } from "../engine/types.ts";
import type { Section } from "../project/space.ts";
import { cornersOf, cross, dot, highOf, lowOf, unit } from "./camera.ts";

/** 0, 1 or 2 if the plane is x, y or z = offset, null for a slanted one. */
export function axisOf({ normal }: Pick<Section, "normal">): 0 | 1 | 2 | null {
  const set = normal.flatMap((n, d) => (n === 0 ? [] : [d]));
  return set.length === 1 && normal[set[0]] === 1 ? (set[0] as 0 | 1 | 2) : null;
}

export const alongAxis = (axis: 0 | 1 | 2): Triple => [Number(axis === 0), Number(axis === 1), Number(axis === 2)];
export const planeOf = ({ normal, offset }: Section): Plane => ({ normal, offset });

/** Least and greatest offset at which the plane meets the box. */
export function offsets(normal: Triple, box: Box): [number, number] {
  const values = cornersOf(box).map((p) => dot(p, normal));
  return [Math.min(...values), Math.max(...values)];
}

export interface PlaneFrame {
  /** Point and directions in the plane: along two axes, or a horizontal one and the one that climbs. */
  readonly plane: SectionPlane;
  /** Names of the two coordinates in the plane. */
  readonly names: readonly [string, string];
  /** Corners of the plane inside the box, in their order around it. Fewer than three if it misses the box. */
  readonly outline: readonly Triple[];
  /** Rectangle in the coordinates of the plane that contains the outline. */
  readonly view: View | null;
}

export function frameOf(section: Section, box: Box): PlaneFrame {
  const { normal, offset } = section;
  const axis = axisOf(section);
  let plane: SectionPlane;
  let names: [string, string] = ["s", "t"];
  if (axis !== null) {
    const [u, v] = ([[1, 2], [0, 2], [0, 1]] as const)[axis];
    plane = { origin: alongAxis(axis).map((n) => n * offset + 0) as unknown as Triple, u: alongAxis(u), v: alongAxis(v) };
    names = [["x", "y", "z"][u], ["x", "y", "z"][v]];
  } else {
    const n = unit(normal);
    const level = Math.abs(n[2]) > 0.999999 ? ([1, 0, 0] as const) : unit(cross([0, 0, 1], n));
    const shift = offset / Math.hypot(...normal);
    plane = { origin: [n[0] * shift, n[1] * shift, n[2] * shift], u: level, v: unit(cross(n, level)) };
  }
  const flat = (p: Triple): [number, number] => {
    const w: Triple = [p[0] - plane.origin[0], p[1] - plane.origin[1], p[2] - plane.origin[2]];
    return [dot(w, plane.u), dot(w, plane.v)];
  };
  const outline = outlineOf(normal, offset, box);
  if (outline.length < 3) return { plane, names, outline: [], view: null };
  const places = outline.map(flat);
  const middle = [0, 1].map((k) => places.reduce((sum, p) => sum + p[k], 0) / places.length);
  const angle = (p: Triple) => {
    const [s, t] = flat(p);
    return Math.atan2(t - middle[1], s - middle[0]);
  };
  const ends = (k: 0 | 1) => [Math.min(...places.map((p) => p[k])), Math.max(...places.map((p) => p[k]))];
  const [[xMin, xMax], [yMin, yMax]] = [ends(0), ends(1)];
  const view = xMax > xMin && yMax > yMin ? { xMin, xMax, yMin, yMax } : null;
  return { plane, names, outline: [...outline].sort((a, b) => angle(a) - angle(b)), view };
}

/** Points in which the plane meets the edges of the box. */
function outlineOf(normal: Triple, offset: number, box: Box): Triple[] {
  const corners = cornersOf(box);
  const size = Math.hypot(...normal) * Math.hypot(box.xMax - box.xMin, box.yMax - box.yMin, box.zMax - box.zMin);
  const beside = corners.map((p) => {
    const value = dot(p, normal) - offset;
    return Math.abs(value) < 1e-12 * size ? 0 : value;
  });
  const points: Triple[] = [];
  const add = (p: Triple) => {
    if (!points.some((q) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]) * Math.hypot(...normal) < 1e-9 * size)) points.push(p);
  };
  for (let i = 0; i < 8; i++) {
    if (beside[i] === 0) add(corners[i]);
    for (const bit of [1, 2, 4]) {
      const j = i | bit;
      if (j === i || beside[i] * beside[j] >= 0) continue;
      const share = beside[i] / (beside[i] - beside[j]);
      const [a, b] = [corners[i], corners[j]];
      add([a[0] + share * (b[0] - a[0]), a[1] + share * (b[1] - a[1]), a[2] + share * (b[2] - a[2])]);
    }
  }
  return points;
}

/** The plane for the graphics card, which works in shares of the box: a point p lies on it if p · abc = d. */
export function inShares(normal: Triple, offset: number, box: Box): [number, number, number, number] {
  const [low, high] = [lowOf(box), highOf(box)];
  const n = [0, 1, 2].map((d) => normal[d] * (high[d] - low[d]));
  const size = Math.hypot(...n);
  return [n[0] / size, n[1] / size, n[2] / size, (offset - dot(low, normal)) / size];
}

export const fromShares = (box: Box, p: ArrayLike<number>, at = 0): Triple => [
  box.xMin + p[at] * (box.xMax - box.xMin),
  box.yMin + p[at + 1] * (box.yMax - box.yMin),
  box.zMin + p[at + 2] * (box.zMax - box.zMin),
];
export const toShares = (box: Box, p: Triple): Triple => [
  (p[0] - box.xMin) / (box.xMax - box.xMin),
  (p[1] - box.yMin) / (box.yMax - box.yMin),
  (p[2] - box.zMin) / (box.zMax - box.zMin),
];

/**
 * Joins the segments of a section to lines. Segments that belong together end in the same bits, because the engine
 * computes the point on an edge of the mesh once. A closed line ends in its first point.
 */
export function joined({ segments }: Pick<CutResult, "segments">): Triple[][] {
  const bits = new Uint32Array(segments.buffer, segments.byteOffset, segments.length);
  const key = (at: number) => `${bits[at]},${bits[at + 1]},${bits[at + 2]}`;
  const count = segments.length / 6;
  const ends = new Map<string, number[]>();
  for (let i = 0; i < count; i++) {
    for (const end of [0, 1]) {
      const k = key(6 * i + 3 * end);
      const list = ends.get(k);
      if (list) list.push(2 * i + end);
      else ends.set(k, [2 * i + end]);
    }
  }
  const used = new Uint8Array(count);
  const point = (end: number): Triple => [segments[3 * end], segments[3 * end + 1], segments[3 * end + 2]];
  /** Goes on from the end of a segment until nothing is left there. */
  const follow = (start: number): number[] => {
    const way: number[] = [];
    let end: number | undefined = start;
    while (end !== undefined) {
      way.push(end);
      end = ends.get(key(3 * end))!.find((e) => !used[e >> 1]);
      if (end === undefined) break;
      used[end >> 1] = 1;
      end ^= 1;
    }
    return way;
  };
  const lines: Triple[][] = [];
  for (let i = 0; i < count; i++) {
    if (used[i]) continue;
    used[i] = 1;
    const forward = follow(2 * i + 1);
    const back = follow(2 * i);
    lines.push([...back.reverse(), ...forward].map(point));
  }
  return lines;
}

/** What the coordinates of a slanted plane mean, for tables: nothing of it can be guessed from the plane alone. */
export function planeWords({ plane, names: [s, t] }: PlaneFrame): string {
  if (s !== "s") return "";
  const point = (p: Triple) => `(${p.join(", ")})`;
  return [
    `The point with the coordinates ${s} and ${t} is (x, y, z) = origin + ${s} u + ${t} v with`,
    `origin = ${point(plane.origin)}`,
    `u = ${point(plane.u)}`,
    `v = ${point(plane.v)}`,
    "These numbers are rounded to double precision. The statement holds for the plane that they span, which differs from the wanted one by about 1e-16 of its size.",
  ].join("\n");
}

/** The lines of sections as a table, in the coordinates of the equation. */
export function cutCsv(cuts: readonly { readonly number: number; readonly cut: CutResult }[], note: string): string {
  const rows = cuts.flatMap(({ number, cut }) =>
    joined(cut).flatMap((line, i) => line.map((p) => [number, i + 1, ...fromShares(cut.settings.box, p)].join(","))),
  );
  return [...note.split("\n").map((l) => `# ${l}`), "surface,line,x,y,z", ...rows, ""].join("\n");
}
