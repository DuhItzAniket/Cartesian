// The picture of a run without a browser: axes, view, time, the lines of the sheet, and how much is drawn per refresh.
import assert from "node:assert/strict";
import test from "node:test";
import { contrast } from "../src/appearance/colour.ts";
import type { Claim } from "../src/claims.ts";
import { palettes } from "../src/appearance/palettes.ts";
import type { System } from "../src/engine/types.ts";
import { changeParameter, newProject, parameterOf, type Project } from "../src/project/project.ts";
import { cameraOn, contains, panned, rangeOf, resized, viewOf, zoomed, type RunCamera } from "../src/simulate/camera.ts";
import { axesOf, choose, columnsOf, directionsOf, speedsOf } from "../src/simulate/columns.ts";
import { requestFor } from "../src/simulate/directions.ts";
import { projectOfSystem, systemExamples } from "../src/simulate/examples.ts";
import { frameOf, runCsv, runSvg, type RunFigure } from "../src/simulate/figure.ts";
import { nameInPicture } from "../src/formula/letters.ts";
import { axesOfScales, without, type Free, type KeptScales } from "../src/plot/annotations.ts";
import { piecesOf, rowsOf } from "../src/simulate/lines.ts";
import { arrowsOf, clipped, freeBeside, paleOf, RunPainter, type RunScene } from "../src/simulate/paint.ts";
import { startOf } from "../src/simulate/start.ts";
import { newSystem, requestOf } from "../src/simulate/system.ts";
import { rowAfter, rowAt, speedsFor, speedText, timeDecimals, timeText, usualSpeed } from "../src/simulate/time.ts";
import { wasmEngine } from "./helpers.ts";

Object.assign(globalThis, { $state: Object.assign(<T>(v: T) => v, { raw: <T>(v: T) => v }) });
const { SimulationWork } = await import("../src/simulate/work.svelte.ts");

const engine = wasmEngine();
const read = async (...lines: string[]) => {
  const system = await engine.readSystem(lines.join("\n"));
  assert.ok(system.ok, JSON.stringify(system));
  return system as System;
};
const names = ({ across, upwards, equal }: ReturnType<typeof axesOf>) => [across.name, upwards.map((c) => c.name).join(" "), equal];
const size = { width: 800, height: 600 };
const near = (a: number, b: number, most = 1e-9) => assert.ok(Math.abs(a - b) <= most, `${a} and ${b}`);
/** A circle that is run through again and again: time, cosine, sine. */
const turning = (count: number, turns = 20) => {
  const rows = new Float64Array(3 * count);
  for (let r = 0; r < count; r++) rows.set([r / 100, Math.cos((2 * Math.PI * turns * r) / count), Math.sin((2 * Math.PI * turns * r) / count)], 3 * r);
  return { id: count, rows, count, width: 3 };
};

test("the first picture of a system: a place, a phase picture, or a value over the time", async () => {
  const of = async (...lines: string[]) => names(axesOf(await read(...lines), null, null));
  assert.deepEqual(await of("x'' = -x", "y'' = -y"), ["x", "y", true]);
  assert.deepEqual(await of("θ'' = -sin θ", "X = sin θ", "Y = -cos θ"), ["theta", "theta'", false]);
  assert.deepEqual(await of("x' = 10 (y - x)", "y' = 28 x - y - x z", "z' = x y - 8z/3"), ["x", "z", true]);
  assert.deepEqual(await of("y' = x - y"), ["x", "y", false]);
  assert.deepEqual(await of("u' = -u"), ["t", "u", false]);
});

