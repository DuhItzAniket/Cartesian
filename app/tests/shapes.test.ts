// Surfaces, sections and polytopes: stored results, native code against WebAssembly, both engines, limits.
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { NativeEngine } from "../src/engine/native-engine.ts";
import type { Call } from "../src/engine/packed.ts";
import { cutCall, polytopeCall, surfaceCall } from "../src/engine/packed-space.ts";
import { PlotError, type CutResult, type Engine, type ErrorKind, type PolytopeResult, type SurfaceRequest, type SurfaceResult } from "../src/engine/types.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import { coarser, LatestSurface, type SurfaceOutcome } from "../src/space/latest.ts";
import { readStoredShapes, TOLERANCE, type StoredShape } from "../src/stored-shapes.ts";
import { FakeWorker, fakeInvoke, settled, storedShapesText, wasmEngine, wasmModule } from "./helpers.ts";

const stored = readStoredShapes(storedShapesText);
const run = { engineVersion: "0.1.0", place: "test", engineMilliseconds: 1 };
const kind = (expected: ErrorKind) => (error: unknown) => error instanceof PlotError && error.kind === expected;
const cube = (half: number) => ({ xMin: -half, xMax: half, yMin: -half, yMax: half, zMin: -half, zMax: half });

function askSurface(equation: string, more: Partial<SurfaceRequest> = {}): SurfaceRequest {
  return { equation, box: cube(1.3), cells: [16, 16, 16], ...more };
}

function callOf(entry: StoredShape): Call<SurfaceResult | CutResult | PolytopeResult> {
  if (entry.job === "surface") return surfaceCall(entry.request);
  return entry.job === "cut" ? cutCall(entry.request, entry.plane) : polytopeCall(entry.request);
}

/** Counts and sizes in the order of the file. */
function summary(entry: StoredShape, result: SurfaceResult | CutResult | PolytopeResult) {
  if (entry.job === "surface") {
    const { positions, triangles, facts } = result as SurfaceResult;
    const { components, eulerCharacteristic, borderEdges, jumpTriangles } = facts;
    return {
      counts: [positions.length / 3, triangles.length / 3, components, eulerCharacteristic, borderEdges, jumpTriangles],
      sizes: [facts.area, facts.volume ?? NaN, facts.largestDeviation ?? NaN],
    };
  }
  if (entry.job === "cut") {
    const { segments, length, area } = result as CutResult;
    return { counts: [segments.length / 6], sizes: [length, area ?? NaN] };
  }
  const { slice, sliceArea, sliceVolume } = result as PolytopeResult;
  return {
    counts: slice ? [slice.positions.length / 3, slice.edges.length / 2, slice.polygonLengths.length] : [0, 0, 0],
    sizes: [sliceArea ?? NaN, sliceVolume ?? NaN],
  };
}

/** The formula uses functions of the mathematical library, whose last digits differ between systems. */
const usesLibrary = (entry: StoredShape) =>
  entry.job === "polytope" ? entry.request.turns!.length > 0 : /sin|cos|tan|ln|e\^|\^2\.5/.test(entry.request.equation);

function near(a: number, b: number, tolerance: number, message: string): void {
  if (Number.isNaN(a) && Number.isNaN(b)) return;
  assert.ok(Math.abs(a - b) <= tolerance * Math.max(1, Math.abs(a), Math.abs(b)), `${message}: ${a} and ${b}`);
}

test("WebAssembly reproduces the stored shapes", () => {
  assert.ok(stored.length >= 30);
  const module = new WasmModule(wasmModule);
  for (const entry of stored) {
    const call = callOf(entry);
    const result = call.unpack(module.run(call.request).answer, run);
    const { counts, sizes } = summary(entry, result);
    assert.deepEqual(counts, entry.counts, entry.text);
    const tolerance = usesLibrary(entry) ? TOLERANCE : 0;
    sizes.forEach((size, i) => near(size, entry.sizes[i], tolerance, entry.text));
    if (entry.job === "surface" && !usesLibrary(entry)) {
      assert.equal((result as SurfaceResult).facts.fingerprint, entry.fingerprint, entry.text);
    }
  }
});

