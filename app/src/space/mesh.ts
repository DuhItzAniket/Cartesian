// Meshes without the graphics card: a simple drawing for devices without WebGL2 and for small pictures, and files.
import { shaded } from "../appearance/colour.ts";
import { mapColour, surfaceColour, type Colours } from "../appearance/palettes.ts";
import type { Box, DrawnPolytope, SurfaceResult, Triple } from "../engine/types.ts";
import { dot, type Lens } from "./camera.ts";
import type { Mark } from "./marks.ts";
import { fromShares } from "./section.ts";

/** A mesh in the coordinates of the equation. */
export interface Mesh {
  readonly corners: readonly Triple[];
  readonly triangles: ArrayLike<number>;
  /** Three numbers per corner. */
  readonly normals?: ArrayLike<number>;
}

/** The outside of a closed surface is the side to which the corners run counter-clockwise. */
export function meshOf({ positions, normals, triangles, settings, facts }: SurfaceResult): Mesh {
  const corners = Array.from({ length: positions.length / 3 }, (_, i) => fromShares(settings.box, positions, 3 * i));
  if ((facts.volume ?? 1) >= 0) return { corners, triangles, normals };
  // The function is positive inside, so the normals of the engine point there.
  const turned = triangles.slice();
  for (let i = 0; i < turned.length; i += 3) [turned[i + 1], turned[i + 2]] = [turned[i + 2], turned[i + 1]];
  return { corners, triangles: turned, normals: normals.map((n) => -n) };
}

/** The faces of a solid, each as a fan of triangles. */
export function meshOfSolid(solid: DrawnPolytope): Mesh {
  const triangles: number[] = [];
  let at = 0;
  for (const n of solid.polygonLengths) {
    for (let i = 1; i + 1 < n; i++) triangles.push(solid.polygonCorners[at], solid.polygonCorners[at + i], solid.polygonCorners[at + i + 1]);
    at += n;
  }
  const corners = Array.from({ length: solid.positions.length / 3 }, (_, i): Triple => [solid.positions[3 * i], solid.positions[3 * i + 1], solid.positions[3 * i + 2]]);
  return { corners, triangles };
}

/** Light on a surface with this normal in stretched space. As in surface-gl.ts. */
export function lightOn(normal: Triple, lens: Lens, strength = 1): number {
  const facing = dot(normal, lens.eye) < 0 ? -1 : 1;
  const light = 0.5 + 0.5 * facing * dot(normal, lens.lamp);
  return 1 + strength * (0.44 + 0.66 * light * light - 1);
}

export interface PaintedSurface {
  readonly result: SurfaceResult;
  readonly colour: number;
  readonly byHeight: boolean;
  /** Side of a plane that is left out. */
  readonly hidden?: (p: Triple) => boolean;
}

/** The triangles of surfaces as areas, those far away first. Good for some thousand triangles. */
export function paintedSurfaces(surfaces: readonly PaintedSurface[], lens: Lens, colours: Colours): Mark[] {
  const areas: { depth: number; mark: Mark }[] = [];
  const { zMin, zMax } = lens.box;
  for (const { result, colour, byHeight, hidden } of surfaces) {
    const corners = Array.from({ length: result.positions.length / 3 }, (_, i) => fromShares(result.settings.box, result.positions, 3 * i));
    const { triangles } = result;
    const seen = corners.map((p) => lens.see(p));
    const base = surfaceColour(colour, colours);
    for (let i = 0; i < triangles.length; i += 3) {
      const v = [triangles[i], triangles[i + 1], triangles[i + 2]];
      const middle = [0, 1, 2].map((d) => (corners[v[0]][d] + corners[v[1]][d] + corners[v[2]][d]) / 3) as unknown as Triple;
      if (hidden?.(middle)) continue;
      const normal = [0, 1, 2].map((d) => result.normals[3 * v[0] + d] + result.normals[3 * v[1] + d] + result.normals[3 * v[2] + d]) as unknown as Triple;
      const own = byHeight ? mapColour((middle[2] - zMin) / (zMax - zMin), colours) : base;
      const fill = shaded(own, lightOn(lens.normal(normal), lens, byHeight ? 0.6 : 1));
      const line = v.flatMap((k) => [seen[k][0], seen[k][1]]);
      areas.push({ depth: seen[v[0]][2] + seen[v[1]][2] + seen[v[2]][2], mark: { kind: "path", lines: [line], closed: true, fill, joined: true } });
    }
  }
  return areas.sort((a, b) => b.depth - a.depth).map((a) => a.mark);
}

