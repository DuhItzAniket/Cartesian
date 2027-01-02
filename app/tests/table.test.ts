// Tables as they come from files, spreadsheets and the clipboard.
import assert from "node:assert/strict";
import test from "node:test";
import { extentOf } from "../src/data/data.ts";
import { decodeTable, isAmbiguous, proposeColumns, readNumber, readTable, TableError, takeColumns, type Table } from "../src/data/table.ts";
import { readProject, writeProject } from "../src/project/format.ts";
import { newProject } from "../src/project/project.ts";

const columns = (text: string, decimal?: "point" | "comma") => readTable(text, decimal).columns;
const refused = (text: string, line: number | null, words: RegExp) =>
  assert.throws(() => readTable(text), (e) => e instanceof TableError && e.line === line && words.test(e.message) && (line === null || e.message.startsWith(`Line ${line}: `)), text);

test("dividers and decimal signs", () => {
  const cases: [string, number[][], string][] = [
    ["48,29.125\n46,30.5625", [[48, 46], [29.125, 30.5625]], "point"],
    ["48;29,125\n46;30,5625", [[48, 46], [29.125, 30.5625]], "comma"],
    ["48;29.125\r\n46;30.5625\r\n", [[48, 46], [29.125, 30.5625]], "point"],
    ["1,5\t2,5", [[1.5], [2.5]], "comma"],
    ["1,5 2,5", [[1.5], [2.5]], "comma"],
    ["1.5   2.5\r 3 4 ", [[1.5, 3], [2.5, 4]], "point"],
    ["1, 2\n3, 4", [[1, 3], [2, 4]], "point"],
    ["\u22121 2e-3", [[-1], [0.002]], "point"],
    ["+.5;-,5E+2", [[0.5], [-50]], "both"],
    ['"1,5","2,5"\n"3","4"', [[1.5, 3], [2.5, 4]], "comma"],
    ["1\u202f234,5;2\n12\u00a0000;3", [[1234.5, 12000], [2, 3]], "comma"],
    ["\ufeff1\t2\n\n\n3\t4\n\n", [[1, 3], [2, 4]], "point"],
    ["1;2;\n3;4;\n;;\n", [[1, 3], [2, 4]], "point"],
    ["5e-324 1.7976931348623157e308", [[5e-324], [Number.MAX_VALUE]], "point"],
  ];
  for (const [text, expected, decimal] of cases) {
    if (decimal === "both") {
      refused(text, 1, /has a comma, the numbers before have a point/);
      continue;
    }
    const table = readTable(text);
    assert.deepEqual([table.columns, table.decimal, table.ambiguous], [expected, decimal, false], text);
  }
  // All digits stay: the text of every number reads back to the same one.
  const values = Array.from({ length: 200 }, (_, i) => Math.sin(i + 1) * 10 ** ((i % 40) - 20));
  assert.deepEqual(columns(values.map((v) => `${v}\t${-v}`).join("\n")), [values, values.map((v) => -v)]);
  assert.deepEqual(columns(values.map((v) => `${v};1`.replace(".", ",")).join("\n"))[0], values);
});

test("a comma that could part thousands is asked about", () => {
  const text = "1,234\t5,678\n2,500\t6,000";
  const table = readTable(text);
  assert.deepEqual([table.ambiguous, table.decimal, table.columns], [true, "comma", [[1.234, 2.5], [5.678, 6]]]);
  const other = readTable(text, "point");
  assert.deepEqual([other.ambiguous, other.columns], [false, [[1234, 2500], [5678, 6000]]]);
  assert.deepEqual(columns("1.234,5;2", "comma"), [[1234.5], [2]]);
  assert.deepEqual(columns("1,234,567.25;2", "point"), [[1234567.25], [2]]);
  // No number with thousands begins with 0, and here one number needs the decimal comma.
  for (const clear of ["0,125\t0,250", "1,234\t5,67"]) assert.ok(!readTable(clear).ambiguous, clear);
});

const labels = (text: string) => readTable(text).labels;

