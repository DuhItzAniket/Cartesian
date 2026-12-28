// Export of the picture as SVG, and the resolution of a PNG file. The PNG itself is drawn by `Painter`.
import { curveNames, textOn, type Colours } from "../appearance/palettes.ts";
import type { PlotResult, View } from "../engine/types.ts";
import { axes, signs, tags, transform } from "./annotations.ts";
import { largeTiles, PLOT_FONT, type Curve } from "./draw.ts";
import { mark, Occupancy } from "./raster.ts";
import type { Size } from "./view.ts";

export const MILLIMETRES = 96 / 25.4;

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
}

const escape = (text: string) =>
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
    const signed: Record<"pos" | "neg", string[]> = { pos: [], neg: [] };
    for (const [x, y, w, h, positive] of largeTiles(tiles, view, size, 0)) {
      signed[positive ? "pos" : "neg"].push(`M${f(x)} ${f(y)}h${f(w)}v${f(h)}h${f(-w)}z`);
    }
    for (const sign of ["pos", "neg"] as const) {
      // Without softened edges, which would show as lines between neighbouring tiles.
      path(signed[sign].join(""), `fill="${colours[sign]}" shape-rendering="crispEdges"`);
    }
    const large = [...largeTiles(tiles, view, size, 4)].map(([x, y, w, h]) => `M${f(x)} ${f(y)}h${f(w)}v${f(h)}h${f(-w)}z`);
    path(large.join(""), `fill="none" stroke="${colours.tile}" stroke-width="0.4"`);
  }
  const all = axes(view, size, fontSize, measure, free);
  if (figure.grid) {
    const lines = [...all.gridX.map((x) => `M${f(to.x(x))} 0V${f(height)}`), ...all.gridY.map((y) => `M0 ${f(to.y(y))}H${f(width)}`)];
    path(lines.join(""), `fill="none" stroke="${tiles ? colours.tile : colours.grid}" stroke-width="0.75"`);
  }
  path(`M${f(to.x(0))} 0V${f(height)}M0 ${f(to.y(0))}H${f(width)}`, `fill="none" stroke="${colours.axis}" stroke-width="0.9"`);
  const font = `font-family="${escape(PLOT_FONT.replaceAll('"', "'"))}"`;
  if (figure.numbers) {
    const ticks = [...all.bottom.map((n) => `M${f(n.tick)} ${f(height)}v-5`), ...all.left.map((n) => `M0 ${f(n.tick)}h5`)];
    path(ticks.join(""), `fill="none" stroke="${colours.axis}" stroke-width="0.9"`);
    out.push(
      `<g ${font} font-size="${f(fontSize)}" fill="${colours.ink2}" stroke="${colours.paper}" stroke-width="${f(fontSize / 5)}" stroke-linejoin="round" paint-order="stroke">`,
      ...[...all.bottom, ...all.left].map(
        (n) => `<text x="${f(n.x)}" y="${f(n.y + 0.34 * fontSize)}" text-anchor="${n.anchor}">${escape(n.text)}</text>`,
      ),
      "</g>",
    );
  }
  if (tiles) {
    out.push(
      `<g ${font} font-size="${f(1.12 * fontSize)}" fill="${colours.enclosed}" text-anchor="middle">`,
      ...signs(tiles, view, size, free, figure.numbers).map((s) => `<text x="${f(s.x)}" y="${f(s.y + 0.36 * fontSize)}">${s.positive ? "+" : "\u2212"}</text>`),
      "</g>",
    );
  }
  if (figure.tagged) {
    const scale = fontSize / 13;
    for (const { number, x, y } of tags(curves.filter((c) => c.result.markedCells > 0), view, size, free, scale)) {
      const ground = colours[curveNames[curves.find((c) => c.number === number)!.colour - 1]];
      out.push(
        `<circle cx="${f(x)}" cy="${f(y)}" r="${f(10 * scale)}" fill="${ground}"/>`,
        `<text ${font} x="${f(x)}" y="${f(y + 0.36 * fontSize)}" font-size="${f(fontSize)}" font-weight="600" text-anchor="middle" fill="${textOn(ground, colours)}">${number}</text>`,
      );
    }
  }
  // First every curve with the width of its line, then all cells once more without it. Cells that belong to
  // several curves are divided among them, so that none is covered by another one.
  const shapes = shared(curves)
    .map((runs, i) => {
      const { settings } = curves[i].result;
      const d = runsPath(runs, 2 ** settings.depth, settings.view, to);
      return { d, curve: curves[i], cell: cellWidth(curves[i].result, view, size) };
    })
    // Large cells below small ones.
    .sort((a, b) => a.curve.result.settings.depth - b.curve.result.settings.depth);
  for (const { d, curve, cell } of shapes) {
    const colour = colours[curveNames[curve.colour - 1]];
    const more = Math.max(0, curve.width - cell);
    if (more > 0) path(d, `fill="${colour}" stroke="${colour}" stroke-width="${f(more)}" stroke-linejoin="round"`);
  }
  for (const { d, curve } of shapes) path(d, `fill="${colours[curveNames[curve.colour - 1]]}"`);
  out.push("</g>", "</svg>", "");
  return out.join("\n");
}

