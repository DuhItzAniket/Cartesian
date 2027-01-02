// Draws the picture of the data on a canvas.
import { curveNames, type Colours } from "../appearance/palettes.ts";
import { italics } from "../formula/letters.ts";
import { transform, type Free } from "../plot/annotations.ts";
import { packColour, PLOT_FONT } from "../plot/draw.ts";
import { dots, mark, Occupancy, paintCurves } from "../plot/raster.ts";
import type { Size } from "../plot/view.ts";
import { marksOf, pointsOf, type Chart, type KeptTexts, type LawCurve, type Mark, type Measure } from "./marks.ts";

export const MATH_FONT = '"STIX Two Math", math, serif';
/** Share of the strength of the curve where there are no points. */
export const PALE = 0.4;

const fontOf = (size: number, math: boolean) => `${size}px ${math ? MATH_FONT : PLOT_FONT}`;
let ruler: CanvasRenderingContext2D | null = null;
export const measure: Measure = (text, size, math) => {
  ruler ??= document.createElement("canvas").getContext("2d")!;
  ruler.font = fontOf(size, math);
  return ruler.measureText(math ? italics(text) : text).width;
};

const context = (canvas: HTMLCanvasElement) => canvas.getContext("2d")!;
const sized = (canvas: HTMLCanvasElement, width: number, height: number) => {
  if (canvas.width !== width) canvas.width = width;
  if (canvas.height !== height) canvas.height = height;
};

/** The pixels of a curve, and where there are none. They are made anew only if something about the curve is another one. */
interface Layer {
  readonly curve: LawCurve;
  readonly view: Chart["view"];
  readonly width: number;
  readonly height: number;
  readonly ratio: number;
  readonly finer: number;
  readonly colour: string;
  readonly free: Free;
}

export class DataPainter {
  readonly #canvas: HTMLCanvasElement;
  readonly #curve = document.createElement("canvas");
  #image: ImageData | null = null;
  #mask = new Uint8Array(0);
  #layer: Layer | null = null;
  #kept: KeptTexts | null = null;

  constructor(canvas: HTMLCanvasElement) {
    this.#canvas = canvas;
  }

