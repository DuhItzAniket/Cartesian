// Simplified and derived equations through both implementations of `Engine`. What they say is tested in
// bridge/tests/algebra.rs.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { NativeEngine } from "../src/engine/native-engine.ts";
import { PlotError, type Engine, type ErrorKind } from "../src/engine/types.ts";
import { ask, FakeWorker, fakeInvoke, settled, wasmEngine } from "./helpers.ts";

/** The same file is compared with the compiled engine and read by the Lean program in the workflow. */
const certificates = readFileSync(new URL("../testdata/certificates.txt", import.meta.url), "utf8")
  .replaceAll("\r\n", "\n")
  .split("END\n")
  .slice(0, -1);
/** In the order of bridge/tests/algebra.rs. */
const certified = [
  "y = x + 0",
  "y = x*x",
  "y = 2x + 3x",
  "y = 3(x+2) - 4(x+1)",
  "y = (x+1)^2 - x^2 - 2x - 1",
  "y = 1/x - 1/x",
  "y = ln(x)*0 + x",
  "y = sqrt(x) - sqrt(x) + x",
  "x^2 + 2x = 2x + 9",
  "y = sin(2 pi x) + 0",
  "y = x^3 - 3x^3",
  "y = 0.1x + 0.2x",
];
const kind = (expected: ErrorKind) => (error: unknown) => error instanceof PlotError && error.kind === expected;

for (const [name, create] of [["WebAssembly", () => wasmEngine()], ["native", () => new NativeEngine(fakeInvoke().invoke)]] as [string, () => Engine][]) {
  test(`${name}: an equation is simplified with its steps and its certificate`, async () => {
    const engine = create();
    const result = await engine.simplify("y = 2x + 3x");
    assert.deepEqual([result.text, result.changed, result.difference, result.stop], ["y = 5*x", true, false, "saturated"]);
    assert.deepEqual(result.steps.map((s) => s.rule), ["distrib_r", "const_fold"]);
    assert.equal(result.steps[0].identity![0], "row");
    assert.equal(result.steps[1].identity, null);
    assert.equal(result.certificateSteps, 2);
    assert.equal(result.certificate, certificates[2]);
    assert.deepEqual(result.conditions, []);
    assert.equal(result.method, "abscissa::simplify_with_report");
    assert.equal(result.place, engine.place);
    assert.match(result.engineVersion, /^\d+\.\d+\.\d+$/);
    // No kind of evidence: the steps were not checked by Lean.
    assert.ok(!("evidence" in result));
    const lost = await engine.simplify("y = 1/x - 1/x");
    assert.deepEqual(lost.conditions, [["row", ["name", "x", null], ["sign", "≠"], ["number", "0"]]]);
    const same = await engine.simplify("y = x/x");
    assert.deepEqual([same.changed, same.text, same.steps, same.certificate], [false, "y = x/x", [], ""]);
    engine.dispose();
  });

  test(`${name}: a function is derived and compared`, async () => {
    const engine = create();
    const formula = await engine.read("z = x y^2", "space");
    assert.ok(formula.ok);
    assert.deepEqual(formula.slopes, ["x", "y"]);
    const result = await engine.derivative("z = x y^2", 1, "space");
    assert.deepEqual([result.text, result.evidence, result.points, result.withoutValue], ["z = 2*x*y", "Measured", 64, 0]);
    assert.ok(result.compared > 50 && result.largest! < 1e-13);
    assert.deepEqual(result.tree[1], ["fraction", ["name", "∂z", null], ["name", "∂y", null]]);
    assert.equal(result.latex, "\\frac{\\partial z}{\\partial y} = 2 x y");
    // Values below the smallest number of the computer are compared with nothing.
    const nowhere = await engine.derivative("y = e^(-10^9 - x^2)", 0);
    assert.deepEqual([nowhere.evidence, nowhere.compared, nowhere.largest], ["Preview", 0, null]);
    // Without a value anywhere there is nothing to derive.
    await assert.rejects(engine.derivative("y = sqrt(-1 - x^2)", 0), { message: "The formula has no value." });
    engine.dispose();
  });

  test(`${name}: what cannot be simplified or derived is refused with a reason`, async () => {
    const engine = create();
    await assert.rejects(engine.simplify(""), kind("empty"));
    await assert.rejects(engine.simplify("x + "), kind("syntax"));
    await assert.rejects(engine.simplify("x+".repeat(600)), kind("too-long"));
    await assert.rejects(engine.simplify(`y = ${Array(201).fill("x").join("+")}`), kind("too-large"));
    await assert.rejects(engine.derivative("x^2 + y^2 = 9", 0), kind("expression"));
    await assert.rejects(engine.derivative("y = x^2", 1), kind("expression"));
    await assert.rejects(engine.derivative("y = cbrt x", 0), kind("expression"));
    const circle = await engine.read("x^2 + y^2 = 9");
    assert.ok(circle.ok);
    assert.deepEqual(circle.slopes, []);
    engine.dispose();
  });

  test(`${name}: an aborted search rejects, and the next plot works`, async () => {
    const engine = create();
    const controller = new AbortController();
    const answers = [engine.simplify("y = (x^2+1)^2 - (x^2-1)^2", "plane", controller.signal), engine.derivative("y = x^2", 0, "plane", controller.signal)];
    controller.abort(new Error("withdrawn"));
    for (const answer of answers) await assert.rejects(answer, { message: "withdrawn" });
    assert.ok((await engine.plot(ask("x = y"))).markedCells > 0);
    engine.dispose();
  });
}

test("WebAssembly: aborting a search ends its worker, because nothing else can", async () => {
  const engine = wasmEngine(true);
  const controller = new AbortController();
  const outcome = engine.simplify("y = x + x", "plane", controller.signal).catch((e: Error) => e.name);
  await settled();
  controller.abort();
  assert.equal(await outcome, "AbortError");
  assert.ok(FakeWorker.all[0].terminated);
});

test("WebAssembly makes the certificates that the compiled engine makes", async () => {
  const engine = wasmEngine();
  assert.equal(certificates.length, certified.length);
  for (const [i, equation] of certified.entries()) assert.equal((await engine.simplify(equation)).certificate, certificates[i], equation);
  engine.dispose();
});

test("WebAssembly: the longest searches end within seconds", async () => {
  const engine = wasmEngine();
  const sum = Array.from({ length: 57 }, (_, i) => `${(i % 7) + 1}x${"abcdfgh"[i % 7]}`).join("+");
  for (const equation of [`y = ${Array(200).fill("x").join(" ")}`, `y = ${sum}`]) {
    const simplified = await engine.simplify(equation);
    const derived = await engine.derivative(equation, 0);
    // A second or less on a laptop. The page gives up after ten.
    const milliseconds = [simplified, derived].map((r) => r.engineMilliseconds);
    console.log(`${equation.slice(0, 20)}...: ${milliseconds.map(Math.round).join(" and ")} ms`);
    assert.ok(Math.max(...milliseconds) < 10_000);
  }
  engine.dispose();
});