const cellWidth = ({ settings }: PlotResult, view: View, size: Size) =>
  (((settings.view.xMax - settings.view.xMin) / 2 ** settings.depth) * size.width) / (view.xMax - view.xMin);

type Run = readonly [column: number, row: number, length: number];

/**
 * The marked cells of every curve as horizontal runs. A cell that several curves of the same grid mark is
 * given to one of them, in turn, so that all of them stay visible.
 */
export function shared(curves: readonly Pick<Curve, "result">[]): Run[][] {
  const gridOf = ({ settings: { view, depth } }: PlotResult) => [depth, ...Object.values(view)].join();
  const bits = new Map<string, Uint8Array>();
  curves.forEach(({ result }, i) => {
    const n = 2 ** result.settings.depth;
    const grid = bits.get(gridOf(result)) ?? new Uint8Array(n * n);
    bits.set(gridOf(result), grid);
    for (let k = 0; k < result.cells.length; k += 2) grid[result.cells[k + 1] * n + result.cells[k]] |= 1 << i;
  });
  return curves.map(({ result }, i) => {
    const n = 2 ** result.settings.depth;
    const grid = bits.get(gridOf(result))!;
    const mine = (column: number, row: number) => {
      const here = grid[row * n + column];
      if ((here & (1 << i)) === 0) return false;
      if ((here & (here - 1)) === 0) return true;
      const owners = curves.map((_, k) => k).filter((k) => here & (1 << k));
      return owners[((column >> 2) + (row >> 2)) % owners.length] === i;
    };
    const runs: Run[] = [];
    for (let row = 0; row < n; row++) {
      for (let column = 0; column < n; column++) {
        if (grid[row * n + column] === 0 || !mine(column, row)) continue;
        const start = column;
        while (column + 1 < n && mine(column + 1, row)) column++;
        runs.push([start, row, column + 1 - start]);
      }
    }
    return runs;
  });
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

/** The marked cells of several curves as a table. The bounds are those of the plotter, bit for bit. */
export function cellsCsv(curves: readonly { readonly number: number; readonly result: PlotResult }[], note: string): string {
  const lines = note.split("\n").map((line) => `# ${line}`);
  lines.push("equation,x_min,x_max,y_min,y_max");
  for (const { number, result } of curves) {
    const { view, depth } = result.settings;
    const x = halvings(view.xMin, view.xMax, depth);
    const y = halvings(view.yMin, view.yMax, depth);
    for (let i = 0; i < result.cells.length; i += 2) {
      const [c, r] = [result.cells[i], result.cells[i + 1]];
      lines.push(`${number},${x[c]},${x[c + 1]},${y[r]},${y[r + 1]}`);
    }
  }
  return `${lines.join("\n")}\n`;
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
