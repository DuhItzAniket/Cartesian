// Project files, palettes, history and parameters.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";
import { contrast, distance, withContrast } from "../src/appearance/colour.ts";
import { complete, readPalette, writePalette } from "../src/appearance/palette-file.ts";
import { colourNames, curveNames, palettes, textOn, weaknesses } from "../src/appearance/palettes.ts";
import { FileError } from "../src/files/lines.ts";
import { PROJECT_VERSION, readProject, writeProject } from "../src/project/format.ts";
import { History } from "../src/project/history.ts";
import { keepHistory, readHistory } from "../src/project/kept.ts";
import {
  addEquation, changeEquation, changeParameter, changeSpace, decimalsOf, entriesOf, MOST_EQUATIONS, moveEquation, newProject, onStep,
  parameterOf, removeEquation, sendEquation, stepOf, tilesFor, type Project,
} from "../src/project/project.ts";
import { newShape } from "../src/project/space.ts";

const versions = { application: "1.2.3", engine: "0.1.0" };
const view = { xMin: -5, xMax: 5, yMin: -4.875, yMax: 0.1 + 0.2 };
/** Everything but the identities, which are new in every session. */
const content = (p: Project) => ({
  ...p, camera: null, range: null, document: 0,
  tilesOf: p.equations.findIndex((e) => e.id === p.tilesOf),
  equations: p.equations.map((e) => ({ ...e, id: 0 })),
});

function example(): Project {
  let p = newProject(["y^2 = x^3 + a*x + b", "(x^2 + y^2 - 9)^2 = 0"], "Elliptic curve and circle");
  p = changeEquation(p, p.equations[0].id, { width: 3 });
  p = changeEquation(p, p.equations[1].id, { shown: false, method: "affine", depth: 9, colour: 5 });
  p = changeParameter(p, "a", { value: -4 });
  p = changeParameter(p, "v_max", { value: 1e-7, min: -1e-6, max: 1e-6 });
  return { ...p, tilesOf: p.equations[1].id, grid: true };
}

test("a project survives saving and opening, bit for bit", () => {
  const text = writeProject(example(), view, versions);
  const { project, notes, versions: found } = readProject(text);
  assert.deepEqual(notes, []);
  assert.deepEqual(content(project), content(example()));
  assert.deepEqual([project.range, found], [view, versions]);
  assert.equal(writeProject(project, project.range, versions), text);
});

test("the example in the description of the format can be read, and names every key", () => {
  const text = readFileSync(new URL("../../docs/PROJECT_FORMAT.md", import.meta.url), "utf8");
  const [project, spatial, further, palette] = [...text.matchAll(/```text\n(cartesian-[^]*?)```/g)].map((m) => m[1]);
  const read = readProject(project);
  assert.deepEqual(read.notes, []);
  const inSpace = readProject(spatial);
  assert.deepEqual(inSpace.notes, []);
  // Written again it is the same text, so every key is known and in its place.
  assert.equal(writeProject(inSpace.project, null, { application: "0.8.0-trial.1", engine: "0.1.0" }), spatial);
  const measured = readProject(further);
  assert.deepEqual(measured.notes, []);
  assert.equal(writeProject(measured.project, null, { application: "0.8.0-trial.1", engine: "0.1.0" }), further);
  const keys = (file: string) => new Set([...file.matchAll(/^([a-z][a-z-]*) = /gm)].map((m) => m[1]));
  assert.deepEqual(keys(project), keys(writeProject(example(), view, versions)));
  assert.deepEqual(readPalette(palette).notes, []);
  for (const name of keys(writePalette({ ...palettes.standard, base: "standard" }))) assert.ok(text.includes(name), name);
});

test("foreign files are refused in plain words", () => {
  for (const [text, words] of [
    ["", "no project"],
    ["{\"a\": 1}", "no project"],
    ["\u0000\u0001PNG", "no project"],
    [writePalette({ name: "x", base: "grey", light: { ink: "#000000" }, dark: {} }), "no project"],
    [`cartesian-project ${PROJECT_VERSION + 1}\n[equation 1]\nformula = y = x`, `version ${PROJECT_VERSION + 1}`],
    ["cartesian-project 1\ntitle = nothing", "no equation"],
    ["cartesian-project 1\n".padEnd(4_194_306, "x"), "too large"],
  ]) {
    assert.throws(() => readProject(text), (e) => e instanceof FileError && e.message.includes(words), words);
  }
});