test("native code and WebAssembly give the same bytes, or the same shape within the tolerance", () => {
  const cwd = fileURLToPath(new URL("..", import.meta.url));
  const build = ["build", "--release", "--locked", "--quiet", "-p", "cartesian-bridge", "--bin", "check-plots"];
  execFileSync("cargo", build, { cwd, stdio: "inherit" });
  const metadata = execFileSync("cargo", ["metadata", "--format-version", "1", "--no-deps", "--offline"], { cwd, encoding: "utf8" });
  const program = join(JSON.parse(metadata).target_directory, "release", "check-plots");
  const module = new WasmModule(wasmModule);
  let [exact, close] = [0, 0];
  for (const entry of stored) {
    const call = callOf(entry);
    const { answer } = module.run(call.request);
    const { stdout, status } = spawnSync(program, ["--answer"], { input: callOf(entry).request, maxBuffer: 1 << 28 });
    assert.equal(status, 0);
    assert.ok(answer.length > 40);
    if (!usesLibrary(entry)) {
      assert.ok(stdout.equals(answer), entry.text);
      exact++;
      continue;
    }
    close++;
    const native = call.unpack(Uint8Array.from(stdout), run);
    const web = call.unpack(answer, run);
    assert.deepEqual(summary(entry, web).counts, summary(entry, native).counts, entry.text);
    const lists = (r: typeof web) =>
      "positions" in r ? [r.positions, r.normals, r.triangles] : "segments" in r ? [r.segments] : [r.body.positions, r.body.edges, r.slice!.positions, r.slice!.edges];
    lists(web).forEach((list, i) => {
      const other = lists(native)[i];
      assert.equal(list.length, other.length);
      // Single precision rounds to 6e-8 of a number; two results on both sides of a border differ by twice that.
      let worst = 0;
      for (let j = 0; j < list.length; j++) worst = Math.max(worst, Math.abs(list[j] - other[j]));
      assert.ok(worst <= 2.4e-7, `${entry.text}: ${worst}`);
    });
  }
  assert.ok(exact >= 20 && close >= 8);
});

test("steps give the same answer as one call, and their progress grows", () => {
  const module = new WasmModule(wasmModule);
  const entry = stored.find((e) => e.text.includes("11.8") && e.job === "surface")!;
  const { request } = callOf(entry);
  const steps = module.steps(request, 100_000);
  const shares: number[] = [];
  let step = steps.next();
  for (; !step.done; step = steps.next()) shares.push(step.value);
  assert.ok(shares.length > 50 && shares.every((s, i) => s <= 1 && s >= (shares[i - 1] ?? 0)));
  assert.deepEqual(step.value.answer, module.run(request).answer);
  // A job that is given up leaves nothing behind.
  module.steps(request, 1000).next();
  module.drop();
  assert.deepEqual(module.run(request).answer, step.value.answer);
});

const engines: [string, () => Engine][] = [
  ["WebAssembly", () => wasmEngine()],
  ["native", () => new NativeEngine(fakeInvoke().invoke)],
];

