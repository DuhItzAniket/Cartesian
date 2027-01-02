// The table of data as it is typed, pasted and opened, and what the page keeps of its laws.
import assert from "node:assert/strict";
import test from "node:test";
import { lawsClaim, restText } from "../src/claims.ts";
import { newData, type Data } from "../src/data/data.ts";
import { boyle } from "../src/data/examples.ts";
import { readTable, takeColumns } from "../src/data/table.ts";
import type { LawsResult } from "../src/engine/types.ts";
import { newProject, type Project } from "../src/project/project.ts";
import type { Notice } from "../src/session.svelte.ts";
import { wasmEngine } from "./helpers.ts";

// The compiler of Svelte makes signals of these two words. Here a field is enough, because nothing waits for a change.
Object.assign(globalThis, { $state: Object.assign(<T>(v: T) => v, { raw: <T>(v: T) => v }) });
const { LawsWork } = await import("../src/data/work.svelte.ts");

/** A page without its engine: what the project is after every change, and what was said. */
function page(project: Project = { ...newProject(), picture: "data" }) {
  const host = {
    engine: wasmEngine(),
    project,
    usedLetters: [] as string[],
    steps: [] as Project[],
    said: [] as Notice[],
    change(next: Project) {
      host.steps.push(host.project);
      host.project = next;
      laws.follow();
    },
    say: (n: Notice) => void host.said.push(n),
    undone: [] as Project[],
    undo() {
      host.undone.push(host.project);
      host.project = host.steps.pop()!;
      laws.follow();
    },
    redo() {
      host.steps.push(host.project);
      host.project = host.undone.pop()!;
      laws.follow();
    },
  };
  const laws = new LawsWork(host);
  laws.follow();
  return { host, laws, table: laws.table };
}

test("only whole rows are points, and uncertainties count when every row has one", () => {
  const { host, table } = page();
  const data = (): Data => host.project.data!;
  table.type(0, 0, "1");
  assert.equal(data(), null);
  assert.deepEqual(table.counts, { whole: 0, short: 1, weighted: 0 });
  table.type(0, 1, "2,5");
  table.type(1, 0, "2");
  table.type(1, 1, "x");
  table.type(2, 0, "3");
  table.type(2, 1, "\u22124e-3");
  assert.deepEqual(data().columns, [[1, 3], [2.5, -0.004]]);
  assert.deepEqual([table.rowOf(0), table.rowOf(1), table.rowOf(2)], [0, 2, -1]);
  assert.ok(table.open);
  table.weigh(true);
  table.type(0, 2, "0.1");
  assert.equal(data().columns.length, 2, "one uncertainty of two");
  const before = data();
  table.type(1, 2, "junk");
  assert.equal(data(), before, "no number of a point has changed");
  table.type(2, 2, "0.2");
  assert.deepEqual(data().columns[2], [0.1, 0.2]);
  table.type(2, 2, "");
  table.fillDown();
  assert.deepEqual(data().columns[2], [0.1, 0.1]);
  // A name keeps the columns, and so the laws.
  const { columns } = data();
  table.name(1, "P (kPa)");
  assert.ok(data().columns === columns && data().labels[1] === "P (kPa)");
  // Undo brings the table back as it was typed, with the row that is no point.
  host.undo();
  host.undo();
  assert.deepEqual([data().columns.length, table.rows, table.weighted], [2, [["1", "2.5", "0.1"], ["2", "x", "junk"], ["3", "\u22124e-3", ""]], true]);
  for (let i = 0; i < 3; i++) table.removeRow(0);
  assert.deepEqual([host.project.data, table.rows], [null, []]);
});

test("one step of Undo takes back one number, and no row that is not finished", () => {
  const { host, table } = page();
  const column = ["1", "2", "3", "4", "5"];
  column.forEach((x, i) => table.type(i, 0, x));
  const first = table.rows;
  table.type(0, 1, "10");
  table.type(1, 1, "20");
  const all = table.rows;
  host.undo();
  assert.deepEqual([host.project.data!.columns, table.rows.map((r) => r[0]), table.rows[1][1]], [[[1], [10]], column, ""]);
  host.undo();
  assert.deepEqual([host.project.data, table.rows], [null, first]);
  host.redo();
  host.redo();
  assert.deepEqual([host.project.data!.columns, table.rows], [[[1, 2], [10, 20]], all]);
  // Data that somebody has removed do not come back with them.
  table.clear();
  assert.deepEqual([host.project.data, table.rows], [null, []]);
  host.undo();
  assert.deepEqual(table.rows, all);
});