test("damaged lines are named and left out, and the rest is used", () => {
  const { project, notes } = readProject(
    [
      "\ufeffcartesian-project 1", "title = A = B", "colour = 3", "nonsense", "[view]", "x = 5 to -5", "y = 0 to 1e999", "tiles = 9",
      "[equation 1]", "formula = y = x^2 = 3", "colour = 7", "depth = 40", "line = 2.5", "method = magic", "shown = perhaps",
      "[equation 2]", "colour = 2", "[parameter a]", "value = Infinity", "range = 0 to 4", "[server]", "address = https://example.org",
      "[parameter __proto__]", "value = 1",
    ].join("\r\n"),
  );
  assert.equal(project.title, "A = B");
  assert.deepEqual(project.equations.map((e) => [e.text, e.colour, e.depth, e.width]), [["y = x^2 = 3", 1, null, null]]);
  assert.equal(project.range, null);
  assert.deepEqual(parameterOf(project, "a"), { name: "a", value: 1, min: 0, max: 4 });
  assert.ok(notes[0].startsWith("Line 3 was skipped"));
  assert.match(notes.at(-1)!, /more lines were skipped/);
});

test("no change of a file stops the reader", () => {
  const good = writeProject(example(), view, versions);
  let seed = 7;
  const random = (n: number) => (seed = (seed * 48271) % 2147483647) % n;
  let read = 0;
  for (let round = 0; round < 4000; round++) {
    let text = good;
    for (let k = 0; k <= random(4); k++) {
      const [at, length] = [random(text.length), random(12)];
      const inserted = ["", "=", "[", "\n", "[equation 1]", "1e400", "\u2028", "-", "\ud800"][random(9)];
      text = text.slice(0, at) + inserted + text.slice(at + length);
    }
    try {
      const { project } = readProject(text);
      read++;
      assert.ok(project.equations.length >= 1 && project.equations.length <= MOST_EQUATIONS);
      for (const p of project.parameters) assert.ok(p.min <= p.value && p.value <= p.max && p.min < p.max);
      for (const e of project.equations) assert.ok(e.colour >= 1 && e.colour <= 6 && (e.depth === null || (e.depth >= 4 && e.depth <= 12)));
      readProject(writeProject(project, project.range, versions));
    } catch (error) {
      assert.ok(error instanceof FileError, String(error));
    }
  }
  assert.ok(read > 2000);
});

test("equations: six at most, colours are not repeated, moving changes the number and not the colour", () => {
  let p = newProject();
  for (let i = 0; i < 8; i++) p = addEquation(p, `x = ${i}`).project;
  assert.deepEqual(p.equations.map((e) => e.colour), [1, 2, 3, 4, 5, 6]);
  const third = p.equations[2].id;
  p = moveEquation(p, third, -1);
  assert.deepEqual(p.equations.map((e) => e.colour), [1, 3, 2, 4, 5, 6]);
  assert.equal(moveEquation(p, p.equations[0].id, -1), p);
  p = removeEquation({ ...p, tilesOf: third }, p.equations[0].id);
  assert.equal(p.tilesOf, third);
  p = removeEquation(p, third);
  assert.equal(p.tilesOf, "selected", "the choice ends with the equation");
  assert.equal(addEquation(p, "x = 9").project.equations.at(-1)!.colour, 1);
});

