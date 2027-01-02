// What the page says about results. Every result here comes from the engines; only the states around them are made.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import {
  basisOfSection,
  derivativeClaim, lawsClaim, lawSign, lightClaim, moveClaim, planeClaim, restText, runClaim, sectionClaim, shareOf, spaceClaim, spoken, stepsSentence, tileClaim, traceClaim, zoomClaim, type Claim,
} from "../src/claims.ts";
import { polytopeCall, surfaceCall } from "../src/engine/packed-space.ts";
import type { Box, Derivative, Formula, Law, LawsResult, PlotRequest, PolytopeRequest, RunPart, RunRequest, Simplified, SurfaceResult, System } from "../src/engine/types.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import { projectOf, examples } from "../src/examples.ts";
import { projectOfSystem, systemExamples } from "../src/simulate/examples.ts";
import { requestOf as runRequestOf } from "../src/simulate/system.ts";
import { boxOnHeights, cellsFor, PROBE, probeRequest, rangeOfHeights } from "../src/space/heights.ts";
import { requestOf } from "../src/space/polytope.ts";
import type { State } from "../src/session.svelte.ts";
import { atMost, number } from "../src/space/words.ts";
import { runToEnd } from "../src/stored-runs.ts";
import { ask, plotDirectly, wasmEngine, wasmModule } from "./helpers.ts";

const module = new WasmModule(wasmModule);
const origin = { engineVersion: module.version, place: "test", engineMilliseconds: 1 };
const formula = {} as Formula;
const one = { number: 1, colour: 1 };

// States of the page --------------------------------------------------------------------------------

const plot = (equation: string, more: Partial<PlotRequest> = {}): State => ({
  kind: "enclosed", formula, result: plotDirectly(module, ask(equation, { depth: 9, tiles: true, ...more })), moved: false, rough: false,
});
const inPlane = { subject: null, n: 1, late: false, stopped: false, changing: false, tiles: { number: 1, others: false }, view: null } as const;
const inSpace = { subject: null, n: 1, late: false, stopped: false, cells: 72 } as const;

const cube = (r: number): Box => ({ xMin: -r, xMax: r, yMin: -r, yMax: r, zMin: -r, zMax: r });
const surface = (equation: string, box: Box, cells: [number, number, number], measure = true): SurfaceResult => {
  const call = surfaceCall({ equation, box, cells, measure });
  return call.unpack(module.run(call.request).answer, origin);
};
const meshed = (result: SurfaceResult, more: Partial<Extract<State, { kind: "surface" }>> = {}): State => ({ kind: "surface", formula, result, moved: false, coarse: false, final: true, needs: null, ...more });
/** An example as the application computes it, with its own heights and cells. */
function shown(title: string, form: "height" | "surface"): SurfaceResult {
  const project = projectOf(examples.find((e) => e.title === title)!);
  const [equation, first] = [project.equations[0].text, project.space.box];
  let box = first;
  if (form === "height") {
    const probe = probeRequest({ equation, box, cells: [2, 2, 2] });
    const call = surfaceCall(probe);
    box = { ...box, ...boxOnHeights(box, [rangeOfHeights(call.unpack(module.run(call.request).answer, origin), PROBE)!], true) };
  }
  return surface(equation, box, cellsFor(form, box, null));
}
const shape = (change: Partial<PolytopeRequest> = {}): State => {
  const call = polytopeCall({ ...requestOf(projectOf(examples.find((e) => e.title === "Cube in four dimensions")!).equations[0].shape!), ...change });
  return { kind: "shape", result: call.unpack(module.run(call.request).answer, origin) };
};

const twoSummits = shown("Two summits", "height");
const fiveHoles = shown("Surface with five holes", "surface");
const hidden = surface("(x^2 + y^2 + z^2 - 1)^2 (x^2 + y^2 + z^2 - 0.1) = 0", cube(1.3), [30, 30, 30]);
const unmeasured = surface("x^2 + y^2 + z^2 = 1", cube(1.3), [30, 30, 30], false);
const nothing = surface("x^2 + y^2 + z^2 = 9", cube(1.3), [30, 30, 30]);

const line = (claim: Claim | null) => claim && [claim.sign, claim.word, claim.rest];

// The line ------------------------------------------------------------------------------------------

