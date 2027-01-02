// Export of the picture as SVG, and the resolution of a PNG file. The PNG itself is drawn by `Painter`.
import { curveNames, textOn, type Colours } from "../appearance/palettes.ts";
import type { PlotResult, View } from "../engine/types.ts";
import { axes, placesOf, signs, tags, transform, without } from "./annotations.ts";
import { HATCH, largeTiles, PLOT_FONT, TILE_BORDER, type Curve, type Underlay } from "./draw.ts";
import { mark, Occupancy } from "./raster.ts";
import type { Size } from "./view.ts";

export const MILLIMETRES = 96 / 25.4;
/** Usual widths of one and of two columns in journals, in millimetres. */
export const columns = { one: 86, two: 178 } as const;
export type Column = keyof typeof columns | "other";

export interface Figure {
  readonly view: View;
  /** Of the plot, in units of 1/96 inch. */
  readonly size: Size;
  readonly curves: readonly Curve[];
  readonly tiles: PlotResult | null;
  readonly grid: boolean;
  readonly numbers: boolean;
  readonly tagged: boolean;
  readonly colours: Colours;
  readonly fontSize: number;
  readonly title: string;
  /** Equations, view, method and version, for people and programs that open the file. */
  readonly caption: string;
  readonly below?: Underlay | null;
}

export const escape = (text: string) =>
  text.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!)
    // Characters that XML does not allow at all.
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, "");
const f = (v: number) => String(Number(v.toFixed(3)));