test("the steps for Undo survive the end of the application, and only with their project", () => {
  const history = new History<Project>(newProject());
  for (let i = 1; i <= 70; i++) history.change(addEquation(removeAll(history.present), `x = ${i}`).project);
  for (let i = 0; i < 5; i++) history.undo();
  const text = keepHistory(history, "the project", false);
  assert.ok(text.length < 100_000, `${text.length} characters for 55 steps`);
  const kept = readHistory(text, "the project")!;
  assert.deepEqual([kept.present, kept.saved, kept.past.length, kept.future.length], [history.present, false, 50, 5]);
  const again = new History<Project>(kept.present, undefined, kept.past, kept.future);
  assert.ok(again.canUndo && again.canRedo);
  again.undo();
  history.undo();
  assert.deepEqual(again.present, history.present);
  // New equations get numbers that no kept state uses.
  const used = [kept.present, ...kept.past, ...kept.future].flatMap((p) => [p.document, ...p.equations.map((e) => e.id)]);
  assert.ok(newProject(["y = x"]).equations[0].id > Math.max(...used));

  assert.equal(readHistory(text, "another project"), null);
  assert.equal(readHistory(null, "the project"), null);
  const damage: ((k: any) => void)[] = [
    (k) => (k.version = 1), (k) => (k.past = {}), (k) => (k.past[3] = null), (k) => (k.past[3].equations[0].text = 7),
    (k) => (k.past[3].equations[0].colour = 9), (k) => (k.past[3].equations[0].id = -1), (k) => (k.present.camera = { x: null }),
    (k) => (k.future[0].parameters = [{ name: "a", value: 5, min: 0, max: 1 }]), (k) => (k.present.tilesOf = "x"), (k) => delete k.present.grid,
    (k) => (k.past = Array(51).fill(k.present)),
  ];
  for (const change of damage) {
    const broken = JSON.parse(text);
    change(broken);
    assert.equal(readHistory(JSON.stringify(broken), "the project"), null, String(change));
  }
  for (let i = 0; i < text.length; i += 997) assert.equal(readHistory(text.slice(0, i), "the project"), null);
});

test("the steps for Undo hold the picture in space, and damaged ones are refused", () => {
  const history = new History<Project>({ ...newProject(["y = x"]), picture: "space" });
  history.change(addEquation(history.present, "z = x*y").project);
  history.change(addEquation(history.present, "", newShape("simplex", 6)).project);
  history.change(changeSpace(history.present, { section: { normal: [1, 0, 0.5], offset: 1, hide: "above", hatch: true, colour: 2 }, scale: "fit", axes: "cross" }));
  history.change({ ...history.present, picture: "plane" });
  history.undo();
  const text = keepHistory(history, "p", true);
  const kept = readHistory(text, "p")!;
  assert.deepEqual([kept.present, kept.past.length, kept.future.length, kept.saved], [history.present, 3, 1, true]);
  assert.equal(kept.past.at(-1)!.equations[2].shape!.dimension, 6);
  const damage: ((p: any) => void)[] = [
    (p) => delete p.space, (p) => (p.picture = "hall"), (p) => (p.space.box.xMin = 5), (p) => (p.space.box.zMax = null), (p) => (p.space.camera.zoom = 0),
    (p) => (p.space.camera.elevation = 91), (p) => (p.space.scale = "x"), (p) => (p.space.axes = null), (p) => (p.space.section.normal = [0, 0, 0]),
    (p) => (p.space.section.normal = [1, 1]), (p) => (p.space.section.hide = 1), (p) => (p.space.section.colour = 1.5), (p) => delete p.equations[1].look,
    (p) => (p.equations[1].look.opacity = 55), (p) => (p.equations[1].look.cells = 1e6), (p) => (p.equations[1].place = "x"), (p) => delete p.equations[1].shape,
    (p) => (p.equations[2].shape.kind = "toString"), (p) => (p.equations[2].shape.dimension = 40), (p) => (p.equations[2].shape.slices = [0]),
    (p) => (p.equations[2].shape.turns = [{ from: 0, to: 9, angle: 1 }]), (p) => (p.equations[2].shape.eye = 1), (p) => (p.equations[0].shape = p.equations[2].shape),
  ];
  for (const change of damage) {
    const broken = JSON.parse(text);
    change(broken.present);
    assert.equal(readHistory(JSON.stringify(broken), "p"), null, String(change));
  }
});

const removeAll = (p: Project): Project => ({ ...p, equations: [] });

