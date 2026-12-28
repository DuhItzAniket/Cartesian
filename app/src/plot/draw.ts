import type { PlotResult } from "../engine/types.ts";
import { rasterise } from "./raster.ts";
import { gridLines, gridStep, label, viewOf, type Camera, type Size } from "./view.ts";

export interface Colours {
  readonly paper: string;
  readonly pending: string;
  readonly grid: string;
  readonly axis: string;
  readonly text: string;
  readonly curve: string;
}

export function readColours(element: Element): Colours {
  const style = getComputedStyle(element);
  const read = (name: string) => style.getPropertyValue(`--${name}`).trim();
  return {
    paper: read("paper"),
    pending: read("pending"),
    grid: read("grid"),
    axis: read("axis"),
    text: read("ink-2"),
    curve: read("curve"),
  };
}

/** Draws the grid, the axes and the marked cells. Everything about the curve comes from `result`. */
export class Painter {
  readonly #canvas: HTMLCanvasElement;
  readonly #layer = document.createElement("canvas");

  constructor(canvas: HTMLCanvasElement) {
    this.#canvas = canvas;
  }

  draw(camera: Camera, size: Size, result: PlotResult | null, colours: Colours, ratio: number): void {
    const width = Math.max(1, Math.round(size.width * ratio));
    const height = Math.max(1, Math.round(size.height * ratio));
    for (const canvas of [this.#canvas, this.#layer]) {
      if (canvas.width !== width) canvas.width = width;
      if (canvas.height !== height) canvas.height = height;
    }
    const g = this.#canvas.getContext("2d")!;
    const view = viewOf(camera, size);
    const toX = (x: number) => ((x - view.xMin) / (view.xMax - view.xMin)) * width;
    const toY = (y: number) => ((view.yMax - y) / (view.yMax - view.yMin)) * height;

    // Parts of the view without a result yet look different from parts without a curve.
    g.fillStyle = result ? colours.pending : colours.paper;
    g.fillRect(0, 0, width, height);
    if (result) {
      const { xMin, xMax, yMin, yMax } = result.settings.view;
      g.fillStyle = colours.paper;
      g.fillRect(toX(xMin), toY(yMax), toX(xMax) - toX(xMin), toY(yMin) - toY(yMax));
    }

    const step = gridStep(camera.unitsPerPixel, 72);
    const xs = gridLines(view.xMin, view.xMax, step);
    const ys = gridLines(view.yMin, view.yMax, step);
    const isAxis = (v: number) => Math.abs(v) < step / 2;
    const line = Math.max(1, Math.round(ratio));
    for (const axis of [false, true]) {
      g.fillStyle = axis ? colours.axis : colours.grid;
      for (const x of xs) if (isAxis(x) === axis) g.fillRect(Math.round(toX(x) - line / 2), 0, line, height);
      for (const y of ys) if (isAxis(y) === axis) g.fillRect(0, Math.round(toY(y) - line / 2), width, line);
    }

    // A border of paper keeps the numbers readable on the grid.
    g.font = `${12 * ratio}px system-ui, sans-serif`;
    g.lineWidth = 4 * ratio;
    g.lineJoin = "round";
    g.strokeStyle = colours.paper;
    g.fillStyle = colours.text;
    const write = (text: string, x: number, y: number) => {
      g.strokeText(text, x, y);
      g.fillText(text, x, y);
    };
    const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
    g.textAlign = "center";
    g.textBaseline = "top";
    const numbersY = clamp(toY(0) + 5 * ratio, 4 * ratio, height - 18 * ratio);
    for (const x of xs) {
      const at = toX(x);
      if (!isAxis(x) && at > 20 * ratio && at < width - 20 * ratio) write(label(x, step), at, numbersY);
    }
    g.textBaseline = "middle";
    const left = toX(0) < 60 * ratio;
    g.textAlign = left ? "left" : "right";
    const numbersX = left ? clamp(toX(0) + 6 * ratio, 6 * ratio, width) : clamp(toX(0) - 6 * ratio, 0, width - 6 * ratio);
    for (const y of ys) {
      const at = toY(y);
      if (!isAxis(y) && at > 12 * ratio && at < height - 12 * ratio) write(label(y, step), numbersX, at);
    }

    // The marked cells come last, so that nothing drawn here covers them.
    if (result && result.markedCells > 0) {
      const layer = this.#layer.getContext("2d")!;
      const image = layer.createImageData(width, height);
      rasterise(new Uint32Array(image.data.buffer), { width, height }, result, view, packColour(colours.curve));
      layer.putImageData(image, 0, 0);
      g.drawImage(this.#layer, 0, 0);
    }
  }
}

/**
 * `#rrggbb` or `#rgb` (the build shortens colours) as one opaque pixel in the byte order of image
 * data on a little-endian machine.
 */
export function packColour(hex: string): number {
  const digits = hex.length === 4 ? hex.replace(/[^#]/g, "$&$&") : hex;
  const match = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(digits);
  if (!match) throw new Error(`Colour ${hex} is not of the form #rrggbb.`);
  const [red, green, blue] = match.slice(1).map((part) => Number.parseInt(part, 16));
  return ((0xff << 24) | (blue << 16) | (green << 8) | red) >>> 0;
}
