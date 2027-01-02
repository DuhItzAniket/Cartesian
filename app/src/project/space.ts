// What a project says about its picture in space: box, view, section, and shapes in four and more dimensions.
import type { Box, PolytopeKind, Triple } from "../engine/types.ts";

export type Place = "plane" | "space";

/**
 * How the picture is seen. The z axis stays upright: the direction turns about it, the elevation tilts it.
 * The angles are those of MATLAB: direction 0 looks along y, with x to the right.
 */
export interface SpaceCamera {
  /** In degrees, above -180 and at most 180. */
  readonly direction: number;
  /** In degrees, from -90 (from below) to 90 (from above). */
  readonly elevation: number;
  /** 1 shows the whole box. */
  readonly zoom: number;
  /** Shift of the picture as shares of the shorter side of the window, to the right and down. */
  readonly right: number;
  readonly down: number;
  readonly perspective: boolean;
}

export const standardView = { direction: -37.5, elevation: 30 } as const;
export const firstSpaceCamera: SpaceCamera = { ...standardView, zoom: 1, right: 0, down: 0, perspective: true };
export const LEAST_ZOOM = 0.05;
export const MOST_ZOOM = 200;

export type Hide = "above" | "below" | "nothing";

/** The plane of all points x with x · normal = offset, for all surfaces. */
export interface Section {
  readonly normal: Triple;
  readonly offset: number;
  /** The side of the surfaces that is not drawn. Above is where the normal points. */
  readonly hide: Hide;
  readonly hatch: boolean;
  /** 1 to 6, the colour of the cut line. */
  readonly colour: number;
}

export type Axes = "box" | "cross" | "none";

export interface Space {
  readonly box: Box;
  /** The heights are chosen by the application from the surfaces z = f(x, y). */
  readonly autoZ: boolean;
  readonly camera: SpaceCamera;
  readonly axes: Axes;
  /** `true`: equal lengths on all axes. `fit`: every side of the box is drawn equally long. Null: chosen by the application. */
  readonly scale: "true" | "fit" | null;
  readonly section: Section | null;
}

export const firstBox: Box = { xMin: -5, xMax: 5, yMin: -5, yMax: 5, zMin: -5, zMax: 5 };
export const firstSpace: Space = { box: firstBox, autoZ: true, camera: firstSpaceCamera, axes: "box", scale: null, section: null };

export type Lines = "contours" | "grid" | "triangles" | "none";

/** How a surface is computed and drawn. Null: chosen by the application. */
export interface Look {
  readonly colouring: "height" | "plain" | null;
  /** In percent. */
  readonly opacity: number;
  readonly lines: Lines | null;
  readonly contourStep: number | null;
  /** Cells of the grid along the longest side of the box. */
  readonly cells: number | null;
}

export const firstLook: Look = { colouring: null, opacity: 100, lines: null, contourStep: null, cells: null };
export const opacities = [100, 80, 60, 40, 20] as const;
export const LEAST_CELLS = 8;
/** Not a limit of the engine: 500 cells per side are 125 million points, 1 GB without the triangles. */
export const MOST_CELLS = 500;

/** A turn in the plane of two axes, counted from 0. */
export interface ShapeTurn {
  readonly from: number;
  readonly to: number;
  /** In degrees. */
  readonly angle: number;
}

/** A regular polytope. Its edges come from the engine; this is what the user chose. */
export interface Shape {
  readonly kind: PolytopeKind;
  readonly dimension: number;
  /** Distance of the corners from the centre. */
  readonly size: number;
  /** Turns away from the first position, one after the other in the order of `planesOf`. */
  readonly turns: readonly ShapeTurn[];
  /** Planes in which dragging and playing turn, at most two for dragging. */
  readonly chosen: readonly (readonly [number, number])[];
  /** Position along the last axis, then along the one before it, down to the fourth. */
  readonly slices: readonly number[];
  /** Distance of the eye on the fourth axis, or 0 for a parallel projection. */
  readonly eye: number;
}

export const LEAST_DIMENSION = 4;
/** The engine can do more; pictures of more edges cannot be read. */
export const MOST_DIMENSION = 10;

export const shapeNames: Record<PolytopeKind, string> = {
  cube: "Cube",
  simplex: "Simplex",
  cross: "Cross-polytope",
  "24-cell": "24-cell",
  "120-cell": "120-cell",
  "600-cell": "600-cell",
};
/** They exist in four dimensions only. */
export const onlyInFour = (kind: PolytopeKind) => kind.endsWith("-cell");

