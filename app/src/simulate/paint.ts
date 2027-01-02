// The picture of a run on canvases that lie on each other: ground, the computed path, the played path, the present moment.
//
// A run has up to 20,000 rows, and the picture moves with every refresh of the screen. So nothing that is done for one
// refresh grows with the run: a path is drawn once and then only continued, and where it has to be drawn anew, because the
// view or the run is another one, this is done in parts while the former picture stays and moves with the view.
import { contrast, mixed } from "../appearance/colour.ts";
import type { Colours } from "../appearance/palettes.ts";
import type { View } from "../engine/types.ts";
import { axesOfScales, transform, unitOf, without, type AxisNumber, type Covered, type Free, type KeptScales } from "../plot/annotations.ts";
import { PLOT_FONT } from "../plot/draw.ts";
import { Occupancy } from "../plot/raster.ts";
import type { Size } from "../plot/view.ts";
import { sameCamera, viewOf, type RunCamera } from "./camera.ts";

/** All rows of a run so far. Under the same number rows are only added. */
export interface Path {
  readonly id: number;
  readonly rows: Float64Array;
  readonly count: number;
  readonly width: number;
}

/** A column that is drawn over the one of the other axis. */
export interface Drawn {
  readonly column: number;
  readonly colour: string;
  /** Beside its point, if there are several. */
  readonly name: string;
}

/** Directions in the middle of the cells of a grid, as the engine returns them. */
export interface Field {
  readonly view: View;
  readonly columns: number;
  readonly rows: number;
  readonly arrows: Float32Array;
}

export interface RunScene {
  readonly camera: RunCamera;
  readonly size: Size;
  /** Pixels of a canvas per unit of the page. */
  readonly ratio: number;
  readonly colours: Colours;
  readonly fontSize: number;
  readonly grid: boolean;
  readonly path: Path | null;
  /** It belongs to a run before the last change: dotted and grey, without a moment. */
  readonly former: boolean;
  readonly across: number;
  readonly upwards: readonly Drawn[];
  /** The time runs to the right. */
  readonly timed: boolean;
  /** The row that is the present moment. */
  readonly at: number;
  /** From this row on both runs disagree. Infinity without such a row. */
  readonly dashedFrom: number;
  readonly trail: boolean;
  readonly lineWidth: number;
  readonly field: Field | null;
  /** Columns of the speed, and the time in which the way is as long as the arrow. */
  readonly speed: { readonly columns: readonly [number, number]; readonly time: number } | null;
  /** Rectangles of the page over the picture, where no number is put. */
  readonly covered: readonly Covered[];
  /** Something moves: the numbers of the axes go with the picture, and which of them are there is decided again at rest. */
  readonly moving?: boolean;
  /** For a figure: the whole path in its full colour, without a moment and without numbers, which stand around it. */
  readonly plain?: { readonly gridX: readonly number[]; readonly gridY: readonly number[] };
}

/** Rows that are drawn without a look at the clock. */
const PIECE = 200;
/** Milliseconds of a refresh that may go into the paths. */
const SHARE = 6;
/** Rows behind the moment that get stronger towards it, and the number of their shades. */
const TAIL = 600;
const SHADES = 24;
/** Lengths of a dash and the gap after it, and the distance of dots. */
const DASH = [7, 5];
const DOTS = 5.5;
/** Nothing further away from the picture than this many units is handed to the canvas, which counts with few digits. */
const FAR = 20_000;
/** Distance of the arrows in units of the page. */
export const SPACING = 56;

/** The same hue, as pale as it may be with a contrast of 3 to the ground. */
export function paleOf(colour: string, paper: string): string {
  for (let share = 0.5; share < 1; share += 0.05) {
    const pale = mixed(paper, colour, share);
    if (contrast(pale, paper) >= 3) return pale;
  }
  return colour;
}

/** The part of a line between two points within FAR, or null. */
export function clipped(x0: number, y0: number, x1: number, y1: number): [number, number, number, number] | null {
  let [from, to] = [0, 1];
  for (const [start, way] of [[x0, x1 - x0], [y0, y1 - y0]]) {
    if (way === 0) {
      if (Math.abs(start) > FAR) return null;
      continue;
    }
    const [a, b] = [(-FAR - start) / way, (FAR - start) / way];
    from = Math.max(from, Math.min(a, b));
    to = Math.min(to, Math.max(a, b));
  }
  if (!(from < to)) return null;
  const at = (s: number, a: number, b: number) => (s === 0 ? a : s === 1 ? b : a + s * (b - a));
  return [at(from, x0, x1), at(from, y0, y1), at(to, x0, x1), at(to, y0, y1)];
}

