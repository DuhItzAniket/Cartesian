import type { Colours } from "../appearance/palettes.ts";
import { curveNames, textOn } from "../appearance/palettes.ts";
import { signOf, type PlotResult, type View } from "../engine/types.ts";
import { axes, hasScale, placesOf, screenAxes, signs, tags, transform, unitOf, without, type AxisNumber, type Covered, type Free, type KeptAxes, type Tag } from "./annotations.ts";
import { dots, fillTiles, mark, Occupancy, paintCurves, type Stroke, type Tints } from "./raster.ts";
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

/** Something else in the plane, such as points of data. It lies below the curves, so that it covers no marked cell. */
export interface Underlay {
  draw(g: CanvasRenderingContext2D, view: View, size: Size, ratio: number, colours: Colours): void;
  /** The same for a figure, as elements. */
  svg(view: View, size: Size, colours: Colours): readonly string[];
  /** Where no number of an axis is put. */
  places(view: View, size: Size): readonly Covered[];
}

export interface Scene {
  readonly camera: Camera;
  readonly size: Size;
  /** Pixels of the canvas per unit of the page. */
  readonly ratio: number;
  /**
   * The curves are drawn this many times finer than the canvas in both directions, and every pixel takes the mean. So a line
   * has no steps on a screen with one pixel per unit, and no cell is left out: a pixel that holds a part of one has a part
   * of its colour.
   */
  readonly finer?: number;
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
  /** The numbers of the axes are those of the screen, see `screenAxes`; without it they are those of a figure. */
  readonly live?: "rest" | "moving";
  /**
   * A result is being computed and none is there yet: the ground has squares. A text that cannot be read, or a plot that was
   * stopped, leaves it plain, because nothing is on its way.
   */
  readonly waiting?: boolean;
  /** Nothing is asked beyond the results, as beside a section that ends with its box: the ground there has the colour of an empty place. */
  readonly bounded?: boolean;
  /** A tile or cell with a frame. */
  readonly frame?: View | null;
  /** Line from the frame to the box with its bounds, in units of the page. */
  readonly leader?: { readonly x: number; readonly from: number; readonly to: number } | null;
  /** Cell on a curve with lines to the borders of the plot. */
  readonly cross?: View | null;
  /** Rectangles of the page that lie over the plot, where no number is put. */
  readonly covered?: readonly Covered[];
  readonly below?: Underlay | null;
}

export const PLOT_FONT = '"Source Sans 3", sans-serif';
/** Bit of the mask for curves that are out of date. The six others belong to the equations. */
const STALE = 128;
/** Tiles smaller than this get no border, else the borders would hide the tints. */
const LEAST_BORDER = 6;

/** Strength of these borders. The tint is the statement; the border only shows how it was found. */
export const TILE_BORDER = 0.4;
/** Side of the squares where there is no result yet, in units of the page. */
const PENDING = 12;

/** Distance of the lines on tiles without a value, in units of the page. */
export const HATCH = 9;

const context = (canvas: HTMLCanvasElement) => canvas.getContext("2d")!;

/**
 * Draws a scene in layers: ground with tiles, then grid, axes and numbers, then signs and the numbers of the
 * curves, then the marked cells. The marked cells come last, so that nothing in the picture covers them.
 *
 * Making the layers takes time, putting them together does not. While the view moves, `move` puts the
 * finished layers in their new place and draws only grid, axes and numbers again. While a value changes, every picture
 * needs new layers. `begin` makes them in parts, so that a slow device can show other things in between. The former
 * picture stays on the canvas until the new one is complete.
 */
export class Painter {
  readonly #canvas: HTMLCanvasElement;
  readonly #ground = document.createElement("canvas");
  readonly #notes = document.createElement("canvas");
  readonly #curves = document.createElement("canvas");
  #image: ImageData | null = null;
  /** For the curves, if they are finer than the ground. */
  #fine: ImageData | null = null;
  #mask = new Uint8Array(0);
  #wide = new Uint8Array(0);
  #made: { camera: Camera; size: Size; free: Free; solid: string } | null = null;
  /** Signs and numbers of the curves in the layer of the annotations. */
  #noted: readonly Covered[] = [];
  /** Both axes have numbers, or none are wanted. If not, the picture does not say which part of the plane it shows. */
  scaled = true;
  /** The numbers of the axes at the last moment of rest. */
  #kept: KeptAxes | null = null;
  /** Layers that are being made in parts. */
  #open: Generator<void, void> | null = null;

  constructor(canvas: HTMLCanvasElement) {
    this.#canvas = canvas;
  }

