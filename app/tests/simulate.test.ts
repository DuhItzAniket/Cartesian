// Systems and runs: both engines against known solutions and the stored runs, the follower, and saved runs in files.
import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { NativeEngine } from "../src/engine/native-engine.ts";
import { arrowsCall, moreCall, openCall, systemCall } from "../src/engine/packed-run.ts";
import { PlotError, type Engine, type ErrorKind, type RunPart, type RunRequest, type System } from "../src/engine/types.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import { LONGEST } from "../src/files/lines.ts";
import { readProject, writeProject } from "../src/project/format.ts";
import { newProject, parameterOf, type Project } from "../src/project/project.ts";
import { projectOfSystem, systemExamples } from "../src/simulate/examples.ts";
import { RunFollower, type FollowedRun } from "../src/simulate/follower.ts";
import { newSystem, requestOf } from "../src/simulate/system.ts";
import { endWords, warningWords } from "../src/simulate/words.ts";
import { compareStoredRuns, isAsStored, readStoredRuns, runToEnd } from "../src/stored-runs.ts";
import { FakeWorker, fakeInvoke, settled, wasmEngine, wasmModule } from "./helpers.ts";

const stored = readStoredRuns(readFileSync(new URL("../testdata/runs.txt", import.meta.url), "utf8"));
const kind = (expected: ErrorKind) => (error: unknown) => error instanceof PlotError && error.kind === expected;
const near = (a: number, b: number, most: number) => assert.ok(Math.abs(a - b) <= most, `${a} and ${b}`);
const versions = { application: "1.2.3", engine: "0.1.0" };
const oscillator: RunRequest = { system: "x'' = -x\nx(0) = 1\nE = x'^2/2 + x^2/2", parameters: { "x'(0)": 0 }, end: 20, rows: 2000 };
const lorenz: RunRequest = {
  system: "x' = σ(y - x); y' = x(ρ - z) - y; z' = x y - β z",
  parameters: { sigma: 10, rho: 28, beta: 8 / 3, "x(0)": 1, "y(0)": 1, "z(0)": 1 },
  end: 40,
  rows: 8000,
};

const engines: [string, () => Engine][] = [
  ["WebAssembly", () => wasmEngine()],
  ["native, answer as a buffer", () => new NativeEngine(fakeInvoke().invoke)],
  ["native, answer as numbers", () => new NativeEngine(fakeInvoke((bytes) => [...bytes]).invoke)],
];