export function figureSvg(figure: Figure, measure: (text: string) => number): string {
  const { view, size, curves, tiles, colours, fontSize } = figure;
  const { width, height } = size;
  const to = transform(view, size);
  const ratio = 3;
  const pixels = { width: Math.ceil(width * ratio), height: Math.ceil(height * ratio) };
  const mask = new Uint8Array(pixels.width * pixels.height);
  curves.forEach((c, i) => mark(mask, pixels, c.result, view, 1 << i));
  const occupancy = new Occupancy(mask, pixels, ratio);
  const free = occupancy.free.bind(occupancy);
  const out: string[] = [];
  const path = (d: string, attributes: string) => d && out.push(`<path d="${d}" ${attributes}/>`);

  out.push(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${f(width / MILLIMETRES)}mm" height="${f(height / MILLIMETRES)}mm" viewBox="0 0 ${f(width)} ${f(height)}">`,
    `<title>${escape(figure.title)}</title>`,
    `<desc>${escape(figure.caption)}</desc>`,
    `<clipPath id="plot"><rect width="${f(width)}" height="${f(height)}"/></clipPath>`,
    `<g clip-path="url(#plot)">`,
    `<rect width="${f(width)}" height="${f(height)}" fill="${colours.paper}"/>`,
  );
  if (tiles) {
    const signed: Record<"pos" | "neg" | "none", string[]> = { pos: [], neg: [], none: [] };
    for (const [x, y, w, h, sign] of largeTiles(tiles, view, size, 0)) {
      signed[sign > 0 ? "pos" : sign < 0 ? "neg" : "none"].push(`M${f(x)} ${f(y)}h${f(w)}v${f(h)}h${f(-w)}z`);
    }
    if (signed.none.length > 0) {
      out.push(
        `<pattern id="undefined" width="${HATCH}" height="${HATCH}" patternUnits="userSpaceOnUse"><path d="M-1 1L1 -1M0 ${HATCH}L${HATCH} 0M${HATCH - 1} ${HATCH + 1}L${HATCH + 1} ${HATCH - 1}" stroke="${colours.tile}" stroke-width="0.75"/></pattern>`,
      );
      path(signed.none.join(""), `fill="url(#undefined)" shape-rendering="crispEdges"`);
    }
    for (const sign of ["pos", "neg"] as const) {
      // Without softened edges, which would show as lines between neighbouring tiles.
      path(signed[sign].join(""), `fill="${colours[sign]}" shape-rendering="crispEdges"`);
    }
    const large = [...largeTiles(tiles, view, size, 4)].filter((t) => t[4] !== 0).map(([x, y, w, h]) => `M${f(x)} ${f(y)}h${f(w)}v${f(h)}h${f(-w)}z`);
    path(large.join(""), `fill="none" stroke="${colours.tile}" stroke-opacity="${TILE_BORDER}" stroke-width="0.4"`);
  }
  const plus = tiles ? signs(tiles, view, size, free, figure.numbers) : [];
  const places = figure.tagged ? tags(curves.filter((c) => c.result.markedCells > 0), view, size, free, fontSize / 13) : [];
  const all = axes(view, size, fontSize, measure, without(free, [...placesOf(plus, places, fontSize), ...(figure.below?.places(view, size) ?? [])]));
  if (figure.grid) {
    const lines = [...all.gridX.map((x) => `M${f(to.x(x))} 0V${f(height)}`), ...all.gridY.map((y) => `M0 ${f(to.y(y))}H${f(width)}`)];
    path(lines.join(""), `fill="none" stroke="${tiles ? colours.tile : colours.grid}" stroke-width="0.75"`);
  }
  path(`M${f(to.x(0))} 0V${f(height)}M0 ${f(to.y(0))}H${f(width)}`, `fill="none" stroke="${colours.axis}" stroke-width="0.9"`);
  const font = `font-family="${escape(PLOT_FONT.replaceAll('"', "'"))}"`;
  if (figure.numbers) {
    const ticks = (inside: boolean) =>
      [
        ...all.bottom.filter((n) => n.inside === inside).map((n) => (n.far ? `M${f(n.tick)} 0v${f(n.length)}` : `M${f(n.tick)} ${f(height)}v-${f(n.length)}`)),
        ...all.left.filter((n) => n.inside === inside).map((n) => (n.far ? `M${f(width)} ${f(n.tick)}h-${f(n.length)}` : `M0 ${f(n.tick)}h${f(n.length)}`)),
      ].join("");
    path(ticks(false), `fill="none" stroke="${colours.axis}" stroke-width="0.9"`);
    path(ticks(true), `fill="none" stroke="${colours.axis}" stroke-width="0.5"`);
    out.push(
      `<g ${font} font-size="${f(fontSize)}" fill="${colours.ink2}" stroke="${colours.paper}" stroke-width="${f(fontSize / 5)}" stroke-linejoin="round" paint-order="stroke">`,
      ...[...all.bottom, ...all.left].map(
        (n) => `<text x="${f(n.x)}" y="${f(n.y + 0.34 * fontSize)}" text-anchor="${n.anchor}">${escape(n.text)}</text>`,
      ),
      "</g>",
    );
  }
  out.push(...(figure.below?.svg(view, size, colours) ?? []));
  if (plus.length > 0) {
    out.push(
      `<g ${font} font-size="${f(1.12 * fontSize)}" fill="${colours.enclosed}" text-anchor="middle">`,
      ...plus.map((s) => `<text x="${f(s.x)}" y="${f(s.y + 0.36 * fontSize)}">${s.positive ? "+" : "\u2212"}</text>`),
      "</g>",
    );
  }
  if (figure.tagged) {
    const scale = fontSize / 13;
    for (const { number, x, y } of places) {
      const ground = colours[curveNames[curves.find((c) => c.number === number)!.colour - 1]];
      out.push(
        `<circle cx="${f(x)}" cy="${f(y)}" r="${f(10 * scale)}" fill="${ground}"/>`,
        `<text ${font} x="${f(x)}" y="${f(y + 0.36 * fontSize)}" font-size="${f(fontSize)}" font-weight="600" text-anchor="middle" fill="${textOn(ground, colours)}">${number}</text>`,
      );
    }
  }
  // First every curve with the width of its line, then all cells once more without it. Cells that belong to
  // several curves are divided among them, so that none is covered by another one. Cells in which the formula
  // may have no value stay as thin as they are.
  const { depth, runs } = shared(curves);
  const n = 2 ** depth;
  for (const [i, curve] of curves.entries()) {
    const colour = colours[curveNames[curve.colour - 1]];
    const more = Math.max(0, curve.width - cellWidth(curve.result, view, size));
    const from = curve.result.settings.view;
    if (more > 0) path(runsPath(runs[i].certain, n, from, to), `fill="${colour}" stroke="${colour}" stroke-width="${f(more)}" stroke-linejoin="round"`);
  }
  for (const [i, curve] of curves.entries()) {
    path(runsPath([...runs[i].certain, ...runs[i].uncertain], n, curve.result.settings.view, to), `fill="${colours[curveNames[curve.colour - 1]]}"`);
  }
  out.push("</g>", "</svg>", "");
  return out.join("\n");
}

