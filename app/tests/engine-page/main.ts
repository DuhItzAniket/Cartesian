// The engine of the web version with its real workers, for tests/browser.mjs. The page does not show shapes yet.
import shapes from "../../testdata/shapes.txt?raw";
import { createEngine } from "../../src/engine/for-web.ts";
import { readStoredShapes, TOLERANCE } from "../../src/stored-shapes.ts";

const engine = createEngine();

/** Computes every stored shape and returns those whose numbers differ. */
async function check() {
  const different: string[] = [];
  const entries = readStoredShapes(shapes);
  let progress = 0;
  for (const entry of entries) {
    let counts: number[];
    let size: number;
    if (entry.job === "surface") {
      const { positions, triangles, facts } = await engine.surface(entry.request, { onProgress: () => progress++ });
      counts = [positions.length / 3, triangles.length / 3];
      size = facts.area;
    } else if (entry.job === "cut") {
      const { segments, length } = await engine.cut(entry.request, entry.plane);
      [counts, size] = [[segments.length / 6], length];
    } else {
      const { slice, sliceArea } = await engine.polytope(entry.request);
      [counts, size] = [[(slice?.positions.length ?? 0) / 3], sliceArea ?? NaN];
    }
    const same = counts.every((n, i) => n === entry.counts[i]);
    const wanted = entry.sizes[0];
    if (!same || Math.abs(size - wanted) > TOLERANCE * Math.max(1, wanted)) different.push(`${entry.text}: ${counts} ${size}`);
  }
  return { shapes: entries.length, different, progress };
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
