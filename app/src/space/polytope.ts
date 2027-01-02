// Pictures of a shape in four or more dimensions: its projection as edges, and its slice as a solid.
import { shaded } from "../appearance/colour.ts";
import { depthColour, surfaceColour, textOn, type Colours } from "../appearance/palettes.ts";
import type { DrawnPolytope, PolytopeRequest, PolytopeResult, Triple } from "../engine/types.ts";
import { planesOf, type Shape } from "../project/space.ts";
import { cross, type Lens, type Seen } from "./camera.ts";
import type { Mark, Point } from "./marks.ts";
import { lightOn } from "./mesh.ts";

export function requestOf(shape: Shape): PolytopeRequest {
  const turns = planesOf(shape.dimension).flatMap(([from, to]) => {
    const turn = shape.turns.find((t) => t.from === from && t.to === to);
    return turn ? [{ from, to, angle: (turn.angle * Math.PI) / 180 }] : [];
  });
  return { kind: shape.kind, dimension: shape.dimension, circumradius: shape.size, turns, eye: shape.eye, slices: shape.slices };
}

/**
 * How far the projection reaches from the centre at most. A corner whose hidden coordinates add up to h is enlarged by
 * eye / (eye - h); in k hidden directions h is at most the square root of k times its distance from the centre.
 */
export function reachOf(size: number, eye: number, dimension: number): number {
  const share = eye > 0 ? ((dimension - 3) * size * size) / (eye * eye) : 0;
  // A nearer eye can still see the body in some positions; the picture is then not larger than this.
  return size / Math.sqrt(1 - Math.min(share, 0.75));
}

const point = (p: ArrayLike<number>, i: number): Triple => [p[3 * i], p[3 * i + 1], p[3 * i + 2]];

export interface ShapeStyle {
  readonly colours: Colours;
  /** 1 to 6, the colour of the slice. */
  readonly colour: number;
  /** Width of the lines, 1 on the screen. */
  readonly line: number;
}

/** Above this number the edges are thin and have one colour each. */
const MANY = 700;

/** Edges of the whole shape. Colour and width give the place along the last axis; the slice is tinted. */
export function projectionMarks(result: PolytopeResult, lens: Lens, style: ShapeStyle): Mark[] {
  const { colours, line } = style;
  const { body, last, slice, settings } = result;
  const { circumradius: size, eye = 0, slices = [], dimension } = settings;
  const count = body.positions.length / 3;
  const seen: Seen[] = Array.from({ length: count }, (_, i) => lens.see(point(body.positions, i)));
  const marks: Mark[] = [];
  // In four dimensions the place of the slice in the projection is known: its own shape, enlarged by the distance to the eye.
  if (dimension === 4 && slice && slice.dimension === 3) {
    const larger = eye > 0 ? eye / (eye - slices[0]) : 1;
    marks.push(...glass(slice, larger, lens, style));
  }
  const share = (s: number) => (s / size + 1) / 2;
  const edges = body.edges.length / 2;
  const [parts, wide] = edges > MANY ? [1, 1] : [Math.max(1, Math.round(240 / edges)), 2.4];
  const pieces: { depth: number; marks: Mark[] }[] = [];
  for (let i = 0; i < edges; i++) {
    const [a, b] = [body.edges[2 * i], body.edges[2 * i + 1]];
    const [p, q] = [seen[a], seen[b]];
    // Along a straight edge the last coordinate grows evenly in space, but not in the projection from an eye.
    const nearer = (s: number) => (eye > 0 ? eye / (eye - s) : 1);
    const [na, nb] = [nearer(last[a]), nearer(last[b])];
    const at = (t: number): [number, number, number] => {
      const s = last[a] + t * (last[b] - last[a]);
      const along = na === nb ? t : (t * nearer(s)) / nb;
      return [p[0] + along * (q[0] - p[0]), p[1] + along * (q[1] - p[1]), s];
    };
    const widthAt = (s: number) => line * wide * (0.6 + 0.8 * share(s));
    const own: Mark[] = [];
    if (edges <= MANY) own.push({ kind: "path", lines: [[p[0], p[1], q[0], q[1]]], stroke: colours.paper, width: widthAt((last[a] + last[b]) / 2) + 3 * line });
    for (let k = 0; k < parts; k++) {
      const [from, to] = [at(k / parts), at((k + 1) / parts)];
      const s = (from[2] + to[2]) / 2;
      own.push({ kind: "path", lines: [[from[0], from[1], to[0], to[1]]], stroke: depthColour(share(s), colours), width: widthAt(s) });
    }
    pieces.push({ depth: p[2] + q[2], marks: own });
  }
  marks.push(...pieces.sort((a, b) => b.depth - a.depth).flatMap((e) => e.marks));
  if (count <= 160) {
    const order = Array.from({ length: count }, (_, i) => i).sort((a, b) => seen[b][2] - seen[a][2]);
    for (const i of order) marks.push({ kind: "disc", at: [seen[i][0], seen[i][1]], radius: 4 * line, fill: depthColour(share(last[i]), colours), stroke: colours.paper, width: 1.5 * line });
  }
  return marks;
}

