// What the parts for algebra, laws and simulations share: lanes, kinds of errors, commands, and projects that hold more
// than equations.
import assert from "node:assert/strict";
import test from "node:test";
import { commands, inBar, moreItems, toolsOf } from "../src/commands.ts";
import { newData, type Data } from "../src/data/data.ts";
import { NativeEngine } from "../src/engine/native-engine.ts";
import { errorKinds, type Engine } from "../src/engine/types.ts";
import { PROJECT_VERSION, readProject, writeProject } from "../src/project/format.ts";
import { History } from "../src/project/history.ts";
import { keepHistory, readHistory } from "../src/project/kept.ts";
import { addEquation, changeParameter, isEmpty, newProject, parameterOf, pictures, placeOf, sendEquation, type Project } from "../src/project/project.ts";
import { firstSpace } from "../src/project/space.ts";
import { openPictures, shownPicture } from "../src/pictures.ts";
import type { Session } from "../src/session.svelte.ts";
import { newSystem } from "../src/simulate/system.ts";
import { FakeWorker, fakeInvoke, settled, wasmEngine } from "./helpers.ts";

const versions = { application: "1.2.3", engine: "0.1.0" };
const pairs = newData([[48, 46.5, 1e-7], [29.125, 30.5625, -4]], "boyle.csv", ["V (ml)", ""]);
const oscillator = newSystem(["x'' = -k x", "x(0) = 1", "E = x'^2/2 + k x^2/2", "x >= -2"]);

test("the kinds of errors have the numbers of the bridge", () => {
  assert.deepEqual(["position", "data", "system", "start", "run", "saved"].map((k) => errorKinds.indexOf(k as "data")), [12, 13, 14, 15, 16, 17]);
  assert.equal(errorKinds.length, 18);
});

for (const [name, create] of [["WebAssembly", () => wasmEngine()], ["native", () => new NativeEngine(fakeInvoke().invoke)]] as [string, () => Engine][]) {
  test(`${name}: one engine answers for algebra, laws and simulations`, async () => {
    const engine = create();
    const formula = await engine.read("z = x y^2", "space");
    assert.ok(formula.ok);
    assert.deepEqual(formula.slopes, ["x", "y"]);
    assert.equal((await engine.simplify("y = x + x")).text, "y = 2*x");
    assert.equal((await engine.derivative("z = x y", 1, "space")).text, "z = x");
    const found = await engine.laws({ columns: [[1, 2, 4, 5, 8, 10], [2, 4, 8, 10, 16, 20]] });
    assert.ok(found.outcome === "law");
    assert.equal(found.laws[0].text, "y = 2*x");
    const system = await engine.readSystem("x'' = -x");
    assert.ok(system.ok);
    const request = { system: "x' = x\nx(0) = 1", end: 1, rows: 10 };
    const { run } = await engine.openRun(request);
    let part = await engine.continueRun(run, 0, 200);
    while (part.phase !== "done") part = await engine.continueRun(run, 0, 200);
    assert.equal(part.evidence, "Measured");
    assert.ok(Math.abs(part.facts[0].last - Math.E) < 1e-6);
    const again = await engine.restoreRun(await engine.saveRun(run), request);
    await engine.closeRun(run);
    await engine.closeRun(again.run);
    const view = { xMin: 0, xMax: 1, yMin: 0, yMax: 1 };
    const field = await engine.arrows({ system: "x' = y\ny' = -x", time: 0, across: 0, upwards: 1, values: [0, 0], view, columns: 2, rows: 2 });
    assert.equal(field.arrows.length, 8);
    engine.dispose();
  });
}

test("WebAssembly: an aborted search ends its worker, an aborted piece of a run leaves the worker and its runs", async () => {
  const engine = wasmEngine(true);
  const [search, piece] = [new AbortController(), new AbortController()];
  const outcomes = [engine.laws({ columns: pairs.columns }, { signal: search.signal }), engine.continueRun(1, 0, 200, piece.signal)].map((p) =>
    p.then(() => "answered", (e: Error) => e.name),
  );
  await settled();
  // A search, a run and a plot do not wait for each other.
  const plot = engine.plot({ equation: "x = y", view: { xMin: 0, xMax: 1, yMin: 0, yMax: 1 }, depth: 4 });
  await settled();
  assert.deepEqual(FakeWorker.all.map((w) => w.received), [[1], [2], [3]]);
  search.abort();
  piece.abort();
  assert.deepEqual(await Promise.all(outcomes), ["AbortError", "AbortError"]);
  const [laws, runs, plots] = FakeWorker.all;
  assert.deepEqual([laws.terminated, laws.cancelled, runs.terminated, runs.cancelled, plots.terminated], [true, [], false, [2], false]);
  const next = engine.continueRun(1, 0, 200).catch((e: Error) => e.name);
  await settled();
  assert.deepEqual(runs.received, [2, 4], "the same worker");
  runs.release();
  plots.release();
  assert.equal(await next, "PlotError");
  assert.ok((await plot).markedCells > 0);
});

