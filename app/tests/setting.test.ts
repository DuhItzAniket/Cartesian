// How formulas are set: signs in front of fractions, and fractions in exponents.
import assert from "node:assert/strict";
import test from "node:test";
import { isShorter, piecesOf } from "../src/algebra/forms.ts";
import type { FormulaNode } from "../src/engine/types.ts";
import { setOf } from "../src/formula/setting.ts";
import { lineOf } from "../src/formula/text.ts";
import { wasmEngine } from "./helpers.ts";

const engine = wasmEngine();
const read = async (text: string) => {
  const reading = await engine.read(text);
  assert.ok(reading.ok, text);
  return reading.tree;
};
const fractionsIn = (node: unknown): number => (Array.isArray(node) ? Number(node[0] === "fraction") + node.reduce((n: number, c) => n + fractionsIn(c), 0) : 0);

async function runWithRows(system: string) {
  const { run } = await engine.openRun({ system, end: 2.5, rows: 50, compare: false });
  for (;;) {
    const part = await engine.continueRun(run, 0, 1000);
    if (part.done) return { part, rows: part.rows };
  }
}

test("a minus stands in front of its fraction and takes the place of a plus", async () => {
  const cases: [string, string][] = [
    ["y = (-x)/3", "y = \u2212x/3"],
    ["y = 1 + (-x)/3", "y = 1 \u2212 x/3"],
    ["y = 1 + (-2x sin x)/3", "y = 1 \u2212 (2x sin(x))/3"],
    // Behind a minus and as a factor it keeps brackets, and the minus of a sum belongs to the first term only.
    ["y = 1 - (-x)/3", "y = 1 \u2212 (\u2212x/3)"],
    ["y = (1 - x)/3", "y = (1 \u2212 x)/3"],
    ["y = (-x + 1)/3", "y = (\u2212x + 1)/3"],
    ["y = x - 1", "y = x \u2212 1"],
  ];
  for (const [text, set] of cases) assert.equal(lineOf(setOf(await read(text))), set, text);
  // Once more changes nothing.
  for (const [text] of cases) {
    const once = setOf(await read(text));
    assert.deepEqual(setOf(once), once);
  }
});

test("a fraction in an exponent has a slash, and brackets where it needs them", async () => {
  for (const [text, set] of [
    ["y = e^(-x/2)", "y = e^(\u2212x/2)"],
    ["y = e^((x+1)/2)", "y = e^((x + 1)/2)"],
    ["y = e^(1/(2x))", "y = e^(1/(2x))"],
    ["y = x^(1/2)", "y = x^(1/2)"],
  ]) {
    const tree = setOf(await read(text));
    assert.equal(lineOf(tree), set);
    assert.equal(fractionsIn(tree), 0, text);
  }
  assert.equal(fractionsIn(setOf(await read("y = x^2/3"))), 1);
});

test("the value of a formula is the same however it is set", async () => {
  // Set as text and read again, every formula has the same points.
  for (const text of ["y = 1 + (-x)/3", "y = 2 - (-x)/3 + (-x^2)/(x+1)", "y = e^(-x/2) (-x)/3", "y = x*(-1)/2 + 1"]) {
    const set = lineOf(setOf(await read(text))).replaceAll("\u2212", "-").replaceAll("\u00b2", "^2").replaceAll("\u00b7", "*");
    // The engine gives the values of both along a run in which x goes from 0.5 to 3.
    const { part, rows } = await runWithRows(`x' = 1\nx(0) = 0.5\nu = x\nA = ${text.slice(4).replaceAll("x", "u")}\nB = ${set.slice(4).replaceAll("x", "u").replaceAll("u(", "u*(")}`);
    for (let r = 0; r < part.rowsComputed; r++) {
      const [a, b] = [rows[r * part.width + 3], rows[r * part.width + 4]];
      assert.ok(Number.isFinite(a) && Math.abs(a - b) <= 1e-12 * Math.max(1, Math.abs(a)), `${text} became ${set}: ${a} and ${b}`);
    }
  }
});

test("a form that is longer on paper is no shorter form, and an index belongs to its letter", async () => {
  const long = "(x^2+y^2-1)^3 = x^2 y^3 + (x+y)^2 - x^2 - 2x y - y^2";
  const result = await engine.simplify(long);
  assert.ok(result.changed && !isShorter(result.tree, await read(long)), lineOf(result.tree));
  const short = ["y = a x + b x", "y = a x^2 + b x^2", "y = x*x", "y = x*x*x"];
  for (const text of [...short, "y = x(x+3) - 3x", "y = 1/x - 1/x", "x^2 + 2x = 2x + 9 - y^2"]) assert.ok(isShorter((await engine.simplify(text)).tree, await read(text)), text);
  const indexed: FormulaNode = ["name", "\u03b8\u2033", "1"];
  assert.equal(lineOf(indexed), "\u03b8_1\u2033");
  // Long results are divided in their brackets, too.
  assert.ok(piecesOf(result.tree).length >= 6);
});

test("a formula without any value has no derivative and no shorter form", async () => {
  await assert.rejects(engine.derivative("y = x/0", 0), /The formula has no value\./);
  await assert.rejects(engine.derivative("y = ln(-1) x", 0), /The formula has no value\./);
  await assert.rejects(engine.simplify("y = x/0 + 1 - 1"), /The formula has no value\./);
  // (-1)^a has one at every whole a, although the condition of a power says more than is needed.
  assert.ok((await engine.simplify("y = (-1)^a x + 2x - 2x")).changed);
});