test("the button of a message leads back to its state, whatever was changed since", () => {
  const history = new History(0);
  for (const n of [1, 2, 3, 4]) history.change(n);
  history.undoTo(2);
  assert.equal(history.present, 2);
  history.redo();
  assert.equal(history.present, 3);
  history.undoTo(7);
  assert.equal(history.present, 3, "a state that is not there");
});

test("tiles belong to the chosen equation, else to the selected one, and never to a hidden one", () => {
  let p = newProject(["x = 1", "x = 2", "x = 3"]);
  const [a, b, c] = p.equations.map((e) => e.id);
  const owner = (selected: number | null, last: number | null = null, can = (_: { id: number }) => true) => tilesFor(p, selected, last, can);
  assert.deepEqual([owner(b), owner(null), owner(null, c), owner(99)], [b, a, c, a]);
  p = changeEquation(p, b, { shown: false });
  assert.deepEqual([owner(b), owner(b, c), owner(b, b)], [a, c, a]);
  p = { ...p, tilesOf: c };
  assert.deepEqual([owner(a), owner(b)], [c, c]);
  assert.equal(owner(b, null, (e) => e.id !== c), a, "the chosen one has no tiles at the moment");
  p = { ...p, tilesOf: b };
  assert.equal(owner(c), c, "the chosen one is hidden");
  for (const id of [a, c]) p = changeEquation(p, id, { shown: false });
  assert.equal(owner(a), null);
});

test("tiles belong to the plane only", () => {
  let p = newProject(["y = x", "y = 2x"]);
  const [a, b] = p.equations.map((e) => e.id);
  const { project, id } = addEquation({ ...p, picture: "space", tilesOf: b }, "z = x");
  p = project;
  assert.equal(tilesFor(p, id, null, () => true), b);
  assert.equal(tilesFor({ ...p, tilesOf: "selected" }, id, null, () => true), a, "a surface is selected");
  assert.equal(tilesFor({ ...p, tilesOf: "selected" }, id, b, () => true), b, "the last one keeps them during a look into space");
  assert.equal(sendEquation(p, b, "space")!.tilesOf, "selected");
});

test("old project files keep the equation of their tiles", () => {
  const file = (tiles: string) => `cartesian-project 1\n[view]\n${tiles}\n[equation 1]\nformula = x = 1\n[equation 2]\nformula = x = 2\n`;
  const read = (tiles: string) => {
    const { project, notes } = readProject(file(tiles));
    return [project.tilesOf === null ? "off" : project.tilesOf === "selected" ? "selected" : project.equations.findIndex((e) => e.id === project.tilesOf) + 1, notes.length];
  };
  assert.deepEqual(["tiles = 1", "tiles = 2", "tiles = 5", "tiles = off", "tiles = selected", "grid = on", "tiles = x"].map(read), [[1, 0], [2, 0], ["selected", 0], ["off", 0], ["selected", 0], ["selected", 0], ["selected", 1]]);
});

