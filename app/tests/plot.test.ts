import assert from "node:assert/strict";
import test from "node:test";
import type { Engine, PlotRequest, PlotResult } from "../src/engine/types.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import { LatestPlot } from "../src/plot/latest.ts";
import { packColour } from "../src/plot/draw.ts";
import { mark } from "../src/plot/raster.ts";
import { firstCamera, gridLines, gridStep, label, pan, rangeText, viewOf, zoom } from "../src/plot/view.ts";
import { readStoredPlots } from "../src/stored-plots.ts";
import { ask, plotDirectly, storedText, wasmModule } from "./helpers.ts";

const size = { width: 390, height: 520 };

test("zooming keeps the point under the pointer", () => {
  const camera = firstCamera(size);
  const point = (c: typeof camera) => {
    const view = viewOf(c, size);
    return [view.xMin + 100 * c.unitsPerPixel, view.yMax - 77 * c.unitsPerPixel];
  };
  const before = point(camera);
  const zoomed = zoom(camera, size, 3.7, 100, 77);
  point(zoomed).forEach((v, i) => assert.ok(Math.abs(v - before[i]) < 1e-12));
  assert.ok(Math.abs(camera.unitsPerPixel / zoomed.unitsPerPixel - 3.7) < 1e-12);
});

test("panning moves the picture with the pointer, and zoom has limits", () => {
  const camera = firstCamera(size);
  const moved = viewOf(pan(camera, 10, 20), size);
  const view = viewOf(camera, size);
  assert.ok(Math.abs(moved.xMin - (view.xMin - 10 * camera.unitsPerPixel)) < 1e-12);
  assert.ok(Math.abs(moved.yMin - (view.yMin + 20 * camera.unitsPerPixel)) < 1e-12);
  for (const factor of [1e30, 1e-30]) {
    const { xMin, xMax } = viewOf(zoom(camera, size, factor), size);
    assert.ok(xMax - xMin >= 0.99e-9 && xMax - xMin <= 1.01e9);
  }
});

test("grid lines are round numbers with exact labels", () => {
  assert.equal(gridStep(0.01, 72), 1);
  assert.equal(gridStep(0.05, 72), 5);
  assert.ok(Math.abs(gridStep(0.0002, 72) - 0.02) < 1e-12);
  assert.deepEqual(gridLines(-1.2, 1.1, 0.5), [-1, -0.5, 0, 0.5, 1]);
  assert.deepEqual([label(-0.5, 0.5), label(1.2000000000000002, 0.2), label(0, 1), label(30, 10)], ["\u22120.5", "1.2", "0", "30"]);
  assert.equal(label(2_000_000, 1_000_000), "2e6");
});

test("the description of a view keeps both ends apart", () => {
  assert.equal(rangeText({ xMin: -5.504, xMax: 5.504, yMin: -4.8, yMax: 4.8 }), "x from \u22125.5 to 5.5, y from \u22124.8 to 4.8");
  const deep = { xMin: -1.9140000005, xMax: -1.9139999995, yMin: 0, yMax: 1e-9 };
  assert.equal(rangeText(deep), "x from \u22121.9140000005 to \u22121.9139999995, y from 0 to 1e\u22129");
  assert.equal(rangeText({ xMin: -5e8, xMax: 5e8, yMin: -0.0001, yMax: 1e9 }), "x from \u2212500000000 to 500000000, y from 0 to 1000000000");
});

/** Marked cells against coloured pixels: no point of a marked cell may stay uncoloured. */
function assertNothingHidden(result: PlotResult, view = result.settings.view, { width, height } = size) {
  const pixels = new Uint8Array(width * height);
  mark(pixels, { width, height }, result, view, 4);
  const n = 2 ** result.settings.depth;
  const from = result.settings.view;
  let inside = 0;
  for (let i = 0; i < result.cells.length; i += 2) {
    for (const [u, v] of [[0.5, 0.5], [0.001, 0.001], [0.999, 0.001], [0.001, 0.999], [0.999, 0.999]]) {
      const x = from.xMin + ((result.cells[i] + u) / n) * (from.xMax - from.xMin);
      const y = from.yMin + ((result.cells[i + 1] + v) / n) * (from.yMax - from.yMin);
      const px = Math.floor(((x - view.xMin) / (view.xMax - view.xMin)) * width);
      const py = Math.floor(((view.yMax - y) / (view.yMax - view.yMin)) * height);
      if (px < 0 || px >= width || py < 0 || py >= height) continue;
      inside++;
      assert.equal(pixels[py * width + px], 4, `${result.settings.equation}: cell ${i / 2}`);
    }
  }
  return { inside, coloured: pixels.reduce((sum, p) => sum + (p === 4 ? 1 : 0), 0) };
}

