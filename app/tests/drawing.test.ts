// The drawing of several curves, places of numbers, and the exported figures.
import assert from "node:assert/strict";
import test from "node:test";
import { palettes } from "../src/appearance/palettes.ts";
import type { PlotRequest, PlotResult, View } from "../src/engine/types.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import { axes, cornerFor, hasScale, placeNear, placesOf, screenAxes, signs, tags, transform, without, type Axes, type Free } from "../src/plot/annotations.ts";
import { boundsOf, nearestCell, nextCell, tileAt } from "../src/plot/cells.ts";
import { fillPending, packColour, type Curve } from "../src/plot/draw.ts";
import { cellsCsv, figureSvg, halvings, shared, withResolution } from "../src/plot/figure.ts";
import { cameraOnAll, extent } from "../src/plot/fit.ts";
import { dots, fillTiles, mark, Occupancy, paintCurves } from "../src/plot/raster.ts";
import { cameraOn, firstCamera, viewOf } from "../src/plot/view.ts";
import { readStoredPlots } from "../src/stored-plots.ts";
import { ask, plotDirectly, storedText, wasmModule } from "./helpers.ts";

const module = new WasmModule(wasmModule);
const plot = (equation: string, more: Partial<PlotRequest> = {}) => plotDirectly(module, ask(equation, { depth: 8, tiles: true, ...more }));
const size = { width: 390, height: 390 };
const colours = palettes.standard.light;
const COLOURS = [colours.curve1, colours.curve2, colours.curve3, colours.curve4, colours.curve5, colours.curve6].map(packColour);

/** Draws curves as the application does and returns pixels and mask. */
function drawn(results: PlotResult[], view: View, s = size, width = 3, order = results.map((_, i) => i)) {
  const mask = new Uint8Array(s.width * s.height);
  results.forEach((r, i) => mark(mask, s, r, view, 1 << i));
  const pixels = new Uint32Array(s.width * s.height);
  paintCurves(pixels, mask, s, results.map((_, i) => ({ colour: COLOURS[i], width })), order, 3);
  return { pixels, mask };
}

test("no marked cell of six curves is hidden: every one shows the full colour of a curve that marks it", () => {
  const equations = ["(x^2 + y^2 - 9)^2 = 0", "y^2 = x^3 - 4x + 1", "sin(xy) = 0", "y = sin x", "x y = 1", "exp(sin x + cos y) = sin(exp(x + y))"];
  const results = equations.map((e) => plot(e));
  const views = [results[0].settings.view, { xMin: 1.23, xMax: 4.5, yMin: -2.2, yMax: 1.07 }, { xMin: -40, xMax: 31, yMin: -35.5, yMax: 35.5 }];
  for (const view of views) {
    for (const width of [1, 2, 3, 6, 12]) {
      for (const order of [[0, 1, 2, 3, 4, 5], [5, 4, 3, 2, 1, 0]]) {
        const { pixels, mask } = drawn(results, view, size, width, order);
        const seen = new Set<number>();
        for (let p = 0; p < mask.length; p++) {
          if (mask[p] === 0) continue;
          const index = COLOURS.indexOf(pixels[p]);
          assert.ok(index >= 0 && mask[p] & (1 << index), `pixel ${p}, width ${width}`);
          seen.add(index);
        }
        assert.equal(seen.size, 6, "every curve is seen");
      }
    }
  }
});

test("two equations with the same curve are both seen", () => {
  const results = [plot("x^2 + y^2 = 9"), plot("2x^2 + 2y^2 = 18")];
  const { pixels, mask } = drawn(results, results[0].settings.view);
  const both = [0, 0];
  let common = 0;
  for (let p = 0; p < mask.length; p++) {
    if (mask[p] !== 3) continue;
    common++;
    both[COLOURS.indexOf(pixels[p])]++;
  }
  assert.ok(common > 500 && Math.min(...both) > 0.3 * common, `${both} of ${common}`);
});

