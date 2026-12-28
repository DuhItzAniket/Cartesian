import type { Colours } from "../appearance/palettes.ts";
import { curveNames, textOn } from "../appearance/palettes.ts";
import type { PlotResult, View } from "../engine/types.ts";
import { axes, signs, tags, transform, type Free, type Tag } from "./annotations.ts";
import { dots, fillTiles, mark, Occupancy, paintCurves, type Stroke } from "./raster.ts";
import { viewOf, type Camera, type Size } from "./view.ts";

/** One equation in the picture. Everything about its curve comes from `result`. */
export interface Curve {
  readonly number: number;
  /** 1 to 6, the colour of the palette. */
  readonly colour: number;
  /** Width of the line in units of the page. */
  readonly width: number;
  readonly result: PlotResult;
  /** The result belongs to a former equation: dotted, in the colour of hints. */
  readonly stale: boolean;
}

export interface Scene {
  readonly camera: Camera;
  readonly size: Size;
  /** Pixels of the canvas per unit of the page. */
  readonly ratio: number;
  readonly curves: readonly Curve[];
  /** Number of the curve that lies on top where the widened lines meet. */
  readonly front: number | null;
  /** The result whose empty tiles are shown. */
  readonly tiles: PlotResult | null;
  readonly grid: boolean;
  readonly numbers: boolean;
  readonly tagged: boolean;
  readonly colours: Colours;
  readonly fontSize: number;
  /** A tile or cell with a frame. */
  readonly frame?: View | null;
  /** Line from the frame to the box with its bounds, in units of the page. */
  readonly leader?: { readonly x: number; readonly from: number; readonly to: number } | null;
  /** Cell on a curve with lines to the borders of the plot. */
  readonly cross?: View | null;
  /** Rectangles of the page that lie over the plot, where no number is put. */
  readonly covered?: readonly { readonly left: number; readonly top: number; readonly width: number; readonly height: number }[];
}

export const PLOT_FONT = '"Source Sans 3", sans-serif';
/** Bit of the mask for curves that are out of date. The six others belong to the equations. */
const STALE = 128;
/** Tiles smaller than this get no border, else the borders would hide the tints. */
const LEAST_BORDER = 6;

/** Draws a scene. The marked cells come last, so that nothing in the picture covers them. */
export class Painter {
  readonly #canvas: HTMLCanvasElement;
  readonly #layer = document.createElement("canvas");
  #image: ImageData | null = null;
  #mask = new Uint8Array(0);

  constructor(canvas: HTMLCanvasElement) {
    this.#canvas = canvas;
  }