test("files that earlier applications have written open without a note and keep their meaning", () => {
  const folder = new URL("../testdata/projects/", import.meta.url);
  const expected: Record<string, [place: string, tiles: string | number, plane: number, space: number, version: number]> = {
    // Written by the first Graph view (commits 60e9573 and c69a878), which knew only numbers and `off`.
    "plane-first": ["plane", 2, 2, 0, 1],
    "plane-one": ["plane", "selected", 1, 0, 1],
    "plane-off": ["plane", "off", 2, 0, 1],
    // By the Graph view after the second test on devices (d07261e).
    "plane-selected": ["plane", "selected", 2, 0, 1],
    "plane-chosen": ["plane", 2, 2, 0, 1],
    // By the first Space view (51606c7), which wrote numbers as well, and `off` without an equation in the plane.
    "space-both": ["space", 1, 2, 2, 2],
    "space-one-curve": ["plane", "selected", 1, 2, 2],
    "space-only": ["space", "selected", 0, 2, 2],
    // By this one: `tiles = selected` in version 2, a chosen equation behind a surface, and a former section.
    "both": ["plane", 3, 2, 3, 2],
    "both-selected": ["space", "selected", 2, 3, 2],
  };
  assert.deepEqual(readdirSync(folder).sort(), Object.keys(expected).map((n) => `${n}.cartesian`).sort());
  for (const [name, [place, tiles, plane, space, version]] of Object.entries(expected)) {
    const text = readFileSync(new URL(`${name}.cartesian`, folder), "utf8");
    const { project: p, notes } = readProject(text);
    assert.deepEqual(notes, [], name);
    const owner = p.tilesOf === null ? "off" : p.tilesOf === "selected" ? "selected" : p.equations.findIndex((e) => e.id === p.tilesOf) + 1;
    assert.deepEqual([p.picture, owner, entriesOf(p, "plane").length, entriesOf(p, "space").length], [place, tiles, plane, space], name);
    const again = writeProject(p, p.range, { application: "0.8.0-trial.1", engine: "0.1.0" });
    // Only the word for the tiles may differ from what was there.
    const rest = (file: string) => file.replace(/^tiles = .*$/m, "");
    assert.equal(rest(again), rest(text), name);
    assert.ok(again.startsWith(`cartesian-project ${version}\n`) && text.startsWith(`cartesian-project ${version}\n`), name);
    assert.deepEqual(content(readProject(again).project), content(p), name);
    if (name.startsWith("both")) assert.equal(again, text, name);
  }
});

test("a number for the tiles counts equations that were skipped", () => {
  const { project } = readProject("cartesian-project 1\n[view]\ntiles = 3\n[equation 1]\nformula =\n[equation 2]\nformula = x = 1\n[equation 3]\nformula = x = 2\n");
  assert.deepEqual([project.equations.length, project.tilesOf], [2, project.equations[1].id]);
});

test("in an old file with one equation the tiles go on to the next one that is added", () => {
  const { project } = readProject("cartesian-project 1\n[view]\ntiles = 1\n[equation 1]\nformula = y = x\n");
  assert.equal(project.tilesOf, "selected");
  const { project: both, id } = addEquation(project, "y = ln x");
  assert.equal(tilesFor(both, id, both.equations[0].id, () => true), id);
});

test("parameters stay in their range, and steps are round numbers", () => {
  let p = changeParameter(newProject(), "a", { value: 25 });
  assert.deepEqual(parameterOf(p, "a"), { name: "a", value: 25, min: -10, max: 25 });
  p = changeParameter(p, "a", { min: 0, max: 5 });
  assert.equal(parameterOf(p, "a").value, 5);
  assert.equal(changeParameter(p, "a", { min: 9 }), p);
  assert.equal(changeParameter(p, "a", { value: Number.NaN }), p);
  const step = stepOf({ name: "a", value: 0, min: -10, max: 10 });
  assert.deepEqual([step, decimalsOf(step), onStep(0.1 + 0.2, step), onStep(-4.004, 0.01)], [0.05, 2, 0.3, -4]);
  assert.deepEqual([stepOf({ name: "a", value: 0, min: 0, max: 1e-6 }), decimalsOf(2e-9)], [2e-9, 9]);
});

test("undo and redo, with the letters of one word as one step", () => {
  let time = 0;
  const h = new History("", () => time);
  for (const text of ["y", "y =", "y = x"]) {
    time += 100;
    h.change(text, "typing");
  }
  time += 5000;
  h.change("y = x^2", "typing");
  h.change("z", null);
  h.change("z", null);
  h.undo();
  h.undo();
  assert.equal(h.present, "y = x");
  h.undo();
  assert.deepEqual([h.present, h.canUndo, h.canRedo], ["", false, true]);
  h.redo();
  h.redo();
  assert.equal(h.present, "y = x^2");
  h.endGroup();
  h.change("y = x^3", "typing");
  assert.deepEqual([h.canRedo, h.present], [false, "y = x^3"]);
  h.undo();
  assert.equal(h.present, "y = x^2");
  for (let i = 0; i < 1000; i++) h.change(String(i));
  let steps = 0;
  while (h.canUndo) (h.undo(), steps++);
  assert.equal(steps, History.LONGEST);
});