const cellWidth = ({ settings }: PlotResult, view: View, size: Size) =>
  (((settings.view.xMax - settings.view.xMin) / 2 ** settings.depth) * size.width) / (view.xMax - view.xMin);

type Run = readonly [column: number, row: number, length: number];
export interface Runs {
  readonly certain: readonly Run[];
  readonly uncertain: readonly Run[];
}

/**
 * The marked cells of every curve as horizontal runs in the grid of the finest one; all curves must show the
 * same view. A field that several curves mark is given to one of them, in turn, so that all of them stay
 * visible. If the cells of the curves differ in size, the pieces are single fields, so that no larger cell
 * disappears under finer ones where two or three curves meet.
 */
export function shared(curves: readonly Pick<Curve, "result">[]): { depth: number; runs: Runs[] } {
  const depths = curves.map((c) => c.result.settings.depth);
  const depth = Math.max(0, ...depths);
  const piece = depths.every((d) => d === depth) ? 2 : 0;
  const n = 2 ** depth;
  const grid = new Uint8Array(n * n);
  const unsure = new Uint8Array(curves.some((c) => c.result.uncertainCells > 0) ? n * n : 0);
  curves.forEach(({ result }, i) => {
    const size = 2 ** (depth - result.settings.depth);
    const { cells } = result;
    const certain = cells.length - 2 * result.uncertainCells;
    for (let k = 0; k < cells.length; k += 2) {
      for (let row = cells[k + 1] * size; row < (cells[k + 1] + 1) * size; row++) {
        for (let p = row * n + cells[k] * size; p < row * n + (cells[k] + 1) * size; p++) {
          grid[p] |= 1 << i;
          if (k >= certain) unsure[p] |= 1 << i;
        }
      }
    }
  });
  const runs = curves.map((_, i) => {
    /** 0 if the field is not drawn for this curve, 1 if it is, 2 if the formula may have no value there. */
    const mine = (column: number, p: number) => {
      const here = grid[p];
      if ((here & (1 << i)) === 0) return 0;
      if ((here & (here - 1)) !== 0) {
        const owners = curves.map((_, k) => k).filter((k) => here & (1 << k));
        if (owners[((column >> piece) + (((p - column) / n) >> piece)) % owners.length] !== i) return 0;
      }
      return unsure.length > 0 && unsure[p] & (1 << i) ? 2 : 1;
    };
    const certain: Run[] = [];
    const uncertain: Run[] = [];
    for (let row = 0; row < n; row++) {
      for (let column = 0; column < n; column++) {
        const p = row * n + column;
        const kind = grid[p] === 0 ? 0 : mine(column, p);
        if (kind === 0) continue;
        const start = column;
        while (column + 1 < n && mine(column + 1, row * n + column + 1) === kind) column++;
        (kind === 1 ? certain : uncertain).push([start, row, column + 1 - start]);
      }
    }
    return { certain, uncertain };
  });
  return { depth, runs };
}

