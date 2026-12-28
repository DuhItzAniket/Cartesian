// The engine of the web version with its real workers, for tests/browser.mjs.
import shapes from "../../testdata/shapes.txt?raw";
import { createEngine } from "../../src/engine/for-web.ts";
import { compareStoredShapes, readStoredShapes } from "../../src/stored-shapes.ts";

const engine = createEngine();

/** Computes every stored shape and returns those whose numbers differ. */
async function check() {
  const entries = readStoredShapes(shapes);
  let progress = 0;
  const different = await compareStoredShapes(engine, entries, () => progress++);
  return { shapes: entries.length, different: different.map((e) => e.text), progress };
}

/** Gives a long surface up and asks for a section of an earlier one. Returns times in milliseconds. */
async function giveUp() {
  const box = { xMin: -2, xMax: 2, yMin: -2, yMax: 2, zMin: -2, zMax: 2 };
  const ball = { equation: "x^2 + y^2 + z^2 = 3", box, cells: [120, 120, 120] as const };
  const { engineMilliseconds } = await engine.surface(ball);
  const controller = new AbortController();
  const long = { equation: "sin(9x) sin(9y) sin(9z) = 0.1", box, cells: [350, 350, 350] as const, megabytes: 3000 };
  const reports: number[] = [];
  const outcome = engine
    .surface(long, {
      signal: controller.signal,
      onProgress(share) {
        reports.push(share);
        if (reports.length === 3) controller.abort();
      },
    })
    .then(() => "finished", (error: Error) => error.name);
  const ended = await outcome;
  const start = performance.now();
  const cut = await engine.cut(ball, { normal: [0, 0, 1], offset: 0.5 });
  return { ended, reports, engineMilliseconds, cutMilliseconds: cut.engineMilliseconds, waited: performance.now() - start, segments: cut.segments.length / 6 };
}

Object.assign(window, { check, giveUp });