test("lines have the chosen width and end nowhere near the empty part of the view", () => {
  const line = plot("x = 1.3");
  for (const width of [1, 2, 3, 4, 6]) {
    const { pixels } = drawn([line], line.settings.view, size, width);
    const row = [...pixels.subarray(200 * size.width, 201 * size.width)].map((p) => (p >>> 24) / 255);
    const opacity = row.reduce((a, b) => a + b, 0);
    const cells = plotCells(line, 200);
    assert.ok(opacity >= Math.max(width, cells) - 0.02 && opacity <= Math.max(width, 0) + cells, `width ${width}: ${opacity}`);
    assert.ok(row.slice(0, 240).every((o) => o === 0) && row.slice(255).every((o) => o === 0));
  }
});

function plotCells(result: PlotResult, y: number): number {
  const mask = new Uint8Array(size.width * size.height);
  mark(mask, size, result, result.settings.view, 1);
  return mask.subarray(y * size.width, (y + 1) * size.width).reduce((a, b) => a + b, 0);
}

const tints = { positive: 1, negative: 2, hatch: 3, ground: 4, apart: 5, thick: 1 };

test("tiles are tinted after their sign and lie under every curve", () => {
  for (const { request } of readStoredPlots(storedText).slice(0, 12)) {
    const result = plotDirectly(module, { ...request, tiles: true });
    const pixels = new Uint32Array(size.width * size.height);
    fillTiles(pixels, size, result, request.view, tints);
    const mask = new Uint8Array(size.width * size.height);
    mark(mask, size, result, request.view, 1);
    // Together they cover the view, and a pixel in the middle of a tile has the colour of its sign.
    assert.ok(pixels.every((p, i) => p !== 0 || mask[i] !== 0), request.equation);
    const to = transform(request.view, size);
    for (let i = 0; i < result.tiles.length; i += 3) {
      const level = result.tiles[i + 2] & 255;
      const { xMin, xMax, yMin, yMax } = boundsOf(request.view, { level, column: result.tiles[i], row: result.tiles[i + 1] });
      if (to.x(xMax) - to.x(xMin) < 3) continue;
      const p = Math.floor(to.y((yMin + yMax) / 2)) * size.width + Math.floor(to.x((xMin + xMax) / 2));
      assert.equal(pixels[p], result.tiles[i + 2] >> 8 ? 1 : 2);
    }
  }
});

test("numbers, signs and labels lie beside the curves", () => {
  const results = ["(x^2 + y^2 - 9)^2 = 0", "y^2 = x^3 - 4x + 1", "y = 2x sin 3x"].map((e) => plot(e));
  for (const s of [{ width: 800, height: 780 }, { width: 390, height: 352 }, { width: 360, height: 216 }]) {
    const view = viewOf(firstCamera(s), s);
    const at = results.map((r) => plot(r.settings.equation, { view }));
    const pixels = { width: 2 * s.width, height: 2 * s.height };
    const mask = new Uint8Array(pixels.width * pixels.height);
    at.forEach((r, i) => mark(mask, pixels, r, view, 1 << i));
    const occupancy = new Occupancy(mask, pixels, 2);
    const free = occupancy.free.bind(occupancy);
    const clear = (l: number, t: number, r: number, b: number) => {
      for (let y = Math.floor(2 * t); y < 2 * b; y++) {
        for (let x = Math.floor(2 * l); x < 2 * r; x++) if (mask[y * pixels.width + x]) return false;
      }
      return true;
    };
    const places = tags(at.map((result, i) => ({ number: i + 1, result, width: 3 })), view, s, free);
    assert.equal(places.length, 3, "each curve has its number");
    for (const { x, y } of places) assert.ok(clear(x - 10, y - 10, x + 10, y + 10));
    const plus = signs(at[1], view, s, free);
    assert.ok(plus.some((p) => p.positive) && plus.some((p) => !p.positive));
    for (const { x, y } of plus) assert.ok(clear(x - 6, y - 6, x + 6, y + 6));
    const { bottom, left } = axes(view, s, 13, (t) => 7 * t.length, free);
    assert.ok(bottom.length >= 4 && left.length >= 3, `${bottom.length} and ${left.length} numbers at ${s.width}: ${bottom.map((n) => n.text)}; ${left.map((n) => n.text)}`);
    for (let i = 1; i < bottom.length; i++) assert.ok(bottom[i].x > bottom[i - 1].x);
  }
});

