// The search for laws from the page down to the engine, and what the page keeps of it.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { addLaw } from "../src/data/add-law.ts";
import { changeData, newData } from "../src/data/data.ts";
import { NativeEngine } from "../src/engine/native-engine.ts";
import { lawsCall } from "../src/engine/packed-laws.ts";
import { PlotError, type Engine, type Law, type LawsResult } from "../src/engine/types.ts";
import { addEquation, changeParameter, newProject, parameterOf, type Project } from "../src/project/project.ts";
import { FakeWorker, fakeInvoke, settled, square, wasmEngine } from "./helpers.ts";

/** x, y and perhaps uncertainties of every case of testdata/laws.txt, and the first law of the reference in Python. */
const references = new Map<string, { structure: string; constants: number[] }>();
const cases = new Map(
  readFileSync(new URL("../testdata/laws.txt", import.meta.url), "utf8")
    .split(/^case /m)
    .slice(1)
    .map((text) => {
      const [name, ...lines] = text.trim().split("\n");
      const law = / structure=(\S+) .* constants=(\S+)/.exec(lines.at(-1)!);
      if (law) references.set(name, { structure: law[1], constants: law[2].split(",").map(Number) });
      return [name, lines.slice(0, -1).map((l) => l.split(" ").map(Number))] as const;
    }),
);
const boyle = cases.get("boyle")!;
const search = (engine: Engine, name: string, keep?: number) => engine.laws({ columns: cases.get(name)!, keep });

for (const [name, create] of [["WebAssembly", () => wasmEngine()], ["native", () => new NativeEngine(fakeInvoke().invoke)]] as [string, () => Engine][]) {
  test(`${name}: the law of Boyle`, async () => {
    const engine = create();
    const request = { columns: boyle };
    const result = await engine.laws(request);
    assert.ok(result.outcome === "law" && result.evidence === "Measured");
    const [first, ...others] = result.laws;
    assert.deepEqual([first.structure, first.text, first.letters, first.close, first.chiSquared], ["C*x^-1", "y = 1406.9/x", "y = {0}/x", true, null]);
    assert.deepEqual(first.tree, ["row", ["name", "y", null], ["sign", "="], ["fraction", ["number", "1406.9"], ["name", "x", null]]]);
    assert.ok(Math.abs(first.constants[0] - 1406.904039) < 1e-3);
    assert.equal(first.equation, `y = ${first.constants[0]}/x`);
    const rest = boyle[0].map((x, i) => boyle[1][i] - first.constants[0] / x);
    assert.ok(rest.every((r, i) => Math.abs(r - first.residuals[i]) < 1e-12));
    assert.ok(Math.abs(Math.sqrt(rest.reduce((s, r) => s + r * r, 0) / rest.length) - first.deviation) < 1e-12);
    assert.ok(others.length > 3 && others.every((l) => !l.close && l.score > first.score));
    assert.deepEqual([result.signs, result.close, result.suspect, result.offset, result.fitted, result.notice], [["no-uncertainty"], { count: 1, atLeast: false }, null, 0, 866, ""]);
    assert.equal(result.settings.columns, request.columns, "the page finds the result by its columns");
    assert.match(result.state, /^[0-9a-f]{12}$/);
    assert.match(result.method, /866 structures/);
    engine.dispose();
  });
}

test("WebAssembly: signs and first laws are those of the reference", async () => {
  const engine = wasmEngine();
  const expected: Record<string, [LawsResult["outcome"], ...string[]]> = {
    boyle: ["law", "no-uncertainty"],
    "line-sigma": ["law"],
    line: ["law", "no-uncertainty"],
    years: ["law", "no-uncertainty"],
    "one-wrong-point": ["law", "little-explained", "suspect-point", "no-uncertainty"],
    "sigma-too-small": ["undescribed", "beyond-uncertainty"],
    "not-in-list-sigma": ["undescribed", "beyond-uncertainty"],
    "peak-not-in-list": ["undescribed", "pattern", "no-uncertainty"],
    constant: ["constant", "no-uncertainty"],
    few: ["law", "few-points", "no-uncertainty"],
    vague: ["constant", "not-separated", "no-uncertainty"],
  };
  assert.deepEqual(Object.keys(expected).sort(), [...cases.keys()].sort());
  for (const [name, [outcome, ...signs]] of Object.entries(expected)) {
    const result = await search(engine, name, 3);
    assert.deepEqual([result.outcome, result.signs], [outcome, signs], name);
    // A law that does not describe the data has no place where the page would look for a result.
    assert.equal("laws" in result, outcome !== "undescribed", name);
    assert.equal("closest" in result, outcome === "undescribed", name);
    assert.equal(result.evidence, outcome === "undescribed" ? "Preview" : "Measured", name);
    const reference = references.get(name);
    if (reference) {
      const [first] = result.outcome === "undescribed" ? result.closest : result.outcome === "none" ? [] : result.laws;
      assert.equal(first.structure, reference.structure, name);
      reference.constants.forEach((c, i) => assert.ok(Math.abs(first.constants[i] - c) <= 1e-3 * Math.abs(c), `${name}: ${first.constants[i]}`));
    }
    if (name === "vague") assert.deepEqual(result.close, { count: 3, atLeast: false });
    if (name === "line-sigma") assert.ok(result.outcome === "law" && Math.abs(result.laws[0].chiSquared! - 0.85984) < 1e-4);
    if (name === "one-wrong-point") {
      const { index, x, y, changesLaw, equation } = result.suspect!;
      assert.deepEqual([index, x, y, changesLaw], [12, 3.08, 22.147, true]);
      assert.match(equation, /^y = 2\.00457\d+\*x \+ 0\.97263\d+$/);
    }
  }
});