test("axes are chosen by name, over the time several, and survive another system", async () => {
  const system = await read("θ'' = -sin θ", "E = θ'^2/2 - cos θ");
  const axes = (a: string | null, u: string[] | null) => axesOf(system, a, u);
  assert.deepEqual(columnsOf(system).map((c) => [c.index, c.name, c.kind]), [[0, "t", "time"], [1, "theta", "state"], [2, "theta'", "state"], [3, "E", "quantity"]]);
  const [t, theta, speed, energy] = columnsOf(system);
  // Over the time in the order of the columns, whatever was pressed first.
  let chosen = choose(axes(null, null), "across", t);
  assert.deepEqual(names(axes(chosen.across, chosen.upwards)), ["t", "theta'", false]);
  chosen = choose(axes(chosen.across, chosen.upwards), "upwards", energy);
  chosen = choose(axes(chosen.across, chosen.upwards), "upwards", theta);
  assert.deepEqual(names(axes(chosen.across, chosen.upwards)), ["t", "theta theta' E", false]);
  chosen = choose(axes(chosen.across, chosen.upwards), "upwards", speed);
  assert.deepEqual(names(axes(chosen.across, chosen.upwards)), ["t", "theta E", false]);
  // The last one stays.
  const one = axes("t", ["E"]);
  assert.deepEqual(choose(one, "upwards", energy), { across: "t", upwards: ["E"] });
  // A path has one column on each axis, and both change places.
  assert.deepEqual(names(axes("theta", ["theta'", "E"])), ["theta", "theta'", false]);
  const swapped = choose(axes(null, null), "across", speed);
  assert.deepEqual(names(axes(swapped.across, swapped.upwards)), ["theta'", "theta", false]);
  assert.deepEqual(names(axes("gone", ["lost"])), ["theta", "theta'", false]);
});

test("arrows of direction only where every place has one", async () => {
  const of = async (lines: string[], across: string | null = null, upwards: string[] | null = null) => {
    const system = await read(...lines);
    return directionsOf(system, axesOf(system, across, upwards));
  };
  assert.deepEqual(await of(["θ'' = -sin θ - b θ'"]), { across: 0, upwards: 1 });
  assert.deepEqual(await of(["y' = x - y"]), { across: null, upwards: 0 });
  assert.equal(await of(["x'' = -x + sin t"]), null, "another direction at every time");
  assert.equal(await of(["x'' = -x + f", "f = cos(3t)"]), null);
  assert.deepEqual(await of(["x'' = -x + theta_t"]), { across: 0, upwards: 1 }, "an index is no time");
  assert.equal(await of(["x'' = -x/r^3", "y'' = -y/r^3", "r = sqrt(x^2 + y^2)"]), null, "the speed decides as well");
  assert.equal(await of(["x'' = -x", "E = x^2"], "x", ["E"]), null);
  const orbit = await read("x'' = -x", "y'' = -y");
  assert.deepEqual(speedsOf(orbit, axesOf(orbit, null, null)), [2, 4]);
  assert.equal(speedsOf(orbit, axesOf(orbit, "x", ["x'"])), null);

  // The cells lie at the same places of the plane, wherever the view is.
  const system = await read("x'' = -x");
  const camera = cameraOn([-2, 2], [-1, 1], size, false);
  const at = (c: typeof camera) => requestFor(system, "x'' = -x", {}, { across: 0, upwards: 1 }, c, size);
  const [here, there] = [at(camera), at(panned(camera, 30, 20))];
  const width = (r: typeof here) => (r.view.xMax - r.view.xMin) / r.columns;
  near(width(here), width(there), 1e-12);
  near(((here.view.xMin - there.view.xMin) / width(here)) % 1, 0, 1e-9);
  const field = await engine.arrows(here);
  const arrows = [...arrowsOf({ ...here, arrows: field.arrows }, viewOf(camera, size), size)];
  assert.ok(arrows.length > 60 && arrows.length <= here.columns * here.rows);
  // x' = y: to the right above the axis. Every arrow has the same length on the screen.
  for (const [x0, y0, x1, y1] of arrows) {
    near(Math.hypot(x1 - x0, y1 - y0), 18, 1e-9);
    if ((y0 + y1) / 2 < size.height / 2 - camera.y / camera.upwards - 30) assert.ok(x1 > x0);
  }
});