test("headers, rows of units, comments and empty lines", () => {
  const units = readTable("V,P\nml,kPa\n1,2");
  assert.deepEqual([units.labels, units.columns, units.lines, units.skipped], [["V (ml)", "P (kPa)"], [[1], [2]], [3], 0]);
  assert.deepEqual(labels("V;P\n[ml];(kPa)\n1;2"), ["V (ml)", "P (kPa)"]);
  assert.deepEqual(labels("time;n\ns;\n1;2"), ["time (s)", "n"]);
  assert.deepEqual(labels('"Volume, in ml","P ""abs"""\n1,2'), ["Volume, in ml", 'P "abs"']);
  assert.deepEqual(labels("1 2\n3 4"), ["", ""]);
  assert.deepEqual(labels("t 1\n3 4"), ["t", "1"], "one number in a line does not begin the table");
  const long = readTable("# of 1662\n\nMeasured by Boyle\nin Oxford, with care\n\nV\tP\n# again\n48\t29.125 # first\n\n46\t30.5625\n");
  assert.deepEqual([long.labels, long.columns, long.lines, long.skipped], [["V", "P"], [[48, 46], [29.125, 30.5625]], [8, 10], 2]);
  // A first row that lacks a value is a row. It is left out and named, and does not become a name or a unit.
  for (const [text, labels] of [["x,y\nNA,2\n3,4", ["x", "y"]], ["1;\n-;2\n3;4", ["", ""]]] as const) {
    const table = readTable(text);
    assert.deepEqual([table.labels, table.skipped], [labels, 0], text);
    const { data, leftOut } = takeColumns(table, [0, 1]);
    assert.deepEqual([data.columns, leftOut], [[[3], [4]], text.startsWith("x") ? [2] : [1, 2]], text);
  }
  assert.deepEqual(columns("\u20131 2\n3 \u20134"), [[-1, 3], [2, -4]], "a dash in place of a minus");
  // Names with spaces do not fit a table with spaces. The numbers do.
  const spaces = readTable("Volume (ml) Pressure\n1 2");
  assert.deepEqual([spaces.labels, spaces.skipped], [["", ""], 1]);
  assert.equal(readTable(`${"word\n".repeat(49)}1 2`).skipped, 49);
  refused(`${"word\n".repeat(50)}1 2`, null, /No line holds two numbers/);
});

test("missing values leave out a row and nothing else", () => {
  const table = readTable("1,2\n3,\n4,5\nNA,1\n5,n/a\n-,7\n5,8\n");
  assert.deepEqual(table.columns, [[1, 3, 4, null, 5, null, 5], [2, null, 5, 1, null, 7, 8]]);
  const { data, leftOut } = takeColumns(table, [0, 1], "a.csv");
  assert.deepEqual([data.columns, leftOut, data.name, data.shown], [[[1, 4, 5], [2, 5, 8]], [2, 4, 5, 6], "a.csv", true]);
  // Only the chosen columns count; the order of the rows and equal x stay.
  const three = readTable("x y z\n3 1 NaN\n1 2 5\n3 null 6");
  assert.deepEqual(takeColumns(three, [0, 1]).data.columns, [[3, 1], [1, 2]]);
  const swapped = takeColumns(three, [2, 0]);
  assert.deepEqual([swapped.data.columns, swapped.data.labels, swapped.leftOut], [[[5, 6], [1, 3]], ["z", "x"], [2]]);
  assert.throws(() => takeColumns(readTable("1 2 NA\n3 4 NA\nNA NA 5"), [0, 2]), /No row has a number in every chosen column/);
});

test("signs for a missing value, and words that somebody has to see", () => {
  for (const sign of ["---", "--", "\u2014", ".", "?", "*", "N/A", ""]) assert.deepEqual(columns(`1;2\n${sign};3\n4;5`), [[1, null, 4], [2, 3, 5]], sign);
  const text = "V;P\n1;2\n3;off\n4;5\n6;7\n";
  refused(text, 3, /"off" is not a number/);
  assert.deepEqual(readTable(text, undefined, true).columns, [[1, 3, 4, 6], [2, null, 5, 7]]);
  // A number with the other decimal sign is no word.
  assert.throws(() => readTable("1,5;2\n2.5;3", undefined, true), /has a point/);
  assert.deepEqual(["1,234", "12,345,678", "1,5", "1234"].map(isAmbiguous), [true, false, false, false]);
});

test("a third column is proposed as uncertainties only if it can be one", () => {
  const sigma = (text: string) => proposeColumns(readTable(text)).sigma;
  assert.deepEqual(proposeColumns(readTable("# note\n\nV P s\n1 2 0.1")), { x: 0, y: 1, sigma: 2 });
  for (const name of ["σ", "sigma", "sigma_P", "u(P)", "±", "dy", "Δy", "Error (kPa)", "std. dev."]) assert.equal(sigma(`V;P;${name}\n1;2;0,1`), 2, name);
  assert.equal(sigma("1 2 0.1"), 2);
  for (const name of ["b", "speed", "user", "yield", "time"]) assert.equal(sigma(`t;a;${name}\n1;2;3`), null, name);
  for (const text of ["1 2 0", "1 2 -1", "1 2 3 4", "1 2"]) assert.equal(sigma(text), null, text);
  // A column with words of missing values alone is passed over.
  assert.deepEqual(proposeColumns(readTable("a;b;c\n1;NA;2\n3;NA;4")), { x: 0, y: 2, sigma: null });
});