  /** Returns where no curve lies, whatever covers the plot, and the places of the numbers. */
  draw(scene: Scene): { free: Free; tags: Tag[] } {
    this.#open = null;
    for (const _ of this.#make(scene));
    return this.annotate(scene);
  }

  /** As `draw`, in parts of a few milliseconds: every call of `next` does one, and the last one returns the result. */
  *begin(scene: Scene): Generator<void, { free: Free; tags: Tag[] }> {
    const own = (this.#open = this.#make(scene));
    while (this.#open === own && !own.next().done) yield;
    // Something else was drawn meanwhile, so the layers are no longer those of this scene.
    if (this.#open !== own) return this.draw(scene);
    this.#open = null;
    const tags = this.#annotations(scene);
    yield;
    this.#canvas.dataset.view = JSON.stringify(viewOf(scene.camera, scene.size));
    return { free: this.#compose(scene), tags };
  }

  /** As `draw`, for a scene that differs only in the frame, the lines and the boxes over the plot. */
  annotate(scene: Scene): { free: Free; tags: Tag[] } {
    if (!this.#made || this.#open) return this.draw(scene);
    const tags = this.#annotations(scene);
    // What the pixels show, for the test that compares them with the table of cells.
    this.#canvas.dataset.view = JSON.stringify(viewOf(scene.camera, scene.size));
    return { free: this.#compose(scene), tags };
  }

  /** As `draw`, for a scene that differs only in the camera. The curves keep their former detail. */
  move(scene: Scene): { free: Free } {
    if (!this.#made || this.#open) return this.draw(scene);
    return { free: this.#compose(scene) };
  }

  *#make(scene: Scene): Generator<void, void> {
    const { camera, size, ratio, colours, curves } = scene;
    const whole = { width: Math.max(1, Math.round(size.width * ratio)), height: Math.max(1, Math.round(size.height * ratio)) };
    const { width, height } = whole;
    const finer = scene.finer ?? 1;
    const fine = { width: width * finer, height: height * finer };
    const pixels = this.#resize(whole, fine);
    const view = viewOf(camera, size);
    const to = transform(view, whole);

    const mask = this.#mask.fill(0);
    for (const [i, c] of curves.entries()) {
      mark(mask, fine, c.result, view, c.stale ? STALE : 1 << i);
      if (finer > 1) yield;
    }
    const occupancy = new Occupancy(mask, fine, ratio * finer);
    const solid = JSON.stringify(curves.flatMap((c) => (c.stale ? [] : [{ number: c.number, equation: c.result.settings.equation, values: c.result.settings.parameters }])));
    this.#made = { camera, size, free: occupancy.free.bind(occupancy), solid };
    // Former curves keep numbers and boxes away, but are no part of the result.
    if (curves.some((c) => c.stale)) for (let p = 0; p < mask.length; p++) mask[p] &= ~STALE;
    yield;

    // What has no result yet, be it a part or all of the view, looks different from a view without a curve.
    const current = curves.filter((c) => !c.stale).map((c) => c.result);
    const paper = packColour(colours.paper);
    if (scene.bounded) pixels.fill(packColour(colours.sunk));
    else if (current.length > 0 || scene.waiting) fillPending(pixels, width, ratio, colours);
    else pixels.fill(paper);
    for (const { settings } of current) {
      const { xMin, xMax, yMin, yMax } = settings.view;
      const [left, right] = [to.x(xMin), to.x(xMax)].map((v) => Math.min(width, Math.max(0, Math.round(v))));
      const [top, bottom] = [to.y(yMax), to.y(yMin)].map((v) => Math.min(height, Math.max(0, Math.round(v))));
      for (let y = top; y < bottom && left < right; y++) pixels.fill(paper, y * width + left, y * width + right);
    }
    const g = context(this.#ground);
    if (scene.tiles) {
      const tints: Tints = {
        positive: packColour(colours.pos),
        negative: packColour(colours.neg),
        hatch: packColour(colours.tile),
        ground: paper,
        apart: Math.max(4, Math.round(HATCH * ratio)),
        thick: Math.max(1, Math.round(ratio)),
      };
      fillTiles(pixels, whole, scene.tiles, view, tints);
    }
    yield;
    g.putImageData(this.#image!, 0, 0);
    if (scene.tiles) this.#borders(g, scene.tiles, view, whole, ratio, colours);

    yield;
    const image = this.#fine ?? this.#image!;
    const lines = new Uint32Array(image.data.buffer).fill(0);
    if (current.some((r) => r.markedCells > 0)) {
      const strokes = curves.map((c): Stroke | null =>
        c.stale ? null : { colour: packColour(colours[curveNames[c.colour - 1]]), width: c.width * ratio * finer },
      );
      const order = curves.map((_, i) => i).sort((a, b) => Number(curves[a].number === scene.front) - Number(curves[b].number === scene.front));
      // Cells in which the formula may have no value stay as thin as they are, so that a pole differs from a curve.
      let wide = mask;
      if (current.some((r) => r.uncertainCells > 0)) {
        wide = this.#wide.fill(0);
        curves.forEach((c, i) => c.stale || mark(wide, fine, c.result, view, 1 << i, true));
      }
      yield;
      paintCurves(lines, mask, fine, strokes, order, Math.max(2, Math.round(3 * ratio)) * finer, wide);
    }
    if (finer > 1) yield;
    context(this.#curves).putImageData(image, 0, 0);
  }

  /** Signs of the tiles, dots of former curves, numbers of the curves. */
  #annotations(scene: Scene): Tag[] {
    const { colours, size, camera, curves } = scene;
    const canvas = this.#notes;
    const ratio = canvas.width / size.width;
    const whole = { width: canvas.width, height: canvas.height };
    const view = viewOf(camera, size);
    const free = without(this.#made!.free, scene.covered);
    const g = context(canvas);
    g.clearRect(0, 0, whole.width, whole.height);
    const plus = scene.tiles ? signs(scene.tiles, view, size, free, scene.numbers) : [];
    if (plus.length > 0) {
      g.fillStyle = colours.enclosed;
      g.font = `${1.12 * scene.fontSize * ratio}px ${PLOT_FONT}`;
      g.textAlign = "center";
      g.textBaseline = "middle";
      for (const s of plus) g.fillText(s.positive ? "+" : "\u2212", s.x * ratio, s.y * ratio);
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
    this.#noted = placesOf(plus, places, scene.fontSize);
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
    return places;
  }

  /** Puts the layers together. They may belong to another camera. */
  #compose(scene: Scene): Free {
    const { camera, size, ratio, colours } = scene;
    const made = this.#made!;
    const canvas = this.#canvas;
    const whole = { width: Math.max(1, Math.round(size.width * ratio)), height: Math.max(1, Math.round(size.height * ratio)) };
    if (canvas.width !== whole.width) canvas.width = whole.width;
    if (canvas.height !== whole.height) canvas.height = whole.height;
    const g = context(canvas);
    const scale = made.camera.unitsPerPixel / camera.unitsPerPixel;
    const left = size.width / 2 + (made.camera.x - camera.x) / camera.unitsPerPixel - (made.size.width / 2) * scale;
    const top = size.height / 2 - (made.camera.y - camera.y) / camera.unitsPerPixel - (made.size.height / 2) * scale;
    const still = scale === 1 && this.#ground.width === whole.width && this.#ground.height === whole.height;
    const put = (layer: HTMLCanvasElement) => {
      if (still) g.drawImage(layer, Math.round(left * ratio), Math.round(top * ratio), whole.width, whole.height);
      else g.drawImage(layer, left * ratio, top * ratio, made.size.width * scale * ratio, made.size.height * scale * ratio);
    };
    const view = viewOf(camera, size);
    if (left !== 0 || top !== 0 || !still) {
      g.fillStyle = this.#squares(g, ratio, colours);
      g.fillRect(0, 0, whole.width, whole.height);
    }
    put(this.#ground);
    const free: Free = (l, t, r, b) => made.free((l - left) / scale, (t - top) / scale, (r - left) / scale, (b - top) / scale);
    const noted = this.#noted.map((c) => ({ left: left + c.left * scale, top: top + c.top * scale, width: c.width * scale, height: c.height * scale }));
    this.#lines(g, scene, view, whole, without(free, [...(scene.covered ?? []), ...noted, ...(scene.below?.places(view, size) ?? [])]));
    scene.below?.draw(g, view, size, ratio, colours);
    this.#marks(g, scene, view, whole);
    put(this.#notes);
    put(this.#curves);
    // Equations and values of the curves in full colour, for the tests that compare the pixels with the words of the page.
    canvas.dataset.solid = made.solid;
    return free;
  }

  /** The squares of `fillPending` as a pattern, because this is drawn with every picture while the view moves. */
  #squares(g: CanvasRenderingContext2D, ratio: number, colours: Colours): CanvasPattern {
    const key = `${ratio} ${colours.paper} ${colours.mark}`;
    if (this.#pattern?.key !== key) {
      const side = 2 * sideOf(ratio);
      const tile = new ImageData(side, side);
      fillPending(new Uint32Array(tile.data.buffer), side, ratio, colours);
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = side;
      context(canvas).putImageData(tile, 0, 0);
      this.#pattern = { key, pattern: g.createPattern(canvas, "repeat")! };
    }
    return this.#pattern.pattern;
  }
  #pattern: { key: string; pattern: CanvasPattern } | null = null;

  #resize({ width, height }: Size, fine: Size): Uint32Array {
    for (const [canvas, size] of [[this.#ground, { width, height }], [this.#notes, { width, height }], [this.#curves, fine]] as const) {
      if (canvas.width !== size.width) canvas.width = size.width;
      if (canvas.height !== size.height) canvas.height = size.height;
    }
    if (this.#image?.width !== width || this.#image.height !== height) this.#image = new ImageData(width, height);
    if (fine.width === width) this.#fine = null;
    else if (this.#fine?.width !== fine.width || this.#fine.height !== fine.height) this.#fine = new ImageData(fine.width, fine.height);
    const pixels = fine.width * fine.height;
    // Kept while the curves are drawn coarser for a movement.
    if (this.#mask.length !== pixels) [this.#mask, this.#wide] = [new Uint8Array(pixels), new Uint8Array(pixels)];
    return new Uint32Array(this.#image.data.buffer);
  }

  #borders(g: CanvasRenderingContext2D, result: PlotResult, view: View, size: Size, ratio: number, colours: Colours): void {
    g.beginPath();
    for (const [x, y, w, h, sign] of largeTiles(result, view, size, LEAST_BORDER * ratio)) if (sign !== 0) g.rect(x, y, w, h);
    g.strokeStyle = colours.tile;
    g.lineWidth = Math.max(0.6 * ratio, 0.6);
    g.globalAlpha = TILE_BORDER;
    g.stroke();
    g.globalAlpha = 1;
  }

  #lines(g: CanvasRenderingContext2D, scene: Scene, view: View, size: Size, free: Free): void {
    const { ratio, colours, fontSize } = scene;
    const to = transform(view, size);
    g.font = `${fontSize}px ${PLOT_FONT}`;
    const measure = (text: string) => g.measureText(text).width;
    const now = scene.live ? screenAxes(view, scene.size, fontSize, measure, free) : null;
    // What is stated at the end of a movement is about the numbers that will be there then.
    this.scaled = !scene.numbers || hasScale(now?.axes ?? axes(view, scene.size, fontSize, measure, free));
    const shown = scene.live === "moving" ? screenAxes(view, scene.size, fontSize, measure, free, this.#kept) : now;
    this.#kept = shown?.kept ?? null;
    const all = shown?.axes ?? axes(view, scene.size, fontSize, measure, free);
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
    g.lineWidth = 3 * unitOf(fontSize) * ratio;
    g.lineJoin = "round";
    g.strokeStyle = colours.paper;
    // Long ones are thinner, so that nobody takes them for an axis.
    const thick = (n: AxisNumber) => (n.inside ? Math.max(1, 0.7 * ratio) : axis);
    for (const n of [...all.bottom, ...(all.without?.bottom ?? [])]) g.fillRect(n.tick * ratio - thick(n) / 2, n.far ? 0 : size.height - n.length * ratio, thick(n), n.length * ratio);
    for (const n of [...all.left, ...(all.without?.left ?? [])]) g.fillRect(n.far ? size.width - n.length * ratio : 0, n.tick * ratio - thick(n) / 2, n.length * ratio, thick(n));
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

const sideOf = (ratio: number) => Math.max(1, Math.round(PENDING * ratio));

/** Squares where there is no result yet. A flat colour would look like the tint of a tile, which states something. */
export function fillPending(pixels: Uint32Array, width: number, ratio: number, colours: Pick<Colours, "paper" | "mark">): void {
  const both = [packColour(colours.paper), packColour(colours.mark)];
  const side = sideOf(ratio);
  for (let y = 0; y * width < pixels.length; y++) {
    const row = Math.floor(y / side);
    for (let x = 0; x < width; x += side) pixels.fill(both[(x / side + row) % 2], y * width + x, y * width + Math.min(width, x + side));
  }
}

/** Tiles in the view of at least `least` pixels: left, top, width, height, and the sign of F or 0. */
export function* largeTiles(
  result: PlotResult,
  view: View,
  size: Size,
  least: number,
): Generator<[number, number, number, number, 1 | 0 | -1]> {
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
    yield [x, y, wide, tall, signOf(tiles[i + 2])];
  }
}

/** `#rrggbb` as one opaque pixel in the byte order of image data on a little-endian machine. */
export function packColour(hex: string): number {
  const match = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  if (!match) throw new Error(`Colour ${hex} is not of the form #rrggbb.`);
  const [red, green, blue] = match.slice(1).map((part) => Number.parseInt(part, 16));
  return ((0xff << 24) | (blue << 16) | (green << 8) | red) >>> 0;
}