test("the view holds the path, keeps its place while zooming, and has round circles for a place", () => {
  const free = cameraOn([-2, 2], [-5, 5], size, false);
  assert.ok(contains(viewOf(free, size), [-2, 2], [-5, 5]));
  assert.notEqual(free.across, free.upwards);
  const round = cameraOn([-2, 2], [-5, 5], size, true);
  assert.equal(round.across, round.upwards);
  assert.ok(contains(viewOf(round, size), [-2, 2], [-5, 5]));
  const before = viewOf(free, size);
  const closer = viewOf(zoomed(free, size, 3, 200, 450), size);
  near(before.xMin + (200 / 800) * (before.xMax - before.xMin), closer.xMin + (200 / 800) * (closer.xMax - closer.xMin));
  near(before.yMax - (450 / 600) * (before.yMax - before.yMin), closer.yMax - (450 / 600) * (closer.yMax - closer.yMin));
  near((closer.xMax - closer.xMin) * 3, before.xMax - before.xMin);
  // A value that does not change has a width as well.
  const flat = viewOf(cameraOn([0, 20], [3, 3], size, false), size);
  assert.ok(flat.yMin < 3 && flat.yMax > 3);
  const other = resized(free, size, { width: 400, height: 900 }, false);
  const same = viewOf(other, { width: 400, height: 900 });
  for (const k of ["xMin", "xMax", "yMin", "yMax"] as const) near(same[k], before[k]);
});

test("a solution that grows without bound does not fill the view with its last steps", async () => {
  const request = { system: "x' = x^2\nx(0) = 1", end: 3, rows: 2000 };
  const { run } = await engine.openRun(request);
  let part = await engine.continueRun(run, 0, 10_000);
  const rows: number[] = [...part.rows];
  while (!part.done) {
    part = await engine.continueRun(run, rows.length / part.width, 10_000);
    rows.push(...part.rows);
  }
  assert.equal(part.ended, "blow-up");
  const path = { rows: Float64Array.from(rows), count: rows.length / part.width, width: part.width };
  assert.ok(part.facts[0].high > 1000);
  const [low, high] = rangeOf(part, path, 1)!;
  assert.ok(low >= 1 && low < 1.1 && high > 5 && high < 100, `${low} to ${high}`);
  await engine.closeRun(run);
});

test("the nearest row belongs to a time, forwards and backwards", () => {
  const path = turning(1001);
  assert.deepEqual([rowAt(path, null), rowAt(path, 0), rowAt(path, 5.004), rowAt(path, 5.006), rowAt(path, 99)], [1000, 0, 500, 501, 1000]);
  assert.deepEqual([rowAfter(path, 5.004), rowAfter(path, 5), rowAfter(path, 99)], [501, 501, 1001]);
  const back = { ...path, rows: path.rows.map((v, i) => (i % 3 === 0 ? -v : v)) };
  assert.deepEqual([rowAt(back, -5.004), rowAfter(back, -5.004)], [500, 501]);
  assert.deepEqual([20, 5, 100, 0.01, 1e6].map(usualSpeed), [1, 1, 1, 0.001, 1e5]);
  assert.deepEqual(speedsFor(20), [0.1, 0.25, 0.5, 1, 2, 5, 10]);
  assert.ok(speedsFor(0.01).includes(usualSpeed(0.01)));
  assert.deepEqual([speedText(0.25), speedText(1e5)], ["0.25\u00d7", "1e5\u00d7"]);
  assert.deepEqual([20, 5, 200, 1e5, 0.01].map(timeDecimals), [2, 3, 1, 0, 5]);
  assert.deepEqual([timeText(12.4, 2), timeText(-0.001, 2), timeText(-1, 1)], ["12.40", "0.00", "\u22121.0"]);
});