test("the line in the plane: the word, and the limit that belongs to it", () => {
  const circle = plot("x^2 + y^2 = 4");
  const share = planeClaim(circle, inPlane)!;
  assert.deepEqual([share.sign, share.word, share.subject], ["enclosed", "Enclosed", null]);
  assert.match(restText(share.rest), /^9\d\.\d\d % empty$/);
  // Rounded down, so that no more is called empty than is.
  assert.ok(circle.kind === "enclosed" && Number.parseFloat(share.rest[0]) <= 100 * (1 - circle.result.markedShare));
  assert.deepEqual(planeClaim(circle, { ...inPlane, subject: one })!.subject, one);
  assert.deepEqual(line(planeClaim(plot("x^2 + y^2 = 400"), inPlane)), ["enclosed", "Enclosed", ["no point in view"]]);
  const logarithm = plot("y = ln x") as Extract<State, { kind: "enclosed" }>;
  assert.deepEqual(line(planeClaim(logarithm, inPlane)), ["enclosed", "Enclosed", ["thin: may have no value", "no value"]]);
  const sure: State = { ...logarithm, result: { ...logarithm.result, uncertainCells: 0 } };
  assert.deepEqual(planeClaim(sure, inPlane)!.rest, ["no value"]);
  // The hatching belongs to the tiles; without them the share is said.
  assert.match(planeClaim(sure, { ...inPlane, tiles: null })!.rest[0], /% empty$/);
  // Those of another equation say nothing about this one.
  const other = planeClaim(sure, { ...inPlane, tiles: { number: 2, others: true } })!;
  assert.match(other.rest[0], /% empty$/);
  assert.ok(other.sentences.includes("The tinted tiles contain no point of equation 2. They say nothing about the others."));
  // A pole weighs more than the share, and nothing that the axes lack makes it disappear.
  const poles = planeClaim(plot("y = tan x"), inPlane)!;
  assert.equal(poles.rest[0], "thin: may have no value");
  const view = { x: ["\u22125", "5"], y: ["\u22124.5", "4.5"] } as const;
  assert.deepEqual(planeClaim(plot("y = tan x"), { ...inPlane, view })!.rest, ["thin: may have no value", "x \u2208 [\u22125, 5]", "y \u2208 [\u22124.5, 4.5]"]);
  assert.deepEqual(planeClaim(circle, { ...inPlane, view })!.rest, ["x \u2208 [\u22125, 5]", "y \u2208 [\u22124.5, 4.5]"]);
  // Above 99.99 % nobody reads that everything is empty.
  const point = planeClaim(plot("x^2 + y^2 = 0", { depth: 12 }), inPlane)!;
  assert.deepEqual(point.rest, ["> 99.99 % empty"]);
  assert.equal(spoken("Equation 2", { ...share, rest: ["99.79 % empty"] }), "Equation 2: Enclosed, 99.79 % empty");
});

test("the line in space: what was measured, and what the grid can miss", () => {
  assert.deepEqual(line(spaceClaim(meshed(twoSummits), inSpace)), ["measured", "Measured", ["max 0.0048", "may miss < 0.042"]]);
  assert.deepEqual(line(spaceClaim(meshed(fiveHoles), inSpace)), ["measured", "Measured", ["max 0.0044", "may miss only near triangles"]]);
  assert.deepEqual(line(sectionClaim({ enclosed: true, refused: false, surface: "Measured", axis: 2 })), ["enclosed", "Enclosed", ["section", "surface Measured"]]);
  assert.deepEqual(sectionClaim({ enclosed: true, refused: false, surface: "Preview", axis: 2 }).rest, ["section", "surface Preview"]);
  assert.deepEqual(line(sectionClaim({ enclosed: false, refused: false, surface: "Measured", axis: 2 })), ["preview", "Preview", ["section"]]);
  // A part of any size can be missing, and the sign is no longer that of a measurement alone.
  const open = spaceClaim(meshed(hidden), inSpace)!;
  assert.deepEqual([open.sign, open.rest[1]], ["warning", "may miss any size"]);
  assert.ok(hidden.facts.missedCells! > 0);
  assert.deepEqual(line(spaceClaim(meshed(unmeasured), inSpace)), ["warning", "Preview", ["may miss any size"]]);
  assert.deepEqual(line(spaceClaim(meshed(unmeasured, { coarse: true, final: false }), inSpace)), ["preview", "Preview", ["may miss any size"]]);
  assert.deepEqual(line(spaceClaim(meshed(nothing), inSpace)), ["measured", nothing.evidence, ["nothing found", "every cell excluded"]].with(0, nothing.evidence === "Measured" ? "measured" : "preview"));
  assert.deepEqual(spaceClaim(meshed(surface("z = x/2 + y/4", cube(1.3), [30, 30, 2])), inSpace)!.rest, ["rounding only", "may miss < 0.087"]);
  const unknown: SurfaceResult = { ...fiveHoles, evidence: "Preview", facts: { ...fiveHoles.facts, unresolvedPoints: 31 } };
  assert.deepEqual(line(spaceClaim(meshed(unknown), inSpace)), ["preview", "Preview", ["31 points unknown", "may miss only near triangles"]]);
  // Never smaller than what was measured.
  for (const result of [twoSummits, fiveHoles, hidden]) assert.ok(Number(/max (\S+)/.exec(spaceClaim(meshed(result), inSpace)!.rest[0])![1]) >= result.facts.largestDeviation!);

  // The shape was measured and not its slice: the word belongs to the shape alone.
  assert.deepEqual(line(spaceClaim(shape(), inSpace)), ["measured", "Measured", ["shape;", "slice: 12 corners", "18 edges", "8 faces"]]);
  assert.equal(restText(spaceClaim(shape(), inSpace)!.rest), "shape; slice: 12 corners, 18 edges, 8 faces");
  assert.deepEqual(spaceClaim(shape({ slices: [1.9] }), inSpace)!.rest, ["shape;", "slice: 4 corners", "6 edges", "4 faces"]);
  assert.deepEqual(spaceClaim(shape({ slices: [50] }), inSpace)!.rest, ["shape;", "no solid slice"]);
});