test("every ready palette is readable, in light and dark", () => {
  for (const { name, light, dark } of Object.values(palettes)) {
    for (const colours of [light, dark]) {
      assert.deepEqual(weaknesses(colours), [], name);
      for (const curve of curveNames) {
        assert.ok(contrast(textOn(colours[curve], colours), colours[curve]) >= 4.5, `number on ${curve} of ${name}`);
      }
    }
  }
  for (const colours of [palettes.contrast.light, palettes.contrast.dark]) {
    assert.ok(["paper", "panel", "raised"].every((g) => contrast(colours.ink2, colours[g as "paper"]) >= 7));
  }
});

test("curves and the green of Enclosed stay apart for colour-blind eyes, as far as the settings say", () => {
  const least = (key: "standard" | "colourblind", visions: Parameters<typeof distance>[2][]) =>
    Math.min(
      ...(["light", "dark"] as const).flatMap((mode) => {
        const colours = [...curveNames, "enclosed" as const].map((n) => palettes[key][mode][n]);
        return colours.flatMap((a, i) => colours.slice(i + 1).flatMap((b) => visions.map((v) => distance(a, b, v))));
      }),
    );
  assert.ok(least("standard", ["normal", "protanopia", "deuteranopia"]) >= 8, "red-green");
  const all = least("colourblind", ["normal", "protanopia", "deuteranopia", "tritanopia"]);
  assert.ok(all >= 8, `all kinds: ${all}`);
});

test("a proposal for a weak colour keeps the hue and is readable", () => {
  const { light } = palettes.standard;
  const [weak] = weaknesses({ ...light, curve1: "#c8d8ff" });
  assert.deepEqual([weak.name, weak.needed], ["curve1", 3]);
  assert.ok(weak.contrast < 1.5);
  assert.deepEqual(weaknesses({ ...light, curve1: weak.proposal! }), []);
  const [r, , b] = [1, 3, 5].map((i) => Number.parseInt(weak.proposal!.slice(i, i + 2), 16));
  assert.ok(b > r + 20, "still blue");
  assert.equal(withContrast("#777777", ["#000000", "#ffffff"], 10), null);
});

test("a palette survives saving and opening, and damaged ones are explained", () => {
  const own = { name: "Lecture", base: "contrast" as const, light: { curve1: "#112233", badGround: "#ffeeee" }, dark: { ink: "#fefefe" } };
  const { palette, notes } = readPalette(writePalette(own));
  assert.deepEqual([palette, notes], [own, []]);
  assert.equal(complete(palette).light.curve1, "#112233");
  assert.equal(complete(palette).light.curve2, palettes.contrast.light.curve2);
  assert.deepEqual(Object.keys(complete(palette).dark).sort(), [...colourNames].sort());
  const damaged = readPalette("cartesian-palette 1\nbase = neon\n[light]\ncurve1 = red\ncurve2 = #010203\nglow = #fff\n[sepia]\nink = #000000");
  assert.deepEqual([damaged.palette.light, damaged.palette.base, damaged.notes.length], [{ curve2: "#010203" }, "standard", 4]);
  assert.throws(() => readPalette("cartesian-palette 1\n[light]\ncurve1 = url(x)"), FileError);
  assert.throws(() => readPalette("cartesian-palette 2"), /version 2/);
});

test("extreme files are refused or skipped with a reason", () => {
  const file = (first: string, more = "") => `${first}\n[equation 1]\nformula = y = a x\n${more}`;
  assert.throws(() => readProject(file("cartesian-project 0")), /version 0/);
  assert.throws(() => readProject(file("cartesian-project 4")), /version 4/);
  // The ends of the range are numbers, but their distance is not.
  const { project, notes } = readProject(file("cartesian-project 1", "depth = auto\n[parameter a]\nrange = -1e308 to 1e308\n"));
  assert.match(notes[0], /"range" cannot be/);
  assert.deepEqual([parameterOf(project, "a").min, project.equations[0].depth], [-10, null]);
  assert.equal(changeParameter(project, "a", { min: -1e308, max: 1e308 }), project);
});