test("rows of the sheet keep their form and their number while another line is being typed", async () => {
  const lines = ["θ'' = -ω^2 θ", "ω = 2", "v' = -v; w' = v"];
  const system = await read(...lines);
  const rows = rowsOf(lines, system, lines);
  assert.deepEqual(rows.map((r) => [r.number, r.statements?.length, r.offset]), [[1, 1, 0], [null, 1, 13], [2, 2, 19]]);
  const typed = ["θ'' = -ω^2 θ +", "ω = 2", "v' = -v; w' = v", ""];
  assert.deepEqual(rowsOf(typed, system, lines).map((r) => [r.number, r.statements?.length]), [[1, undefined], [null, 1], [2, 2], [null, undefined]]);
  for (const [text, number] of [["dx/dt = v", 1], ["\\dot{x} = v", 1], ["x'(t) = v", 1], ["x(0) = 1", null], ["y >= 0", null], ["E = x'^2", null]] as const) assert.equal(rowsOf([text], null, [])[0].number, number, text);
  // The places of an error count through the whole text.
  const wrong = await engine.readSystem("x' = y\ny' = sin(x");
  assert.ok(!wrong.ok && wrong.line === 1);
  const pieces = piecesOf("y' = sin(x", wrong, 7);
  assert.equal(pieces.map((p) => p.text).join(""), "y' = sin(x");
  assert.deepEqual(pieces.filter((p) => p.marked).map((p) => p.text), ["("]);
  assert.deepEqual(piecesOf("x' =", { opening: null, position: 4 }, 0).filter((p) => p.marked).length, 1);
});

test("the start is moved where it stands: in a letter, or in a line with a number", async () => {
  const project: Project = { ...newProject(), system: newSystem(["x'' = -x", "x(0) = \u22121.5", "y' = y", "y(0) = 2a"]) };
  const system = await read(...project.system!.lines);
  const [x, speed, y] = [0, 1, 2].map((i) => startOf(system, project, i));
  assert.deepEqual([x!.value, speed!.value, y], [-1.5, 0, null]);
  const moved = speed!.put(x!.put(project, -0.00000025), 3);
  assert.equal(moved.system!.lines[1], "x(0) = -0.00000025");
  assert.ok((await engine.readSystem(moved.system!.lines.join("\n"))).ok);
  assert.equal(parameterOf(moved, "x'(0)").value, 3);
  // Two statements in one line: nothing is written into a line that says more.
  const both = await read("x' = -x; x(0) = 1");
  assert.equal(startOf(both, { ...project, system: newSystem(["x' = -x; x(0) = 1"]) }, 0), null);
});

test("the sliders of the examples begin in their middle part", () => {
  for (const example of systemExamples) {
    const project = projectOfSystem(example);
    for (const { name, value, min, max } of project.parameters) if (!name.includes("(")) assert.ok(min === 0 && value >= 0.15 * max && value <= 0.6 * max, `${name} = ${value} of ${max}`);
  }
});

/** A canvas that counts what is drawn on it. */
function fakeCanvas() {
  const counts = { lines: 0, dashes: new Set<string>(), strokes: [] as string[], fills: [] as string[], dots: [] as [number, number][] };
  const context = new Proxy({} as Record<string, unknown>, {
    get: (own, name: string) => {
      if (name in own) return own[name];
      if (name === "measureText") return (t: string) => ({ width: 7 * t.length });
      if (name === "lineTo") return () => counts.lines++;
      if (name === "setLineDash") return (d: number[]) => counts.dashes.add(d.join(" "));
      if (name === "arc") return (x: number, y: number) => counts.dots.push([x, y]);
      if (name === "fill") return () => counts.fills.push(String(own.fillStyle));
      if (name === "stroke") return () => counts.strokes.push(String(own.strokeStyle));
      return () => {};
    },
    set: (own, name: string, value) => ((own[name] = value), true),
  });
  return { counts, canvas: { width: 0, height: 0, style: {} as Record<string, string>, getContext: () => context } as unknown as HTMLCanvasElement };
}
function painting() {
  const made = Array.from({ length: 6 }, fakeCanvas);
  return { painter: new RunPainter(made.map((m) => m.canvas)), counts: made.map((m) => m.counts) };
}
const colours = palettes.standard.light;
const scene = (path: RunScene["path"], more: Partial<RunScene> = {}): RunScene => ({
  camera: cameraOn([-1, 1], [-1, 1], size, true), size, ratio: 1, colours, fontSize: 13, grid: false, path, former: false, across: 1,
  upwards: [{ column: 2, colour: colours.curve1, name: "y" }], timed: false, at: 0, dashedFrom: Infinity, trail: true, lineWidth: 2, field: null, speed: null, covered, ...more,
});
const covered: RunScene["covered"] = [];
const finish = (painter: RunPainter, s: RunScene) => {
  let refreshes = 1;
  while (!painter.draw(s)) refreshes++;
  return refreshes;
};

