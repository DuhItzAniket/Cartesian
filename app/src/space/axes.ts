// The box with its three far sides, grid lines and numbers, or a cross of axes through the origin.
import type { Colours } from "../appearance/palettes.ts";
import type { Box, Triple } from "../engine/types.ts";
import { label } from "../plot/view.ts";
import { highOf, lowOf, stepFor, type Lens, type Seen } from "./camera.ts";
import type { Mark, Point } from "./marks.ts";

const names = ["x", "y", "z"] as const;

export interface AxisStyle {
  readonly colours: Colours;
  readonly fontSize: number;
  /** Width of a text at `fontSize`, in the font of the page or of the names in formulas. */
  readonly measure: (text: string, font?: "name") => number;
  /** Width of thin lines; figures are smaller than the screen. */
  readonly line?: number;
}

export interface AxisMarks {
  /** Behind the surfaces. */
  readonly back: Mark[];
  /** Numbers and names, over everything. */
  readonly front: Mark[];
}

/** Round numbers on every side of the box. */
export function ticksOf(box: Box, parts = 5): { step: number; values: number[] }[] {
  const [low, high] = [lowOf(box), highOf(box)];
  return [0, 1, 2].map((d) => {
    const step = stepFor(high[d] - low[d], parts);
    const values: number[] = [];
    for (let k = Math.ceil(low[d] / step - 1e-9); k * step <= high[d] + 1e-9 * step && values.length < 100; k++) values.push(k * step + 0);
    return { step, values };
  });
}

const put = (p: Triple, changes: readonly (readonly [number, number])[]): Triple => {
  const next: [number, number, number] = [...p];
  for (const [d, v] of changes) next[d] = v;
  return next;
};

export function boxMarks(lens: Lens, style: AxisStyle): AxisMarks {
  const { colours, line = 1 } = style;
  const [low, high] = [lowOf(lens.box), highOf(lens.box)];
  const ticks = ticksOf(lens.box);
  // The sides that are farther from the eye, and the nearer ones.
  const far = [0, 1, 2].map((d) => (lens.eye[d] >= 0 ? low[d] : high[d])) as unknown as Triple;
  const near = [0, 1, 2].map((d) => (lens.eye[d] >= 0 ? high[d] : low[d])) as unknown as Triple;
  const flat = (d: number) => Math.abs(lens.eye[d]) < 0.02;
  const way = (...points: Triple[]) => points.flatMap((p) => lens.see(p).slice(0, 2));

  const faces: number[][] = [];
  const grid: number[][] = [];
  const edges: number[][] = [];
  for (const d of [0, 1, 2]) {
    const [p, q] = [(d + 1) % 3, (d + 2) % 3];
    if (!flat(d)) {
      const corner = (a: number, b: number) => put(far, [[p, a], [q, b]]);
      faces.push(way(corner(low[p], low[q]), corner(high[p], low[q]), corner(high[p], high[q]), corner(low[p], high[q])));
      for (const [along, across] of [[p, q], [q, p]]) {
        for (const v of ticks[along].values) {
          if (v > low[along] && v < high[along]) grid.push(way(put(far, [[along, v], [across, low[across]]]), put(far, [[along, v], [across, high[across]]])));
        }
      }
    }
    // Edges along this axis, but not the one that is nearest to the eye.
    for (const [a, b] of [[far, far], [far, near], [near, far]]) {
      if ((a === near && flat(q)) || (b === near && flat(p))) continue;
      const at = (end: number) => put(far, [[d, end], [p, a[p]], [q, b[q]]]);
      edges.push(way(at(low[d]), at(high[d])));
    }
  }
  const back: Mark[] = [
    { kind: "path", lines: faces, closed: true, fill: colours.panel, opacity: 0.6 },
    { kind: "path", lines: grid, stroke: colours.grid, width: line },
    { kind: "path", lines: edges, stroke: colours.edge, width: line },
  ];

  const numbers = new Numbers(lens, style);
  // Numbers of x and y on the near edges of the floor, those of z on the outer edge on the left.
  numbers.along(0, [near[0], near[1], far[2]], 1, ticks[0]);
  numbers.along(1, [near[0], near[1], far[2]], 0, ticks[1]);
  const uprights: [Triple, number][] = [[[near[0], far[1], 0], 0], [[far[0], near[1], 0], 1]];
  const [left] = uprights.sort((a, b) => lens.see(put(a[0], [[2, low[2]]]))[0] - lens.see(put(b[0], [[2, low[2]]]))[0]);
  numbers.along(2, left[0], left[1], ticks[2]);
  return { back, front: numbers.marks };
}

/** Lines through the origin, or through the point of the box that is nearest to it. */
export function crossLines(box: Box): [Triple, Triple][] {
  const [low, high] = [lowOf(box), highOf(box)];
  const origin = [0, 1, 2].map((d) => Math.min(high[d], Math.max(low[d], 0))) as unknown as Triple;
  return [0, 1, 2].map((d) => [put(origin, [[d, low[d]]]), put(origin, [[d, high[d]]])]);
}