const isRefused = (words: RegExp, row: number | null) => (e: unknown) => e instanceof PlotError && e.kind === "data" && e.position === row && words.test(e.message);

test("pairs that cannot be used are refused with their row", async () => {
  const [x, y] = boyle;
  const engine = wasmEngine();
  const wrong = (c: readonly number[], i: number, value: number) => c.map((v, k) => (k === i ? value : v));
  await assert.rejects(engine.laws({ columns: [x, wrong(y, 3, Number.NaN)] }), isRefused(/missing or not finite/, 3));
  await assert.rejects(engine.laws({ columns: [x, y, wrong(y, 24, 0)] }), isRefused(/has to be positive/, 24));
  await assert.rejects(engine.laws({ columns: [x.slice(0, 4), y.slice(0, 4)] }), isRefused(/At least 5 points/, null));
  await assert.rejects(engine.laws({ columns: [[], []] }), isRefused(/At least 5 points/, null));
  await assert.rejects(engine.laws({ columns: [x.map(() => 2), y] }), isRefused(/All x are equal/, null));
  // These do not reach the engine.
  const { received } = FakeWorker.all[0];
  const before = received.length;
  const many = Array.from({ length: 10_001 }, (_, i) => i);
  await assert.rejects(engine.laws({ columns: [x, y.slice(1)] }), isRefused(/differ in length/, null));
  await assert.rejects(engine.laws({ columns: [x] }), isRefused(/Two columns/, null));
  await assert.rejects(engine.laws({ columns: [many, many] }), isRefused(/At most 10,000 points/, null));
  assert.equal(received.length, before);
  const whole = lawsCall({ columns: [many.slice(1), many.slice(1), many.slice(1)] }).request;
  assert.equal(whole.length, 32 + 24 * 10_000);
});

test("an aborted search ends its worker, and the next one gets another", async () => {
  const engine = wasmEngine(true);
  const stop = new AbortController();
  const first = engine.laws({ columns: boyle }, { signal: stop.signal }).catch((e: Error) => e.name);
  await settled();
  const plot = engine.plot({ equation: "x = y", view: square, depth: 4 });
  await settled();
  const [laws, plots] = FakeWorker.all;
  stop.abort();
  assert.deepEqual([await first, laws.terminated, plots.terminated], ["AbortError", true, false]);
  const second = engine.laws({ columns: cases.get("few")! });
  await settled();
  assert.equal(FakeWorker.all.length, 3);
  for (const worker of FakeWorker.all) worker.release();
  assert.ok((await plot).markedCells > 0 && (await second).outcome === "law");
});

test("the native search reports its progress and can be withdrawn", async () => {
  const { invoke, calls } = fakeInvoke();
  const stop = new AbortController();
  let answer: () => void = () => {};
  const held = new NativeEngine(async (command, args) => {
    if (command === "compute") await new Promise<void>((resolve) => (answer = resolve));
    return invoke(command, args);
  });
  const shares: number[] = [];
  const outcome = held.laws({ columns: boyle }, { signal: stop.signal, onProgress: (s) => shares.push(s) }).catch((e: Error) => e.name);
  await new Promise((resolve) => setTimeout(resolve, 250));
  stop.abort();
  answer();
  assert.equal(await outcome, "AbortError");
  assert.ok(shares.length > 0 && shares.every((s) => s === 0.5));
  assert.ok(calls.some((c) => c.command === "cancel"));
});

const line: Pick<Law, "letters" | "equation" | "constants"> = { letters: "y = {1}*x + {0}", equation: "y = -0.1*x + 1e-300", constants: [1e-300, -0.1] };