for (const [name, create] of engines) {
  test(`${name}: a system is read, with letters for what is missing`, async () => {
    const engine = create();
    const system = await engine.readSystem("# Oscillator\nx'' = -ω^2 x\n\nE = x'^2/2 + ω^2 x^2/2; x >= -3");
    assert.ok(system.ok);
    assert.deepEqual([system.kind, system.independent, system.from, system.conditions], ["equations", "t", 0, 1]);
    assert.deepEqual(system.states.map((s) => [s.name, s.of, s.order, s.letter]), [["x", "x", 0, "x(0)"], ["x'", "x", 1, "x'(0)"]]);
    assert.deepEqual([system.parameters, system.proposals], [["omega", "x(0)", "x'(0)"], [1, 1, 0]]);
    assert.deepEqual(system.letters, [["name", "ω", null], ["row", ["name", "x", null], ["brackets", ["number", "0"]]], ["row", ["name", "x′", null], ["brackets", ["number", "0"]]]]);
    assert.deepEqual(system.statements.map((s) => [s.role, s.name, s.order, s.line, s.text]), [
      ["derivative", "x", 2, 1, "x'' = -omega^2*x"],
      ["definition", "E", 0, 3, "E = x'^2/2 + omega^2*x^2/2"],
      ["condition", null, 0, 3, "x >= -3"],
    ]);
    assert.deepEqual(system.quantities, [{ name: "E", tree: ["name", "E", null] }]);
    // The first values of a project are those that the engine proposes.
    const project = newProject();
    assert.deepEqual(system.parameters.map((n) => parameterOf(project, n).value), system.proposals);
    const problem = await engine.readSystem("x' = x\n  y = z'");
    assert.ok(!problem.ok);
    assert.deepEqual([problem.kind, problem.line, problem.position, problem.proposals], ["syntax", 1, 14, []]);
    const empty = await engine.readSystem("");
    assert.ok(!empty.ok && empty.kind === "empty");
    await assert.rejects(engine.readSystem("x".repeat(16_001)), kind("too-long"));
    engine.dispose();
  });

  test(`${name}: a run is opened, goes on in pieces, and is Measured at the end`, async () => {
    const engine = create();
    const opened = await engine.openRun({ ...oscillator, rates: true });
    assert.deepEqual([opened.states, opened.columns, opened.rates, opened.from, opened.end, opened.evaluationsPerStep], [2, 3, 3, 0, 20, 6]);
    assert.ok(opened.bytes > 1e6);
    const before = await engine.continueRun(opened.run, 0, 0);
    assert.deepEqual([before.rowsComputed, before.ended, before.phase, before.evidence, before.step, before.agreesUntil], [0, null, "running", "Preview", null, null]);
    const rows: number[] = [];
    const phases = new Set<string>();
    let part: RunPart;
    do {
      part = await engine.continueRun(opened.run, rows.length / 7, 5);
      assert.ok(part.share >= 0 && part.share <= 1);
      assert.equal(part.firstRow, rows.length / 7);
      phases.add(part.phase);
      rows.push(...part.rows);
    } while (!part.done);
    assert.deepEqual([...phases], ["running", "comparing", "done"]);
    assert.deepEqual([part.evidence, part.ended, part.width, part.rowsComputed, rows.length], ["Measured", "finished", 7, 2001, 7 * 2001]);
    assert.deepEqual([part.warnings, part.finerWarnings, part.failed, part.comparisonLeftOut, part.offRaster], [[], [], null, false, false]);
    assert.deepEqual([part.time, part.endedAt, part.finerEndedAt, part.agreesUntil, part.interval, part.share], [20, 20, 20, 20, 0.01, 1]);
    assert.equal(part.method, "Dormand-Prince 5(4)");
    assert.equal(part.place, engine.place);
    for (let i = 0; i < rows.length; i += 7) {
      const [t, x, v, energy, xRate, vRate] = rows.slice(i, i + 7);
      near(t, i / 700, 1e-12);
      near(x, Math.cos(t), 5e-8);
      near(v, -Math.sin(t), 5e-8);
      near(energy, 0.5, 1e-7);
      assert.deepEqual([xRate, vRate], [v, -x]);
    }
    const [x, , energy] = part.facts;
    assert.ok(x.difference! > 1e-9 && x.difference! < 5e-8 && part.largestShare! < 5e-8);
    assert.ok(energy.first === 0.5 && energy.change > 0 && energy.change < 1e-7);
    assert.ok(part.counts.steps > 200 && part.finerCounts.steps >= 5000 && part.counts.evaluations > 6 * part.counts.steps);
    await engine.closeRun(opened.run);
    await engine.closeRun(opened.run);
    await assert.rejects(engine.continueRun(opened.run, 0, 1), kind("run"));
    engine.dispose();
  });

  test(`${name}: refusals are typed and say where`, async () => {
    const engine = create();
    const refused = (change: Partial<RunRequest>, expected: ErrorKind) => assert.rejects(engine.openRun({ ...oscillator, ...change }), kind(expected));
    await refused({ parameters: {} }, "parameter");
    await refused({ end: 0 }, "view");
    await refused({ rows: 1 }, "depth");
    await refused({ tolerance: 1 }, "depth");
    await refused({ system: "x = 3" }, "system");
    await refused({ system: "x' = (" }, "syntax");
    const start = await engine.openRun({ ...oscillator, system: "x'' = -10\nx(0) = -1\nx >= 0" }).catch((e: PlotError) => e);
    assert.ok(start instanceof PlotError);
    assert.deepEqual([start.kind, start.line, start.position], ["start", 2, 20]);
    const memory = await engine.openRun({ ...oscillator, megabytes: 1 }).catch((e: PlotError) => e);
    assert.ok(memory instanceof PlotError && memory.kind === "memory" && memory.megabytes! > 1);
    await engine.openRun({ ...oscillator, megabytes: memory.megabytes! });
    engine.dispose();
  });

  test(`${name}: a saved run goes on with the same numbers`, async () => {
    const engine = create();
    const { run } = await engine.openRun(lorenz);
    await engine.continueRun(run, 0, 30);
    const bytes = await engine.saveRun(run);
    const end = async (run: number) => {
      const { engineMilliseconds: _, ...part } = await engine.continueRun(run, 0, 1_000_000);
      return part;
    };
    const again = await engine.restoreRun(bytes, lorenz);
    assert.notEqual(again.run, run);
    assert.deepEqual(await end(again.run), await end(run));
    // It belongs to this system with these values, and to no other.
    for (const other of [oscillator, { ...lorenz, end: 41 }, { ...lorenz, parameters: { ...lorenz.parameters, rho: 27 } }]) {
      await assert.rejects(engine.restoreRun(bytes, other), (e: PlotError) => kind("saved")(e) && /belongs to another system/.test(e.message));
    }
    bytes[500] ^= 1;
    await assert.rejects(engine.restoreRun(bytes, lorenz), kind("saved"));
    await assert.rejects(engine.restoreRun(new Uint8Array(3_000_001), lorenz), kind("saved"));
    engine.dispose();
  });

  test(`${name}: arrows of a system and of slopes`, async () => {
    const engine = create();
    const view = { xMin: -1, xMax: 1, yMin: -1, yMax: 1 };
    const turning = await engine.arrows({ system: "x' = y\ny' = -a x", parameters: { a: 1 }, time: 0, across: 0, upwards: 1, values: [0, 0], view, columns: 2, rows: 2 });
    assert.deepEqual([...turning.arrows], [-0.5, 0.5, -0.5, -0.5, 0.5, 0.5, 0.5, -0.5]);
    assert.deepEqual([turning.evidence, turning.undefinedPoints, turning.usesLibraryFunctions], ["Preview", 0, false]);
    const slopes = await engine.arrows({ system: "y' = ln(x)", time: 0, across: null, upwards: 0, values: [0], view, columns: 2, rows: 3 });
    assert.deepEqual([slopes.undefinedPoints, slopes.arrows[2], slopes.arrows[3]], [3, 1, Math.fround(Math.log(0.5))]);
    await assert.rejects(engine.arrows({ ...slopes.settings, columns: 1000 }), kind("depth"));
    engine.dispose();
  });
}