for (const [name, create] of engines) {
  test(`${name}: a surface is Measured or a Preview, and says what may be missing`, async () => {
    const engine = create();
    const request = askSurface("x^2 + y^2 + z^2 = 1", { measure: true });
    const ball = await engine.surface(request);
    assert.deepEqual([ball.evidence, ball.form, ball.settings, ball.usesLibraryFunctions], ["Measured", "surface", request, false]);
    const { facts } = ball;
    assert.deepEqual([facts.closed, facts.holes, facts.eulerCharacteristic, facts.borderEdges], [true, 0, 2, 0]);
    assert.ok(Math.abs(facts.area / (4 * Math.PI) - 1) < 0.02 && Math.abs(facts.volume! / ((4 / 3) * Math.PI) - 1) < 0.03);
    assert.ok(facts.testPoints === (7 * ball.triangles.length) / 3 && facts.largestDeviation! < 0.02);
    assert.ok(facts.bounds!.xMin > -1.001 && facts.bounds!.xMin < -0.99);
    assert.match(ball.notes[0], /^The formula was computed at 4,913 points of a grid with cells of 0\.16 by 0\.16 by 0\.16\. A part of the surface is found where left minus right side changes its sign between two neighbouring points\.$/);
    assert.match(ball.notes[1], /^Interval arithmetic excludes the equation from all cells that neither hold a triangle nor touch one that does\./);
    assert.deepEqual([facts.missedCells, facts.pointsBeyondEdge], [0, 0]);
    assert.match(ball.notes[2], /^From [\d,]+ test points on the triangles, the equation holds at most 0\.0\d+ away\. Between them it can be more\.$/);
    assert.equal(ball.notes.length, 3);
    // Every vertex lies on the sphere, and its normal points outwards.
    for (let i = 0; i < ball.positions.length; i += 3) {
      const p = [0, 1, 2].map((d) => ball.positions[i + d] * 2.6 - 1.3);
      const along = p.reduce((sum, x, d) => sum + x * ball.normals[i + d], 0);
      assert.ok(Math.abs(Math.hypot(...p) - 1) < 1e-3 && along > 0.99);
    }
    assert.ok(ball.triangles.every((v) => v < ball.positions.length / 3));

    const plain = await engine.surface(askSurface("z = a/x", { parameters: { a: 0.5 }, cells: [21, 9, 2] }));
    assert.deepEqual([plain.evidence, plain.form, plain.facts.holes, plain.facts.volume, plain.facts.largestDeviation], ["Preview", "height", null, null, null]);
    assert.ok(plain.notes.some((n) => n.startsWith("The formula jumps in the box, as at a pole.")));
    assert.ok(plain.notes.includes("The surface goes on outside the box."));
    const root = await engine.surface(askSurface("z = sqrt(x)", { cells: [12, 12, 2] }));
    assert.ok(root.notes.some((n) => /^At 78 of the 169 points the formula has no value\./.test(n)));
    const none = await engine.surface(askSurface("(x - 0.05)^2 + (y - 0.05)^2 + (z - 0.05)^2 = 0.0001"));
    assert.deepEqual([none.triangles.length, none.facts.bounds], [0, null]);
    assert.equal(none.facts.missedCells, null);
    assert.match(none.notes[1], /^Nothing was found\. Parts can be missing: those smaller than a cell, and parts of any size where the sign does not change/);
    // With the search, the small ball is found to be possible, and so is a large one on which the sign does not change.
    for (const [equation, least] of [["(x - 0.05)^2 + (y - 0.05)^2 + (z - 0.05)^2 = 0.0001", 1], ["(x^2 + y^2 + z^2 - 1)^2 = 0", 700]] as const) {
      const looked = await engine.surface(askSurface(equation, { measure: true }));
      assert.ok(looked.triangles.length === 0 && looked.facts.missedCells! >= least, `${equation}: ${looked.facts.missedCells}`);
      assert.match(looked.notes[1], /^Nothing was found, but this does not mean that nothing is there\. Parts of any size can be missing: in [\d,]+ cells? without triangles, for example at x = /);
    }
    engine.dispose();
  });

  test(`${name}: sections and polytopes`, async () => {
    const engine = create();
    const request = askSurface("x^2 + y^2 + z^2 = 1", { cells: [40, 40, 40] });
    const cut = await engine.cut(request, { normal: [0, 0, 2], offset: 0.6 });
    assert.equal(cut.evidence, "Preview");
    assert.ok(Math.abs(cut.length / (2 * Math.PI * Math.sqrt(0.91)) - 1) < 2e-3 && Math.abs(cut.area! / (Math.PI * 0.91) - 1) < 4e-3);
    for (let i = 2; i < cut.segments.length; i += 3) assert.ok(Math.abs(cut.segments[i] - (0.3 + 1.3) / 2.6) < 1e-6);
    await assert.rejects(engine.cut(request, { normal: [0, 0, 0], offset: 0 }), kind("view"));

    const turns = [Math.PI / 4, Math.atan(Math.SQRT1_2), Math.PI / 6].map((angle, from) => ({ from, to: 3, angle }));
    const corner = await engine.polytope({ kind: "cube", dimension: 4, circumradius: 2, turns, eye: 5, slices: [0.4], polygons: true });
    assert.deepEqual([corner.body.dimension, corner.body.counts, corner.body.polygonLengths.length], [4, [16, 32, 24, 8], 24]);
    assert.ok(corner.body.polygonLengths.every((n) => n === 4) && corner.largestError < 1e-14 && corner.last.length === 16);
    assert.deepEqual([corner.slice!.dimension, corner.slice!.counts], [3, [12, 18, 8]]);
    assert.equal(corner.sliceVolume!.toFixed(4), "8.6187");
    const sides = [...corner.slice!.polygonLengths].sort();
    assert.deepEqual(sides, [3, 3, 3, 3, 6, 6, 6, 6]);

    const plain = await engine.polytope({ kind: "simplex", dimension: 9, circumradius: 1 });
    assert.deepEqual([plain.slice, plain.sliceVolume, plain.body.counts.slice(0, 3)], [null, null, [10, 45, 120]]);
    const missed = await engine.polytope({ kind: "600-cell", dimension: 4, circumradius: 1, slices: [2] });
    assert.deepEqual([missed.slice!.dimension, missed.slice!.positions.length], [-1, 0]);
    // A plane through a cell gives the cell. A slice that is refused leaves the body and says why.
    const cell = await engine.polytope({ kind: "cube", dimension: 4, circumradius: 2, slices: [1] });
    assert.deepEqual([cell.slice!.counts, cell.sliceVolume!.toFixed(9), cell.sliceRefused], [[8, 12, 6], "8.000000000", null]);
    const refused = await engine.polytope({ kind: "cube", dimension: 4, circumradius: 2, slices: [Number.NaN] });
    assert.deepEqual([refused.body.edges.length, refused.slice], [64, null]);
    assert.match(refused.sliceRefused!, /finite position/);
    await assert.rejects(engine.polytope({ kind: "24-cell", dimension: 5, circumradius: 1 }), kind("shape"));
    await assert.rejects(engine.polytope({ kind: "cube", dimension: 4, circumradius: -1 }), kind("shape"));
    await assert.rejects(engine.polytope({ kind: "cube", dimension: 4, circumradius: 1, eye: 0.1 }), kind("shape"));
    await assert.rejects(engine.polytope({ kind: "cube", dimension: 3, circumradius: 1, slices: [0, 0, 0] }), kind("shape"));
    await assert.rejects(engine.polytope({ kind: "cube", dimension: 60, circumradius: 1 }), kind("memory"));
    await assert.rejects(engine.polytope({ kind: "cube", dimension: 22, circumradius: 1, megabytes: 100 }), kind("memory"));
    engine.dispose();
  });

  test(`${name}: refusals in space are typed`, async () => {
    const engine = create();
    await assert.rejects(engine.surface(askSurface("")), kind("empty"));
    await assert.rejects(engine.surface(askSurface("z = x + ")), kind("syntax"));
    await assert.rejects(engine.surface(askSurface("sin(x) cos(y)")), kind("expression"));
    await assert.rejects(engine.surface(askSurface("z = a x")), kind("parameter"));
    await assert.rejects(engine.surface(askSurface("z = x", { box: { ...cube(1), zMin: 1 } })), kind("view"));
    await assert.rejects(engine.surface(askSurface("z = x", { box: { ...cube(1), yMax: Infinity } })), kind("view"));
    await assert.rejects(engine.surface(askSurface("z = x", { cells: [16, 1, 16] })), kind("depth"));
    await assert.rejects(engine.surface(askSurface("x = y z", { cells: [2000, 2000, 2000] })), (error: PlotError) => {
      return error.kind === "memory" && /^This has more parts than can be numbered\./.test(error.message);
    });
    await assert.rejects(engine.surface(askSurface("x = y z", { cells: [700, 700, 700] })), (error: PlotError) => {
      return error.kind === "memory" && /^This needs at least 2,[\d]+ MB of memory; 1,024 MB are allowed\.$/.test(error.message) && error.megabytes! > 2000;
    });
    // The samples fit, the mesh does not. Nothing was reserved for it.
    await assert.rejects(engine.surface(askSurface("sin(40x) sin(40y) sin(40z) = 0", { cells: [60, 60, 60], megabytes: 4 })), kind("memory"));
    const formula = await engine.read("z = a sin x", "space");
    assert.ok(formula.ok && formula.form === "height" && formula.parameters.join() === "a");
    const cylinder = await engine.read("x^2 + y^2 = 1", "space");
    assert.ok(cylinder.ok && cylinder.form === "surface");
    const inPlane = await engine.read("z = a sin x");
    assert.ok(inPlane.ok && inPlane.form === "curve" && inPlane.parameters.join() === "a,z");
    const open = await engine.read("x^2 + y^2", "space");
    assert.ok(!open.ok);
    assert.deepEqual(open.proposals.map((p) => p.text), ["z = x^2 + y^2", "x^2 + y^2 = 0"]);
    engine.dispose();
  });
}