test("a system or data alone is a project", () => {
  const none = newProject();
  assert.ok(isEmpty(none));
  for (const p of [newProject(["y = x"]), { ...none, system: oscillator }, { ...none, data: pairs }]) assert.ok(!isEmpty(p));
});

test("new entries belong to space if it is open, and else to the plane", () => {
  assert.deepEqual(pictures.map(placeOf), ["plane", "space", "plane", "plane"]);
  for (const picture of pictures) {
    const { project } = addEquation({ ...newProject(), picture }, "y = x");
    assert.deepEqual([project.picture, project.equations[0].place], [picture, placeOf(picture)]);
  }
  const { project, id } = addEquation({ ...newProject(), picture: "data" }, "z = x");
  assert.equal(sendEquation(project, id!, "space")!.picture, "space");
});

const bare = (p: Project) => ({ ...p, document: 0, equations: p.equations.map((e) => ({ ...e, id: 0 })) });

test("a system and data survive saving and opening, and only they need version 3", () => {
  const plain = newProject(["y = x"]);
  const inSpace = sendEquation(plain, plain.equations[0].id, "space")!;
  const cases: [Project, number][] = [
    [plain, 1],
    [inSpace, 2],
    [{ ...plain, system: oscillator }, 3],
    [{ ...inSpace, system: oscillator, data: pairs }, 3],
    [{ ...newProject(), system: { ...oscillator, end: -5, rows: 20_000, method: "implicit", tolerance: 1e-11, absolute: 1e-12, longest: 0.1 + 0.2 }, picture: "simulate" }, 3],
    [{ ...newProject(), system: oscillator, runView: { across: "t", upwards: ["x", "x'", "E"], range: { xMin: 0, xMax: 0.1 + 0.2, yMin: -1e-9, yMax: 1e21 }, path: false, directions: false }, picture: "simulate" }, 3],
    [{ ...newProject(), system: oscillator, runView: { ...newProject().runView, across: "E" }, picture: "simulate" }, 3],
    [{ ...newProject(), data: { ...pairs, columns: [...pairs.columns, [0.1, 0.2, 0.3]], labels: ["a", "", "c"], shown: false }, dataView: { xMin: 0, xMax: 50, yMin: -1e-9, yMax: 1e21 } }, 3],
    [{ ...newProject(), data: newData([[1], [2]]), picture: "data" }, 3],
    [{ ...plain, picture: "simulate" }, 3],
    [{ ...plain, picture: "data" }, 3],
  ];
  for (const [project, version] of cases) {
    const text = writeProject(project, null, versions);
    assert.ok(text.startsWith(`cartesian-project ${version}\n`), text);
    const read = readProject(text);
    assert.deepEqual(read.notes, [], text);
    assert.deepEqual(bare(read.project), bare(project), text);
    assert.equal(writeProject(read.project, null, versions), text);
  }
  assert.equal(PROJECT_VERSION, 3);
});

test("a file that does not say what is open shows what it has", () => {
  const read = (...parts: string[]) => readProject(["cartesian-project 3", ...parts].join("\n")).project.picture;
  const [system, data, flat] = ["[system]\nformula = x' = x", "[data]\nrow = 1 2", "[equation 1]\nformula = y = x"];
  assert.deepEqual([read(system), read(data), read(system, data), read(system, flat), read("[view]\npicture = plane", system)], ["simulate", "data", "simulate", "plane", "plane"]);
});