test("WebAssembly reproduces the stored runs", async () => {
  assert.equal(stored.length, 11);
  const engine = wasmEngine();
  assert.deepEqual(await compareStoredRuns(engine, stored), []);
  const changed = { ...stored[0], last: stored[0].last.map((v, i) => (i === 1 ? v + 1e-8 : v)) };
  assert.deepEqual(await compareStoredRuns(engine, [changed]), [changed], "a difference is found");
  const part = await runToEnd(engine, stored[0].request);
  assert.ok(isAsStored(stored[0], part) && part.rows.length === 3);
  engine.dispose();
});

test("native code and WebAssembly read systems and compute arrows alike", () => {
  const cwd = fileURLToPath(new URL("..", import.meta.url));
  execFileSync("cargo", ["build", "--release", "--locked", "--quiet", "-p", "cartesian-bridge", "--bin", "check-plots"], { cwd, stdio: "inherit" });
  const metadata = execFileSync("cargo", ["metadata", "--format-version", "1", "--no-deps", "--offline"], { cwd, encoding: "utf8" });
  const program = join(JSON.parse(metadata).target_directory, "release", "check-plots");
  const module = new WasmModule(wasmModule);
  const view = { xMin: -3, xMax: 3, yMin: -2, yMax: 2 };
  const texts = [...systemExamples.map((e) => e.lines.join("\n")), String.raw`\ddot{x} = -\frac{x}{2}; \dot{x}(0) = 1`, "x' = x(t-1)", "u_t = u_xx"];
  const requests = [
    ...texts.map((text) => () => systemCall(text).request),
    () => arrowsCall({ system: "x' = x - x^3/3 - y\ny' = (x + 0.7 - 0.8y)/12.5", time: 0, across: 0, upwards: 1, values: [0, 0], view, columns: 30, rows: 20 }).request,
  ];
  for (const request of requests) {
    const { stdout, status } = spawnSync(program, ["--answer"], { input: request(), maxBuffer: 1 << 26 });
    assert.equal(status, 0);
    assert.ok(stdout.equals(module.run(request()).answer));
  }
});