test("questions and faults have their button in the line", () => {
  const asked = spaceClaim(meshed(twoSummits, { needs: 1350 }), { ...inSpace, cells: 500 })!;
  assert.deepEqual([asked.question, asked.action], ["1,350 MB", { kind: "agree", label: "Compute" }]);
  // The limits of the coarse surface that is shown stay.
  assert.deepEqual(asked.rest, ["max 0.0048", "may miss < 0.042"]);
  const refused = spaceClaim({ kind: "refused", formula, message: "The surface needs more memory.", megabytes: 1350 }, { ...inSpace, cells: 500 })!;
  assert.deepEqual([refused.word, refused.question, refused.action?.kind], ["No result", "1,350 MB", "agree"]);
  for (const claim of [asked, refused]) assert.ok(claim.sentences.includes("With 500 cells along the longest side, the surface needs about 1,350 MB of memory. It is not computed before you agree."));
  const stopped = { ...inPlane, late: true, stopped: true };
  assert.deepEqual(planeClaim({ kind: "stopped", formula }, stopped)!.action, { kind: "resume", label: "Plot again" });
  assert.deepEqual(planeClaim(plot("y = x"), stopped)!.action, { kind: "resume", label: "Go on" });
  assert.deepEqual(spaceClaim({ kind: "stopped", formula }, inSpace)!.action, { kind: "resume", label: "Compute again" });
  assert.deepEqual(line(planeClaim({ kind: "refused", formula, message: "The view is too small for double precision." }, inPlane)), ["error", "No result", ["The view is too small for double precision."]]);
});

test("while something changes, nothing is stated", () => {
  const circle = plot("x^2 + y^2 = 4");
  assert.equal(planeClaim(circle, { ...inPlane, changing: true }), null);
  assert.equal(planeClaim({ kind: "plotting", formula }, { ...inPlane, changing: true, late: true }), null);
  for (const state of [{ kind: "empty" }, { kind: "reading" }, { kind: "plotting", formula }] as const) {
    assert.equal(planeClaim(state, inPlane), null);
    assert.equal(spaceClaim(state, inSpace), null);
  }
  // A plot that takes long has a sign and no word.
  assert.deepEqual(line(planeClaim({ kind: "plotting", formula }, { ...inPlane, late: true })), ["working", "", []]);
  // What does not depend on the view is still said.
  assert.equal(planeClaim({ kind: "hidden", formula }, { ...inPlane, changing: true })!.word, "Hidden");
});

test("a tile and a traced cell in the line", () => {
  const request = ask("x^2 + y^2 = 4", { tiles: true });
  const ends = { x: ["3.75", "5"], y: ["0", "1.25"] } as const;
  const bounds = { view: request.view, low: 10.1, high: 30.9 };
  const tile = tileClaim(one, bounds, ends, ["10.1", "30.9"]);
  assert.deepEqual([tile.sign, tile.word, tile.rest], ["positive", "Empty", ["F \u2208 [10.1, 30.9]", "x \u2208 [3.75, 5]", "y \u2208 [0, 1.25]"]]);
  assert.match(tile.sentences.join(" "), /no point of equation 1\. F, its left minus right side, lies between 10\.1 and 30\.9 on it/);
  assert.equal(tileClaim(one, { ...bounds, low: -3, high: -1 }, ends, ["\u22123", "\u22121"]).sign, "negative");
  const none = tileClaim(one, { ...bounds, low: Number.NaN, high: Number.NaN }, ends, ["", ""]);
  assert.deepEqual([none.sign, none.rest[0]], ["undefined", "no value"]);
  assert.ok(!restText(none.rest).includes("F"));
  // The cell was not excluded, which does not mean that the curve has a point in it.
  const cell = traceClaim(one, ends);
  assert.deepEqual([cell.word, cell.rest, cell.action?.label], ["Undecided", ["x \u2208 [3.75, 5]", "y \u2208 [0, 1.25]"], "End trace"]);
  assert.match(cell.sentences[0], /^If the curve has a point/);
  assert.deepEqual([traceClaim(one, null).word, zoomClaim.word], ["Trace", "Zoom box"]);
});

// Nothing of the former texts is lost ---------------------------------------------------------------

/** What `Statement`, `SpaceStatement` and the section in the inspector said, and the words that say it now if they changed. */
const reworded = new Map([["Every point of its curve in this view lies inside the drawn line.", "Every point of the curve in this view lies inside the line."]]);

test("a coarser picture while it moves is a Preview, and a tool without a button has a way out", () => {
  assert.deepEqual([lightClaim.sign, lightClaim.word, restText(lightClaim.rest)], ["preview", "Preview", "fewer triangles"]);
  assert.deepEqual(lightClaim.sentences, ["The picture has fewer triangles while it moves."]);
  for (const claim of [moveClaim, zoomClaim, traceClaim(one, null)]) assert.deepEqual([claim.sign, claim.action?.kind], [null, "end"]);
});