test("WebAssembly: a surface that is given up keeps its worker, so that sections stay fast", async () => {
  const engine = wasmEngine(true);
  const controller = new AbortController();
  const first = engine.surface(askSurface("z = x"), { signal: controller.signal });
  const second = engine.surface(askSurface("z = y"));
  await settled();
  controller.abort();
  await assert.rejects(first, { name: "AbortError" });
  await settled();
  assert.equal(FakeWorker.all.length, 1);
  assert.deepEqual([FakeWorker.all[0].terminated, FakeWorker.all[0].cancelled, FakeWorker.all[0].received], [false, [1], [1, 2]]);
  FakeWorker.all[0].release();
  assert.ok((await second).triangles.length > 0);
});

test("native: the progress is asked for while a surface is computed, and not afterwards", async () => {
  const { calls, invoke } = fakeInvoke();
  const slow: typeof invoke = async (command, args) => {
    if (command === "compute") await new Promise((resolve) => setTimeout(resolve, 350));
    return invoke(command, args);
  };
  const shares: number[] = [];
  await new NativeEngine(slow).surface(askSurface("z = x"), { onProgress: (share) => shares.push(share) });
  const asked = calls.filter((c) => c.command === "progress").length;
  assert.ok(asked >= 2 && shares.length >= 2 && shares.every((s) => s === 0.5));
  await new Promise((resolve) => setTimeout(resolve, 250));
  assert.equal(calls.filter((c) => c.command === "progress").length, asked);
});