// Files --------------------------------------------------------------------------------------------

/**
 * Whether single precision is too coarse for a mesh at its place, as far from the origin: a step of it is more than a
 * thousandth of an edge of the grid.
 */
export function tooFarForStl({ settings: { box, cells } }: SurfaceResult): boolean {
  const axes = [[box.xMin, box.xMax, cells[0]], [box.yMin, box.yMax, cells[1]], [box.zMin, box.zMax, cells[2]]] as const;
  return axes.some(([low, high, n]) => Math.max(Math.abs(low), Math.abs(high)) * 2 ** -23 > (1e-3 * (high - low)) / n);
}

export const middleOf = (box: Box): Triple => [(box.xMin + box.xMax) / 2, (box.yMin + box.yMax) / 2, (box.zMin + box.zMax) / 2];

/** The mesh with this point at the origin. */
export const moved = (mesh: Mesh, [x, y, z]: Triple): Mesh => ({ ...mesh, corners: mesh.corners.map((p): Triple => [p[0] - x, p[1] - y, p[2] - z]) });

/** Binary STL. The format has no units and no colours, and its numbers have single precision. */
export function stl({ corners, triangles }: Mesh, title: string): Uint8Array<ArrayBuffer> {
  const count = triangles.length / 3;
  const bytes = new Uint8Array(84 + 50 * count);
  const data = new DataView(bytes.buffer);
  // The first 80 bytes are free text. It must not begin with "solid", which would mark a file as text.
  bytes.set(new TextEncoder().encode(`Cartesian: ${title}`).subarray(0, 80));
  data.setUint32(80, count, true);
  for (let i = 0, at = 84; i < triangles.length; i += 3, at += 50) {
    const [a, b, c] = [corners[triangles[i]], corners[triangles[i + 1]], corners[triangles[i + 2]]];
    const [p, q] = [[b[0] - a[0], b[1] - a[1], b[2] - a[2]], [c[0] - a[0], c[1] - a[1], c[2] - a[2]]];
    const n = [p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]];
    const length = Math.hypot(...n) || 1;
    [...n.map((v) => v / length), ...a, ...b, ...c].forEach((v, k) => data.setFloat32(at + 4 * k, v, true));
  }
  return bytes;
}

/** Wavefront OBJ as text, with a normal for every corner of a surface. */
export function obj({ corners, triangles, normals }: Mesh, note: string): Uint8Array<ArrayBuffer> {
  const encoder = new TextEncoder();
  const pieces: Uint8Array[] = [];
  let lines = note.split("\n").map((l) => `# ${l}`);
  const add = (line: string) => {
    lines.push(line);
    if (lines.length < 10_000) return;
    pieces.push(encoder.encode(`${lines.join("\n")}\n`));
    lines = [];
  };
  const short = (v: number) => String(Number(v.toPrecision(8)));
  // With all digits: far from the origin, eight would move the corners.
  for (const p of corners) add(`v ${p.join(" ")}`);
  if (normals) for (let i = 0; i < normals.length; i += 3) add(`vn ${short(normals[i])} ${short(normals[i + 1])} ${short(normals[i + 2])}`);
  const corner = (i: number) => (normals ? `${i + 1}//${i + 1}` : String(i + 1));
  for (let i = 0; i < triangles.length; i += 3) add(`f ${corner(triangles[i])} ${corner(triangles[i + 1])} ${corner(triangles[i + 2])}`);
  pieces.push(encoder.encode(`${lines.join("\n")}\n`));
  const out = new Uint8Array(pieces.reduce((sum, p) => sum + p.length, 0));
  let at = 0;
  for (const piece of pieces) {
    out.set(piece, at);
    at += piece.length;
  }
  return out;
}