test("every limit of the former statements is still there, and none is stronger", () => {
  const poles = plot("y = tan x") as Extract<State, { kind: "enclosed" }>;
  const logarithm = plot("y = ln x");
  const late = { ...inPlane, late: true };
  const cut = { enclosed: true, refused: false, surface: "Measured", axis: 2 } as const;
  const shaped = shape() as Extract<State, { kind: "shape" }>;
  const error = spaceClaim(shaped, inSpace)!;
  const cases: [Claim | null, readonly string[]][] = [
    [planeClaim(plot("y = x"), inPlane), ["The tinted tiles contain no point of equation 1.", "Every point of its curve in this view lies inside the drawn line."]],
    [planeClaim(plot("y = x"), { ...inPlane, tiles: { number: 1, others: true } }), ["The tinted tiles contain no point of equation 1. They say nothing about the others."]],
    [planeClaim(plot("x = 90"), inPlane), ["This view contains no point of equation 1."]],
    [planeClaim(logarithm, inPlane), ["In the hatched tiles the formula has no value."]],
    [planeClaim(poles, inPlane), [`Where the line is thin, the formula may have no value, for example at a pole. ${String(poles.result.uncertainCells).replace(/\B(?=(\d{3})+$)/g, ",")} undecided cells are of this kind.`]],
    [planeClaim(plot("y = x"), { ...late, stopped: true }), ["The finer plot was stopped.", "Every point of its curve in this view lies inside the drawn line."]],
    [planeClaim(plot("y = x"), late), ["A finer plot is being computed."]],
    [planeClaim({ kind: "plotting", formula }, late), ["The engine has not finished equation 1. A dotted line is a former curve; nothing is stated about it."]],
    [planeClaim({ kind: "stopped", formula }, inPlane), ["There is no result for equation 1."]],
    [planeClaim({ kind: "hidden", formula }, inPlane), ["Equation 1 is not drawn and not computed."]],
    [planeClaim({ kind: "problem", problem: { ok: false, kind: "syntax", position: 0, opening: null, message: "", advice: "", proposals: [] } }, inPlane), ["Equation 1 is not computed until it can be read."]],
    [planeClaim({ kind: "refused", formula, message: "The view is too small for double precision." }, inPlane), ["The view is too small for double precision."]],
    // The sentences of the engine are taken as they are.
    [spaceClaim(meshed(twoSummits), inSpace), twoSummits.notes],
    [spaceClaim(meshed(fiveHoles), inSpace), fiveHoles.notes],
    [spaceClaim(meshed(hidden), inSpace), hidden.notes],
    [spaceClaim(meshed(unmeasured), inSpace), unmeasured.notes],
    [spaceClaim(meshed(nothing), inSpace), nothing.notes],
    [spaceClaim(meshed(unmeasured, { moved: true }), inSpace), ["The picture belongs to the box before the last change."]],
    [spaceClaim(meshed(unmeasured, { coarse: true, final: false }), inSpace), ["A finer surface is being computed."]],
    [spaceClaim(meshed(unmeasured, { final: false }), inSpace), ["Its distance to the formula is being measured."]],
    [spaceClaim(meshed(unmeasured, { final: false }), { ...inSpace, stopped: true }), ["The finer surface was stopped.", ...unmeasured.notes]],
    [spaceClaim({ kind: "plotting", formula }, { ...inSpace, late: true }), ["A grey surface is a former one; nothing is stated about it."]],
    [spaceClaim({ kind: "hidden", formula }, inSpace), ["Surface 1 is not drawn and not computed."]],
    [spaceClaim({ kind: "hidden", formula: null }, inSpace), ["Shape 1 is not drawn and not computed."]],
    [spaceClaim({ kind: "shape", result: { ...shaped.result, slice: null, sliceRefused: "The plane touches too many corners." } }, inSpace), ["There is no slice. The plane touches too many corners."]],
    [error, [
      `Corners, edges and faces come from the structure of the shape. The computed distance of every corner from the centre was compared with the exact one: ${/: (.*)\.$/.exec(error.sentences[0])![1]}.`,
      "Corners nearer to the plane of the slice than 0.0000003 of the size count as lying in it, because angles and positions are rounded.",
      "Area and volume of the slice are computed from its corners. Their error is not measured.",
    ]],
    [sectionClaim(cut), ["Every point of the section in the box lies inside the solid line.", "The surface itself is Measured."]],
    [sectionClaim({ ...cut, axis: null, surface: "Preview" }), ["Every point of the section in the box lies inside the solid line, apart from the rounding of the slanted plane, about 1e\u221216 of its size.", "The surface itself is a Preview."]],
    [sectionClaim({ ...cut, enclosed: false }), ["The dotted line is the cut of the triangles.", "The plotter encloses the curve when the plane is at rest."]],
    [sectionClaim({ ...cut, enclosed: false, refused: true }), ["The plotter cannot enclose this section."]],
  ];
  for (const [claim, former] of cases) {
    assert.ok(claim && former.length > 0);
    const now = [...claim.sentences, ...claim.rest];
    for (const sentence of former) assert.ok(now.includes(reworded.get(sentence) ?? sentence), `"${sentence}" is not in ${JSON.stringify(now)}`);
  }
  // How it was found stands in the fold of the details.
  assert.deepEqual(basisOfSection({ axis: 2, names: ["x", "y"] }), ["With z fixed, the equation has only x and y.", "The plotter excludes every tinted tile. The solid line in space shows the cells that are left."]);
  assert.match(basisOfSection({ axis: null, names: ["s", "t"] })[0], /^Every point of the plane has two coordinates, s and t\./);
  // The word is the one of the engine, whatever happens.
  for (const result of [twoSummits, fiveHoles, hidden, unmeasured, nothing]) {
    const claim = spaceClaim(meshed(result), inSpace)!;
    assert.ok(claim.word === result.evidence && !JSON.stringify(claim).includes("Enclosed"));
  }
  assert.equal(spaceClaim(meshed(unmeasured, { moved: true }), inSpace)!.word, "Preview");
});