test("damaged systems and data are named and left out", () => {
  const { project, notes } = readProject(
    ["cartesian-project 3", "[system]", "formula = x' = x", "formula =", "end = soon", "rows = 1", "method = magic", "tolerance = 1", "longest-step = -1", "[data]", "name =", "row = 1 2", "row = 1 2 3", "row = 1 nan", "row = 3 4"].join("\n"),
  );
  assert.deepEqual(project.system, newSystem(["x' = x"]));
  assert.deepEqual(project.data, newData([[1, 3], [2, 4]]));
  assert.equal(notes.length, 8, notes.join("\n"));
  assert.ok(notes[0].startsWith("Line 4 was skipped") && notes[6].startsWith("Line 13 was skipped"), notes.join("\n"));
  const looked = readProject("cartesian-project 3\n[system]\nformula = x' = x\nacross = a b\nupwards = x; = y\nx = 3 to 1\ny = 0 to 1\npath = perhaps\ndirections = off\n");
  assert.deepEqual([looked.project.runView, looked.notes.length], [{ ...newProject().runView, directions: false }, 4]);
  const refused = (...lines: string[]) => assert.throws(() => readProject(["cartesian-project 3", ...lines].join("\n")), /contains no equation/);
  refused("[system]", "end = 3");
  refused("[data]", "name = nothing");
  // Times, places and momenta of a later application are no pairs with uncertainties.
  refused("[data]", "kind = trajectory", "row = 0 1 2");
  const twice = readProject("cartesian-project 3\n[data]\nrow = 1 2\n[data]\nrow = 3 4\n");
  assert.deepEqual([twice.project.data!.columns, twice.notes.length], [[[1], [2]], 1]);
  const many = readProject(`cartesian-project 3\n[data]\n${"row = 1 2\n".repeat(10_003)}`);
  assert.deepEqual([many.project.data!.columns[0].length, many.notes], [10_000, ["Line 2: only 10000 rows of data fit. 3 were skipped."]]);
});

test("10,000 rows with all digits fit into a file", () => {
  const column = (k: number) => Array.from({ length: 10_000 }, (_, i) => -Math.PI * 10 ** -(100 + k) * (i + 1) ** 0.5);
  const data: Data = { ...pairs, columns: [column(1), column(2), column(3)], labels: ["", "", ""] };
  const text = writeProject({ ...newProject(), data }, null, versions);
  assert.deepEqual(readProject(text).project.data, data);
});

test("the steps for Undo hold a system and every table once", () => {
  const columns = [Array.from({ length: 1000 }, (_, i) => i / 7), Array.from({ length: 1000 }, (_, i) => i / 3)];
  const history = new History<Project>({ ...newProject(), data: newData(columns) });
  const change = (more: Partial<Project>) => history.change({ ...history.present, ...more });
  for (let i = 0; i < 20; i++) change({ data: { ...history.present.data!, name: `Table ${i}` } });
  change({ system: oscillator, picture: "simulate", dataView: { xMin: 0, xMax: 1, yMin: 0, yMax: 1 } });
  change({ data: pairs });
  change({ data: null });
  history.undo();
  const text = keepHistory(history, "p", true);
  assert.ok(text.length < 2 * JSON.stringify(columns).length, `${text.length} characters`);
  const kept = readHistory(text, "p")!;
  assert.deepEqual([kept.present, kept.past, kept.future], [history.present, history.around(50).past, history.around(50).future]);
  const damage: ((k: any) => void)[] = [
    (k) => (k.version = 2), (k) => delete k.tables, (k) => (k.tables[0] = [[1, 2], [3]]), (k) => (k.tables[1][0][0] = null), (k) => (k.tables[1] = [[], []]),
    (k) => (k.present.data.columns = 7), (k) => (k.present.data.labels = ["a"]), (k) => (k.present.data.shown = 1), (k) => delete k.present.data,
    (k) => (k.present.dataView = { xMin: 1, xMax: 0, yMin: 0, yMax: 1 }), (k) => delete k.present.system, (k) => (k.present.system.lines = "x"),
    (k) => (k.present.system.lines[0] = 5), (k) => (k.present.system.rows = 1), (k) => (k.present.system.method = "guess"), (k) => (k.present.system.tolerance = 1),
    (k) => (k.present.system.end = null), (k) => delete k.present.runView, (k) => (k.present.runView.across = "a b"), (k) => (k.present.runView.upwards = [1]), (k) => (k.present.runView.path = 1), (k) => (k.present.runView.range = { xMin: 1, xMax: 0, yMin: 0, yMax: 1 }), (k) => (k.present.system.longest = 0), (k) => (k.present.picture = "motion"),
  ];
  for (const harm of damage) {
    const broken = JSON.parse(text);
    harm(broken);
    assert.equal(readHistory(JSON.stringify(broken), "p"), null, String(harm));
  }
});