  /** `ratio`: pixels of the canvas per unit of the page. */
  draw(chart: Chart, colours: Colours, ratio: number): void {
    const { size, strip } = chart;
    const whole = { width: Math.max(1, Math.round(size.width * ratio)), height: Math.max(1, Math.round(size.height * ratio)) };
    const below = strip > 0 && chart.residuals ? Math.round(strip * ratio) : 0;
    sized(this.#canvas, whole.width, whole.height + below);
    const g = context(this.#canvas);
    const layer = chart.curve && this.#made(chart, chart.curve, whole, ratio, colours);
    const marks = marksOf(chart, measure, layer?.free, this.#kept);
    this.#kept = marks.kept;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.fillStyle = colours.paper;
    g.fillRect(0, 0, whole.width, whole.height + below);
    g.save();
    g.beginPath();
    g.rect(0, 0, whole.width, whole.height);
    g.clip();
    for (const m of marks.picture) put(g, m, colours, ratio);
    if (chart.curve) this.#put(g, chart, chart.curve, whole, ratio, colours);
    for (const m of marks.points) put(g, m, colours, ratio);
    g.restore();
    if (below > 0) {
      g.save();
      g.translate(0, whole.height);
      g.beginPath();
      g.rect(0, 0, whole.width, below);
      g.clip();
      g.fillStyle = colours.line;
      g.fillRect(0, 0, whole.width, Math.max(1, Math.round(ratio)));
      for (const m of marks.strip) put(g, m, colours, ratio);
      g.restore();
    }
  }

  #made(chart: Chart, curve: LawCurve, whole: Size, ratio: number, colours: Colours): Layer {
    const { view, finer = 1 } = chart;
    const fine = { width: whole.width * finer, height: whole.height * finer };
    const colour = colours[curveNames[curve.colour - 1]];
    const old = this.#layer;
    const same = (a: LawCurve, b: LawCurve) => a.result === b.result && a.width === b.width && a.former === b.former;
    if (old && same(old.curve, curve) && old.view === view && old.width === whole.width && old.height === whole.height && old.ratio === ratio && old.finer === finer && old.colour === colour) return old;
    if (this.#image?.width !== fine.width || this.#image.height !== fine.height) {
      this.#image = new ImageData(fine.width, fine.height);
      this.#mask = new Uint8Array(fine.width * fine.height);
    }
    const mask = this.#mask.fill(0);
    mark(mask, fine, curve.result, view, 1);
    const occupancy = new Occupancy(mask, fine, ratio * finer);
    if (!curve.former) {
      const pixels = new Uint32Array(this.#image.data.buffer).fill(0);
      // As in the plane: cells in which the formula may have no value stay as thin as they are, so that a pole differs from a curve.
      let wide = mask;
      if (curve.result.uncertainCells > 0) mark((wide = new Uint8Array(mask.length)), fine, curve.result, view, 1, true);
      paintCurves(pixels, mask, fine, [{ colour: packColour(colour), width: curve.width * ratio * finer }], [0], 1, wide);
      sized(this.#curve, fine.width, fine.height);
      context(this.#curve).putImageData(this.#image, 0, 0);
    }
    return (this.#layer = { curve, view, ...whole, ratio, finer, colour, free: occupancy.free.bind(occupancy) });
  }

  #put(g: CanvasRenderingContext2D, { view, finer = 1 }: Chart, curve: LawCurve, whole: Size, ratio: number, colours: Colours): void {
    const to = transform(view, whole);
    const clip = (x: number) => Math.min(whole.width, Math.max(0, Math.round(to.x(x))));
    const [from, end] = [clip(curve.from), clip(curve.to)];
    const centres = curve.former ? dots(whole, curve.result, view, 5.5 * ratio) : [];
    for (const [left, right, alpha] of [[0, from, PALE], [from, end, 1], [end, whole.width, PALE]] as const) {
      if (right <= left) continue;
      g.globalAlpha = curve.former ? 1 : alpha;
      if (!curve.former) g.drawImage(this.#curve, left * finer, 0, (right - left) * finer, whole.height * finer, left, 0, right - left, whole.height);
      else {
        g.fillStyle = colours.ink3;
        for (const [x, y] of centres) {
          if (x < left || x >= right) continue;
          g.beginPath();
          g.arc(x, y, 1.15 * ratio, 0, 2 * Math.PI);
          g.fill();
        }
      }
    }
    g.globalAlpha = 1;
  }
}

/** The points on a canvas that shows something else as well, such as the plane. Below the curves, so that none is covered. */
export function drawPoints(g: CanvasRenderingContext2D, points: Parameters<typeof pointsOf>[0], colours: Colours, ratio: number): void {
  for (const m of pointsOf(points).marks) put(g, m, colours, ratio);
}

function put(g: CanvasRenderingContext2D, m: Mark, colours: Colours, ratio: number): void {
  if (m.kind === "line") {
    const width = Math.max(1, m.width * ratio);
    g.fillStyle = colours[m.colour];
    // Upright and level lines lie on whole pixels.
    const [x1, y1, x2, y2] = [m.x1, m.y1, m.x2, m.y2].map((v) => v * ratio);
    if (x1 === x2) g.fillRect(Math.round(x1 - width / 2), Math.min(y1, y2), width, Math.abs(y2 - y1));
    else g.fillRect(Math.min(x1, x2), Math.round(y1 - width / 2), Math.abs(x2 - x1), width);
  } else if (m.kind === "ring") {
    g.beginPath();
    g.arc(m.x * ratio, m.y * ratio, m.r * ratio, 0, 2 * Math.PI);
    if (m.fill) {
      g.fillStyle = colours[m.fill];
      g.fill();
    }
    if (m.width > 0) {
      g.strokeStyle = colours[m.colour];
      g.lineWidth = m.width * ratio;
      g.stroke();
    }
  } else {
    const text = m.math ? italics(m.text) : m.text;
    g.font = fontOf(m.size * ratio, m.math);
    g.textAlign = m.anchor === "start" ? "left" : m.anchor === "end" ? "right" : "center";
    g.textBaseline = "alphabetic";
    // The middle of the small letters stands at the place, in both fonts.
    const y = (m.y + 0.34 * m.size) * ratio;
    g.lineWidth = (m.size / 5) * ratio;
    g.lineJoin = "round";
    g.strokeStyle = colours.paper;
    g.strokeText(text, m.x * ratio, y);
    g.fillStyle = colours[m.colour];
    g.fillText(text, m.x * ratio, y);
  }
}