test("a law becomes an equation with sliders at exactly the fitted numbers", async () => {
  const engine = wasmEngine();
  const result = await search(engine, "one-wrong-point");
  assert.ok(result.outcome === "law");
  for (const law of result.laws) {
    const { project, id } = addLaw({ ...newProject(), picture: "data" }, law);
    const added = project.equations[0];
    assert.deepEqual([added.id, added.place, project.equations.length], [id, "plane", 1]);
    const reading = await engine.read(added.text);
    assert.ok(reading.ok && reading.warnings.length === 0, added.text);
    assert.equal(reading.parameters.length, law.constants.length);
    assert.deepEqual(law.constants.map((_, i) => parameterOf(project, "abcdkmnp"[i]).value), law.constants);
  }
  // Letters of other formulas and values that wait for a letter to come back are left alone.
  const before = changeParameter(newProject(["y = a x"]), "b", { value: 7 });
  const { project } = addLaw(before, line, ["a"]);
  assert.equal(project.equations[1].text, "y = d*x + c");
  assert.deepEqual(project.parameters, [{ name: "b", value: 7, min: -10, max: 10 }, { name: "c", value: 1e-300, min: 0, max: 2e-300 }, { name: "d", value: -0.1, min: -0.2, max: 0 }]);
  assert.deepEqual(parameterOf(addLaw(newProject(), { ...line, constants: [0, 1] }).project, "a"), { name: "a", value: 0, min: -10, max: 10 });
  // Without enough letters, and for numbers whose range would overflow, the numbers stand in the equation.
  for (const [law, used] of [[line, "abcdkmnpqrsuv"], [{ ...line, constants: [1, 1e308] }, ""]] as const) {
    const { project } = addLaw(newProject(), law, used);
    assert.deepEqual([project.equations[0].text, project.parameters], [line.equation, []]);
  }
  let full = newProject();
  for (let i = 0; i < 6; i++) full = addEquation(full, "y = x").project;
  assert.deepEqual(addLaw(full, line), { project: full, id: null });
});

test("another table is shown with all its points", () => {
  const view = { xMin: 0, xMax: 1, yMin: 0, yMax: 1 };
  const project: Project = { ...newProject(), data: newData(boyle), dataView: view };
  assert.equal(changeData(project, { ...project.data!, name: "Air" }).dataView, view);
  assert.equal(changeData(project, newData(boyle.map((c) => [...c]))).dataView, null);
  assert.deepEqual(changeData(project, null), { ...project, data: null, dataView: null });
});

// The compiler of Svelte makes signals of these two words. Here a field is enough, because nothing waits for a change.
Object.assign(globalThis, { $state: Object.assign(<T>(v: T) => v, { raw: <T>(v: T) => v }) });
const { LawsWork } = await import("../src/data/work.svelte.ts");

test("a result belongs to its table, whatever happens in between", async () => {
  const host = {
    engine: wasmEngine(true),
    project: newProject(),
    usedLetters: ["a"],
    changes: 0,
    change(project: Project) {
      this.project = project;
      this.changes++;
    },
  };
  const work = new LawsWork(host);
  const show = (columns: readonly (readonly number[])[] | null) => {
    host.project = changeData(host.project, columns && newData(columns));
    work.follow();
  };
  const release = async () => {
    await settled();
    FakeWorker.all.at(-1)!.release();
    await settled();
  };
  await work.find();
  assert.deepEqual([work.state, work.add(0)], [{ kind: "empty" }, null]);
  show(boyle);
  assert.deepEqual(work.state, { kind: "ready" });
  const first = work.find();
  assert.deepEqual(work.state, { kind: "searching", share: null });
  await release();
  await first;
  assert.ok(work.state.kind === "found" && work.state.result.outcome === "law");
  const id = work.add(0);
  assert.deepEqual([host.project.equations.map((e) => [e.id, e.text]), host.changes, work.add(99)], [[[id, "y = b/x"]], 1, null]);

  // Another table: its search ends with it, and the result of the first one comes back.
  const few = cases.get("few")!;
  show(few);
  const second = work.find();
  await settled();
  const worker = FakeWorker.all.at(-1)!;
  show(boyle);
  await second;
  assert.ok(worker.terminated && work.state.kind === "found");
  show(few);
  assert.deepEqual(work.state, { kind: "ready" });

  // Stopped by hand; a former result stays.
  show(boyle);
  const third = work.find();
  await settled();
  assert.equal(work.state.kind, "searching");
  work.stop();
  await third;
  assert.equal(work.state.kind, "found");

  const wrong = [[1, 2, 3, 4, 5], [1, 2, 3, 4, 5], [1, 1, -1, 1, 1]];
  show(wrong);
  const fourth = work.find();
  await release();
  await fourth;
  assert.deepEqual(work.state, { kind: "refused", message: "An uncertainty has to be positive.", row: 2 });
  show(null);
  assert.deepEqual(work.state, { kind: "empty" });
  host.engine.dispose();
});