test("a comma is seen as it was read, and rows that lack a number survive the end of the application", () => {
  const { host, table } = page();
  assert.equal(table.type(0, 1, "1,234"), "1.234");
  assert.equal(host.said.at(-1)!.text, "1,234 was read as 1.234.");
  assert.equal(table.type(0, 0, "1,5"), "1.5");
  assert.equal(host.said.length, 1, "1,5 can be read in one way only");
  assert.deepEqual([table.rows, host.project.data!.columns], [[["1.5", "1.234", ""]], [[1.5], [1.234]]]);
  assert.ok(table.paste(1, 1, "2,345\n3,456\n"));
  assert.deepEqual([table.rows.map((r) => r[1]), host.said.at(-1)!.text], [["1.234", "2.345", "3.456"], "2,345 was read as 2.345."]);

  const kept = JSON.parse(JSON.stringify(table.unfinished));
  assert.equal(kept.rows.length, 3);
  const again = page(host.project);
  assert.equal(again.table.rows.length, 1);
  again.table.bring(kept);
  again.laws.follow();
  assert.deepEqual(again.table.rows, table.rows);
  // Rows of another project, and damaged ones, change nothing.
  const other = page({ ...host.project, data: newData([[1], [2]]) });
  for (const wrong of [kept, null, { rows: [[1, 2, 3]] }, { rows: "no" }]) other.table.bring(wrong);
  assert.deepEqual(other.table.rows, [["1", "2", ""]]);
  again.table.removeRow(1);
  again.table.removeRow(1);
  assert.equal(again.table.unfinished, null);
});

test("tables from elsewhere are asked about unless they can be read in one way", () => {
  const { host, table } = page();
  assert.ok(table.take("run 7.csv", "V,P\nml,kPa\n1,2\n3,4\n"));
  assert.deepEqual([host.project.data!.labels, host.project.title, table.asked, host.said.length], [["V (ml)", "P (kPa)"], "run 7", null, 0]);
  const first = host.project;
  for (const [text, sample] of [["1,2,3\n4,5,6", null], ["1,2\n3,\n4,5", null], ["1,234\t2,345\n3,456\t4,567", "1,234"]] as const) {
    assert.ok(table.take("b.csv", text));
    assert.equal(table.asked!.sample, sample);
    assert.equal(host.project, first, "nothing is taken before the answer");
  }
  const { asked } = table;
  table.use(takeColumns(readTable(asked!.text, "point"), [0, 1], asked!.name));
  assert.deepEqual(host.project.data!.columns, [[1234, 3456], [2345, 4567]]);
  assert.equal(host.project.title, "run 7", "a project with a name keeps it");
  assert.deepEqual([host.said[0].text, host.said[0].undoTo === first], ["b.csv replaced run 7.csv.", true]);
  assert.ok(!table.take("c.csv", "1,2\nabc,3"));
  assert.match(host.said[1].text, /^c\.csv: Line 2: "abc" is not a number\./);
  // With enough whole rows somebody sees what a word costs.
  const last = host.project;
  assert.ok(table.take("d.csv", "1,2\nabc,3\n3,4\n5,6"));
  assert.ok(table.asked!.table.columns[0][1] === null && host.project === last && host.said.length === 2);
  table.use(takeColumns(readTable("1,2\n3,\n4,5"), [0, 1]));
  assert.deepEqual(table.leftOut, [2]);
  table.type(0, 0, "9");
  assert.deepEqual(table.leftOut, [], "the table is no longer that of the file");

  // Into a table that has rows: single values are left to the field, columns and blocks go in from the cell on.
  assert.ok(!table.paste(0, 0, "7.5"));
  assert.ok(table.paste(1, 1, "50\n60\n"));
  assert.deepEqual(table.rows, [["9", "2", ""], ["4", "50", ""], ["", "60", ""]]);
  assert.ok(table.paste(1, 0, "1\t2\t3\n4\t5\t6"));
  assert.deepEqual(table.rows.slice(1), [["1", "2", "3"], ["4", "5", "6"]]);
  assert.ok(table.weighted);
  const said = host.said.length;
  assert.ok(table.paste(0, 1, "1\t2\t3\n4\t5\t6") && host.said.length === said + 1);
  table.clear();
  assert.equal(host.project.data, null);
  assert.ok(table.paste(0, 0, "x;y;s\n1,5;2;1\n2,5;3;1"), "an empty table asks like a file");
  assert.equal(table.asked!.table.columns.length, 3);
});