test("the work of a refresh does not grow with the run", () => {
  const most = (count: number) => {
    const { painter } = painting();
    const s = scene(turning(count));
    const { camera } = s;
    finish(painter, { ...s, at: count / 2 });
    let pieces = 0;
    for (let at = count / 2; at < count / 2 + 50; at++) {
      assert.ok(painter.draw({ ...s, camera, at }));
      pieces = Math.max(pieces, painter.pieces);
    }
    return pieces;
  };
  const [short, long] = [most(2000), most(20_000)];
  assert.ok(long <= 700, `${long} pieces`);
  assert.equal(long, short, "ten times the rows, the same work");
});

test("a new view is made in parts, and until then the former picture moves with it", () => {
  const { painter, counts } = painting();
  const s = scene(turning(20_000), { at: 19_999 });
  finish(painter, s);
  const now = performance.now;
  // A device on which every look at the clock finds the time used up.
  let clock = 0;
  performance.now = () => (clock += 10);
  try {
    const moved = { ...s, camera: panned(s.camera, 50, -20) };
    const before = painter.layers[1];
    assert.ok(!painter.draw(moved));
    assert.equal(painter.layers[1], before);
    assert.equal(before.style.transform, "translate(50px, -20px) scale(1, 1)");
    assert.ok(painter.pieces < 1200, `${painter.pieces} pieces`);
    finish(painter, moved);
    assert.notEqual(painter.layers[1], before);
    assert.equal(painter.layers[1].style.transform, "none");
  } finally {
    performance.now = now;
  }
  assert.ok(counts.every((c) => c.lines < 200_000));
});

test("solid, dashed and dotted have one meaning each", () => {
  const draw = (more: Partial<RunScene>) => {
    const { painter, counts } = painting();
    finish(painter, scene(turning(500), { at: 499, ...more }));
    const all = (layers: number[]) => layers.flatMap((i) => [...counts[i].dashes]);
    return { lines: counts[1].lines + counts[2].lines, dots: [1, 2].flatMap((i) => counts[i].dots), fills: new Set([1, 2].flatMap((i) => counts[i].fills)), path: all([1, 2]), played: all([3, 4]), colours: new Set(layersColours(counts)), moment: counts[5].lines };
  };
  const layersColours = (counts: ReturnType<typeof painting>["counts"]) => [1, 2, 3, 4].flatMap((i) => counts[i].strokes);
  const grey = paleOf(colours.ink3, colours.paper);
  const measured = draw({});
  assert.deepEqual([measured.path, measured.played], [[""], [""]]);
  assert.deepEqual(measured.colours, new Set([grey, paleOf(colours.curve1, colours.paper)]));
  const beyond = draw({ dashedFrom: 300 });
  assert.deepEqual([new Set(beyond.path), new Set(beyond.played)], [new Set(["", "7 5"]), new Set(["", "7 5"])]);
  const former = draw({ former: true });
  // Dots and no line at all. They keep their distance where the path goes around the same way again.
  assert.deepEqual([former.lines, former.played, former.moment], [0, [], 0]);
  assert.ok(former.dots.length > 50);
  former.dots.forEach(([x, y], i) => former.dots.slice(0, i).forEach(([u, v]) => assert.ok(Math.hypot(u - x, v - y) > 4.9, `${[x, y, u, v]}`)));
  assert.deepEqual(former.fills, new Set([colours.ink3]));
  // Without its path only the point is seen.
  assert.deepEqual(draw({ trail: false }).path, []);
});

test("the played path and the computed one can be seen in every palette", () => {
  for (const palette of Object.values(palettes)) {
    for (const mode of ["light", "dark"] as const) {
      const c = palette[mode];
      for (const colour of [c.curve1, c.curve2, c.curve3, c.curve4, c.curve5, c.curve6, c.ink3]) assert.ok(contrast(paleOf(colour, c.paper), c.paper) >= 3);
    }
  }
});