function facesOf(solid: DrawnPolytope, factor: number, lens: Lens) {
  const corners = Array.from({ length: solid.positions.length / 3 }, (_, i) => point(solid.positions, i).map((v) => v * factor) as unknown as Triple);
  const seen = corners.map((p) => lens.see(p));
  let start = 0;
  return Array.from(solid.polygonLengths, (n) => {
    const list = Array.from(solid.polygonCorners.subarray(start, start + n));
    start += n;
    const outline = list.flatMap((i) => [seen[i][0], seen[i][1]]);
    // The corners run counter-clockwise from outside; on the screen y points down.
    let turned = 0;
    for (let i = 0; i < list.length; i++) {
      const [p, q] = [seen[list[i]], seen[list[(i + 1) % list.length]]];
      turned += p[0] * q[1] - q[0] * p[1];
    }
    return { list, outline, front: turned < 0, normal: normalOf(list.map((i) => corners[i]), lens) };
  });
}

/** Newell's method, which is good for faces with short edges as well. */
function normalOf(corners: readonly Triple[], lens: Lens): Triple {
  const w = corners.map((p) => p.map((v, d) => v * lens.stretch[d]) as unknown as Triple);
  const sum = w.reduce((n: Triple, p, i) => {
    const c = cross(p, w[(i + 1) % w.length]);
    return [n[0] + c[0], n[1] + c[1], n[2] + c[2]];
  }, [0, 0, 0]);
  const length = Math.hypot(...sum) || 1;
  return [sum[0] / length, sum[1] / length, sum[2] / length];
}

function glass(slice: DrawnPolytope, factor: number, lens: Lens, { colours, colour, line }: ShapeStyle): Mark[] {
  const faces = facesOf(slice, factor, lens);
  return [
    { kind: "path", lines: faces.filter((f) => f.front).map((f) => f.outline), closed: true, fill: surfaceColour(colour, colours), opacity: 0.3, joined: true },
    { kind: "path", lines: faces.map((f) => f.outline), closed: true, stroke: colours.ink3, width: 0.8 * line, opacity: 0.8 },
  ];
}

/** The slice as a solid with shaded faces; edges behind it are thin and pale. A flat slice is drawn as its edges. */
export function sliceMarks(slice: DrawnPolytope, lens: Lens, { colours, colour, line }: ShapeStyle): Mark[] {
  if (slice.dimension < 3) {
    const seen = Array.from({ length: slice.positions.length / 3 }, (_, i) => lens.see(point(slice.positions, i)));
    const lines = Array.from({ length: slice.edges.length / 2 }, (_, i) => [slice.edges[2 * i], slice.edges[2 * i + 1]].flatMap((v) => seen[v].slice(0, 2)));
    const discs = seen.map((p): Mark => ({ kind: "disc", at: [p[0], p[1]] as Point, radius: 3 * line, fill: colours.ink }));
    return [{ kind: "path", lines, stroke: colours.ink, width: 2 * line }, ...discs];
  }
  const base = surfaceColour(colour, colours);
  const faces = facesOf(slice, 1, lens);
  const front = faces.filter((f) => f.front);
  const back = faces.filter((f) => !f.front);
  const wide = (faces.length > 200 ? 1 : 2) * line;
  return [
    ...front.map((f): Mark => ({ kind: "path", lines: [f.outline], closed: true, fill: shaded(base, lightOn(f.normal, lens)), joined: true })),
    { kind: "path", lines: back.map((f) => f.outline), closed: true, stroke: textOn(base, colours), width: 0.8 * line, opacity: 0.35 },
    { kind: "path", lines: front.map((f) => f.outline), closed: true, stroke: colours.ink, width: wide },
  ];
}

/** Places along the last axis at which the slice passes corners, for marks on the slider. */
export function cornerPlaces({ last }: PolytopeResult, most = 9): number[] {
  const places: number[] = [];
  for (const s of [...last].sort((a, b) => a - b)) {
    if (places.length === 0 || s - places.at(-1)! > 1e-4) places.push(Number(s.toFixed(4)) + 0);
    if (places.length > most) return [];
  }
  return places;
}