test("the drawing hides no marked cell", () => {
  const module = new WasmModule(wasmModule);
  for (const { request } of readStoredPlots(storedText)) {
    const { inside } = assertNothingHidden(plotDirectly(module, request));
    assert.ok(inside > 0);
  }
  // Cells much smaller than a pixel, and the old result while the view has already moved.
  const fine = plotDirectly(module, ask("(x^2 + y^2 - 9)^2 = 0", { depth: 10 }));
  assertNothingHidden(fine, fine.settings.view, { width: 97, height: 61 });
  assertNothingHidden(fine, { xMin: 1.23, xMax: 4.5, yMin: -2.2, yMax: 3.1 });
  assertNothingHidden(fine, { xMin: -40, xMax: 31, yMin: -20, yMax: 30 });
});

test("the drawing marks nothing without a marked cell, and no more than one pixel beside one", () => {
  const module = new WasmModule(wasmModule);
  assert.equal(assertNothingHidden(plotDirectly(module, ask("x^2 = -1"))).coloured, 0);
  // Cells of 8 by 8 pixels on the borders of pixels are drawn exactly.
  const line = plotDirectly(module, ask("x = 1.3", { depth: 5 }));
  const { coloured } = assertNothingHidden(line, line.settings.view, { width: 256, height: 256 });
  assert.equal(coloured, line.markedCells * 64);
});

test("colours are packed in the byte order of image data", () => {
  assert.equal(packColour("#0b5a8f"), 0xff8f5a0b);
  assert.throws(() => packColour("blue"));
});

/** An engine that answers when told to. */
function manualEngine() {
  const jobs: { request: PlotRequest; signal: AbortSignal; answer: () => void }[] = [];
  const other = () => Promise.reject(new Error("not used"));
  const engine: Engine = {
    place: "test",
    dispose() {},
    read: other,
    tileBounds: other,
    signTest: other,
    plot: (request, signal) =>
      new Promise((resolve, reject) => {
        signal!.addEventListener("abort", () => reject(signal!.reason));
        jobs.push({ request, signal: signal!, answer: () => resolve({ settings: request } as PlotResult) });
      }),
  };
  return { engine, jobs };
}
const settled = () => new Promise((resolve) => setTimeout(resolve, 0));

test("while the view moves, running plots are shown and only the newest waiting one follows", async () => {
  const { engine, jobs } = manualEngine();
  const shown: number[] = [];
  const latest = new LatestPlot(engine, (o) => shown.push("result" in o ? o.result.settings.view.xMin : NaN));
  const at = (xMin: number) => ask("x = y", { view: { xMin, xMax: 9, yMin: 0, yMax: 1 } });
  for (const xMin of [1, 2, 3, 4]) latest.request(at(xMin));
  assert.equal(jobs.length, 1);
  jobs[0].answer();
  await settled();
  assert.deepEqual([shown, jobs.length, jobs[1].request.view.xMin], [[1], 2, 4]);
  jobs[1].answer();
  await settled();
  assert.deepEqual([shown, jobs.length], [[1, 4], 2]);
});

test("a new equation or depth aborts the running plot, whose answer is never shown", async () => {
  const { engine, jobs } = manualEngine();
  const shown: string[] = [];
  const latest = new LatestPlot(engine, (o) => shown.push("result" in o ? o.result.settings.equation : "error"));
  latest.request(ask("x = 1"));
  latest.request(ask("x = 1", { view: { xMin: 0, xMax: 1, yMin: 0, yMax: 1 } }));
  latest.request(ask("x = 2"));
  latest.request(ask("x = 2", { depth: 7 }));
  latest.request(ask("x = 2", { depth: 7, method: "affine" }));
  // Other values of the parameters wait like another view: the picture follows the slider.
  latest.request(ask("x = 2", { depth: 7, method: "affine", parameters: { a: 1 } }));
  assert.deepEqual(jobs.map((j) => j.signal.aborted), [true, true, true, false]);
  jobs.forEach((j) => j.answer());
  await settled();
  assert.deepEqual([shown, jobs.length], [["x = 2"], 5]);
});

test("a slow plot of a former view is aborted, a fast one is not", async () => {
  const { engine, jobs } = manualEngine();
  let time = 0;
  const shown: number[] = [];
  const latest = new LatestPlot(engine, (o) => shown.push(o.request.view.xMin), () => time);
  const at = (xMin: number) => ask("x = y", { view: { xMin, xMax: 9, yMin: 0, yMax: 1 } });
  latest.request(at(1));
  time = 900;
  latest.request(at(2));
  assert.deepEqual([jobs.length, jobs[0].signal.aborted], [1, false]);
  time = 1100;
  latest.request(at(3));
  assert.deepEqual([jobs.length, jobs[0].signal.aborted], [2, true]);
  jobs.forEach((j) => j.answer());
  await settled();
  assert.deepEqual([shown, jobs.length], [[3], 2]);
});