test("a claim is short: no part of the rest is a sentence, apart from a message of an engine", () => {
  const view = { x: ["\u22125", "5"], y: ["\u22124.5", "4.5"] } as const;
  const all = [planeClaim(plot("y = tan x"), { ...inPlane, view }), spaceClaim(meshed(hidden), inSpace), spaceClaim(meshed(twoSummits), inSpace), spaceClaim(shape(), inSpace)];
  for (const claim of all) for (const part of claim!.rest) assert.ok(part.length <= 28 && !part.endsWith("."), part);
});

// Runs ----------------------------------------------------------------------------------------------

const engine = wasmEngine();
const oscillator: RunRequest = { system: "x'' = -x", parameters: { "x(0)": 1, "x'(0)": 0 }, end: 20, rows: 200 };
async function ran(request: RunRequest): Promise<{ part: RunPart; system: System }> {
  const system = await engine.readSystem(request.system);
  assert.ok(system.ok);
  return { part: await runToEnd(engine, request), system };
}
const end = (claim: Claim) => restText(claim.rest);

test("a run is Measured with its largest difference, or Preview as far as both runs agree, and never Enclosed", async () => {
  const { part, system } = await ran(oscillator);
  const claim = runClaim(part, { system, moving: false });
  assert.deepEqual([claim.sign, claim.word], ["measured", "Measured"]);
  assert.match(end(claim), /^max \u0394 \d\.\d+ \u00d7 10\u207b\S+$/);
  const largest = Math.max(...part.facts.map((f) => f.difference!));
  const [, factor, power] = /max \u0394 (\S+) \u00d7 10\u207b(\S+)/.exec(end(claim))!;
  const exponent = [..."\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079"];
  assert.ok(Number(`${factor}e-${[...power].map((c) => exponent.indexOf(c)).join("")}`) >= largest, "rounded up");
  assert.match(claim.sentences.join(" "), /No bound of the error: both runs can miss something shorter than a step, or lose the same digits by rounding\./);
  assert.match(claim.sentences[0], /^Largest difference at the rows to a run with a hundredth of the tolerance: .*, in x′?\.$/);

  // Before the end, and for a value that still moves, nothing is known about the error.
  const half: RunPart = { ...part, evidence: "Preview", done: false, phase: "comparing" };
  assert.deepEqual(line(runClaim(half, { system, moving: false })), ["preview", "Preview", []]);
  const moving = await ran({ ...oscillator, compare: false });
  assert.deepEqual(line(runClaim(moving.part, { system, moving: true })), ["preview", "Preview", []]);

  // Lorenz: both runs part.
  const lorenz = projectOfSystem(systemExamples.find((e) => e.title === "Lorenz")!);
  const values = Object.fromEntries(lorenz.parameters.map((p) => [p.name, p.value]));
  const chaos = await ran(runRequestOf(lorenz.system!, values));
  const preview = runClaim(chaos.part, { system: chaos.system, moving: false });
  assert.deepEqual([preview.sign, preview.word, preview.rest.length], ["preview", "Preview", 1]);
  const until = Number(/^agrees to t (\S+)$/.exec(end(preview))![1]);
  assert.ok(until <= chaos.part.agreesUntil! && until > chaos.part.agreesUntil! - 0.2, `${until} and ${chaos.part.agreesUntil}`);
  assert.match(preview.sentences.join(" "), /No second run confirms this one all the way/);

  // Not rounded up at a round number either, and towards the start if the time runs backwards.
  const agrees = (agreesUntil: number, from = 0) => end(runClaim({ ...chaos.part, agreesUntil }, { system: { ...chaos.system, from }, moving: false }));
  assert.deepEqual([agrees(9.996), agrees(21.44), agrees(21.46), agrees(0), agrees(-9.996)], ["agrees to t 9.99", "agrees to t 21.4", "agrees to t 21.4", "agrees to t 0", "agrees to t \u22129.99"]);

  const long = runClaim({ ...part, evidence: "Preview", comparisonLeftOut: true }, { system, moving: false });
  assert.deepEqual([end(long), long.action], ["not compared", { kind: "compare", label: "Compare" }]);
});