  /** Returns where no curve lies, whatever covers the plot, and the places of the numbers. */
  draw(scene: Scene): { free: Free; tags: Tag[] } {
    const { camera, size, ratio, colours, curves } = scene;
    const width = Math.max(1, Math.round(size.width * ratio));
    const height = Math.max(1, Math.round(size.height * ratio));
    const pixels = this.#resize(width, height);
    const g = this.#canvas.getContext("2d")!;
    const layer = this.#layer.getContext("2d")!;
    const view = viewOf(camera, size);
    // What the pixels show, for the test that compares them with the table of cells.
    this.#canvas.dataset.view = JSON.stringify(view);
    const whole = { width, height };
    const to = transform(view, whole);

    const mask = this.#mask.fill(0);
    curves.forEach((c, i) => mark(mask, whole, c.result, view, c.stale ? STALE : 1 << i));
    const occupancy = new Occupancy(mask, whole, ratio);
    // Former curves keep numbers and boxes away, but are no part of the result.
    if (curves.some((c) => c.stale)) for (let p = 0; p < mask.length; p++) mask[p] &= ~STALE;
    const free: Free = (left, top, right, bottom) =>
      occupancy.free(left, top, right, bottom) &&
      !scene.covered?.some((c) => left < c.left + c.width && right > c.left && top < c.top + c.height && bottom > c.top);

    // Whatever has no result, be it a part or all of the view, looks different from a view without a curve.
    const current = curves.filter((c) => !c.stale).map((c) => c.result);
    if (curves.length > 0) pixels.fill(packColour(colours.sunk));
    else pixels.fill(packColour(colours.paper));
    for (const { settings } of current) {
      const { xMin, xMax, yMin, yMax } = settings.view;
      const [left, right] = [to.x(xMin), to.x(xMax)].map((v) => Math.min(width, Math.max(0, Math.round(v))));
      const [top, bottom] = [to.y(yMax), to.y(yMin)].map((v) => Math.min(height, Math.max(0, Math.round(v))));
      const paper = packColour(colours.paper);
      for (let y = top; y < bottom && left < right; y++) pixels.fill(paper, y * width + left, y * width + right);
    }
    if (scene.tiles) fillTiles(pixels, whole, scene.tiles, view, packColour(colours.pos), packColour(colours.neg));
    g.putImageData(this.#image!, 0, 0);

    if (scene.tiles) this.#borders(g, scene.tiles, view, whole, ratio, colours);
    this.#lines(g, scene, view, whole, free);
    this.#marks(g, scene, view, whole);

    if (scene.tiles) {
      g.fillStyle = colours.enclosed;
      g.font = `${1.12 * scene.fontSize * ratio}px ${PLOT_FONT}`;
      g.textAlign = "center";
      g.textBaseline = "middle";
      for (const s of signs(scene.tiles, view, size, free, scene.numbers)) g.fillText(s.positive ? "+" : "\u2212", s.x * ratio, s.y * ratio);
    }
    for (const c of curves) {
      if (!c.stale) continue;
      g.fillStyle = colours.ink3;
      for (const [x, y] of dots(whole, c.result, view, 5.5 * ratio)) {
        g.beginPath();
        g.arc(x, y, 1.15 * ratio, 0, 2 * Math.PI);
        g.fill();
      }
    }
    const numbered = curves.filter((c) => !c.stale && c.result.markedCells > 0);
    const scale = scene.fontSize / 13;
    const places = scene.tagged ? tags(numbered, view, size, free, scale) : [];
    for (const { number, x, y } of places) {
      const ground = colours[curveNames[curves.find((c) => c.number === number)!.colour - 1]];
      g.beginPath();
      g.arc(x * ratio, y * ratio, 10 * scale * ratio, 0, 2 * Math.PI);
      g.fillStyle = ground;
      g.fill();
      g.fillStyle = textOn(ground, colours);
      g.font = `600 ${scene.fontSize * ratio}px ${PLOT_FONT}`;
      g.textAlign = "center";
      g.textBaseline = "middle";
      g.fillText(String(number), x * ratio, (y + 0.5 * scale) * ratio);
    }

    if (current.some((r) => r.markedCells > 0)) {
      pixels.fill(0);
      const strokes = curves.map((c): Stroke | null =>
        c.stale ? null : { colour: packColour(colours[curveNames[c.colour - 1]]), width: c.width * ratio },
      );
      const order = curves.map((_, i) => i).sort((a, b) => Number(curves[a].number === scene.front) - Number(curves[b].number === scene.front));
      paintCurves(pixels, mask, whole, strokes, order, Math.max(2, Math.round(3 * ratio)));
      layer.putImageData(this.#image!, 0, 0);
      g.drawImage(this.#layer, 0, 0);
    }
    return { free: occupancy.free.bind(occupancy), tags: places };
  }

  #resize(width: number, height: number): Uint32Array {
    for (const canvas of [this.#canvas, this.#layer]) {
      if (canvas.width !== width) canvas.width = width;
      if (canvas.height !== height) canvas.height = height;
    }
    if (this.#image?.width !== width || this.#image.height !== height) {
      this.#image = new ImageData(width, height);
      this.#mask = new Uint8Array(width * height);
    }
    return new Uint32Array(this.#image.data.buffer);
  }

  #borders(g: CanvasRenderingContext2D, result: PlotResult, view: View, size: Size, ratio: number, colours: Colours): void {
    g.beginPath();
    for (const [x, y, w, h] of largeTiles(result, view, size, LEAST_BORDER * ratio)) g.rect(x, y, w, h);
    g.strokeStyle = colours.tile;
    g.lineWidth = Math.max(0.6 * ratio, 0.6);
    g.stroke();
  }

  #lines(g: CanvasRenderingContext2D, scene: Scene, view: View, size: Size, free: Free): void {
    const { ratio, colours, fontSize } = scene;
    const to = transform(view, size);
    g.font = `${fontSize}px ${PLOT_FONT}`;
    const all = axes(view, scene.size, fontSize, (text) => g.measureText(text).width, free);
    const line = Math.max(1, Math.round(ratio));
    if (scene.grid) {
      g.fillStyle = scene.tiles ? colours.tile : colours.grid;
      for (const x of all.gridX) g.fillRect(Math.round(to.x(x) - line / 2), 0, line, size.height);
      for (const y of all.gridY) g.fillRect(0, Math.round(to.y(y) - line / 2), size.width, line);
    }
    g.fillStyle = colours.axis;
    const axis = Math.max(1, 1.25 * ratio);
    g.fillRect(to.x(0) - axis / 2, 0, axis, size.height);
    g.fillRect(0, to.y(0) - axis / 2, size.width, axis);
    if (!scene.numbers) return;
    g.font = `${fontSize * ratio}px ${PLOT_FONT}`;
    g.textBaseline = "middle";
    // A border of paper keeps the numbers readable on tiles and grid.
    g.lineWidth = 3 * ratio;
    g.lineJoin = "round";
    g.strokeStyle = colours.paper;
    for (const { tick } of all.bottom) {
      g.fillStyle = colours.axis;
      g.fillRect(tick * ratio - axis / 2, size.height - 6 * ratio, axis, 6 * ratio);
    }
    for (const { tick } of all.left) g.fillRect(0, tick * ratio - axis / 2, 6 * ratio, axis);
    g.fillStyle = colours.ink2;
    for (const { text, x, y, anchor } of [...all.bottom, ...all.left]) {
      g.textAlign = anchor === "middle" ? "center" : anchor;
      g.strokeText(text, x * ratio, y * ratio);
      g.fillText(text, x * ratio, y * ratio);
    }
  }

  /** The frame of a chosen tile and the lines of the traced cell. Both lie under the curves. */
  #marks(g: CanvasRenderingContext2D, scene: Scene, view: View, size: Size): void {
    const { ratio, colours } = scene;
    const to = transform(view, size);
    g.strokeStyle = colours.ink;
    if (scene.frame) {
      const { xMin, xMax, yMin, yMax } = scene.frame;
      g.lineWidth = 2 * ratio;
      const [x, y] = [to.x(xMin) + ratio, to.y(yMax) + ratio];
      g.strokeRect(x, y, Math.max(ratio, to.x(xMax) - x - ratio), Math.max(ratio, to.y(yMin) - y - ratio));
    }
    if (scene.leader) {
      const { x, from, to: end } = scene.leader;
      g.fillStyle = colours.ink;
      g.fillRect((x - 0.6) * ratio, from * ratio, 1.25 * ratio, (end - from) * ratio);
    }
    if (scene.cross) {
      const { xMin, xMax, yMin, yMax } = scene.cross;
      const [x, y] = [to.x((xMin + xMax) / 2), to.y((yMin + yMax) / 2)];
      g.lineWidth = Math.max(1, ratio);
      g.beginPath();
      g.moveTo(x, 0);
      g.lineTo(x, size.height);
      g.moveTo(0, y);
      g.lineTo(size.width, y);
      g.stroke();
      g.lineWidth = 2 * ratio;
      g.beginPath();
      g.arc(x, y, 9 * ratio, 0, 2 * Math.PI);
      g.stroke();
    }
  }
}

/** Tiles in the view of at least `least` pixels: left, top, width, height, and whether F is positive. */
export function* largeTiles(
  result: PlotResult,
  view: View,
  size: Size,
  least: number,
): Generator<[number, number, number, number, boolean]> {
  const to = transform(view, size);
  const { view: from } = result.settings;
  const [w, h] = [from.xMax - from.xMin, from.yMax - from.yMin];
  const { tiles } = result;
  const scale = size.width / (view.xMax - view.xMin);
  for (let i = 0; i < tiles.length; i += 3) {
    const n = 2 ** (tiles[i + 2] & 255);
    const wide = (w / n) * scale;
    if (wide < least) continue;
    const x = to.x(from.xMin + (tiles[i] / n) * w);
    const y = to.y(from.yMin + ((tiles[i + 1] + 1) / n) * h);
    const tall = to.y(from.yMin + (tiles[i + 1] / n) * h) - y;
    if (x > size.width || y > size.height || x + wide < 0 || y + tall < 0) continue;
    yield [x, y, wide, tall, tiles[i + 2] >> 8 === 1];
  }
}

/** `#rrggbb` as one opaque pixel in the byte order of image data on a little-endian machine. */
export function packColour(hex: string): number {
  const match = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  if (!match) throw new Error(`Colour ${hex} is not of the form #rrggbb.`);
  const [red, green, blue] = match.slice(1).map((part) => Number.parseInt(part, 16));
  return ((0xff << 24) | (blue << 16) | (green << 8) | red) >>> 0;
}