test("nonsense is refused with its line", () => {
  refused("", null, /No line holds two numbers/);
  refused("hello\nworld, 5 or so", null, /No line holds two numbers/);
  refused("hello\nbetween 5 and 6", 2, /"between" is not a number/);
  refused("1\n2\n3", null, /No line holds two numbers/);
  refused("\u0000\u0001PK\u0003", null, /No line holds two numbers/);
  refused("1,2\nabc,3", 2, /"abc" is not a number/);
  refused("V;P\n1;2\n\n3;4\n5;inf", 5, /"inf" is not a number/);
  refused("1,2\n3,4,5", 2, /3 columns, but 2 in the lines before/);
  refused("1 2\n3 4\n5", 3, /1 column, but 2/);
  refused("1.234,5;2", 1, /"1\.234,5" has a comma and a point/);
  refused("1,5;2\n2.5;3", 2, /has a point, the numbers before have a comma/);
  refused("1 2\n1e999 3", 2, /"1e999" is too large/);
  refused("1,5 2,5\n3,5 x", 2, /"x" is not a number/);
  refused("2026-01-05;3;4", 1, /"2026-01-05" is not a number/);
  refused(`1;2\n${"y".repeat(5000)};3`, 2, /^.{50,70}$/);
  refused("1 2\n".repeat(1_048_577), null, /too large/);
});

test("more rows than fit are refused and not thinned out", () => {
  const rows = (n: number) => readTable(Array.from({ length: n }, (_, i) => `${i}\t${i * i}`).join("\n"));
  assert.equal(takeColumns(rows(10_000), [0, 1]).data.columns[0].length, 10_000);
  assert.throws(() => takeColumns(rows(10_001), [0, 1]), /At most 10,000 points fit\. The table has 10,001\./);
});

test("a number in a field takes both decimal signs", () => {
  const cases: [string, number | null][] = [["1,5", 1.5], ["1.5", 1.5], [" \u22122 ", -2], ["1e3", 1000], ["", null], ["-", null], ["1,2,3", null], ["1.234,5", null], ["0x10", null], ["1e999", null], ["Infinity", null]];
  for (const [text, value] of cases) assert.equal(readNumber(text), value, text);
});

test("encodings of old and foreign programs", () => {
  const text = "Länge;Kraft\n1,5;2";
  const utf16 = (little: boolean) => {
    const bytes = new Uint8Array(2 + 2 * text.length);
    const data = new DataView(bytes.buffer);
    [0xfeff, ...[...text].map((c) => c.charCodeAt(0))].forEach((c, i) => data.setUint16(2 * i, c, little));
    return bytes;
  };
  const utf8 = new TextEncoder().encode(text);
  const latin = Uint8Array.from([...text].map((c) => c.charCodeAt(0)));
  for (const bytes of [utf8, Uint8Array.of(0xef, 0xbb, 0xbf, ...utf8), latin, utf16(true), utf16(false)]) assert.equal(decodeTable(bytes), text);
  // The same signs as in src-tauri/src/files.rs.
  const signs = "€\u0081‚ƒ„…†‡ˆ‰Š‹Œ\u008dŽ\u008f\u0090‘’“”•–—˜™š›œ\u009džŸ";
  assert.equal(decodeTable(Uint8Array.from(signs, (_, i) => 0x80 + i)), signs);
});

test("a table survives in a project file", () => {
  const table: Table = readTable("V;P;σ\nml;kPa;kPa\n48;29,125;0,1\n46;30,5625;0,25\n");
  const { x, y, sigma } = proposeColumns(table);
  const { data } = takeColumns(table, [x, y, sigma!], "boyle.csv");
  assert.deepEqual(data.labels, ["V (ml)", "P (kPa)", "σ (kPa)"]);
  assert.deepEqual(extentOf(data), { xMin: 46, xMax: 48, yMin: 29.025, yMax: 30.8125 });
  const { project, notes } = readProject(writeProject({ ...newProject(), data, picture: "data" }, null, { application: "1", engine: "1" }));
  assert.deepEqual([project.data, notes], [data, []]);
});