test("start values are letters: 1 for the unknown and 0 for its derivatives", () => {
  const p = newProject();
  assert.deepEqual(["a", "x(0)", "x'(0)", "θ''(0)"].map((n) => parameterOf(p, n).value), [1, 1, 0, 0]);
  const wider = changeParameter(p, "x'(0)", { max: 20 });
  assert.equal(parameterOf(wider, "x'(0)").value, 0);
  const names = ["x(0)", "x'(0)", "x_1''(-0.5)", "θ'(1e-3)"];
  let all: Project = { ...p, system: oscillator };
  for (const name of names) all = changeParameter(all, name, { value: 2.5 });
  const { project, notes } = readProject(writeProject(all, null, versions));
  assert.deepEqual([notes, project.parameters], [[], all.parameters]);
  const wrong = readProject("cartesian-project 3\n[system]\nformula = x' = x\n[parameter x']\nvalue = 1\n[parameter x(t)]\nvalue = 1\n");
  assert.equal(wrong.notes.length, 2);
});

/** What the list of commands asks of a session. */
const fakeSession = (project: Project) =>
  ({
    project, picture: shownPicture(project.picture), selected: null, canUndo: false, canRedo: false, full: false, tool: "select", playing: false, shapeShown: null, tilesTarget: null, tilesId: null, equation: () => null,
    simulation: { run: null, span: null, system: null, axes: null, camera: null, size: null, playing: false, trail: true, arrows: true },
    laws: { state: { kind: "ready" }, law: null, table: { open: false }, picture: { zooming: false, residuals: true } },
    camera: null, size: null, spaceSize: null, inSpace: placeOf(project.picture) === "space", entries: project.equations.filter((e) => e.place === placeOf(project.picture)),
  }) as unknown as Session;

test("every command has a name of its own that no label changes", () => {
  const seen = new Map<string, string>();
  for (const picture of pictures) {
    for (const texts of [[], ["y = x"]]) {
      const all = commands(fakeSession({ ...newProject(texts), picture }));
      assert.equal(new Set(all.map((c) => c.id)).size, all.length);
      for (const { id, label } of all) {
        assert.match(id, /^[a-z0-9]+(-[a-z0-9]+)*$/);
        assert.equal(seen.get(id) ?? label, label);
        seen.set(id, label);
      }
    }
  }
  assert.ok(["save-project", "undo", "trace", "section", "add-cube", "look-along-x", "go-to-space", "go-to-plane"].every((id) => seen.has(id)));
});

test("no tool and no command of the menu is lost in any arrangement", () => {
  for (const place of openPictures) {
    const session = fakeSession({ ...newProject([place === "space" ? "z = x" : "y = x"]), system: oscillator, data: pairs, picture: place });
    const all = commands(session);
    const { tools, few } = toolsOf(session);
    for (const id of [...tools, ...few]) assert.ok(id === null || all.some((c) => c.id === id && c.icon), String(id));
    // Without a run that has directions the button for them is not there, and it stands in the menu then.
    assert.equal(few.length, place === "simulate" ? 0 : 2);
    for (const layout of ["wide", "tablet", "upright", "phone", "flat"]) {
      const small = layout === "phone" || layout === "flat";
      const labels = moreItems(session, layout).map((i) => i.label);
      assert.equal(new Set(labels).size, labels.length, labels.join());
      for (const c of all) {
        if (c.file || (c.minor && !tools.includes(c.id)) || (c.phone && !small)) continue;
        const button = inBar(layout).includes(c.id) || (small ? few : tools).includes(c.id);
        const names = c.items ? c.items.map((i) => i.label) : [c.label];
        assert.ok(names.every((n) => labels.includes(n) !== button), `${c.id} on ${layout}: ${labels}`);
      }
      // One finger must be enough to enlarge.
      if (small) for (const name of ["Zoom in", "Zoom out", ...(place === "simulate" ? [] : ["Zoom to a rectangle"])]) assert.ok(labels.includes(name), name);
    }
  }
});

test("a project with a system or data alone can be saved from every picture", () => {
  const canSave = (p: Project) => !commands(fakeSession(p)).find((c) => c.id === "save-project")!.disabled;
  const none = { ...newProject(), space: firstSpace };
  for (const picture of pictures) {
    assert.deepEqual([canSave({ ...none, picture }), canSave({ ...none, picture, system: oscillator }), canSave({ ...none, picture, data: pairs })], [false, true, true]);
  }
});