test("every axis has the numbers of its own scale, in line with their ticks and not below a button", () => {
  const view = viewOf(cameraOn([0, 20], [-0.003, 0.003], size, false), size);
  const measure = (t: string) => 7 * t.length;
  const numbers = (free: Free) => axesOfScales(view, size, 13, measure, free).axes;
  const { bottom, left } = numbers(() => true);
  assert.ok(bottom.some((n) => n.text === "10") && left.some((n) => n.text === "0.002"), JSON.stringify(left.map((n) => n.text)));
  assert.ok(bottom.every((n) => n.x === n.tick) && left.every((n) => n.y === n.tick));
  const under = numbers(without(() => true, [{ left: 700, top: 550, width: 100, height: 50 }])).bottom;
  assert.ok(under.length < bottom.length && under.every((n) => n.x + 10 < 700));
});

test("a number that the path crosses is left out with its tick in place, and decided again only at rest", () => {
  // A path along the lower border, from -1 to 0.
  const rows = new Float64Array([0, -1, -1.12, 1, 0, -1.12]);
  const s = scene({ id: 1, rows, count: 2, width: 3 }, { camera: { x: 0, y: 0, across: 0.004, upwards: 0.004 }, size: { width: 800, height: 600 } });
  const { size: of, camera } = s;
  const measure = (t: string) => 7 * t.length;
  const at = (free: Free, kept: KeptScales | null = null) => axesOfScales(viewOf(camera, of), of, 13, measure, free, kept);
  const all = at(() => true);
  const crossed = at(freeBeside(s));
  const texts = (a: typeof all) => a.axes.bottom.map((n) => n.text);
  assert.deepEqual(texts(crossed), texts(all).filter((t) => Number(t.replace("\u2212", "-")) > 0), `${texts(all)} and ${texts(crossed)}`);
  assert.equal(crossed.axes.without!.bottom.length, texts(all).length - texts(crossed).length, "the ticks stay");
  assert.deepEqual(texts(at(() => true, crossed.kept)), texts(crossed), "while something moves nothing comes or goes");
  assert.equal(freeBeside({ ...s, trail: false })(0, 0, of.width, of.height), true);
});

test("a line that leaves the picture far behind is cut where it goes out, with the same direction", () => {
  assert.deepEqual(clipped(0, 0, 10, 10), [0, 0, 10, 10]);
  assert.deepEqual(clipped(0, 0, 1e9, 1e9), [0, 0, 20_000, 20_000]);
  assert.equal(clipped(3e4, 0, 4e4, 0), null);
  const [x0, y0, x1, y1] = clipped(-1e6, -5e5, 1e6, 5e5)!;
  near((y1 - y0) / (x1 - x0), 0.5);
});

test("names of unknowns are slanted like in formulas", () => {
  assert.deepEqual(["x", "h", "θ′", "E", "vx", "x_1"].map(nameInPicture), ["\u{1d465}", "\u210e", "\u{1d703}\u2032", "\u{1d438}", "vx", "x_1"]);
});