export function crossMarks(lens: Lens, style: AxisStyle): Mark[] {
  const { colours, fontSize } = style;
  const ticks = ticksOf(lens.box);
  const marks: Mark[] = [];
  const taken: number[][] = [];
  crossLines(lens.box).forEach(([from, to], d) => {
    const [a, b] = [lens.see(from), lens.see(to)];
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (length < 30) return;
    // Beside the line, on its lower side.
    let across: Point = [-(b[1] - a[1]) / length, (b[0] - a[0]) / length];
    if (across[1] < 0 || (Math.abs(across[1]) < 1e-9 && across[0] > 0)) across = [-across[0], -across[1]];
    for (const v of ticks[d].values) {
      const [x, y] = lens.see(put(from, [[d, v]]));
      marks.push({ kind: "path", lines: [[x - 3 * across[0], y - 3 * across[1], x + 3 * across[0], y + 3 * across[1]]], stroke: colours.axis, width: style.line ?? 1 });
      if (Math.abs(v) < ticks[d].step / 2) continue;
      const text = label(v, ticks[d].step);
      const half = style.measure(text) / 2;
      const at: Point = [x + across[0] * (half + 7), y + across[1] * (fontSize * 0.7 + 5) + fontSize * 0.35];
      if (collides(taken, at, half, fontSize)) continue;
      marks.push({ kind: "text", at, text, size: fontSize, fill: colours.ink2, anchor: "middle", halo: colours.paper });
    }
    const [x, y] = [b[0] + ((b[0] - a[0]) / length) * 13, b[1] + ((b[1] - a[1]) / length) * 13];
    marks.push({ kind: "text", at: [x, y + fontSize * 0.4], text: names[d], size: 1.4 * fontSize, fill: colours.ink, font: "name", anchor: "middle", halo: colours.paper });
  });
  return marks;
}

function collides(taken: number[][], [x, y]: Point, half: number, height: number): boolean {
  if (taken.some(([a, b, h]) => Math.abs(a - x) < h + half + 3 && Math.abs(b - y) < height * 1.05)) return true;
  taken.push([x, y, half]);
  return false;
}

/** Puts numbers and the name of an axis beside an edge of the box, away from it. */
class Numbers {
  readonly marks: Mark[] = [];
  readonly #lens: Lens;
  readonly #style: AxisStyle;
  readonly #taken: number[][] = [];

  constructor(lens: Lens, style: AxisStyle) {
    this.#lens = lens;
    this.#style = style;
  }

  along(axis: number, edge: Triple, side: number, { step, values }: { step: number; values: number[] }): void {
    const { colours, fontSize, measure, line = 1 } = this.#style;
    const [low, high] = [lowOf(this.#lens.box), highOf(this.#lens.box)];
    const see = (v: number): Seen => this.#lens.see(put(edge, [[axis, v]]));
    const [from, to] = [see(low[axis]), see(high[axis])];
    const length = Math.hypot(to[0] - from[0], to[1] - from[1]);
    // Seen from its end it has no direction. A short one keeps its name, and its lowest and highest number if both have room.
    if (length < 6) return;
    const short = length < 3 * fontSize;
    const both = [0, values.length - 1];
    const middle = (low[axis] + high[axis]) / 2;
    const centre = see(middle);
    // Away from the box, along the side that ends at this edge.
    const beyond = edge[side] + (edge[side] === low[side] ? -0.05 : 0.05) * (high[side] - low[side]);
    const outside = this.#lens.see(put(edge, [[axis, middle], [side, beyond]]));
    let away: Point = [outside[0] - centre[0], outside[1] - centre[1]];
    const way: Point = [(to[0] - from[0]) / length, (to[1] - from[1]) / length];
    let reach = Math.hypot(...away);
    if (reach < 2 || Math.abs(away[0] * way[1] - away[1] * way[0]) / reach < 0.5) {
      // That side is seen on edge: straight away from the middle of the box.
      const { box } = this.#lens;
      const heart = this.#lens.see([(box.xMin + box.xMax) / 2, (box.yMin + box.yMax) / 2, (box.zMin + box.zMax) / 2]);
      const normal: Point = [-way[1], way[0]];
      const sign = (centre[0] - heart[0]) * normal[0] + (centre[1] - heart[1]) * normal[1] >= 0 ? 1 : -1;
      away = [normal[0] * sign, normal[1] * sign];
      reach = 1;
    }
    away = [away[0] / reach, away[1] / reach];
    const anchor = away[0] < -0.38 ? "end" : away[0] > 0.38 ? "start" : "middle";
    const every = Math.ceil((2 * fontSize * Math.max(1, values.length - 1)) / length);
    const gap = short && values.length > 1 ? Math.hypot(see(values.at(-1)!)[0] - see(values[0])[0], see(values.at(-1)!)[1] - see(values[0])[1]) : 0;
    const ticks: number[][] = [];
    let widest = 0;
    if (!short || gap >= 14) values.forEach((v, i) => {
      if (short ? !both.includes(i) : i % every !== 0) return;
      const [x, y] = see(v);
      ticks.push([x, y, x + 5 * away[0], y + 5 * away[1]]);
      const text = label(v, step);
      const width = measure(text);
      const at: Point = [x + 9 * away[0], y + 9 * away[1] + fontSize * (away[1] > 0.5 ? 0.75 : away[1] < -0.5 ? 0 : 0.35)];
      const middleOf = at[0] + (anchor === "end" ? -width / 2 : anchor === "start" ? width / 2 : 0);
      if (collides(this.#taken, [middleOf, at[1]], width / 2, fontSize)) return;
      widest = Math.max(widest, width);
      this.marks.push({ kind: "text", at, text, size: fontSize, fill: colours.ink2, anchor, halo: colours.paper });
    });
    this.marks.unshift({ kind: "path", lines: ticks, stroke: colours.axis, width: 1.25 * line });
    const far = 9 + (anchor === "middle" ? 1.9 * fontSize : 1.4 * fontSize + widest);
    const at: Point = [centre[0] + far * away[0], centre[1] + far * away[1] + fontSize * (away[1] > 0.5 ? 0.6 : 0.4)];
    this.marks.push({ kind: "text", at, text: names[axis], size: 1.4 * fontSize, fill: colours.ink, font: "name", anchor: "middle", halo: colours.paper });
  }
}

