// What the page shows of simplified and derived equations, and for how long.
import assert from "node:assert/strict";
import test from "node:test";
import { differenceOf, hiddenSteps, piecesOf } from "../src/algebra/forms.ts";
import { derivativeClaim, drawnBeyond, stepsSentence, unchangedText } from "../src/claims.ts";
import type { Engine, Formula, FormulaNode } from "../src/engine/types.ts";
import { lineOf } from "../src/formula/text.ts";
import { addEquation, changeEquation, newProject, type Project } from "../src/project/project.ts";
import { FakeWorker, settled, wasmEngine } from "./helpers.ts";

// The compiler of Svelte makes signals of these two words. Here a field is enough, because nothing waits for a change.
Object.assign(globalThis, { $state: Object.assign(<T>(v: T) => v, { raw: <T>(v: T) => v }) });
const { AlgebraWork } = await import("../src/algebra/work.svelte.ts");

const engine = wasmEngine();
test.after(() => engine.dispose());
const read = async (text: string) => {
  const reading = await engine.read(text);
  assert.ok(reading.ok, text);
  return reading as Formula;
};

test("F is left minus right side as the engine prints it", async () => {
  for (const [left, right, sign] of [
    ["x^2 + 2x", "2x + 9", "="], ["x y", "1", "="], ["x + y", "-2", ">"], ["1/x - 1/x", "y - x", "="], ["-x", "-x y", "<"], ["x^2 + y^2", "sin(x - y)", "="], ["0", "x - y", "="], ["x + a", "(x - 1)/2", "="], ["|x - 1| + y", "(x + 1)(y - 2)", "="],
  ]) {
    const made = differenceOf((await read(`${left} ${sign} ${right}`)).tree)!;
    // The engine prints the same difference as the side of an equation.
    assert.equal(lineOf(made), lineOf((await read(`w = (${left}) - (${right})`)).tree).replace("w", "F"), `${left} ${sign} ${right}`);
  }
  assert.equal(differenceOf(["name", "x", null]), null);
});

test("a formula is divided before every sign between two terms, and nothing of it is lost", async () => {
  const text = (part: string | FormulaNode) => (typeof part === "string" ? part : lineOf(part));
  const pieces = async (equation: string) => piecesOf((await read(equation)).tree).map((piece) => piece.map(text).join("").replace(/\s/g, ""));
  assert.deepEqual(await pieces("y = x - (2x - (x + 1))"), ["y=x", "−(2x", "−(x", "+1))"]);
  // A minus that belongs to one term stays with it, also behind a bracket and behind another sign.
  assert.deepEqual(await pieces("y = -x + 2(-x - 1)"), ["y=−x", "+2(−x", "−1)"]);
  for (const { steps } of [await engine.simplify("y = (x+1)^2 - x^2 - 2x - 1"), await engine.simplify("x^2 + 2x = 2x + 9 - y^2")]) {
    for (const { tree } of steps) assert.equal(piecesOf(tree).flat().map(text).join("").replace(/\s/g, ""), lineOf(tree).replace(/\s/g, ""));
  }
  // High brackets belong to their fraction and stay whole.
  assert.ok(piecesOf((await read("y = 2(x + 1/x)")).tree).every((piece) => piece.every((part) => typeof part !== "string")));
});

test("of many steps the first two and the last two are seen", () => {
  assert.deepEqual([1, 6, 7, 21].map(hiddenSteps), [0, 0, 3, 17]);
});

test("words: no fourth kind of evidence, and the limit of the search is said", async () => {
  assert.equal(unchangedText(await engine.simplify("y = x/x")), "No shorter form found by ring rules");
  assert.equal(unchangedText(await engine.simplify("y = (x^2+1)^2 - (x^2-1)^2")), "No shorter form found by ring rules, search stopped at its limit");
  const lost = await engine.simplify("y = 1/x - 1/x");
  assert.equal(stepsSentence(lost), "Replayed by this application, not by Lean. Both forms are equal wherever both are defined and the conditions beside the result hold.");
  for (const stop of ["limit", "proof"] as const) assert.match(stepsSentence({ ...lost, stop }), / hold\. The search stopped at its limit\.$/);
  assert.equal(drawnBeyond("simplified", ["x ≥ 0", "a > 0"]), "Equal where x ≥ 0, a > 0; drawn elsewhere too.");
  assert.equal(drawnBeyond("derivative", ["x > 0"]), "The derivative where x > 0; drawn elsewhere too.");
  const half = derivativeClaim(await engine.derivative("y = max(x, |x|)", 0));
  // That half of the points has no value is a limit that changes the meaning of the word.
  assert.deepEqual([half.word, half.rest.at(-1)], ["Measured", "no value at 34 points"]);
  assert.match(half.rest[0], /^max Δ /);
  assert.equal(half.rest[1], "30 points");
});