test("boxes over the plot take a place without a curve, or none", () => {
  const free = (l: number, t: number, r: number, b: number) => !(l < 60 && b > 60) && l >= 0 && t >= 0 && r <= 100;
  const margin = { left: 5, right: 5, top: 5, bottom: 5 };
  const box = { width: 30, height: 20 };
  assert.equal(cornerFor(box, { width: 100, height: 100 }, free, ["bottom-left", "bottom-right"], margin)?.corner, "bottom-right");
  assert.equal(cornerFor(box, { width: 100, height: 100 }, () => false, ["bottom-left", "top-left"], margin), null);
  const near = placeNear(box, { left: 40, top: 40, right: 50, bottom: 50 }, { width: 200, height: 200 }, free);
  assert.ok(near.clear && !(near.left < 50 && near.left + 30 > 40 && near.top < 50 && near.top + 20 > 40));
  assert.equal(placeNear(box, { left: 40, top: 40, right: 50, bottom: 50 }, { width: 200, height: 200 }, () => false).clear, false);
});

test("a curve that is out of date is dotted, with even gaps", () => {
  const circle = plot("(x^2 + y^2 - 9)^2 = 0");
  const points = dots(size, circle, circle.settings.view, 6);
  const length = (2 * Math.PI * 3 * size.width) / 10;
  assert.ok(points.length > length / 13 && points.length < length / 5, `${points.length} dots on ${length} pixels`);
  points.forEach(([x, y], i) => points.slice(i + 1).forEach(([u, v]) => assert.ok(Math.hypot(x - u, y - v) >= 6)));
});

test("tiles and cells are found by position, and tracing follows the curve", () => {
  const result = plot("y = sin x");
  const { view } = result.settings;
  assert.equal(tileAt(result, 0.0001, 0.0001), null);
  assert.equal(tileAt(result, 6, 0), null);
  const tile = tileAt(result, 1, 4)!;
  const b = boundsOf(view, tile);
  assert.ok(tile.sign === 1 && b.xMin <= 1 && b.xMax >= 1 && b.yMin <= 4 && b.yMax >= 4);
  let cell = nearestCell(result, 1.5, 3)!;
  for (let i = 0; i < 40; i++) {
    const next = nextCell(result, cell, 1, 0, 2);
    assert.ok(next.column >= cell.column + 2);
    cell = next;
    const { xMin, xMax, yMin, yMax } = boundsOf(view, cell);
    const values = [Math.sin(xMin), Math.sin(xMax)];
    assert.ok(Math.min(...values) <= yMax + 1e-3 && Math.max(...values) >= yMin - 1e-3);
  }
  assert.equal(nearestCell(plot("x^2 = -1"), 0, 0), null);
});

test("the whole curve is found, and an endless one gets the first view", async () => {
  const engine = { plot: async (r: PlotRequest) => plotDirectly(module, r) } as never;
  const circle = (await extent(engine, { equation: "(x - 100)^2 + (y + 20)^2 = 4" }))!;
  assert.ok(circle.xMin <= 98 && circle.xMin > 97.6 && circle.xMax >= 102 && circle.yMax >= -18 && circle.yMax < -17.6);
  assert.equal(await extent(engine, { equation: "y = sin x" }), null);
  assert.equal(await extent(engine, { equation: "x^2 = -1" }), null);
  const point = (await extent(engine, { equation: "x^2 + y^2 = 0" }))!;
  assert.ok(point.xMin >= -1 && point.xMin <= 0 && point.xMax >= 0);
  const s = { width: 800, height: 400 };
  const view = viewOf(cameraOnAll([circle], s), s);
  assert.ok(view.yMin < circle.yMin && view.yMax > circle.yMax && Math.abs(view.xMin + view.xMax - 200) < 1);
  assert.deepEqual(cameraOnAll([null], s), firstCamera(s));
  const both = viewOf(cameraOnAll([circle, null], s), s);
  assert.ok(both.xMin <= -5 && both.xMax >= 102);
});

/** Number of fields that each curve gets in a figure. */
const fields = (curves: Pick<Curve, "result">[]) =>
  shared(curves).runs.map(({ certain, uncertain }) => [...certain, ...uncertain].reduce((n, r) => n + r[2], 0));