test("steps of a request give the same answer as one call", () => {
  const module = new WasmModule(wasmModule);
  const open = () => openCall(lorenz).unpack(module.run(openCall(lorenz).request).answer, { engineVersion: "", place: "", engineMilliseconds: 1 }).run;
  const [a, b] = [open(), open()];
  const steps = module.steps(moreCall(a, 0, 1000).request, 20_000);
  const shares: number[] = [];
  let step = steps.next();
  for (; !step.done; step = steps.next()) shares.push(step.value);
  assert.ok(shares.length > 5 && shares.every((s, i) => s <= 1 && s >= (shares[i - 1] ?? 0)));
  assert.deepEqual(step.value.answer, module.run(moreCall(b, 0, 1000).request).answer);
});

test("WebAssembly: a withdrawn piece leaves the run open with all its rows", async () => {
  const engine = wasmEngine(true);
  const release = async <T>(answer: Promise<T>): Promise<T> => {
    await settled();
    FakeWorker.all.forEach((w) => w.release());
    return answer;
  };
  const { run } = await release(engine.openRun(oscillator));
  const controller = new AbortController();
  const withdrawn = engine.continueRun(run, 0, 1, controller.signal);
  await settled();
  controller.abort();
  await assert.rejects(withdrawn, { name: "AbortError" });
  const part = await release(engine.continueRun(run, 0, 10_000));
  assert.deepEqual([part.rowsComputed, part.evidence, FakeWorker.all.length, FakeWorker.all[0].terminated], [2001, "Measured", 1, false]);
  engine.dispose();
});

test("e^t does not end, but the numbers do", async () => {
  const engine = wasmEngine();
  const part = await runToEnd(engine, { system: "x' = x; x(0) = 1", end: 800, rows: 100 });
  assert.deepEqual([part.ended, part.failed, part.evidence], ["overflow", 0, "Preview"]);
  const sudden = await runToEnd(engine, { system: "x' = x^2; x(0) = 1", end: 2, rows: 100 });
  assert.deepEqual([sudden.ended, sudden.failed], ["blow-up", 0]);
  engine.dispose();
});

test("every example runs to its end", async () => {
  const engine = wasmEngine();
  for (const example of systemExamples) {
    const project = projectOfSystem(example);
    const text = project.system!.lines.join("\n");
    const system = (await engine.readSystem(text)) as System;
    assert.ok(system.ok, example.title);
    assert.deepEqual([...system.parameters].sort(), Object.keys(example.parameters).sort(), example.title);
    const values = Object.fromEntries(system.parameters.map((n) => [n, parameterOf(project, n).value]));
    assert.deepEqual(values, Object.fromEntries(Object.entries(example.parameters)));
    const part = await runToEnd(engine, requestOf(project.system!, values));
    assert.equal(part.evidence, example.title === "Lorenz" ? "Preview" : "Measured", example.title);
    assert.equal(part.ended, example.title === "Throw" ? "condition" : "finished", example.title);
    const file = writeProject(project, null, versions);
    assert.deepEqual(readProject(file).project.system, project.system);
  }
  engine.dispose();
});