test("a finer run is finer even beside the shortest steps, and where it is not the word is Preview", async () => {
  // The longest step is as short as that of the finer run would be without it. Both took the same steps, and a difference
  // of 2.8e-5 stood beside an error of 1.7e-3.
  const { part, system } = await ran({ system: "x'' = -10000 x", parameters: { "x(0)": 1, "x'(0)": 0 }, end: 5, rows: 5000, tolerance: 1e-2, longestStep: 0.004 });
  const error = Math.max(...Array.from({ length: part.rows.length / part.width }, (_, i) => Math.abs(part.rows[i * part.width + 1] - Math.cos(100 * part.rows[i * part.width]))));
  assert.ok(part.evidence === "Measured" && error > 1e-3 && error < 1.1 * part.facts[0].difference!, `${error} and ${part.facts[0].difference}`);
  assert.ok(part.finerCounts.steps > 2 * part.counts.steps, `${part.counts.steps} and ${part.finerCounts.steps}`);
  const claim = runClaim(part, { system, moving: false });
  assert.deepEqual([claim.sign, claim.word, claim.rest.length], ["measured", "Measured", 1]);
  // The engine gives the word Preview to a run whose finer one took nearly the same steps, although both agree.
  const same: RunPart = { ...part, evidence: "Preview", finerCounts: { ...part.finerCounts, steps: part.counts.steps + 6 } };
  const weak = runClaim(same, { system, moving: false });
  assert.deepEqual([weak.sign, weak.word, weak.rest.at(-1)], ["warning", "Preview", "finer run hardly finer"]);
  assert.match(weak.sentences.join(" "), /The error can be much larger than the difference\./);
  // Without a limit of its own, or with an ordinary one, the finer run has far more.
  for (const longestStep of [undefined, 0.5]) assert.equal(runClaim((await ran({ ...oscillator, longestStep })).part, { system, moving: false }).sign, "measured");
});

test("the end of a run and its warnings stand in the line", async () => {
  const fall = await ran({ system: "y'' = -g\ny >= 0", parameters: { g: 10, "y(0)": 0, "y'(0)": 5 }, end: 20, rows: 200 });
  const landed = runClaim(fall.part, { system: fall.system, moving: false });
  // It was asked for, so it is no warning, and the difference stays beside it.
  assert.deepEqual([landed.sign, landed.word, landed.rest[0], landed.rest.length], ["measured", "Measured", "ends at t = 1", 2]);
  const growth = await ran({ system: "x' = x^2", parameters: { "x(0)": 1 }, end: 20, rows: 200 });
  const lost = runClaim(growth.part, { system: growth.system, moving: false });
  assert.deepEqual([lost.sign, lost.word, end(lost)], ["warning", "Preview", "unbounded near t = 1"]);
  assert.equal(lost.sentences[0], "x grows without bound near t = 1.");
  const stiff = runClaim({ ...fall.part, evidence: "Preview", ended: "finished", endedAt: 20, warnings: ["stiff"] }, { system: fall.system, moving: false });
  assert.deepEqual([stiff.sign, stiff.rest.at(-1)], ["warning", "stiff"]);
  // A stiff system takes hardly more steps the second time, and the warning stands beside that.
  const vanDerPol = await ran({ system: "x'' = 1000(1 - x^2) x' - x", parameters: { "x(0)": 2, "x'(0)": 0 }, end: 20, rows: 200 });
  const slow = runClaim(vanDerPol.part, { system: vanDerPol.system, moving: false });
  assert.deepEqual([slow.sign, slow.word, slow.rest], ["warning", "Preview", ["finer run hardly finer", "stiff"]]);
  assert.doesNotMatch(slow.sentences.join(" "), /dashed/);
  // Both agree to the end, so nothing is dashed, and only the warning stands against the word Measured.
  const agreed = runClaim({ ...fall.part, evidence: "Preview", warnings: ["stiff"] }, { system: fall.system, moving: false });
  assert.deepEqual([agreed.sign, agreed.word, agreed.rest], ["warning", "Preview", ["ends at t = 1", "both runs agree", "stiff"]]);
  assert.match(agreed.sentences.join(" "), /agree to the end\. Beside the warning their difference is no measure of the error\./);
  assert.doesNotMatch(agreed.sentences.join(" "), /dashed/);
  assert.match(stiff.sentences.at(-1)!, /Stability sets the steps/);
});