/** The nearest eye that sees a shape in every position, a little farther: every hidden direction can come nearer to it. */
export const leastEye = (size: number, dimension: number) => Number((1.05 * Math.sqrt(dimension - 3) * size).toFixed(6));

export function newShape(kind: PolytopeKind, dimension = 4, size?: number): Shape {
  const n = onlyInFour(kind) ? 4 : Math.min(MOST_DIMENSION, Math.max(LEAST_DIMENSION, Math.round(dimension)));
  // A cube with edges of length 2, all others with corners at the distance 2.
  const reach = size ?? (kind === "cube" ? Number(Math.sqrt(n).toFixed(6)) : 2);
  return { kind, dimension: n, size: reach, turns: [], chosen: [[0, n - 1]], slices: Array(n - 3).fill(0), eye: Number((2.5 * Math.sqrt(n - 3) * reach).toFixed(6)) };
}

export const shapeTitle = (s: Shape) => (onlyInFour(s.kind) ? shapeNames[s.kind] : `${shapeNames[s.kind]} in ${["four", "five", "six", "seven", "eight", "nine", "ten"][s.dimension - 4]} dimensions`);

/** "4-cube": as short as in books, for the list. */
export const shapeShort = (s: Shape) => (onlyInFour(s.kind) ? shapeNames[s.kind] : `${s.dimension}-${shapeNames[s.kind].toLowerCase()}`);

/** The planes with one of the axes after the third, in which a turn changes the shape of the picture. */
export function planesOf(dimension: number): [number, number][] {
  const planes: [number, number][] = [];
  for (let to = 3; to < dimension; to++) for (let from = 0; from < to; from++) planes.push([from, to]);
  return planes;
}

/** x, y, z, w, and then the axes by number. */
export const axisName = (axis: number) => ["x", "y", "z", "w"][axis] ?? `x${axis + 1}`;
export const planeName = ([from, to]: readonly [number, number]) => (to < 4 ? axisName(from) + axisName(to) : `${axisName(from)} ${axisName(to)}`);

export const angleOf = (s: Shape, [from, to]: readonly [number, number]) => s.turns.find((t) => t.from === from && t.to === to)?.angle ?? 0;

/** An angle above -180 and at most 180, without the digits that binary numbers add. */
export function wrapped(angle: number): number {
  const turned = ((((angle + 180) % 360) + 360) % 360) - 180;
  return Number((turned === -180 ? 180 : turned).toFixed(6)) + 0;
}

export function turned(s: Shape, plane: readonly [number, number], angle: number): Shape {
  const turns = planesOf(s.dimension).flatMap((p) => {
    const same = p[0] === plane[0] && p[1] === plane[1];
    const value = same ? wrapped(angle) : angleOf(s, p);
    return value === 0 ? [] : [{ from: p[0], to: p[1], angle: value }];
  });
  return { ...s, turns };
}

const degrees = (radians: number) => Number(((radians * 180) / Math.PI).toFixed(6));
/** What of a cube in four dimensions points along the fourth axis. */
export const cubePositions = {
  cell: ["Cell", []],
  face: ["Face", [45]],
  edge: ["Edge", [45, degrees(Math.atan(Math.SQRT1_2))]],
  corner: ["Corner", [45, degrees(Math.atan(Math.SQRT1_2)), 30]],
} as const satisfies Record<string, readonly [string, readonly number[]]>;
export type CubePosition = keyof typeof cubePositions;

export function cubePositionOf(s: Shape): CubePosition | null {
  const now = JSON.stringify(s.turns);
  return (Object.keys(cubePositions) as CubePosition[]).find((p) => JSON.stringify(inPosition(s, p).turns) === now) ?? null;
}

export const inPosition = (s: Shape, position: CubePosition): Shape => ({
  ...s,
  turns: cubePositions[position][1].map((angle, from) => ({ from, to: 3, angle })),
});

/** A shape in four dimensions that somebody wrote as an equation, from the text as the engine prints it. */
export function shapeOf(text: string): Shape | null {
  const compact = text.replace(/\s/g, "");
  const [left, right] = compact.split("=");
  const reach = Number(right);
  if (!(reach > 0) || !Number.isFinite(reach)) return null;
  const letters = (list: string[]) => list.length === 4 && [...list].sort().join() === "abs(w),abs(x),abs(y),abs(z)";
  if (letters(left.split("+"))) return newShape("cross", 4, reach);
  const parts = left.replace(/max\(/g, "").match(/abs\([xyzw]\)/g) ?? [];
  const nested = left.replace(/abs\([xyzw]\)/g, "").replace(/[,()]/g, "") === "maxmaxmax";
  return nested && letters(parts) ? newShape("cube", 4, 2 * reach) : null;
}