interface Look {
  /** Where this differs, the path is drawn anew. */
  readonly key: string;
  readonly path: Path;
  readonly across: number;
  readonly lines: readonly { readonly column: number; readonly colour: string }[];
  readonly width: number;
  readonly dashedFrom: number;
  readonly dotted: boolean;
}
/** Where the line of a column has come to. */
interface Pen {
  x: number;
  y: number;
  /** There is no value before. */
  up: boolean;
  /** So that dashes go on in the next piece where they ended. */
  length: number;
}
interface Drawing {
  readonly key: string;
  readonly camera: RunCamera;
  readonly size: Size;
  readonly ratio: number;
  /** Rows that are drawn. */
  row: number;
  /** The dots of a former path, for every line its own: where two of them meet both go on. */
  readonly dots: readonly Dots[];
  readonly pens: Pen[];
}

const context = (canvas: HTMLCanvasElement) => canvas.getContext("2d")!;
function fit(canvas: HTMLCanvasElement, { width, height }: Size, ratio: number): void {
  const [w, h] = [Math.max(1, Math.round(width * ratio)), Math.max(1, Math.round(height * ratio))];
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
}

/** A path on two canvases: one is seen, and on the other one the next picture is made. */
class PathLayer {
  #seen: HTMLCanvasElement;
  #spare: HTMLCanvasElement;
  #shown: Drawing | null = null;
  #next: { readonly look: Look; readonly to: number; readonly drawing: Drawing } | null = null;
  /** Length of the first line up to every row, for dashes that are drawn on it. */
  readonly lengths = new Float32Array(20_002);
  /** Pieces of line of the last refresh. */
  pieces = 0;