function runsPath(runs: readonly Run[], n: number, from: View, to: ReturnType<typeof transform>): string {
  const x = (k: number) => to.x(from.xMin + (k / n) * (from.xMax - from.xMin));
  const y = (k: number) => to.y(from.yMin + (k / n) * (from.yMax - from.yMin));
  return runs.map(([c, r, l]) => `M${f(x(c))} ${f(y(r + 1))}H${f(x(c + l))}V${f(y(r))}H${f(x(c))}z`).join("");
}

/** Writes the size of a pixel into a PNG file, so that programs show it with the wanted millimetres. */
export function withResolution(png: Uint8Array<ArrayBuffer>, pixelsPerMillimetre: number): Uint8Array<ArrayBuffer> {
  const HEADER_END = 33;
  const chunk = new Uint8Array(21);
  const data = new DataView(chunk.buffer);
  const perMetre = Math.round(1000 * pixelsPerMillimetre);
  data.setUint32(0, 9);
  chunk.set(new TextEncoder().encode("pHYs"), 4);
  data.setUint32(8, perMetre);
  data.setUint32(12, perMetre);
  chunk[16] = 1;
  data.setUint32(17, crc(chunk.subarray(4, 17)));
  const out = new Uint8Array(png.length + chunk.length);
  out.set(png.subarray(0, HEADER_END));
  out.set(chunk, HEADER_END);
  out.set(png.subarray(HEADER_END), HEADER_END + chunk.length);
  return out;
}

function crc(bytes: Uint8Array): number {
  let c = 0xffff_ffff;
  for (const byte of bytes) {
    c ^= byte;
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb8_8320 : c >>> 1;
  }
  return (c ^ 0xffff_ffff) >>> 0;
}

/** Most lines of a table of cells. Programs for tables end at about the same number. */
export const MOST_ROWS = 1_000_000;

/**
 * The marked cells of several curves as a table; the coordinates of a section have other names than x and y. The bounds are those of the plotter, bit for bit. The text
 * is encoded in pieces, because one string of that length would not fit into every browser.
 */
export function cellsCsv(curves: readonly { readonly number: number; readonly result: PlotResult }[], note: string, [x, y]: readonly [string, string] = ["x", "y"]): Uint8Array<ArrayBuffer> {
  if (curves.reduce((sum, c) => sum + c.result.markedCells, 0) > MOST_ROWS) throw new Error("The table would have too many lines.");
  const encoder = new TextEncoder();
  const pieces: Uint8Array[] = [];
  let lines = [...note.split("\n").map((line) => `# ${line}`), `equation,${x}_min,${x}_max,${y}_min,${y}_max`];
  const flush = () => {
    pieces.push(encoder.encode(`${lines.join("\n")}\n`));
    lines = [];
  };
  for (const { number, result } of curves) {
    const { view, depth } = result.settings;
    const across = halvings(view.xMin, view.xMax, depth);
    const up = halvings(view.yMin, view.yMax, depth);
    for (let i = 0; i < result.cells.length; i += 2) {
      const [c, r] = [result.cells[i], result.cells[i + 1]];
      lines.push(`${number},${across[c]},${across[c + 1]},${up[r]},${up[r + 1]}`);
      if (lines.length === 10_000) flush();
    }
  }
  if (lines.length > 0) flush();
  const out = new Uint8Array(pieces.reduce((sum, p) => sum + p.length, 0));
  let at = 0;
  for (const piece of pieces) {
    out.set(piece, at);
    at += piece.length;
  }
  return out;
}

/** Borders of the cells after `depth` halvings, computed as in the plotter. */
export function halvings(lo: number, hi: number, depth: number): Float64Array {
  let borders = Float64Array.of(lo, hi);
  for (let d = 0; d < depth; d++) {
    const next = new Float64Array(2 * borders.length - 1);
    for (let k = 0; k < borders.length; k++) {
      next[2 * k] = borders[k];
      if (k + 1 < borders.length) next[2 * k + 1] = 0.5 * (borders[k] + borders[k + 1]);
    }
    borders = next;
  }
  return borders;
}