test("where a formula has no value, tiles are hatched and no cell is marked", () => {
  const result = plot("y = ln x");
  assert.ok(result.undefinedTiles > 0);
  const pixels = new Uint32Array(size.width * size.height);
  fillTiles(pixels, size, result, result.settings.view, tints);
  const left = new Set<number>();
  for (let y = 0; y < size.height; y++) for (let x = 0; x < size.width / 2 - 2; x++) left.add(pixels[y * size.width + x]);
  assert.deepEqual([...left].sort(), [3, 4]);
  assert.equal(tileAt(result, -2, 1)!.sign, 0);
  assert.ok(signs(result, result.settings.view, size, () => true).every((s) => s.x > size.width / 2));
  for (let i = 0; i < result.cells.length; i += 2) assert.ok(result.cells[i] >= 2 ** (result.settings.depth - 1));
});

test("poles stay thin, the curve gets the width of its line, and no cell is lost", () => {
  const result = plot("y = tan x", { view: { xMin: -4.7, xMax: 5, yMin: -5, yMax: 5 } });
  assert.ok(result.uncertainCells > 100 && result.uncertainCells < result.markedCells);
  const [mask, wide] = [new Uint8Array(size.width * size.height), new Uint8Array(size.width * size.height)];
  mark(mask, size, result, result.settings.view, 1);
  mark(wide, size, result, result.settings.view, 1, true);
  const drawn = (w: Uint8Array) => {
    const pixels = new Uint32Array(mask.length);
    paintCurves(pixels, mask, size, [{ colour: 0xff112233, width: 5 }], [0], 3, w);
    assert.ok(mask.every((m, p) => m === 0 || pixels[p] === 0xff112233));
    const row = pixels.subarray(5 * size.width, 6 * size.width);
    // The branch at the left border of the window belongs to the curve; the pole is at pi / 2.
    const at = Math.round(((Math.PI / 2 + 4.7) / 9.7) * size.width);
    return row.subarray(at + 1, at + 8).filter((p) => p !== 0).length;
  };
  assert.ok(drawn(mask) - drawn(wide) >= 1, `${drawn(mask)} and ${drawn(wide)} pixels`);
});

test("no number of an axis lies under a curve, and each axis keeps a scale", () => {
  const equations = ["y = x", "y = -x", "x^2 + y^2 = 9", "y = 2x sin 3x", "y^2 = x^3 - 4x + 1", "sin(x^2 + y^2) = cos(xy)"];
  for (const s of [{ width: 800, height: 780 }, { width: 390, height: 352 }, { width: 390, height: 260 }]) {
    for (const fontSize of [13, 26]) {
      const view = viewOf(firstCamera(s), s);
      const mask = new Uint8Array(4 * s.width * s.height);
      const pixels = { width: 2 * s.width, height: 2 * s.height };
      // The sixth one fills the picture; there may be no place for a number then.
      const full = s.width === 800 && fontSize === 13;
      equations.slice(0, full ? 6 : 5).forEach((e, i) => mark(mask, pixels, plot(e, { view, depth: 10 }), view, 1 << i));
      const occupancy = new Occupancy(mask, pixels, 2);
      const measure = (t: string) => 0.55 * fontSize * t.length;
      const { bottom, left } = axes(view, s, fontSize, measure, occupancy.free.bind(occupancy));
      assert.ok(bottom.length >= 2 && left.length >= 2, `${bottom.length} and ${left.length} numbers at ${s.width}, ${fontSize}`);
      const boxes = [...bottom, ...left].map(({ text, x, y, anchor }) => {
        const wide = measure(text);
        const l = anchor === "middle" ? x - wide / 2 : anchor === "end" ? x - wide : x;
        return [l, y - fontSize / 2, l + wide, y + fontSize / 2];
      });
      for (const [l, t, r, b] of boxes) {
        assert.ok(l >= 0 && t >= 0 && r <= s.width && b <= s.height);
        for (let y = Math.floor(2 * t); y < 2 * b; y++) for (let x = Math.floor(2 * l); x < 2 * r; x++) assert.equal(mask[y * pixels.width + x], 0);
      }
    }
  }
});