test("every warning and every end has its words", () => {
  assert.equal(Object.values(warningWords).filter(({ word, more }) => word.length < 25 && more.endsWith(".")).length, 6);
  const both = (ended: RunPart["ended"], failed: number | null = null) => endWords({ ended, failed }, "t = 3.2", (i) => ["x", "x′"][i]);
  const words = (...of: Parameters<typeof both>) => both(...of)?.whole ?? null;
  assert.deepEqual([words(null), words("finished"), words("condition"), words("blow-up", 0)], [null, null, "A condition ends the run at t = 3.2", "x grows without bound near t = 3.2"]);
  // What stands in the line is shorter, and not stronger.
  assert.deepEqual([both("condition"), both("blow-up", 0), both("overflow", 0)].map((w) => w!.short), ["ends at t = 3.2", "unbounded near t = 3.2", "too large from t = 3.2"]);
  // The solution itself may be finite there.
  assert.equal(words("overflow", 0), "x is too large for the numbers of a computer from t = 3.2");
  // The unknown has a value there; its rate has none.
  assert.equal(words("undefined", 0), "x′ has no value at t = 3.2");
  assert.deepEqual([words("undefined", 1), words("undefined"), words("step-too-small")], ["x″ has no value at t = 3.2", "A right side has no value at t = 3.2", "No solution found beyond t = 3.2"]);
});

// The follower ----------------------------------------------------------------------------------------------

/** Notes the calls of an engine and lets a test change answers. */
function watched(engine: Engine, more: (part: RunPart, n: number) => RunPart = (p) => p) {
  const calls: string[] = [];
  const budgets: number[] = [];
  const opened: RunRequest[] = [];
  const spy = {
    openRun: async (request: RunRequest) => (calls.push("open"), opened.push(request), engine.openRun(request)),
    continueRun: async (run: number, from: number, budget: number) => {
      calls.push("more");
      budgets.push(budget);
      // As with a real worker, other things happen between a question and its answer.
      await settled();
      return more(await engine.continueRun(run, from, budget), budgets.length);
    },
    closeRun: async (run: number) => (calls.push("close"), engine.closeRun(run)),
    saveRun: (run: number) => engine.saveRun(run),
    restoreRun: async (bytes: Uint8Array<ArrayBuffer>, request: RunRequest) => (calls.push("restore"), engine.restoreRun(bytes, request)),
  };
  return { engine: spy as unknown as Engine, calls, budgets, opened };
}

async function until(condition: () => boolean): Promise<void> {
  for (let i = 0; i < 2000 && !condition(); i++) await new Promise((resolve) => setTimeout(resolve, 1));
  assert.ok(condition(), "it took too long");
}

const unwanted = (error: unknown) => assert.fail(String(error));

test("the follower hands over all rows and adapts its requests to the device", async () => {
  // A device that takes 400 ms for the first answer, and 1 ms for all others.
  const spy = watched(wasmEngine(), (part, n) => ({ ...part, engineMilliseconds: n === 1 ? 400 : 1 }));
  const shown: FollowedRun[] = [];
  const follower = new RunFollower(spy.engine, (run) => shown.push(run), unwanted);
  const long = { ...lorenz, longestStep: 0.001 };
  follower.start(long);
  await until(() => shown.at(-1)?.part.done === true);
  assert.deepEqual(spy.budgets.slice(0, 4), [200, 50, 200, 800]);
  const last = shown.at(-1)!;
  assert.deepEqual([last.rowCount, last.rows.length, last.moving, last.request], [8001, 4 * 8001, false, long]);
  assert.ok(shown.every((s, i) => s.rowCount >= (shown[i - 1]?.rowCount ?? 0)));
  for (let i = 0; i < 8001; i++) near(last.rows[4 * i], i * 0.005, 1e-9);
  const engine = wasmEngine();
  const direct = await runToEnd(engine, long);
  assert.deepEqual([...last.rows.slice(-4)], [...direct.rows]);
  const asked = spy.calls.length;
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.equal(spy.calls.length, asked, "a run that is complete asks for nothing more");
  follower.stop();
  assert.equal(spy.calls.at(-1), "close");
});