test("a line between rows that are too far apart is no result, and a run that was stopped says so", async () => {
  // 101 Hz with 100 rows in a second: the rows are right, and their line has one period.
  const fast = await ran({ system: "x'' = -(202 pi)^2 x", parameters: { "x(0)": 1, "x'(0)": 0 }, end: 20, rows: 2000 });
  const claim = runClaim(fast.part, { system: fast.system, moving: false });
  assert.deepEqual(line(claim), ["warning", "Preview", ["rows too far apart"]]);
  assert.match(claim.sentences[0], /^The line joins the rows\. Between them x\u2032? leaves it by \d+ % of its range, near t = \d/);
  assert.match(claim.sentences.join(" "), /Both runs agree to the end\. Largest difference at the rows/);
  assert.ok(fast.part.facts[0].low < -0.99, "the lowest value is that of the solution");
  // What leaves it is named: an orbit looks right while one of its speeds does not.
  const orbit = projectOfSystem(systemExamples.find((e) => e.title === "Orbit")!);
  const slower = { ...Object.fromEntries(orbit.parameters.map((p) => [p.name, p.value])), "y'(0)": 0.9 };
  const round = await ran(runRequestOf(orbit.system!, slower));
  const named = runClaim(round.part, { system: round.system, moving: false });
  assert.match(named.sentences[0], /^The line joins the rows\. Between them y\u2032 leaves it by 2\.\d % of its range, near t = \d/);
  // Without a comparison the run itself knows it.
  const alone = await ran({ system: "x'' = -400000 x", parameters: { "x(0)": 1, "x'(0)": 0 }, end: 5, rows: 2000, compare: false });
  assert.deepEqual(line(runClaim(alone.part, { system: alone.system, moving: true })), ["warning", "Preview", ["rows too far apart"]]);

  const { part, system } = await ran(oscillator);
  const half: RunPart = { ...part, evidence: "Preview", done: false };
  const halted = (phase: RunPart["phase"]) => runClaim({ ...half, phase, time: 4.6234 }, { system, moving: false, halted: true });
  assert.deepEqual(line(halted("comparing")), ["preview", "Preview", ["not compared"]]);
  assert.match(halted("comparing").sentences.join(" "), /^The comparison with a finer run was stopped\. Nothing is known about the error\.$/);
  assert.deepEqual([halted("running").rest, halted("running").sentences], [["stopped"], ["The run was stopped at t = 4.623."]]);
});

test("a pole at a row or beside one is said, and no infinite number stops the page", async () => {
  const pole = (k: number, x = "x' = 1") => ran({ system: `${x}\nq = 1/(${x === "x' = 1" ? "x" : "t"} - ${k})`, parameters: { "x(0)": x === "x' = 1" ? 0 : 1 }, end: 20, rows: 2000 });
  // In one of the two runs there is no number, or in both.
  for (const { part, system } of [await pole(1), await pole(5, "x' = -x")]) {
    const claim = runClaim(part, { system, moving: false });
    assert.equal(claim.word, "Preview");
    assert.match(end(claim), /q has no value at t = [15]$/);
    assert.doesNotMatch(claim.sentences.join(" "), /\u2013|NaN|Infinity/);
  }
  // A number of any size in one row would be the whole range.
  const beside = await pole(11);
  const claim = runClaim(beside.part, { system: beside.system, moving: false });
  assert.deepEqual(line(claim), ["warning", "Preview", ["q may be unbounded near t = 11"]]);
  assert.equal(claim.sentences[0], "q may be unbounded near t = 11. Its lowest or highest value is that of one row.");
  assert.deepEqual([atMost(Infinity), number(Infinity), number(NaN)], ["\u2013", "\u2013", "\u2013"]);
});

test("a quantity or a right side without a value is named, and the runs agree all the same", async () => {
  const { part, system } = await ran({ system: "x' = -1\nL = ln x", parameters: { "x(0)": 1 }, end: 3, rows: 200 });
  const claim = runClaim(part, { system, moving: false });
  assert.deepEqual([claim.sign, claim.word], ["preview", "Preview"]);
  assert.match(end(claim), /^L has no value at t = 1(\.0\d*)?$/);
  assert.match(claim.sentences.join(" "), /^Both runs agree to the end\..*L has no value at t = 1/);
  assert.doesNotMatch(claim.sentences.join(" "), /dashed|No second run/);
  // What has no value is the rate; x is 1 there.
  for (const [text, parameters, words] of [["x' = ln(-x)", { "x(0)": 1 }, "x\u2032 has no value at t = 0"], ["x'' = ln(-x)", { "x(0)": 1, "x'(0)": 0 }, "x\u2033 has no value at t = 0"]] as const) {
    const at = await ran({ system: text, parameters, end: 3, rows: 200 });
    const lost = runClaim(at.part, { system: at.system, moving: false });
    assert.deepEqual([lost.sign, lost.rest[0], lost.sentences[0]], ["warning", words, `${words}.`]);
  }
});

// Laws ----------------------------------------------------------------------------------------------

const tables = new Map(
  readFileSync(new URL("../testdata/laws.txt", import.meta.url), "utf8").split(/^case /m).slice(1).map((text) => {
    const [name, ...lines] = text.trim().split("\n");
    return [name, lines.slice(0, -1).map((l) => l.split(" ").map(Number))] as const;
  }),
);
const search = (name: string, keep?: number): Promise<LawsResult> => engine.laws({ columns: tables.get(name)!, keep });
type Found = Extract<LawsResult, { laws: unknown }>;