test("a figure and a table hold what the engine returned", async () => {
  const system = await read("x'' = -x", "E = x'^2/2 + x^2/2");
  const project = changeParameter(newProject(), "x(0)", { value: 1 });
  const { run } = await engine.openRun({ ...requestOf(newSystem(["x'' = -x", "E = x'^2/2 + x^2/2"]), { "x(0)": parameterOf(project, "x(0)").value, "x'(0)": 0 }), rows: 100 });
  let part = await engine.continueRun(run, 0, 10_000);
  while (!part.done) part = await engine.continueRun(run, 0, 10_000);
  const all = (await engine.continueRun(run, 0, 0)).rows;
  const path = { id: 1, rows: all, count: all.length / part.width, width: part.width };
  const table = runCsv(system, path, "Note <1>\nsecond").split("\n");
  assert.deepEqual(table.slice(0, 3), ["# Note <1>", "# second", "t,x,x',E"]);
  assert.equal(table.length, 3 + path.count + 1);
  assert.deepEqual(table.slice(3, -1).flatMap((l) => l.split(",").map(Number)), [...all]);
  const s = scene(path);
  const figure: RunFigure = { ...s, dashedFrom: 50, numbers: true, names: ["x", "x\u2032"], title: "A & B", caption: "x < y", grid: true };
  const svg = runSvg(figure, (t) => 7 * t.length);
  assert.ok(svg.includes("<title>A &amp; B</title>") && svg.includes("<desc>x &lt; y</desc>"));
  assert.equal(svg.match(/stroke-dasharray/g)!.length, 1);
  // The first point of the path, at its place in the drawing.
  const x = size.width / 2 + (1 - s.camera.x) / s.camera.across;
  const y = size.height / 2 + s.camera.y / s.camera.upwards;
  assert.ok(svg.includes(`M${Number(x.toFixed(2))} ${Number(y.toFixed(2))}L`), `${x} ${y}`);
  assert.ok(!/NaN|Infinity/.test(svg));
  // Every number stands outside the plot, so that none is left out for a curve: the steps are even on both axes.
  const frame = frameOf(figure, (t) => 7 * t.length);
  const shown = (inside: (t: (typeof frame.texts)[number]) => boolean) => frame.texts.filter((t) => !t.name && inside(t)).map((t) => Number(t.text.replace("\u2212", "-")));
  for (const [numbers, grid] of [[shown((t) => t.x >= 0), frame.gridX], [shown((t) => t.x < 0), frame.gridY]] as const) {
    assert.deepEqual(numbers, grid.map((v) => Number(v.toFixed(9))));
    assert.ok(numbers.length >= 4 && new Set(numbers.slice(1).map((v, i) => (v - numbers[i]).toFixed(6))).size === 1, numbers.join());
  }
  assert.equal(frame.texts.filter((t) => !t.name && t.x >= 0 && t.y <= size.height).length, 0);
  assert.ok(svg.includes(`viewBox="0 0 ${Number((frame.left + size.width + frame.right).toFixed(2))} `));
  await engine.closeRun(run);
});

// The state of the picture --------------------------------------------------------------------------

function page(project: Project) {
  const host = {
    engine, project,
    change: (next: Project) => ((host.project = next), work.follow(true)),
    amend: (next: Project) => void (host.project = next),
    say: () => {}, announce: () => {},
  };
  const work = new SimulationWork(host);
  work.resize(size);
  work.follow(true);
  return { host, work };
}
async function until(test: () => boolean) {
  for (const start = Date.now(); !test(); await new Promise((resolve) => setTimeout(resolve, 5))) if (Date.now() - start > 10_000) throw new Error("waited in vain");
}
const example = (title: string) => projectOfSystem(systemExamples.find((e) => e.title === title)!);

test("the run that is compared goes on with the path of the one before it", async () => {
  const { host, work } = page(example("Orbit"));
  await until(() => work.settled);
  const { path } = work;
  host.change(changeParameter(host.project, "y'(0)", { value: 1.8 }));
  await until(() => work.run !== null);
  assert.ok(work.run!.moving && work.path!.id !== path!.id);
  const { id } = work.path!;
  let least = Infinity;
  await until(() => ((least = Math.min(least, work.path!.count)), work.settled));
  assert.deepEqual([work.path!.id, work.path!.count, least > 1], [id, 2001, true]);
  work.reset();
});

test("while values move the line keeps one weak word, and it is dotted if the next path is late", async () => {
  const { host, work } = page(example("Orbit"));
  assert.equal(work.calmLine.claim, null, "nothing is known yet");
  await until(() => work.settled);
  assert.equal(work.calmLine.claim!.word, "Measured");
  host.change(changeParameter(host.project, "y'(0)", { value: 1.8 }));
  assert.deepEqual([work.calmLine.claim!.word, work.calmLine.claim!.rest, work.stale], ["Preview", [], false]);
  await until(() => work.settled);
  assert.equal(work.calmLine.claim!.word, "Measured");
  // Another text has no word until its run is there, and one that cannot be read stays dotted.
  work.setLines(["x'' = -x +"]);
  await until(() => work.reading !== null);
  const said = (): Claim | null => work.calmLine.claim;
  assert.ok([undefined, "No result"].includes(said()?.word));
  await until(() => work.stale);
  assert.ok(work.path !== null && work.shown === null && work.axes !== null);
  work.setLines([]);
  assert.deepEqual([work.path, work.axes], [null, null]);
  work.reset();
});