test("a coarse surface comes first, then the wanted one, then the measured distance", async () => {
  const engine = wasmEngine();
  const outcomes: SurfaceOutcome[] = [];
  const latest = new LatestSurface(engine, (outcome) => outcomes.push(outcome), undefined, 0);
  const until = async (count: number) => {
    for (let i = 0; i < 500 && outcomes.length < count; i++) await new Promise((resolve) => setTimeout(resolve, 10));
    assert.equal(outcomes.length, count);
  };
  const request = askSurface("x^2 + y^2 + z^2 = 1", { cells: [60, 60, 60], measure: true });
  latest.request(request, "surface");
  await until(3);
  const results = outcomes.map((o) => ("result" in o ? o.result : assert.fail(String(o.error))));
  assert.deepEqual(results.map((r) => r.evidence), ["Preview", "Preview", "Measured"]);
  assert.deepEqual(outcomes.map((o) => o.final), [false, false, true]);
  assert.ok(results[0].settings.cells[0] < 40 && results[0].triangles.length < results[1].triangles.length / 2);
  assert.deepEqual(results[1].triangles, results[2].triangles);

  // A small surface needs no coarse one before it, and only the newest of several requests is finished.
  outcomes.length = 0;
  latest.request(askSurface("z = x"), "height");
  latest.request(askSurface("z = 2x"), "height");
  await until(1);
  assert.deepEqual([outcomes[0].request.equation, outcomes[0].final], ["z = 2x", true]);
  // An error ends the sequence.
  outcomes.length = 0;
  latest.request(askSurface("z = ", { cells: [60, 60, 60] }), "surface");
  await until(1);
  assert.ok("error" in outcomes[0] && outcomes[0].final);
  latest.cancel();
  engine.dispose();
});

test("the coarse grid keeps the proportions", () => {
  const request = askSurface("z = x", { cells: [400, 200, 100] });
  assert.equal(coarser(request, "height", 100_000), null);
  assert.deepEqual(coarser(request, "height", 20_000)!.cells, [199, 99, 49]);
  const three = coarser(request, "surface")!.cells;
  assert.ok((three[0] + 1) * (three[1] + 1) * (three[2] + 1) <= 45_000 && three[0] === 2 * three[1]);
});