  constructor(a: HTMLCanvasElement, b: HTMLCanvasElement) {
    [this.#seen, this.#spare] = [a, b];
    b.style.visibility = "hidden";
  }

  get seen(): HTMLCanvasElement {
    return this.#seen;
  }

  clear(): void {
    this.#next = null;
    if (!this.#shown) return;
    context(this.#seen).clearRect(0, 0, this.#seen.width, this.#seen.height);
    this.#shown = null;
  }

  /** Draws the rows before `to` as far as the time allows. Returns whether the picture is complete. */
  update(look: Look, { camera, size, ratio }: Pick<RunScene, "camera" | "size" | "ratio">, to: number, deadline: number): boolean {
    for (;;) {
      if (!this.#next) {
        const old = this.#shown;
        const goesOn = old && old.key === look.key && old.ratio === ratio && old.size === size && sameCamera(old.camera, camera) && old.row <= to;
        if (goesOn) return this.#draw(context(this.#seen), old, look, to, deadline);
        fit(this.#spare, size, ratio);
        const g = context(this.#spare);
        g.setTransform(1, 0, 0, 1, 0, 0);
        g.clearRect(0, 0, this.#spare.width, this.#spare.height);
        const pens = look.lines.map((): Pen => ({ x: 0, y: 0, up: true, length: 0 }));
        this.#next = { look, to, drawing: { key: look.key, camera, size, ratio, row: 0, pens, dots: look.lines.map(() => new Dots()) } };
      }
      const { drawing, look: own, to: end } = this.#next;
      if (!this.#draw(context(this.#spare), drawing, own, end, deadline)) return false;
      this.#next = null;
      this.#shown = drawing;
      [this.#seen, this.#spare] = [this.#spare, this.#seen];
      this.#seen.style.visibility = "visible";
      this.#spare.style.visibility = "hidden";
      this.#seen.style.width = `${drawing.size.width}px`;
      this.#seen.style.height = `${drawing.size.height}px`;
    }
  }

  /** Puts the picture where the view wants it until there is a new one. */
  place({ camera, size }: Pick<RunScene, "camera" | "size">): void {
    const shown = this.#shown;
    if (!shown) return;
    const [sx, sy] = [shown.camera.across / camera.across, shown.camera.upwards / camera.upwards];
    const left = size.width / 2 + (shown.camera.x - camera.x) / camera.across - (sx * shown.size.width) / 2;
    const top = size.height / 2 - (shown.camera.y - camera.y) / camera.upwards - (sy * shown.size.height) / 2;
    const still = sx === 1 && sy === 1 && left === 0 && top === 0;
    this.#seen.style.transform = still ? "none" : `translate(${left}px, ${top}px) scale(${sx}, ${sy})`;
  }

  #draw(g: CanvasRenderingContext2D, drawing: Drawing, look: Look, to: number, deadline: number): boolean {
    const { camera, size, ratio, pens } = drawing;
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.lineJoin = g.lineCap = "round";
    g.lineWidth = look.width;
    while (drawing.row < to) {
      const from = drawing.row;
      let end = Math.min(to, from + PIECE);
      if (from < look.dashedFrom) end = Math.min(end, Math.max(from + 1, look.dashedFrom));
      const dashed = from >= look.dashedFrom;
      if (dashed) g.lineCap = "butt";
      g.setLineDash(dashed ? DASH : []);
      look.lines.forEach(({ column, colour }, i) => {
        g.strokeStyle = g.fillStyle = colour;
        if (look.dotted) return drawing.dots[i].put(g, look, [look.across, column], [from, end], camera, size, pens[i]);
        g.lineDashOffset = pens[i].length;
        line(g, look.path, [look.across, column], [from, end], camera, size, pens[i], i === 0 ? this.lengths : null);
      });
      this.pieces += (end - from) * look.lines.length;
      drawing.row = end;
      if (performance.now() >= deadline) break;
    }
    return drawing.row >= to;
  }
}

/**
 * Dots along a path, with even gaps also where it goes around the same way again. A line with gaps would fill them then, and
 * look like a path that is there.
 */
class Dots {
  readonly #taken = new Map<string, readonly [number, number]>();

  #isFree(x: number, y: number): boolean {
    // Two dots never share a field: its diagonal is the least distance.
    const least = 0.9 * DOTS;
    const [c, r] = [x, y].map((v) => Math.floor((v * Math.SQRT2) / least));
    for (let i = c - 2; i <= c + 2; i++) {
      for (let j = r - 2; j <= r + 2; j++) {
        const other = this.#taken.get(`${i} ${j}`);
        if (other && Math.hypot(other[0] - x, other[1] - y) < least) return false;
      }
    }
    this.#taken.set(`${c} ${r}`, [x, y]);
    return true;
  }

  put(g: CanvasRenderingContext2D, { path: { rows, width }, width: thick }: Look, [cx, cy]: readonly [number, number], [from, end]: readonly [number, number], camera: RunCamera, size: Size, pen: Pen): void {
    const [left, top] = [size.width / 2 - camera.x / camera.across, size.height / 2 + camera.y / camera.upwards];
    g.beginPath();
    for (let r = from; r < end; r++) {
      const x = left + rows[r * width + cx] / camera.across;
      const y = top - rows[r * width + cy] / camera.upwards;
      const part = pen.up || !Number.isFinite(x + y) ? null : clipped(pen.x, pen.y, x, y);
      if (part) {
        const [x0, y0, x1, y1] = part;
        const long = Math.hypot(x1 - x0, y1 - y0);
        // `length` is the way since the last dot.
        let at = DOTS - pen.length;
        for (; at <= long; at += DOTS) {
          const [px, py] = [x0 + ((x1 - x0) * at) / long, y0 + ((y1 - y0) * at) / long];
          if (px < 0 || py < 0 || px > size.width || py > size.height || !this.#isFree(px, py)) continue;
          g.moveTo(px + thick / 2, py);
          g.arc(px, py, thick / 2, 0, 2 * Math.PI);
        }
        pen.length = long - (at - DOTS);
      }
      [pen.x, pen.y, pen.up] = [x, y, !Number.isFinite(x + y)];
    }
    g.fill();
  }
}

/** Strokes the rows [from, end) as one line that goes on at the pen. */
function line(g: CanvasRenderingContext2D, { rows, width }: Path, [cx, cy]: readonly [number, number], [from, end]: readonly [number, number], camera: RunCamera, size: Size, pen: Pen, lengths: Float32Array | null): void {
  const [left, top] = [size.width / 2 - camera.x / camera.across, size.height / 2 + camera.y / camera.upwards];
  g.beginPath();
  if (!pen.up) g.moveTo(pen.x, pen.y);
  for (let r = from; r < end; r++) {
    const x = left + rows[r * width + cx] / camera.across;
    const y = top - rows[r * width + cy] / camera.upwards;
    if (!Number.isFinite(x) || !Number.isFinite(y)) pen.up = true;
    else if (pen.up) {
      // A single value is seen as a dot.
      if (Math.abs(x) < FAR && Math.abs(y) < FAR) {
        g.moveTo(x, y);
        g.lineTo(x, y);
      }
      [pen.x, pen.y, pen.up] = [x, y, false];
    } else if (Math.abs(x - pen.x) + Math.abs(y - pen.y) >= 0.4) {
      if (Math.abs(x) < FAR && Math.abs(y) < FAR && Math.abs(pen.x) < FAR && Math.abs(pen.y) < FAR) {
        g.lineTo(x, y);
        pen.length += Math.hypot(x - pen.x, y - pen.y);
      } else {
        const part = clipped(pen.x, pen.y, x, y);
        if (part) {
          g.moveTo(part[0], part[1]);
          g.lineTo(part[2], part[3]);
        }
      }
      [pen.x, pen.y] = [x, y];
    }
    if (lengths) lengths[r] = pen.length;
  }
  g.stroke();
}

export class RunPainter {
  readonly #ground: HTMLCanvasElement;
  readonly #computed: PathLayer;
  readonly #played: PathLayer;
  readonly #moment: HTMLCanvasElement;
  #last: RunScene | null = null;
  #kept: KeptScales | null = null;

  /** Six canvases from below: ground, two for the computed path, two for the played one, the moment. */
  constructor([ground, a, b, c, d, moment]: readonly HTMLCanvasElement[]) {
    this.#ground = ground;
    this.#computed = new PathLayer(a, b);
    this.#played = new PathLayer(c, d);
    this.#moment = moment;
  }

  /** Pieces of line that the last refresh has drawn. */
  pieces = 0;

  /** Draws what the scene needs in one refresh of the screen. Returns whether the picture is complete. */
  draw(scene: RunScene): boolean {
    const last = this.#last;
    this.#last = scene;
    const same = (...keys: (keyof RunScene)[]) => last !== null && keys.every((k) => last[k] === scene[k]);
    // At rest a number that the path crosses is left out.
    const crossed = !scene.moving && !same("path", "moving", "trail", "former", "across", "upwards", "timed");
    if (crossed || !same("size", "ratio", "colours", "fontSize", "grid", "field", "covered") || !sameCamera(last!.camera, scene.camera)) this.#drawGround(scene);

    this.#computed.pieces = this.#played.pieces = this.pieces = 0;
    const deadline = performance.now() + SHARE;
    const complete = this.#drawPaths(scene, deadline);
    this.#computed.place(scene);
    this.#played.place(scene);
    this.#drawMoment(scene);
    this.pieces += this.#computed.pieces + this.#played.pieces;
    return complete;
  }

  /** The canvases that are seen, from below. */
  get layers(): readonly HTMLCanvasElement[] {
    return [this.#ground, this.#computed.seen, this.#played.seen];
  }

  #drawPaths(scene: RunScene, deadline: number): boolean {
    const { path, former, trail, timed, colours, upwards, across, dashedFrom, lineWidth } = scene;
    if (!path || (!trail && !former && !timed)) {
      this.#computed.clear();
      this.#played.clear();
      return true;
    }
    const look = (colour: (d: Drawn) => string, width: number): Look => {
      const lines = upwards.map((d) => ({ column: d.column, colour: colour(d) }));
      const dashed = former ? Infinity : dashedFrom;
      return { key: JSON.stringify([path.id, across, lines, width, dashed === Infinity ? "" : dashed, former]), path, across, lines, width, dashedFrom: dashed, dotted: former };
    };
    const complete = this.#computed.update(look(() => (former ? colours.ink3 : paleOf(colours.ink3, colours.paper)), former ? 2.3 : 1), scene, path.count, deadline);
    if (former) {
      this.#played.clear();
      return complete;
    }
    // Over the time nothing lies on itself, so the line keeps its strength. A path in the plane gets paler behind the point.
    const played = look((d) => (timed || scene.plain ? d.colour : paleOf(d.colour, colours.paper)), lineWidth);
    return this.#played.update(played, scene, Math.min(path.count, scene.at + 1), deadline) && complete;
  }

  /** The end of the played path, the point with its speed, and the names of several lines. */
  /** Rectangles of the numbers on the ground. */
  #numbers: readonly Covered[] = [];

  #drawMoment(scene: RunScene): void {
    const { path, former, size, ratio, camera, colours, upwards, across, timed, lineWidth } = scene;
    const canvas = this.#moment;
    fit(canvas, size, ratio);
    const g = context(canvas);
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, canvas.width, canvas.height);
    if (!path || former || scene.plain || path.count === 0) return;
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.lineJoin = g.lineCap = "round";
    const at = Math.min(scene.at, path.count - 1);
    const place = (column: number) => {
      const row = at * path.width;
      return [size.width / 2 + (path.rows[row + across] - camera.x) / camera.across, size.height / 2 - (path.rows[row + column] - camera.y) / camera.upwards] as const;
    };
    const isIn = (x: number, y: number) => x > -20 && y > -20 && x < size.width + 20 && y < size.height + 20;

    if (timed) {
      const [x] = place(upwards[0].column);
      g.fillStyle = mixed(colours.paper, colours.edge, 0.6);
      if (x >= 0 && x <= size.width) g.fillRect(x - 0.5, 0, 1, size.height);
    } else if (scene.trail) this.#drawTail(g, scene, path, at);

    const points = upwards.map((d) => ({ ...d, at: place(d.column) }));
    for (const { at: [x, y], colour } of points) {
      if (!isIn(x, y)) continue;
      if (scene.speed) {
        const { columns, time } = scene.speed;
        const [dx, dy] = columns.map((c) => path.rows[at * path.width + c] * time);
        g.strokeStyle = colour;
        g.lineWidth = lineWidth;
        arrow(g, x, y, x + dx / camera.across, y - dy / camera.upwards, 8);
        // A number below it can still be read.
        for (const n of this.#numbers) g.clearRect(n.left, n.top, n.width, n.height);
      }
      g.beginPath();
      g.arc(x, y, 6, 0, 2 * Math.PI);
      g.fillStyle = colour;
      g.strokeStyle = colours.paper;
      g.lineWidth = 4;
      g.stroke();
      g.fill();
    }
    if (points.length > 1) this.#drawNames(g, scene, points.filter((p) => isIn(...p.at)));
  }

  #drawTail(g: CanvasRenderingContext2D, scene: RunScene, path: Path, at: number): void {
    const { camera, size, colours, across, upwards: [{ column, colour }], dashedFrom } = scene;
    const pale = paleOf(colour, colours.paper);
    const from = Math.max(0, at - TAIL);
    const pen: Pen = { x: 0, y: 0, up: true, length: 0 };
    g.lineWidth = scene.lineWidth;
    for (let i = 0; i < SHADES; i++) {
      const [start, end] = [i, i + 1].map((k) => from + Math.round((k / SHADES) * (at + 1 - from)));
      if (end <= start) continue;
      const dashed = start >= dashedFrom;
      pen.length = this.#played.lengths[start] ?? 0;
      g.setLineDash(dashed ? DASH : []);
      g.lineCap = dashed ? "butt" : "round";
      g.lineDashOffset = pen.length;
      g.strokeStyle = mixed(pale, colour, (i + 1) / SHADES);
      line(g, path, [across, column], [start, end], camera, size, pen, null);
      this.pieces += end - start;
    }
    g.setLineDash([]);
    g.lineCap = "round";
  }

  #drawNames(g: CanvasRenderingContext2D, { size, colours, fontSize }: RunScene, points: { readonly name: string; readonly colour: string; readonly at: readonly [number, number] }[]): void {
    const high = 1.35 * fontSize;
    g.font = `${1.25 * fontSize}px "STIX Two Math", ${PLOT_FONT}`;
    g.textBaseline = "middle";
    g.strokeStyle = colours.paper;
    g.lineWidth = 4;
    let below = -Infinity;
    for (const { name, colour, at: [x, y] } of [...points].sort((a, b) => a.at[1] - b.at[1])) {
      const wide = g.measureText(name).width;
      const left = x + 12 + wide < size.width - 4 ? x + 12 : x - 12 - wide;
      // One below the other, where two lines meet.
      const middle = Math.max(y, below + high);
      below = middle;
      g.fillStyle = colour;
      g.strokeText(name, left, middle);
      g.fillText(name, left, middle);
    }
  }

  #drawGround(scene: RunScene): void {
    const { camera, size, ratio, colours, fontSize, field } = scene;
    fit(this.#ground, size, ratio);
    const g = context(this.#ground);
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.fillStyle = colours.paper;
    g.fillRect(0, 0, size.width, size.height);
    const view = viewOf(camera, size);
    const to = transform(view, size);
    g.font = `${fontSize}px ${PLOT_FONT}`;
    const free = without(scene.moving ? () => true : freeBeside(scene), scene.covered);
    const { axes: all, kept } = axesOfScales(view, size, fontSize, (text) => g.measureText(text).width, free, scene.moving ? this.#kept : null);
    this.#kept = kept;
    this.#numbers = scene.plain ? [] : boxesOf([...all.bottom, ...all.left], fontSize, (text) => g.measureText(text).width);
    const thin = Math.max(1, Math.round(ratio)) / ratio;
    const sharp = (v: number, w: number) => Math.round((v - w / 2) * ratio) / ratio;
    if (scene.grid) {
      g.fillStyle = colours.grid;
      for (const x of (scene.plain ?? all).gridX) g.fillRect(sharp(to.x(x), thin), 0, thin, size.height);
      for (const y of (scene.plain ?? all).gridY) g.fillRect(0, sharp(to.y(y), thin), size.width, thin);
    }
    if (field) {
      g.strokeStyle = mixed(colours.paper, colours.edge, 0.6);
      g.lineWidth = scene.plain ? 0.7 : 1;
      g.lineJoin = g.lineCap = "round";
      for (const [x0, y0, x1, y1] of arrowsOf(field, view, size, this.#numbers)) arrow(g, x0, y0, x1, y1, 4.5);
    }
    const axis = 1.25;
    g.fillStyle = colours.axis;
    g.fillRect(to.x(0) - axis / 2, 0, axis, size.height);
    g.fillRect(0, to.y(0) - axis / 2, size.width, axis);
    if (scene.plain) return;
    const thick = (n: AxisNumber) => (n.inside ? 0.7 : axis);
    for (const n of [...all.bottom, ...all.without!.bottom]) g.fillRect(n.tick - thick(n) / 2, n.far ? 0 : size.height - n.length, thick(n), n.length);
    for (const n of [...all.left, ...all.without!.left]) g.fillRect(n.far ? size.width - n.length : 0, n.tick - thick(n) / 2, n.length, thick(n));
    g.textBaseline = "middle";
    g.lineWidth = 3 * unitOf(fontSize);
    g.lineJoin = "round";
    g.strokeStyle = colours.paper;
    g.fillStyle = colours.ink2;
    for (const { text, x, y, anchor } of [...all.bottom, ...all.left]) {
      g.textAlign = anchor === "middle" ? "center" : anchor;
      g.strokeText(text, x, y);
      g.fillText(text, x, y);
    }
  }
}

/** Pixels of the picture in which places are looked for, in units of the page. */
const FIELD = Occupancy.FIELD;
/** Steps in which a line goes through these fields. */
const STEP = 3;

/** Where no path lies. Asked at rest only, because every row is looked at. */
export function freeBeside({ path, trail, former, timed, across, upwards, camera, size }: Pick<RunScene, "path" | "trail" | "former" | "timed" | "across" | "upwards" | "camera" | "size">): Free {
  if (!path || (!trail && !former && !timed)) return () => true;
  const [wide, high] = [Math.ceil(size.width / FIELD), Math.ceil(size.height / FIELD)];
  const mask = new Uint8Array(wide * high);
  const put = (x: number, y: number) => {
    if (x >= 0 && y >= 0 && x < size.width && y < size.height) mask[Math.floor(y / FIELD) * wide + Math.floor(x / FIELD)] = 1;
  };
  const [left, top] = [size.width / 2 - camera.x / camera.across, size.height / 2 + camera.y / camera.upwards];
  for (const { column } of upwards) {
    let [px, py] = [Number.NaN, Number.NaN];
    for (let r = 0; r < path.count; r++) {
      const x = left + path.rows[r * path.width + across] / camera.across;
      const y = top - path.rows[r * path.width + column] / camera.upwards;
      // A line between two places far outside can still cross the picture; most do not.
      const beside = Math.max(x, px) < 0 || Math.max(y, py) < 0 || Math.min(x, px) > size.width || Math.min(y, py) > size.height;
      const part = beside || !Number.isFinite(x + y + px + py) ? null : clipped(px, py, x, y);
      if (part) {
        const [x0, y0, x1, y1] = part;
        const steps = Math.max(1, Math.ceil(Math.hypot(x1 - x0, y1 - y0) / STEP));
        for (let i = 0; i <= steps; i++) put(x0 + ((x1 - x0) * i) / steps, y0 + ((y1 - y0) * i) / steps);
      } else if (!beside) put(x, y);
      [px, py] = [x, y];
    }
  }
  const occupancy = new Occupancy(mask, { width: wide, height: high }, 1 / FIELD);
  return occupancy.free.bind(occupancy);
}

/** The places that the numbers of the axes take, with a small distance. */
const boxesOf = (numbers: readonly AxisNumber[], fontSize: number, measure: (text: string) => number): Covered[] =>
  numbers.map(({ text, x, y, anchor }) => {
    const wide = measure(text);
    const left = anchor === "middle" ? x - wide / 2 : anchor === "end" ? x - wide : x;
    return { left: left - 3, top: y - 0.62 * fontSize, width: wide + 6, height: 1.24 * fontSize };
  });

/** The arrows of a field in units of the page, all of one length; only their direction is a result. None meets a name in `covered`. */
export function* arrowsOf({ view: from, columns, rows, arrows }: Field, view: View, size: Size, covered: readonly Covered[] = []): Generator<[number, number, number, number]> {
  const to = transform(view, size);
  const [wide, high] = [(from.xMax - from.xMin) / columns, (from.yMax - from.yMin) / rows];
  const [across, upwards] = [size.width / (view.xMax - view.xMin), size.height / (view.yMax - view.yMin)];
  const half = Math.min(9, 0.3 * wide * across, 0.3 * high * upwards);
  for (let k = 0; k < columns * rows; k++) {
    const [dx, dy] = [arrows[2 * k] * across, -arrows[2 * k + 1] * upwards];
    const length = Math.hypot(dx, dy);
    if (!(length > 0) || !Number.isFinite(length)) continue;
    const x = to.x(from.xMin + ((k % columns) + 0.5) * wide);
    const y = to.y(from.yMin + (Math.floor(k / columns) + 0.5) * high);
    if (x < -half || y < -half || x > size.width + half || y > size.height + half) continue;
    if (!without(() => true, covered)(x - half, y - half, x + half, y + half)) continue;
    const [ux, uy] = [(half * dx) / length, (half * dy) / length];
    yield [x - ux, y - uy, x + ux, y + uy];
  }
}

/** The three points of the head of an arrow. Null if the arrow is too short to have a direction. */
export function headOf(x0: number, y0: number, x1: number, y1: number, size: number): readonly [number, number][] | null {
  const length = Math.hypot(x1 - x0, y1 - y0);
  if (!(length > 3)) return null;
  const reach = Math.min(size, 0.6 * length);
  const [ux, uy] = [((x1 - x0) / length) * reach, ((y1 - y0) / length) * reach];
  return [[x1 - ux - 0.5 * uy, y1 - uy + 0.5 * ux], [x1, y1], [x1 - ux + 0.5 * uy, y1 - uy - 0.5 * ux]];
}

function arrow(g: CanvasRenderingContext2D, x0: number, y0: number, x1: number, y1: number, size: number): void {
  const head = headOf(x0, y0, x1, y1, size);
  if (!head) return;
  g.beginPath();
  g.moveTo(x0, y0);
  g.lineTo(x1, y1);
  g.moveTo(...head[0]);
  g.lineTo(...head[1]);
  g.lineTo(...head[2]);
  g.stroke();
}