test("the clock goes on to the end, waits for the run, and begins again", async () => {
  const { work } = page(example("Orbit"));
  await until(() => work.settled);
  assert.deepEqual([work.time, work.span], [null, { from: 0, to: 20, reached: 20 }]);
  work.play();
  assert.deepEqual([work.time, work.playing], [0, true]);
  work.tick(1.5);
  assert.equal(work.time, 1.5);
  work.speed = 10;
  work.tick(1);
  assert.equal(work.time, 11.5);
  work.tick(1);
  assert.deepEqual([work.time, work.playing], [null, false]);
  work.step(-1 / 20);
  assert.equal(work.time, 19);
  work.seek(25);
  assert.equal(work.time, null);
  work.seek(-3);
  assert.equal(work.time, 0);
  work.reset();
});

test("the view follows a new system and not a value, until the path leaves it", async () => {
  const { host, work } = page(example("Orbit"));
  const frame = async () => {
    await until(() => work.settled);
    work.frame();
    return work.camera!;
  };
  const first = await frame();
  const holds = () => contains(viewOf(work.camera!, size), [work.run!.part.facts[0].low, work.run!.part.facts[0].high], [work.run!.part.facts[2].low, work.run!.part.facts[2].high]);
  assert.ok(holds());
  host.change(changeParameter(host.project, "y'(0)", { value: 1.9 }));
  assert.equal(await frame(), first, "the path is smaller, the view stays");
  host.change(changeParameter(host.project, "y'(0)", { value: 2.1 }));
  const wider = await frame();
  assert.notEqual(wider, first);
  assert.ok(holds());
  // A view of the user stays, also for another system.
  const own = zoomed(wider, size, 4);
  const isOwn = (c: RunCamera) => (["x", "y", "across", "upwards"] as const).every((k) => Math.abs(c[k] - own[k]) <= 1e-12 * size.width * own.across);
  work.look(own);
  host.change(changeParameter(host.project, "y'(0)", { value: 1 }));
  assert.ok(isOwn(await frame()));
  work.showAll();
  assert.ok(holds());
  // Other axes need another view.
  work.look(own);
  work.choose("across", columnsOf(work.drawn!)[0]);
  assert.ok(!isOwn(await frame()));
  work.choose("across", columnsOf(work.drawn!)[1]);
  await frame();
  // And so do other unknowns, which nobody has to choose.
  work.look(own);
  host.change({ ...host.project, system: newSystem(["u' = v", "v' = -u"]) });
  assert.ok(!isOwn(await frame()));
  assert.equal(host.project.runView.range, null);
  host.change(example("Orbit"));
  await frame();
  // Nothing moves below the hand.
  const now = work.camera;
  work.holding = true;
  host.change(changeParameter(host.project, "y(0)", { value: 1.2 }));
  assert.equal(await frame(), now);
  work.holding = false;
  work.frame();
  assert.notEqual(work.camera, now);
  work.reset();
});

test("lines: Enter opens the next one, an empty one goes, and they change places", async () => {
  const { host, work } = page(newProject());
  work.editing = 0;
  work.type(0, "x' = v");
  work.finish(true);
  assert.equal(work.editing, 1);
  work.type(1, "v' = -x");
  work.leave(1);
  assert.deepEqual([work.lines, work.editing], [["x' = v", "v' = -x"], null]);
  work.move(1, -1);
  work.move(0, -1);
  assert.deepEqual(work.lines, ["v' = -x", "x' = v"]);
  work.type(0, "");
  work.leave(0);
  assert.deepEqual(work.lines, ["x' = v"]);
  work.type(0, "");
  work.leave(0);
  assert.equal(host.project.system, null);
  // The first line takes what it proposes.
  work.editing = 0;
  work.finish();
  assert.deepEqual([work.lines, work.editing], [["x'' = -x"], null]);
  work.reset();
});