test("a law never stands without its limits", async () => {
  const boyle = (await search("boyle")) as Found;
  const claim = lawsClaim(boyle, 0);
  assert.deepEqual(line(claim), ["warning", "Measured", ["rms 0.235", "\u03c3 unknown"]]);
  assert.match(claim.sentences.join(" "), /^rms 0\.235 at the 25 points; nothing was measured between them\. Another form, also one outside the list, can fit as well\. No uncertainties: nothing tells whether the deviations are too large for the law\.$/);
  assert.equal(shareOf(boyle.laws[0]), "R\u00b2 0.9999");
  // No notation of an uncertainty for what is none.
  assert.ok(!JSON.stringify(claim).includes("\u00b1"));

  const weighted = (await search("line-sigma")) as Found;
  assert.deepEqual(line(lawsClaim(weighted, 0)), ["measured", "Measured", ["rms 0.0445", "\u03c7\u00b2/\u03bd 0.86", "other forms can fit"]]);
  assert.equal(lawSign(weighted.laws[0], weighted), "measured");

  // Little explained, one point that decides, and few points: each has its words, and the row has the sign.
  const wrong = (await search("one-wrong-point")) as Found;
  assert.deepEqual(line(lawsClaim(wrong, 0)), ["warning", "Measured", ["rms 3.04", "\u03c3 unknown", "little explained: R\u00b2 0.5533", "point 13 far off"]]);
  assert.equal(lawSign(wrong.laws[0], wrong), "warning");
  assert.ok(lawsClaim((await search("few")) as Found, 0).rest.includes("few points"));
  const constant = lawsClaim((await search("constant")) as Found, 0);
  assert.deepEqual([constant.word, constant.rest[0]], ["Measured", "no clear dependence on x"]);

  const alike: Found = { ...boyle, signs: ["not-separated"], close: { count: 3, atLeast: true } };
  assert.ok(lawsClaim(alike, 0).rest.includes("\u2265 3 laws alike"));
  const open = { ...boyle, laws: [{ ...boyle.laws[0], loose: true }] } as unknown as Found;
  assert.ok(lawsClaim(open, 0).rest.includes("constants not fixed") && lawSign({ ...weighted.laws[0], loose: true }, weighted) === "warning");
  for (const found of [boyle, weighted, wrong]) assert.match(lawsClaim(found, 0).sentences.join(" "), /Another form, also one outside the list, can fit as well\./);
  const other = boyle.laws.findIndex((l, i) => i > 0 && !l.close);
  if (other > 0) assert.ok(lawsClaim(boyle, other).rest.includes("another law fits better"));
});

test("without a law there is no word of evidence and no formula", async () => {
  for (const name of ["sigma-too-small", "not-in-list-sigma", "peak-not-in-list"]) {
    const result = await search(name);
    assert.equal(result.outcome, "undescribed");
    for (const closest of [false, true]) {
      const claim = lawsClaim(result, 0, closest);
      assert.deepEqual([claim.sign, claim.word, claim.action?.label], ["warning", "No law found", closest ? undefined : "Closest"]);
      assert.ok(!/Measured|Enclosed|R\u00b2/.test(JSON.stringify(claim)));
      assert.deepEqual(claim.sentences, [result.notice]);
    }
  }
  const facts = (await search("boyle")) as Found;
  const none = lawsClaim({ ...facts, laws: undefined, outcome: "none", evidence: "Preview", notice: "No law could be fitted." } as unknown as LawsResult, 0);
  assert.deepEqual([none.word, none.action], ["No law found", undefined]);
});

test("the explained share is rounded down, and is 1 only if it is 1", () => {
  const of = (explained: number) => shareOf({ explained } as Law);
  assert.deepEqual([1, 0.99999999, 0.99991, 0.55335, 0, 1e-16, -1e-16, 1e-7, -0.00001, -3].map(of), ["R\u00b2 1", "R\u00b2 0.9999", "R\u00b2 0.9999", "R\u00b2 0.5533", "R\u00b2 0", "R\u00b2 0", "R\u00b2 0", "R\u00b2 0.0000", "R\u00b2 \u22120.0001", "R\u00b2 \u22123.0000"]);
});

// Algebra -------------------------------------------------------------------------------------------

test("steps are counted and not proved, and a derivative says with what it was compared", async () => {
  const short = await engine.simplify("y = (x + 1)^2 - x^2 - 2x - 1 + 1/x - 1/x");
  const sentence = stepsSentence(short as Simplified);
  assert.match(sentence, /^Replayed by this application, not by Lean\./);
  assert.equal(sentence.includes("the conditions beside the result hold"), short.conditions.length > 0);
  assert.ok(!/Measured|Enclosed|proved/i.test(sentence));
  const slope: Derivative = await engine.derivative("y = sin(x^2)", 0);
  const claim = derivativeClaim(slope);
  assert.equal(claim.word, slope.evidence);
  // The number of the points stands beside the word, and the sentence speaks of these.
  assert.equal(claim.rest[1], `${slope.compared} points`);
  assert.match(claim.sentences[0], /^Largest relative difference to a second method at these points, absolute where the formula is 0\. Elsewhere it can be larger\.$/);
  const few = derivativeClaim({ ...slope, evidence: "Preview", compared: 3, largest: null });
  assert.deepEqual([few.word, few.rest], ["Preview", ["compared at 3 points"]]);
});