/** A page with one equation, and an engine that answers when `release` is called. */
function page(text: string, own: Pick<Engine, "simplify" | "derivative"> = wasmEngine(true)) {
  const first = addEquation(newProject(), text);
  const host = {
    engine: own,
    project: first.project,
    full: false,
    said: [] as { text: string; undoTo?: Project }[],
    steps: 0,
    adjust: (id: number, change: { text: string }) => void ((host.project = changeEquation(host.project, id, change)), host.steps++),
    add: (added: string) => void (added && ((host.project = addEquation(host.project, added).project), host.steps++)),
    say: (notice: { text: string; undoTo?: Project }) => void host.said.push(notice),
  };
  const work = new AlgebraWork(host);
  const e = () => host.project.equations.find((q) => q.id === first.id)!;
  return { host, work, e };
}
const release = async () => {
  await settled();
  FakeWorker.all.at(-1)!.release();
  await settled();
};

test("a result is taken over in one step, and its conditions go into the message", async () => {
  const { host, work, e } = page("y = 1/x - 1/x");
  const before = host.project;
  const first = work.simplify(e());
  await release();
  await first;
  assert.equal(work.shownFor(e())?.answer.kind, "simplified");
  work.replace();
  assert.deepEqual([e().text, host.steps, work.shownFor(e())], ["y = 0", 1, null]);
  assert.deepEqual(host.said, [{ text: "Equal where x ≠ 0; drawn elsewhere too.", undoTo: before }]);
  // Without a condition nothing is said, because the list shows what has happened.
  host.adjust(e().id, { text: "y = x^2" });
  const second = work.derivative(e(), 0);
  await release();
  await second;
  host.full = true;
  work.add();
  assert.deepEqual([host.project.equations.length, work.shownFor(e())?.answer.kind], [1, "derivative"]);
  host.full = false;
  work.add();
  assert.deepEqual([host.project.equations.map((q) => q.text), host.said.length], [["y = x^2", "y = 2*x"], 1]);
  work.add();
  assert.equal(host.project.equations.length, 2, "only once");
});

test("an answer belongs to its text: another one ends the search, and the block never comes back", async () => {
  const { host, work, e } = page("y = x + x");
  const first = work.simplify(e());
  await release();
  await first;
  assert.ok(work.shownFor(e()));
  const shown = e();
  host.adjust(shown.id, { text: "y = x + x + 1" });
  assert.equal(work.shownFor(e()), null);
  work.leave(shown.id + 1);
  assert.ok(work.shownFor(shown), "the place of another equation has nothing to do with it");
  work.leave(shown.id);
  assert.equal(work.shownFor(shown), null);
  // The equation changes before the answer.
  const second = work.simplify(e());
  await settled();
  host.adjust(shown.id, { text: "y = x" });
  FakeWorker.all.at(-1)!.release();
  await second;
  assert.equal(work.shownFor(e()), null);
  // A new question ends the former one.
  const third = work.simplify(e());
  await settled();
  const worker = FakeWorker.all.at(-1)!;
  const fourth = work.derivative(e(), 0);
  await third;
  assert.ok(worker.terminated);
  await release();
  await fourth;
  assert.equal(work.shownFor(e())?.action, "derivative");
});

test("long work is shown after a moment, can be stopped, and ends after ten seconds", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const turn = async () => {
    for (let i = 0; i < 8; i++) await Promise.resolve();
  };
  const never = (signal?: AbortSignal) => new Promise<never>((_, reject) => signal!.addEventListener("abort", () => reject(signal!.reason)));
  const { work, e } = page("y = x + x", { simplify: (_, __, signal) => never(signal), derivative: async () => Promise.reject(new Error("No usable formula for this derivative.")) });
  const first = work.simplify(e());
  t.mock.timers.tick(99);
  assert.equal(work.shownFor(e()), null);
  t.mock.timers.tick(1);
  assert.equal(work.shownFor(e())?.answer.kind, "working");
  work.close();
  await first;
  await turn();
  assert.equal(work.shownFor(e()), null);
  const second = work.simplify(e());
  t.mock.timers.tick(10_000);
  await second;
  assert.deepEqual(work.shownFor(e())?.answer, { kind: "stopped", message: "Stopped after 10 seconds." });
  await work.derivative(e(), 0);
  assert.deepEqual(work.shownFor(e())?.answer, { kind: "refused", message: "No usable formula for this derivative." });
});