/** The laws of a search, or the ones that do not describe the data. */
const lawsOf = (result: LawsResult) => (result.outcome === "undescribed" ? result.closest : result.outcome === "none" ? [] : result.laws);

test("the line says what holds for the chosen law, a point, or a rectangle", async () => {
  const { host, laws } = page({ ...newProject(), picture: "data", data: boyle });
  const said = () => laws.line.claim!;
  assert.equal(said(), null);
  await laws.find();
  assert.ok(laws.state.kind === "found");
  const { result } = laws.state;
  assert.deepEqual(laws.line.claim, lawsClaim(result, 0));
  laws.chosen = 1;
  assert.deepEqual([laws.law, laws.line.claim], [lawsOf(result)[1], lawsClaim(result, 1)]);
  laws.chosen = 0;
  laws.picture.picked = 2;
  assert.deepEqual([said().sign, said().word, restText(said().rest)], [null, "Point 3", "x 44, y 31.9375, y \u2212 f \u22120.0376"]);
  laws.picture.zooming = true;
  assert.equal(said().word, "Zoom box");
  for (const word of ["Point 3", "Measured"]) {
    laws.line.act!("end");
    assert.equal(said().word, word);
  }

  // Into the plane: one step, with the rectangle around the points if nothing else is there.
  const steps = host.steps.length;
  const id = laws.draw(0);
  const { project } = host;
  assert.deepEqual([project.picture, project.equations.map((e) => [e.id, e.text]), host.steps.length], ["plane", [[id, "y = a/x"]], steps + 1]);
  const { range } = project;
  assert.ok(range && range.xMin < 12 && range.xMax > 48 && range.yMin < 29 && range.yMax > 117.6);
  host.change({ ...project, range: null });
  laws.draw(1);
  assert.equal(host.project.range, null, "other equations keep their view");
  const full = { ...host.project, equations: Array.from({ length: 6 }, (_, i) => ({ ...project.equations[0], id: 1000 + i })) };
  host.change(full);
  assert.equal(laws.draw(0), null);
  assert.ok(host.project === full && /^The plane holds 6 equations/.test(host.said.at(-1)!.text));
  host.engine.dispose();
});

test("laws that do not describe the data are shown when asked for, and drawn when chosen", async () => {
  const x = Array.from({ length: 41 }, (_, i) => -3 + 0.15 * i);
  const { host, laws } = page({ ...newProject(), data: newData([x, x.map((v) => 1 / (1 + 9 * (v - 0.7) ** 2))]) });
  await laws.find();
  assert.ok(laws.state.kind === "found" && laws.state.result.outcome === "undescribed");
  assert.deepEqual([laws.shown, laws.law, laws.line.claim!.word], [[], null, "No law found"]);
  laws.line.act!("closest");
  assert.ok(laws.shown.length > 1 && laws.law === null);
  laws.chosen = 0;
  assert.equal(laws.law, laws.shown[0]);
  assert.equal(laws.line.claim!.word, "No law found");
  // A refused row is named as it stands in the table.
  host.change({ ...host.project, data: newData([[1, 2, 3, 4, 5], [1, 2, 3, 4, 5], [1, 1, -1, 1, 1]]) });
  await laws.find();
  assert.deepEqual([laws.line.claim!.word, laws.line.claim!.rest], ["No result", ["Row 3: An uncertainty has to be positive."]]);
  host.engine.dispose();
});