test("while a value moves only the newest request is kept, and a compared run follows", async () => {
  const spy = watched(wasmEngine());
  const shown: FollowedRun[] = [];
  const follower = new RunFollower(spy.engine, (run) => shown.push(run), unwanted, { rest: 30 });
  for (let i = 1; i <= 50; i++) follower.start({ ...oscillator, parameters: { "x'(0)": i } }, true);
  await until(() => shown.at(-1)?.part.evidence === "Measured");
  assert.deepEqual(spy.opened.map((r) => [r.parameters!["x'(0)"], r.compare]), [[1, false], [50, false], [50, undefined]]);
  assert.ok(shown.slice(0, -1).some((s) => s.moving) && !shown.at(-1)!.moving);
  // Every opened run but the last was closed.
  assert.equal(spy.calls.filter((c) => c === "close").length, 2);
  // Every run was seen at least once.
  assert.deepEqual([...new Set(shown.map((s) => s.request.parameters!["x'(0)"]))], [1, 50]);
  follower.stop();
});

test("a pause sends no request, and the run goes on where it was", async () => {
  // Slow answers, so that the run does not end at once.
  const spy = watched(wasmEngine(), (part) => ({ ...part, engineMilliseconds: 1e6 }));
  const shown: FollowedRun[] = [];
  const follower = new RunFollower(spy.engine, (run) => shown.push(run), unwanted);
  follower.start({ ...lorenz, longestStep: 0.0005 });
  await until(() => shown.length >= 3);
  follower.pause();
  await new Promise((resolve) => setTimeout(resolve, 20));
  const [asked, rows] = [spy.calls.length, shown.at(-1)!.rowCount];
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.ok(spy.calls.length === asked && follower.paused && !shown.at(-1)!.part.done);
  const bytes = await follower.save();
  follower.resume();
  await until(() => shown.at(-1)!.rowCount > rows);
  assert.equal(spy.opened.length, 1);
  follower.stop();
  // The saved state goes on after a new start of the application.
  const other = watched(wasmEngine());
  const later: FollowedRun[] = [];
  const next = new RunFollower(other.engine, (run) => later.push(run), unwanted);
  await next.restore({ ...lorenz, longestStep: 0.0005 }, bytes);
  await until(() => later.length > 0);
  assert.ok(later[0].part.firstRow === 0 && later[0].rowCount >= rows && later[0].rows[0] === 0);
  bytes[99] ^= 1;
  await assert.rejects(next.restore(oscillator, bytes), kind("saved"));
  await until(() => later.at(-1)!.part.evidence === "Measured");
  assert.deepEqual(other.calls.filter((c) => c === "open" || c === "restore"), ["restore", "restore", "open"]);
  next.stop();
});