test("the ground without a result has both colours in squares, and none of them is the tint of a tile", () => {
  const [width, height] = [50, 40];
  const pixels = new Uint32Array(width * height);
  fillPending(pixels, width, 1, colours);
  const [paper, other] = [packColour(colours.paper), packColour(colours.mark)];
  const at = (x: number, y: number) => pixels[y * width + x];
  assert.deepEqual([at(0, 0), at(11, 11), at(12, 0), at(0, 12), at(12, 12), at(49, 0)], [paper, paper, other, other, paper, paper]);
  assert.deepEqual([...new Set(pixels)].sort(), [paper, other].sort());
  for (const { light, dark } of Object.values(palettes)) for (const c of [light, dark]) assert.ok(new Set([c.paper, c.mark, c.pos, c.neg]).size === 4);
});

test("the figure in SVG contains every marked cell and is well formed", () => {
  const view = { xMin: -5, xMax: 5, yMin: -4.9, yMax: 4.9 };
  const curves: Curve[] = [plot("(x^2 + y^2 - 9)^2 = 0", { view }), plot("y^2 = x^3 - 4x + 1", { view })].map((result, i) => ({
    number: i + 1, colour: i + 1, width: 2, result, stale: false,
  }));
  const figure = {
    view, size: { width: 325, height: 325 * 0.98 }, curves, tiles: curves[1].result, grid: true, numbers: true, tagged: true,
    colours, fontSize: 9.3, title: 'A & "B" <c>', caption: "y < x\u0001",
  };
  const svg = figureSvg(figure, (t) => 5 * t.length);
  assert.match(svg, /^<svg [^>]*width="85\.99mm" height="84\.27mm"/);
  assert.ok(svg.includes("<title>A &amp; &quot;B&quot; &lt;c&gt;</title>") && svg.includes("<desc>y &lt; x</desc>"));
  const open = [...svg.matchAll(/<(\/?)([a-zA-Z]+)[^>]*?(\/?)>/g)].reduce((n, m) => n + (m[3] ? 0 : m[1] ? -1 : 1), 0);
  assert.equal(open, 0);
  // The cells of the last two paths are those of the engine.
  const last = [...svg.matchAll(/<path d="([^"]*)" fill="(#[0-9a-f]{6})"\/>/g)];
  assert.deepEqual(last.map((m) => m[2]), [colours.curve1, colours.curve2]);
  const counts = fields(curves);
  const all = new Set(curves.flatMap(({ result: { cells } }) => Array.from({ length: cells.length / 2 }, (_, i) => `${cells[2 * i]},${cells[2 * i + 1]}`)));
  assert.equal(counts[0] + counts[1], all.size);
  assert.ok(counts.every((c, i) => c > 0.9 * curves[i].result.markedCells));
});

test("cells of two equal curves are divided among them", () => {
  const curves = [plot("x^2 + y^2 = 9"), plot("2x^2 + 2y^2 = 18")].map((result) => ({ result }));
  const counts = fields(curves);
  assert.equal(counts[0] + counts[1], curves[0].result.markedCells);
  assert.ok(Math.min(...counts) > 0.3 * curves[0].result.markedCells);
});

test("in a figure no cell of a coarse curve disappears under a finer one", () => {
  const curves = [plot("y = x/3 + 1", { depth: 7 }), plot("2^x = x^2 + 1 - y", { depth: 8 }), plot("3y = x + 3", { depth: 9 })].map((result) => ({ result }));
  const { depth, runs } = shared(curves);
  assert.equal(depth, 9);
  const seen = curves.map(() => new Set<number>());
  const all = new Set<number>();
  runs.forEach(({ certain, uncertain }, i) => {
    const step = 2 ** (depth - curves[i].result.settings.depth);
    for (const [column, row, length] of [...certain, ...uncertain]) {
      for (let c = column; c < column + length; c++) {
        assert.ok(!all.has(row * 512 + c), "no field is drawn twice");
        all.add(row * 512 + c);
        seen[i].add(Math.floor(row / step) * 512 + Math.floor(c / step));
      }
    }
  });
  // Cells of the finest curve are single fields, which go to one of several owners.
  assert.deepEqual([seen[0].size, seen[1].size], [curves[0].result.markedCells, curves[1].result.markedCells]);
  assert.ok(seen[2].size > 0.4 * curves[2].result.markedCells);
});

test("a table with too many lines is refused", () => {
  const full = { markedCells: 1_000_001 } as PlotResult;
  assert.throws(() => cellsCsv([{ number: 1, result: full }], ""), /too many lines/);
});

test("the table of cells holds the bounds of the plotter", () => {
  const view = { xMin: -0.1, xMax: 0.3, yMin: -7, yMax: 1 / 3 };
  const result = plot("y = 20x - 1", { view, depth: 5 });
  const lines = new TextDecoder().decode(cellsCsv([{ number: 2, result }], "one\ntwo")).trimEnd().split("\n");
  assert.deepEqual(lines.slice(0, 3), ["# one", "# two", "equation,x_min,x_max,y_min,y_max"]);
  assert.equal(lines.length, 3 + result.markedCells);
  const [number, x0, x1, y0, y1] = lines[3].split(",").map(Number);
  assert.equal(number, 2);
  assert.ok(x0 < x1 && y0 < y1 && 20 * x0 - 1 <= y1 && 20 * x1 - 1 >= y0);
  // Repeated halving, not a multiple of the width of a cell.
  const borders = halvings(-0.1, 0.3, 5);
  assert.deepEqual([borders.length, borders[0], borders[16], borders[32]], [33, -0.1, 0.5 * (-0.1 + 0.3), 0.3]);
  assert.ok(borders.includes(x0) && borders.includes(x1));
});

test("the size in millimetres is written into a PNG file", () => {
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");
  const out = Buffer.from(withResolution(new Uint8Array(png), 300 / 25.4));
  assert.equal(out.toString("latin1", 37, 41), "pHYs");
  assert.deepEqual([out.readUInt32BE(33), out.readUInt32BE(41), out.readUInt32BE(45), out[49]], [9, 11811, 11811, 1]);
  // Checksum of this chunk, computed with zlib.
  assert.equal(out.readUInt32BE(50).toString(16), "78a53f76");
  assert.ok(out.subarray(54).equals(png.subarray(33)));
});

test("a view of a file is shown completely", () => {
  const range = { xMin: -5, xMax: 5, yMin: -1, yMax: 1 };
  for (const s of [{ width: 800, height: 780 }, { width: 300, height: 30 }]) {
    const view = viewOf(cameraOn(range, s), s);
    assert.ok(view.xMin <= -5 + 1e-12 && view.xMax >= 5 - 1e-12 && view.yMin <= -1 + 1e-12 && view.yMax >= 1 - 1e-12);
  }
});

test("every number stands at its tick, on the screen and in a figure, or is left out", () => {
  // Curves along the borders and through the corners, where numbers have to give way.
  const sets = [["sin(x^2 + y^2) = cos(xy)"], ["y = x"], ["x^2 + y^2 = 9", "y = 2x sin 3x"], ["x = -4.8", "y = -4.7"], ["sin(4x) sin(4y) = 0"], ["y = -4.6 + sin(9x)/4", "x = -4.6 + sin(9y)/4"], ["sin(xy) = 0", "y^2 = x^3 - 4x + 1"]];
  let [moved, out, all, within] = [0, 0, 0, 0];
  for (const equations of sets) {
    for (const s of [{ width: 800, height: 780 }, { width: 390, height: 520 }, { width: 325, height: 325 }]) {
      const view = viewOf(firstCamera(s), s);
      const curves = equations.map((e, i): Curve => ({ number: i + 1, colour: i + 1, width: 2, stale: false, result: plot(e, { view, depth: 9 }) }));
      const fontSize = s.width === 325 ? 9.33 : 13;
      const measure = (t: string) => 0.55 * fontSize * t.length;
      const svg = figureSvg({ view, size: s, curves, tiles: null, grid: false, numbers: true, tagged: false, colours, fontSize, title: "", caption: "" }, measure);
      const found = [...svg.matchAll(/M(\S+) (\S+)([vh])(-?)(\d[\d.]*)/g)].map((m) => ({ x: Number(m[1]), y: Number(m[2]), along: m[3], back: m[4] === "-", length: Number(m[5]) }));
      // First those of the lower axis, as the numbers. Short ones and long ones are two paths.
      const ticks = [...found.filter((t) => t.along === "v"), ...found.filter((t) => t.along === "h")];
      const texts = [...svg.matchAll(/<text x="(\S+)" y="(\S+)" text-anchor="(\w+)">([^<]*)</g)].map((m) => ({ x: Number(m[1]), y: Number(m[2]) - 0.34 * fontSize, anchor: m[3], wide: measure(m[4]) }));
      assert.equal(ticks.length, texts.length);
      texts.forEach(({ x, y, anchor, wide }, i) => {
        const tick = ticks[i];
        const [left, right] = anchor === "middle" ? [x - wide / 2, x + wide / 2] : anchor === "end" ? [x - wide, x] : [x, x + wide];
        // Distance across the tick, and from its end.
        const [across, away] = tick.along === "v"
          ? [Math.max(0, left - tick.x, tick.x - right), Math.abs(tick.y - y)]
          : [Math.max(0, Math.abs(y - tick.y) - 0.62 * fontSize), tick.back ? tick.x - right : left - tick.x];
        // One inside the plot stands at the end of a long tick.
        const inside = tick.length > 0.8 * fontSize;
        const near = inside ? across < 0.1 && Math.abs(away - tick.length) < 0.8 * fontSize : across <= 0.4 * fontSize && away <= 2.4 * fontSize;
        assert.ok(near, `${equations}, ${s.width}: number ${i} is ${across} and ${away} away, the tick is ${tick.length} long`);
        within += Number(inside);
        if (across > 0 || away > 1.5 * fontSize) moved++;
        // Beside another number it would belong to that tick as well.
        for (const other of ticks) if (other !== tick && other.along === tick.along) assert.ok(tick.along === "v" ? other.x < left || other.x > right : Math.abs(other.y - y) > 0.5 * fontSize);
        all++;
      });
      const far = (along: string) => new Set(ticks.filter((t) => t.along === along).map((t) => t.back)).size;
      assert.ok(far("v") <= 1 && far("h") <= 1, "the numbers of an axis stand at one border");
      out += Number(texts.length < 8);
    }
  }
  assert.ok(moved > 5 && out > 0 && all > 100 && within > 5, `${within} inside, ${moved} moved, ${out} pictures with few numbers, ${all} in all`);
});

test("on the screen a number stands at its tick or is left out, and while something moves the choice stays", () => {
  const view = { xMin: -6, xMax: 6, yMin: -4.5, yMax: 4.5 };
  const s = { width: 1080, height: 810 };
  const measure = (t: string) => 7 * t.length;
  const freeOf = (equation: string, v = view): Free => {
    const mask = new Uint8Array(s.width * s.height);
    mark(mask, s, plot(equation, { view: v, depth: 10 }), v, 1);
    const occupancy = new Occupancy(mask, s, 1);
    return occupancy.free.bind(occupancy);
  };
  const names = ({ bottom, left }: Axes) => [bottom, left].map((all) => all.map((n) => n.text.replace("\u2212", "-")).join(" "));
  const atTicks = ({ bottom, left }: Axes) => {
    for (const n of bottom) assert.deepEqual([n.anchor, n.x, n.y], ["middle", n.tick, bottom[0].y]);
    for (const n of left) assert.deepEqual([n.y, n.x], [n.tick, left[0].x]);
  };
  const whole = ["-5 -4 -3 -2 -1 0 1 2 3 4 5", "-4 -3 -2 -1 0 1 2 3 4"];
  const empty = screenAxes(view, s, 13, measure, () => true);
  assert.deepEqual(names(empty.axes), whole, "whole numbers on a computer");
  atTicks(empty.axes);
  // The curve crosses the lower border at 3 and the left one at -2.
  const rest = screenAxes(view, s, 13, measure, freeOf("(x - 3)(y + 2) = 0"));
  assert.deepEqual(names(rest.axes), ["-5 -4 -3 -2 -1 0 1 2 4 5", "-4 -3 -1 0 1 2 3 4"]);
  atTicks(rest.axes);
  assert.deepEqual([rest.axes.without!.bottom, rest.axes.without!.left].map((all) => all.map((n) => n.text)), [["3"], ["\u22122"]], "their ticks stay");
  // A slider moves the curve to other numbers: nothing blinks, and the next rest decides again.
  const other = freeOf("(x - 1)(y - 3) = 0");
  const moving = screenAxes(view, s, 13, measure, other, rest.kept);
  assert.deepEqual(names(moving.axes), names(rest.axes));
  assert.deepEqual(names(screenAxes(view, s, 13, measure, other, null).axes), ["-5 -4 -3 -2 -1 0 2 3 4 5", "-4 -3 -2 -1 0 1 2 4"]);
  // The view moves: the numbers go with the plane and stay at their ticks, and new ones come in at the border.
  const moved = screenAxes({ xMin: -4.6, xMax: 7.4, yMin: -4.2, yMax: 4.8 }, s, 13, measure, other, rest.kept);
  assert.deepEqual(names(moved.axes), ["-4 -3 -2 -1 0 1 2 4 5 6 7", "-3 -1 0 1 2 3 4"]);
  atTicks(moved.axes);
  // Another step has other numbers, so they are chosen anew.
  const near = { xMin: -1.2, xMax: 1.2, yMin: -0.9, yMax: 0.9 };
  assert.deepEqual(names(screenAxes(near, s, 13, measure, () => true, rest.kept).axes)[0], "-1.0 -0.8 -0.6 -0.4 -0.2 0 0.2 0.4 0.6 0.8 1.0");
});

test("a view with many curves keeps a scale, and one without room for any number is told", () => {
  // Number of equations and sizes at which both borders were full before.
  for (const [equation, s, scale] of [
    ["sin(x^2 + y^2) = cos(xy)", { width: 390, height: 570 }, true],
    ["sin(x^2 + y^2) = cos(xy)", { width: 390, height: 420 }, true],
    ["sin(5x) sin(5y) = 0", { width: 800, height: 650 }, true],
    ["sin(5x) sin(5y) = 0", { width: 1270, height: 760 }, true],
    ["sin(xy) = 0", { width: 844, height: 250 }, true],
    ["sin(20x) sin(20y) = 0", { width: 390, height: 570 }, false],
  ] as const) {
    const view = viewOf(firstCamera(s), s);
    const result = plot(equation, { view, depth: 11 });
    const mask = new Uint8Array(4 * s.width * s.height);
    const pixels = { width: 2 * s.width, height: 2 * s.height };
    mark(mask, pixels, result, view, 1);
    const occupancy = new Occupancy(mask, pixels, 2);
    const free = occupancy.free.bind(occupancy);
    const others = placesOf(signs(result, view, s, free), tags([{ number: 1, result, width: 2 }], view, s, free), 13);
    const all = axes(view, s, 13, (t) => 7 * t.length, without(free, others));
    assert.equal(hasScale(all), scale, `${equation} at ${s.width}: ${all.bottom.length} and ${all.left.length}`);
    for (const { text, x, y, anchor } of [...all.bottom, ...all.left]) {
      const left = anchor === "middle" ? x - 3.5 * text.length : anchor === "end" ? x - 7 * text.length : x;
      const right = left + 7 * text.length;
      assert.ok(left >= 0 && right <= s.width && y >= 6 && y <= s.height - 6);
      for (let v = Math.floor(2 * (y - 6)); v < 2 * (y + 6); v++) for (let u = Math.floor(2 * left); u < 2 * right; u++) assert.equal(mask[v * pixels.width + u], 0);
      for (const o of others) assert.ok(left >= o.left + o.width || right <= o.left || y - 6 >= o.top + o.height || y + 6 <= o.top, `${text} lies under a sign`);
    }
  }
});

test("the small preview of a figure has the numbers where the figure has them", () => {
  const view = { xMin: -5, xMax: 5, yMin: -5, yMax: 5 };
  const whole = { width: 325, height: 325 };
  const blocked = [60, 300, 140, 325] as const;
  const at = (share: number) => {
    const free = (l: number, _: number, r: number, b: number) => l / share > blocked[2] || r / share < blocked[0] || b / share < blocked[1];
    const { bottom, left } = axes(view, { width: whole.width * share, height: whole.height * share }, 9.33 * share, (t) => 5 * share * t.length, free);
    return [...bottom, ...left].map((n) => [n.text, n.anchor, n.x / share, n.y / share] as const);
  };
  const [figure, preview] = [at(1), at(0.45)];
  assert.ok(figure.length > 12);
  figure.forEach(([text, anchor, x, y], i) => {
    assert.deepEqual(preview[i].slice(0, 2), [text, anchor]);
    assert.ok(Math.hypot(preview[i][2] - x, preview[i][3] - y) < 0.01);
  });
});