test("faults are handed over, and a run that was lost starts again once", async () => {
  const errors: unknown[] = [];
  const shown: FollowedRun[] = [];
  const engine = wasmEngine();
  const spy = watched(engine, (part) => ({ ...part, engineMilliseconds: 1e6 }));
  const follower = new RunFollower(spy.engine, (run) => shown.push(run), (e) => errors.push(e));
  follower.start({ ...oscillator, system: "x = 3" });
  await until(() => errors.length === 1);
  assert.ok(kind("system")(errors[0]) && shown.length === 0);
  const long = { ...lorenz, longestStep: 0.0005 };
  follower.start(long);
  await until(() => shown.length >= 2);
  // Four other runs push it out.
  for (let i = 0; i < 4; i++) await engine.openRun(oscillator);
  await until(() => spy.opened.length === 3);
  await until(() => shown.at(-1)!.rowCount > 0);
  assert.equal(errors.length, 1);
  follower.stop();
  const broken = { ...spy.engine, openRun: spy.engine.openRun, continueRun: () => Promise.reject(new PlotError("run", "This run is closed.")) } as Engine;
  const second = new RunFollower(broken, unwanted, (e) => errors.push(e));
  second.start(oscillator);
  await until(() => errors.length === 2);
  assert.ok(kind("run")(errors[1]));
});

test("a run that is stopped while it is opened is closed and not shown", async () => {
  const spy = watched(wasmEngine());
  const shown: FollowedRun[] = [];
  const follower = new RunFollower(spy.engine, (run) => shown.push(run), unwanted);
  follower.start(oscillator);
  follower.stop();
  await until(() => spy.calls.includes("close"));
  await new Promise((resolve) => setTimeout(resolve, 20));
  assert.deepEqual([spy.calls, shown.length], [["open", "close"], 0]);
  // The same for a saved run, whose promise must not stay open.
  follower.start(oscillator);
  await until(() => shown.at(-1)?.part.done === true);
  const bytes = await follower.save();
  const restored = follower.restore(oscillator, bytes);
  follower.stop();
  await assert.rejects(restored, { name: "AbortError" });
  await until(() => spy.calls.filter((c) => c === "close").length === 3);
  // And it can be started again at once.
  follower.start(lorenz);
  follower.stop();
  follower.start(oscillator);
  await until(() => shown.at(-1)?.part.evidence === "Measured");
  assert.ok(shown.every((s) => s.request === oscillator));
  follower.stop();
});

test("a saved run of another system is not shown, and the wanted one is computed", async () => {
  const shown: FollowedRun[] = [];
  const follower = new RunFollower(wasmEngine(), (run) => shown.push(run), unwanted);
  follower.start({ ...oscillator, system: "x'' = -4x\nx(0) = 7\nE = x" });
  await until(() => shown.at(-1)?.part.done === true);
  const bytes = await follower.save();
  const before = shown.length;
  await assert.rejects(follower.restore(oscillator, bytes), kind("saved"));
  await until(() => shown.length > before && shown.at(-1)!.part.done);
  assert.ok(shown.slice(before).every((s) => s.request === oscillator && s.rows[1] === 1));
  follower.stop();
});

test("a run whose answer fails is closed", async () => {
  const errors: unknown[] = [];
  const spy = watched(wasmEngine(), () => {
    throw new Error("incomplete");
  });
  const follower = new RunFollower(spy.engine, unwanted, (e) => errors.push(e));
  follower.start(oscillator);
  await until(() => errors.length === 1);
  assert.deepEqual(spy.calls, ["open", "more", "close"]);
});

// Saved runs in project files ---------------------------------------------------------------------------------

test("a run in a project file survives, and a damaged one is named and left out", () => {
  const project: Project = { ...newProject(), system: newSystem(["x'' = -x"]), picture: "simulate" };
  const plain = writeProject(project, null, versions);
  for (const length of [1, 2, 3, 749, 750, 751, 100_000, 3_000_000]) {
    const run = Uint8Array.from({ length }, (_, i) => (i * 131 + (i >> 8)) & 255);
    const text = writeProject(project, null, versions, run);
    assert.ok(text.startsWith(plain) && text.split("\n").every((l) => l.length <= 1007));
    const read = readProject(text);
    assert.deepEqual(read.notes, []);
    assert.deepEqual(read.run, run);
    assert.deepEqual(read.project.system, project.system);
  }
  assert.equal(readProject(plain).run, null);
  const text = writeProject(project, null, versions, Uint8Array.of(1, 2, 3, 4));
  for (const broken of [text.replace("bytes = 4", "bytes = 5"), text.replace("bytes = 4\n", ""), text.replace("data = A", "data = ?"), text.replace("data = ", "date = "), text.replace(/data = .*\n/, "")]) {
    const { run, notes, project: read } = readProject(broken);
    assert.ok(run === null && notes.length === 1 && /the saved run is damaged/.test(notes[0]), broken);
    assert.deepEqual(read.system, project.system);
  }
  // Without a system a run means nothing, and it is not written.
  const flat = newProject(["y = x"]);
  assert.ok(!writeProject(flat, null, versions, Uint8Array.of(1)).includes("[run]"));
  assert.equal(readProject("cartesian-project 3\n[equation 1]\nformula = y = x\n[run]\nbytes = 1\ndata = AQ==\n").run, null);
});

test("a run that would make the file too large to be opened is left out", () => {
  const column = Array.from({ length: 10_000 }, (_, i) => -Math.PI * 10 ** -101 * (i + 1) ** 0.5);
  const data = { name: "a", labels: ["", "", ""], shown: true, columns: [column, column, column] };
  const project = { ...newProject(), system: newSystem(["x'' = -x"]), data } as unknown as Project;
  const text = writeProject(project, null, versions, new Uint8Array(3_000_000));
  assert.ok(!text.includes("[run]") && text.length < LONGEST);
  assert.ok(readProject(text).project.data);
});

test("the size of a file is counted in bytes, as the application does when it opens one", () => {
  // 15,000 characters with 45,000 bytes, and data beside them.
  const column = Array.from({ length: 5200 }, (_, i) => -Math.PI * (i + 1));
  const data = { name: "a", labels: ["", ""], shown: true, columns: [column, column] };
  const system = newSystem([`# ${"漢".repeat(15_000)}`, "x'' = -x"]);
  const project = (rows: number) =>
    ({ ...newProject(), system, data: { ...data, columns: data.columns.map((c) => c.slice(0, rows)) } }) as unknown as Project;
  const run = new Uint8Array(3_000_000);
  let [kept, left] = [0, 0];
  for (let rows = 100; rows <= 5200; rows += 100) {
    const text = writeProject(project(rows), null, versions, run);
    assert.ok(Buffer.byteLength(text) <= LONGEST, `${rows} rows: ${Buffer.byteLength(text)} bytes`);
    if (text.includes("[run]")) kept++;
    else left++;
  }
  assert.ok(kept > 0 && left > 0, `${kept} and ${left}`);
});

test("a file keeps every system that the engine reads", async () => {
  const engine = wasmEngine();
  const terms = Array.from({ length: 30 }, (_, i) => `q_${i} = ${"1 + ".repeat(10)}${i}`);
  const inOneLine = ["x' = -x", ...terms].join("; ");
  const commented = ["x' = -x", ...Array.from({ length: 100 }, (_, i) => `# Note ${i}`), ...terms, "x(0) = 2"];
  assert.ok(inOneLine.length > 1000);
  for (const lines of [[inOneLine], commented]) {
    const project: Project = { ...newProject(), system: newSystem(lines), picture: "simulate" };
    assert.ok((await engine.readSystem(lines.join("\n"))).ok);
    const { project: read, notes } = readProject(writeProject(project, null, versions));
    assert.deepEqual([read.system!.lines, notes], [lines, []]);
  }
  // Beyond what the engine reads, lines are left out and named.
  const { project, notes } = readProject(`cartesian-project 3\n[system]\nformula = x' = -x\nformula = # ${"y".repeat(15_999)}\n`);
  assert.deepEqual([project.system!.lines, notes.length], [["x' = -x"], 1]);
  engine.dispose();
});
