// The picture in space: camera, heights, sections, files, and what a project says about it.
import assert from "node:assert/strict";
import test from "node:test";
import { palettes } from "../src/appearance/palettes.ts";
import { plotCall, readCall } from "../src/engine/packed.ts";
import { cutCall, polytopeCall, surfaceCall } from "../src/engine/packed-space.ts";
import type { Box, Formula, PolytopeRequest, SurfaceRequest, SurfaceResult, Triple } from "../src/engine/types.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import { FileError } from "../src/files/lines.ts";
import { readProject, writeProject } from "../src/project/format.ts";
import { addEquation, changeEquation, changeSpace, entriesOf, MOST_EQUATIONS, moveEquation, newProject, sendEquation, type Project } from "../src/project/project.ts";
import {
  angleOf, cubePositionOf, firstSpace, firstSpaceCamera, inPosition, newShape, planesOf, shapeOf, shapeTitle, turned, wrapped, type SpaceCamera,
} from "../src/project/space.ts";
import { boxMarks, ticksOf } from "../src/space/axes.ts";
import { between, closer, cornersOf, dot, holding, Lens, lookAlong, lookOf, onto, orbit, roundBelow, shifted } from "../src/space/camera.ts";
import { ALLOWED, boxOnHeights, cellsFor, isFitted, megabytesFor, PROBE, probeRequest, rangeOfHeights, roundBox, scaleNote } from "../src/space/heights.ts";
import { toSvg } from "../src/space/marks.ts";
import { meshOf, meshOfSolid, middleOf, moved, obj, stl, tooFarForStl, type Mesh } from "../src/space/mesh.ts";
import { cornerPlaces, projectionMarks, reachOf, requestOf, sliceMarks } from "../src/space/polytope.ts";
import { contourStep, heightFor, sectionColour, sectionName, surfacePicture } from "../src/space/scene.ts";
import { axisOf, cutCsv, frameOf, fromShares, inShares, joined, offsets, planeWords, toShares } from "../src/space/section.ts";
import { atMost, degrees, facesOf, inShort, missing, number, seenFrom } from "../src/space/words.ts";
import { Pace } from "../src/space/pace.ts";
import { pointAt } from "../src/space/pick.ts";
import { italics } from "../src/formula/letters.ts";
import { isApart, isHigh, lineOf, partsOf } from "../src/formula/text.ts";
import { History } from "../src/project/history.ts";
import { wasmModule } from "./helpers.ts";

const module = new WasmModule(wasmModule);
const run = { engineVersion: "0.1.0", place: "test", engineMilliseconds: 1 };
const box: Box = { xMin: -2, xMax: 3, yMin: -1, yMax: 1.5, zMin: 0, zMax: 4 };
const cube = (half: number): Box => ({ xMin: -half, xMax: half, yMin: -half, yMax: half, zMin: -half, zMax: half });
const size = { width: 800, height: 600 };
const room = [10, 20, 30, 40] as const;
const near = (a: number, b: number, tolerance = 1e-9, message = "") => assert.ok(Math.abs(a - b) <= tolerance * Math.max(1, Math.abs(a), Math.abs(b)), `${message} ${a} and ${b}`);
const surface = (equation: string, more: Partial<SurfaceRequest> = {}): SurfaceResult => {
  const call = surfaceCall({ equation, box: cube(1.3), cells: [30, 30, 30], ...more });
  return call.unpack(module.run(call.request).answer, run);
};
const shapeResult = (request: PolytopeRequest) => {
  const call = polytopeCall(request);
  return call.unpack(module.run(call.request).answer, run);
};
const cameras: SpaceCamera[] = [
  firstSpaceCamera,
  { direction: 120, elevation: -50, zoom: 3, right: 0.2, down: -0.4, perspective: true },
  { direction: 180, elevation: 90, zoom: 0.5, right: 0, down: 0, perspective: false },
  { direction: -90, elevation: 0, zoom: 1, right: 0, down: 0, perspective: false },
];

// Camera -------------------------------------------------------------------------------------------

test("the matrix for the graphics card puts every point where the drawing puts it", () => {
  for (const camera of cameras) {
    for (const fitted of [false, true]) {
      const lens = new Lens(camera, size, box, fitted, room);
      const m = lens.matrix();
      for (const share of [[0, 0, 0], [1, 1, 1], [0.25, 0.5, 0.875], [1, 0, 0.5]]) {
        const [x, y, z, w] = [0, 1, 2, 3].map((r) => m[r] * share[0] + m[4 + r] * share[1] + m[8 + r] * share[2] + m[12 + r]);
        const [px, py, depth] = lens.see(fromShares(box, share));
        near((x / w + 1) * 400, px, 1e-5);
        near((1 - y / w) * 300, py, 1e-5);
        near(z / w, depth, 1e-5);
        assert.ok(Math.abs(z / w) < 1, "between the two planes at which the card cuts off");
      }
    }
  }
});

test("the view is that of its two angles, computed here in another way", () => {
  // Turn about z, tilt about the axis that points to the right, and look along the last axis.
  const [direction, elevation] = [(-37.5 * Math.PI) / 180, (30 * Math.PI) / 180];
  const lens = new Lens({ ...firstSpaceCamera, perspective: false }, size, cube(1), false, room);
  const seen = (p: Triple) => {
    const across = p[0] * Math.cos(direction) + p[1] * Math.sin(direction);
    const away = -p[0] * Math.sin(direction) + p[1] * Math.cos(direction);
    return [across, p[2] * Math.cos(elevation) + away * Math.sin(elevation)];
  };
  const middle = lens.see([0, 0, 0]);
  const unit = lens.scale * lens.stretch[0];
  for (const p of cornersOf(cube(1))) {
    const [x, y] = seen(p);
    near(lens.see(p)[0], middle[0] + unit * x, 1e-9);
    near(lens.see(p)[1], middle[1] - unit * y, 1e-9);
  }
});

test("the box fits beside the numbers in the standard view, and keeps its size while it turns", () => {
  for (const perspective of [true, false]) {
    const lens = new Lens({ ...firstSpaceCamera, perspective }, size, box, false, room);
    const corners = cornersOf(box).map((p) => lens.see(p));
    const [xs, ys] = [corners.map((c) => c[0]), corners.map((c) => c[1])];
    assert.ok(Math.min(...xs) > 39.99 && Math.max(...xs) < 780.01 && Math.min(...ys) > 9.99 && Math.max(...ys) < 570.01);
    // In every direction the middle of the box is in the middle of the room, and every standard view shows all of it.
    const centre: Triple = [(box.xMin + box.xMax) / 2, (box.yMin + box.yMax) / 2, (box.zMin + box.zMax) / 2];
    for (const [direction, elevation] of [[10, 70], [170, -40], [90, 0], [-90, 0], [0, 0], [180, 0], [0, 90], [0, -90]]) {
      for (const [b, middle] of [[box, centre], [{ ...cube(5), zMin: -1, zMax: 1 }, [0, 0, 0]]] as [Box, Triple][]) {
        const [first, other] = [firstSpaceCamera, { ...firstSpaceCamera, direction, elevation }].map((c) => new Lens({ ...c, perspective }, size, b, false, room));
        assert.equal(other.scale, first.scale);
        near(other.see(middle)[0], 410);
        near(other.see(middle)[1], 290);
        if (direction % 90 !== 0) continue;
        for (const [x, y] of cornersOf(b).map((p) => other.see(p))) assert.ok(x > 39.99 && x < 780.01 && y > 9.99 && y < 570.01, `${direction} ${elevation}: ${x} ${y}`);
      }
    }
    // For a figure the present view alone counts, and the box touches the room on two sides.
    const only = new Lens({ ...firstSpaceCamera, perspective }, size, box, false, room, "this view");
    const places = cornersOf(box).map((p) => only.see(p));
    const free = [Math.min(...places.map((c) => c[0])) - 40, 780 - Math.max(...places.map((c) => c[0])), Math.min(...places.map((c) => c[1])) - 10, 570 - Math.max(...places.map((c) => c[1]))];
    assert.ok(free.filter((v) => Math.abs(v) < 1e-9).length >= 2 && Math.abs(free[0] - free[1]) < 1e-9 && Math.abs(free[2] - free[3]) < 1e-9, free.join());
  }
});

test("an enlarged picture turns about the point that is studied, which stays where it is", () => {
  const ball = surface("x^2 + y^2 + z^2 = 1");
  const entry = { id: 1, result: ball, colour: 1, byHeight: false, opacity: 1, lines: "none", step: 1, stale: false } as const;
  let camera = closer(firstSpaceCamera, size, 6, 470, 260);
  const lens = new Lens(camera, size, cube(1.3), false, room);
  const pressed = [430, 310] as const;
  const p = pointAt(lens, [entry], null, ...pressed)!;
  // Shares of a triangle on the screen are not exactly those in space, so the point is a fraction of a pixel beside.
  const at = [lens.see(p)[0], lens.see(p)[1]] as const;
  assert.ok(Math.hypot(at[0] - pressed[0], at[1] - pressed[1]) < 0.1);
  near(Math.hypot(...p), 1, 4e-3, "a point of the ball");
  assert.ok(dot(p, lens.eye) > 0, "on the near side");
  for (const [dx, dy] of [[100, 0], [-30, 60], [55, -20]]) {
    camera = holding(orbit(camera, dx, dy), lens, p, at);
    const seen = lens.with(camera).see(p);
    near(seen[0], at[0], 1e-6);
    near(seen[1], at[1], 1e-6);
  }
  // What the section hides cannot be taken hold of, and beside the surface there is nothing.
  const section = { normal: [0, 0, 1], offset: p[2] - 0.1, hide: "above", hatch: true, colour: 2 } as const;
  assert.notDeepEqual(pointAt(lens, [entry], section, ...at), p);
  assert.equal(pointAt(new Lens(firstSpaceCamera, size, cube(1.3), false, room), [entry], null, 5, 5), null);
});

test("between two views the way is the shorter one and ends exactly", () => {
  const [from, to] = [{ ...firstSpaceCamera, direction: 170, zoom: 1 }, { ...firstSpaceCamera, direction: -170, elevation: 90, zoom: 4 }];
  const half = between(from, to, 0.5);
  assert.deepEqual([half.direction, half.elevation, half.zoom], [180, 60, 2]);
  assert.deepEqual([between(from, to, 0).direction, between(from, to, 1)], [170, to]);
});

test("a slow device is known by the pace of its screen, and one disturbance does not count for ever", () => {
  const thirty = new Pace();
  assert.ok(thirty.unknown);
  for (let i = 0; i < 6; i++) thirty.rested(33.3);
  assert.ok(!thirty.unknown);
  thirty.begin(0);
  for (let i = 0; i < 50; i++) thirty.moved(33.4, i * 33);
  assert.ok(!thirty.weak, "a screen with 30 pictures per second is not a slow device");
  const sixty = new Pace();
  for (let i = 0; i < 6; i++) sixty.rested(16.7);
  sixty.begin(0);
  for (const late of [30, 30, 30, 17, 40, 40, 40]) sixty.moved(late, 100);
  assert.ok(!sixty.weak, "three late ones in a row are not enough");
  sixty.moved(40, 100);
  assert.ok(sixty.weak);
  sixty.begin(2000);
  assert.ok(sixty.weak, "the next movement follows at once");
  sixty.begin(9000);
  assert.ok(!sixty.weak, "after a rest the fine picture is tried again");
});

test("views that follow each other are one step of undo, whatever the pause between them", () => {
  let now = 0;
  const history = new History("a", () => now);
  history.change("b", "text");
  for (const view of ["b1", "b2", "b3"]) {
    now += 5000;
    history.change(view, "gaze", true);
  }
  history.undo();
  assert.equal(history.present, "b");
  history.undo();
  assert.equal(history.present, "a");
  for (let i = 0; i < 2; i++) history.redo();
  assert.equal(history.present, "b3");
});

test("turning has no surprises: z stays upright, the way back leads back, the poles are ends", () => {
  let camera = firstSpaceCamera;
  for (const [dx, dy] of [[100, 30], [-250, 80], [40, -200], [700, 0]]) {
    camera = orbit(camera, dx, dy);
    const lens = new Lens({ ...camera, perspective: false }, size, cube(1), false, room);
    const [foot, tip] = [lens.see([0, 0, 0]), lens.see([0, 0, 1])];
    near(foot[0], tip[0], 1e-9, "the z axis is vertical");
    assert.ok(tip[1] <= foot[1] + 1e-9, "and points up");
    assert.ok(Math.abs(camera.elevation) <= 90 && camera.direction > -180 && camera.direction <= 180);
  }
  const there = orbit(firstSpaceCamera, 33, -21);
  const back = orbit(there, -33, 21);
  near(back.direction, -37.5);
  near(back.elevation, 30);
  // A point in front follows the pointer.
  const front = (c: SpaceCamera) => new Lens(c, size, cube(1), false, room).see([0, -1, 0]);
  assert.ok(front(orbit({ ...firstSpaceCamera, direction: 0 }, 20, 0))[0] > front({ ...firstSpaceCamera, direction: 0 })[0]);
  assert.equal(orbit(firstSpaceCamera, 0, 9999).elevation, 90);
});

test("enlarging keeps the point under the pointer, a rectangle fills the window, and there are limits", () => {
  const p: Triple = [1.2, 0.4, 2.2];
  const at = (c: SpaceCamera) => new Lens(c, size, box, false, room).see(p);
  let camera = shifted(firstSpaceCamera, size, 31, -17);
  const [x, y] = at(camera);
  for (const factor of [1.5, 3, 0.2, 1.1]) camera = closer(camera, size, factor, x, y);
  near(at(camera)[0], x);
  near(at(camera)[1], y);
  assert.equal(closer(camera, size, 1e9).zoom, 200);
  assert.equal(closer(camera, size, 1e-9).zoom, 0.05);
  const [cx, cy] = at(firstSpaceCamera);
  const shown = at(onto(firstSpaceCamera, size, [cx - 40, cy - 30], [cx + 40, cy + 30]));
  near(shown[0], 400, 1e-6);
  near(shown[1], 300, 1e-6);
  assert.equal(onto(firstSpaceCamera, size, [0, 0], [80, 60]).zoom, 10);
});

test("standard views are known by their angles, and once more turns round", () => {
  assert.equal(lookOf(firstSpaceCamera), "standard");
  for (const axis of ["x", "y", "z"] as const) {
    const once = lookAlong(firstSpaceCamera, axis);
    const twice = lookAlong(once, axis);
    assert.deepEqual([lookOf(once), lookOf(twice)], [axis, axis]);
    const eyes = [once, twice].map((c) => new Lens(c, size, cube(1), false, room).eye);
    assert.equal(dot(eyes[0], eyes[1]), -1);
    assert.equal(Math.abs(eyes[0]["xyz".indexOf(axis)]), 1);
  }
  assert.equal(lookOf(orbit(firstSpaceCamera, 1, 0)), null);
});

test("numbers of the axes are round, inside the box and do not lie on each other", () => {
  assert.deepEqual(ticksOf(box).map((t) => t.values), [[-2, -1, 0, 1, 2, 3], [-1, -0.5, 0, 0.5, 1, 1.5], [0, 1, 2, 3, 4]]);
  const measure = (text: string) => 7 * text.length;
  for (let direction = -180; direction < 180; direction += 23) {
    for (const elevation of [-90, -40, 0, 1, 30, 89, 90]) {
      const lens = new Lens({ ...firstSpaceCamera, direction, elevation }, size, box, false, room);
      const { front } = boxMarks(lens, { colours: palettes.standard.light, fontSize: 13, measure });
      const texts = front.flatMap((m) => (m.kind === "text" && !m.font ? [m] : []));
      assert.ok(texts.length >= 4, `${direction} ${elevation}`);
      const places = texts.map((t) => {
        const width = measure(t.text);
        const left = t.at[0] - (t.anchor === "end" ? width : t.anchor === "middle" ? width / 2 : 0);
        return [left, left + width, t.at[1]];
      });
      places.forEach((a, i) => places.slice(i + 1).forEach((b) => assert.ok(a[1] <= b[0] || b[1] <= a[0] || Math.abs(a[2] - b[2]) >= 13, `${direction} ${elevation}`)));
    }
  }
});

// Box ----------------------------------------------------------------------------------------------

test("heights of the box follow the surface, with round ends, and a pole does not stretch them", () => {
  const found = (equation: string, half = 2.5) => {
    const request = probeRequest({ equation, box: cube(half), cells: [9, 9, 9], measure: true });
    const call = surfaceCall(request);
    const range = rangeOfHeights(call.unpack(module.run(call.request).answer, run), PROBE);
    return range && boxOnHeights(request.box, [range], true);
  };
  assert.deepEqual(found("z = (x^2 + 3y^2) e^(1 - x^2 - y^2)"), { zMin: 0, zMax: 3 });
  assert.deepEqual(found("z = sin(x) cos(y)"), { zMin: -1, zMax: 1 });
  assert.deepEqual(found("z = 7"), { zMin: 6, zMax: 8 });
  const pole = found("z = 1/x")!;
  assert.ok(pole.zMax - pole.zMin < 60 && pole.zMin < -1 && pole.zMax > 1, JSON.stringify(pole));
  assert.equal(found("z = ln(-1 - x^2)"), null);
  // Beside another surface the box is at least as high as it is wide.
  assert.deepEqual(boxOnHeights(cube(5), [[-1, 1]], false), { zMin: -5, zMax: 5 });
  assert.deepEqual(boxOnHeights({ ...cube(5), xMin: 0 }, [], false), { zMin: -2.5, zMax: 2.5 });
  assert.deepEqual(roundBox([{ ...cube(1), xMax: 1.234 }]).zMin, -1.2);
});

test("cells are nearly cubes, and a needle is drawn with equal sides", () => {
  assert.deepEqual(cellsFor("surface", { ...cube(1), zMax: 0 }, null), [72, 72, 36]);
  assert.deepEqual(cellsFor("height", { ...cube(1), zMax: 100 }, null), [120, 120, 2]);
  assert.deepEqual(cellsFor("surface", { ...cube(1), xMax: 999 }, 50), [50, 4, 4]);
  const high = (zMin: number, zMax: number): Box => ({ ...cube(5), zMin, zMax });
  // Lengths are equal, also for a hemisphere and for waves that are ten times as wide as high. Only extreme boxes are fitted.
  assert.deepEqual([cube(1), high(0, 3), high(-1, 1), high(0, 1), high(0, 0.9), high(-15, 15), high(-25, 25)].map((b) => isFitted(null, b)), [false, false, false, false, true, false, true]);
  assert.equal(isFitted("true", high(-25, 25)), false);
  // Whatever is not equal is said.
  assert.deepEqual([scaleNote(null, high(-1, 1)), scaleNote("fit", high(-1, 1)), scaleNote(null, high(-25, 25)), scaleNote("fit", cube(1)), scaleNote("fit", { ...cube(1), xMax: 3 })],
    [null, "z drawn 5 times as high", "z drawn at 1/5 of its height", null, "x, y and z drawn at different scales"]);
  // The need is told before the work: the grid of 500 cells and its triangles do not fit into the usual limit.
  assert.ok(megabytesFor("surface", [72, 72, 72]) < 20 && megabytesFor("surface", [400, 400, 400]) < ALLOWED && megabytesFor("surface", [500, 500, 500]) > ALLOWED);
  assert.deepEqual([roundBelow(0.7), roundBelow(5), roundBelow(4.9), roundBelow(1234)], [0.5, 5, 2, 1000]);
  assert.deepEqual([contourStep(0, 3), contourStep(-5, 5), contourStep(0, 1e-3)], [0.25, 1, 1e-4]);
});

// Section ------------------------------------------------------------------------------------------

const cutOf = (request: SurfaceRequest, normal: Triple, offset: number) => {
  const call = cutCall(request, { normal, offset });
  return call.unpack(module.run(call.request).answer, run);
};

test("the plane of a section has its corners in the box and coordinates of its own", () => {
  const flat = { normal: [0, 0, 1] as const, offset: 1, hide: "above" as const, hatch: true, colour: 2 };
  const level = frameOf(flat, box);
  assert.deepEqual([level.names, level.outline.length, level.view], [["x", "y"], 4, { xMin: -2, xMax: 3, yMin: -1, yMax: 1.5 }]);
  assert.deepEqual(frameOf({ ...flat, normal: [0, 1, 0] }, box).plane, { origin: [0, 1, 0], u: [1, 0, 0], v: [0, 0, 1] });
  const slanted = { ...flat, normal: [1, 1, 1] as const, offset: 0 };
  const frame = frameOf(slanted, cube(1));
  assert.equal(frame.outline.length, 6, "a cube cut through its middle is a hexagon");
  for (const p of frame.outline) near(p[0] + p[1] + p[2], 0, 1e-12);
  const { u, v, origin } = frame.plane;
  for (const [a, b, value] of [[u, u, 1], [v, v, 1], [u, v, 0], [u, slanted.normal, 0], [v, slanted.normal, 0]] as const) near(dot(a, b), value, 1e-12);
  near(dot(origin, slanted.normal), 0, 1e-12);
  // The order goes round: neighbours share a side of the box.
  const sides = (p: Triple) => p.flatMap((c, d) => (Math.abs(Math.abs(c) - 1) < 1e-9 ? [`${d}${Math.sign(c)}`] : []));
  frame.outline.forEach((p, i) => assert.ok(sides(p).some((s) => sides(frame.outline[(i + 1) % 6]).includes(s))));
  assert.equal(frameOf({ ...flat, offset: 9 }, box).outline.length, 0);
  assert.deepEqual([axisOf(flat), axisOf(slanted), offsets([1, 1, 1], cube(1))], [2, null, [-3, 3]]);
  assert.deepEqual([sectionName(flat), sectionName({ normal: [1, -2, 0], offset: -0.5 })], ["z = 1", "x \u2212 2y = \u22120.5"]);
  // A table of a slanted section says how its two coordinates lie in space, with all digits.
  assert.equal(planeWords(level), "");
  const words = planeWords(frame).split("\n");
  const read = (name: string) => words.find((l) => l.startsWith(`${name} = (`))!.slice(name.length + 4, -1).split(",").map(Number);
  assert.deepEqual([read("origin"), read("u"), read("v")], [origin, u, v].map((p) => p.map((c) => c + 0)));
  assert.match(words.at(-1)!, /rounded to double precision/);
  // In shares of the box, as the graphics card needs it.
  const plane = inShares([1, -2, 0.5], 0.7, box);
  const p: Triple = [0.7 + 2 * 0.25 - 0.5, 0.25, 1];
  const share = toShares(box, p);
  near(plane[0] * share[0] + plane[1] * share[1] + plane[2] * share[2], plane[3], 1e-12);
});

test("segments of a section become closed lines, and the table holds their points in the coordinates of the equation", () => {
  // Two circles of a torus, cut across its hole.
  const request = { equation: "(sqrt(x^2 + y^2) - 0.8)^2 + z^2 = 0.09", box: cube(1.3), cells: [40, 40, 40] as const };
  const cut = cutOf(request, [0, 1, 0], 0);
  const lines = joined(cut);
  assert.equal(lines.length, 2);
  for (const line of lines) {
    assert.deepEqual(line[0], line.at(-1));
    for (const share of line) {
      const [x, y, z] = fromShares(request.box, share);
      near(y, 0, 1e-6);
      near(Math.hypot(Math.abs(x) - 0.8, z), 0.3, 4e-3);
    }
  }
  assert.equal(lines.reduce((sum, l) => sum + l.length - 1, 0), cut.segments.length / 6, "every segment once");
  // An open line has two ends.
  const open = joined(cutOf({ equation: "z = x*y", box: cube(1), cells: [10, 10, 2] }, [1, 1, 0.3], 0.1));
  assert.equal(open.length, 1);
  assert.notDeepEqual(open[0][0], open[0].at(-1));
  const rows = cutCsv([{ number: 3, cut }], "note\nmore").split("\n");
  assert.deepEqual(rows.slice(0, 3), ["# note", "# more", "surface,line,x,y,z"]);
  assert.equal(rows.length, 3 + lines.flat().length + 1);
  const [n, line, x, , z] = rows[3].split(",").map(Number);
  assert.deepEqual([n, line], [3, 1]);
  near(Math.hypot(Math.abs(x) - 0.8, z), 0.3, 4e-3);
});

test("the enclosed curve of a section contains the cut of the mesh, for every kind of plane", () => {
  const equation = "x^4 + y^4 + z^4 - 5(x^2 + y^2 + z^2) + 11.8 = 0";
  for (const [normal, offset] of [[[0, 0, 1], 1.5], [[1, 0, 0], -0.4], [[0, 1, 0], 0.9], [[1, 1, 1], 0.5], [[0.3, -1, 0.2], 0.1]] as [Triple, number][]) {
    const section = { normal, offset, hide: "above", hatch: true, colour: 2 } as const;
    const bounds = cube(2.6);
    const frame = frameOf(section, bounds);
    const call = plotCall({ equation, view: frame.view!, depth: 7, section: frame.plane });
    const plot = call.unpack(module.run(call.request).answer, run);
    assert.equal(plot.evidence, "Enclosed");
    const marked = new Set(Array.from({ length: plot.markedCells }, (_, i) => `${plot.cells[2 * i]},${plot.cells[2 * i + 1]}`));
    const { xMin, xMax, yMin, yMax } = frame.view!;
    const cut = cutOf({ equation, box: bounds, cells: [72, 72, 72] }, normal, offset);
    let far = 0;
    const points = joined(cut).flat().map((s) => fromShares(bounds, s));
    for (const p of points) {
      const w: Triple = [p[0] - frame.plane.origin[0], p[1] - frame.plane.origin[1], p[2] - frame.plane.origin[2]];
      const [c, r] = [Math.floor(((dot(w, frame.plane.u) - xMin) / (xMax - xMin)) * 128), Math.floor(((dot(w, frame.plane.v) - yMin) / (yMax - yMin)) * 128)];
      // The triangles are up to 0.0044 beside the formula, a cell is about 0.04 wide.
      if (![-1, 0, 1].some((dx) => [-1, 0, 1].some((dy) => marked.has(`${c + dx},${r + dy}`)))) far++;
    }
    assert.ok(points.length > 100 && far === 0, `${normal}: ${far} of ${points.length}`);
  }
});

// Shapes -------------------------------------------------------------------------------------------

test("a typed cube or cross-polytope in four dimensions is recognised, and nothing else", () => {
  const read = (text: string) => {
    const call = readCall(text, "space");
    return shapeOf((call.unpack(module.run(call.request).answer, run) as Formula).text);
  };
  assert.deepEqual(read("max(|x|, |y|, |z|, |w|) = 1"), newShape("cube", 4, 2));
  assert.deepEqual(read("max(|w|, |x|, |z|, |y|) = 2.5"), newShape("cube", 4, 5));
  assert.deepEqual(read("|x| + |w| + |y| + |z| = 3"), newShape("cross", 4, 3));
  for (const text of ["max(|x|, |y|, |z|) = 1", "|x| + |y| + |z| + |z| = 1", "max(|x|,|y|,|z|,|w|) = a", "max(|x|,|y|,|z|,|w|) = -1", "min(|x|,|y|,|z|,|w|) = 1", "|x| + |y| + |z| + 2|w| = 1"]) {
    assert.equal(read(text), null, text);
  }
});

test("turns of a shape: planes, angles, standard positions of the cube", () => {
  assert.deepEqual(planesOf(4), [[0, 3], [1, 3], [2, 3]]);
  assert.equal(planesOf(6).length, 3 + 4 + 5);
  let shape = turned(newShape("cube"), [2, 3], 370);
  assert.equal(angleOf(shape, [2, 3]), 10);
  shape = turned(turned(shape, [0, 3], -180), [2, 3], 0);
  assert.deepEqual(shape.turns, [{ from: 0, to: 3, angle: 180 }]);
  assert.deepEqual([wrapped(540), wrapped(-181), wrapped(-0)], [180, 179, 0]);
  // The position says what lies at the largest distance along the fourth axis.
  for (const [position, corners] of [["cell", 8], ["face", 4], ["edge", 2], ["corner", 1]] as const) {
    const cube4 = inPosition(newShape("cube"), position);
    assert.equal(cubePositionOf(cube4), position);
    const { last } = shapeResult(requestOf(cube4));
    const most = Math.max(...last);
    assert.equal([...last].filter((s) => most - s < 1e-4).length, corners, position);
  }
  assert.equal(cubePositionOf(turned(newShape("cube"), [0, 3], 1)), null);
  assert.deepEqual([shapeTitle(newShape("simplex", 7)), shapeTitle(newShape("24-cell", 9))], ["Simplex in seven dimensions", "24-cell"]);
});

test("the pictures of a shape show its corners, edges and faces where they are", () => {
  const shape = { ...inPosition(newShape("cube"), "corner"), slices: [0.4] };
  const result = shapeResult(requestOf(shape));
  assert.deepEqual(cornerPlaces(result), [-2, -1, 0, 1, 2]);
  assert.equal(facesOf(result.slice!), "4 triangles, 4 hexagons");
  const lens = new Lens(firstSpaceCamera, size, cube(1.7), false, room);
  const style = { colours: palettes.standard.light, colour: 1, line: 1 };
  const marks = projectionMarks(result, lens, style);
  const discs = marks.filter((m) => m.kind === "disc");
  assert.equal(discs.length, 16);
  // The projection by hand: turn in the three planes, divide by the distance to the eye.
  const turns = [[0, 45], [1, (Math.atan(Math.SQRT1_2) * 180) / Math.PI], [2, 30]];
  for (let i = 0; i < 16; i++) {
    const p: number[] = [0, 1, 2, 3].map((d) => (i & (1 << d) ? 1 : -1));
    for (const [d, angle] of turns) {
      const [c, s] = [Math.cos((angle * Math.PI) / 180), Math.sin((angle * Math.PI) / 180)];
      [p[d], p[3]] = [c * p[d] - s * p[3], s * p[d] + c * p[3]];
    }
    const near4 = 5 / (5 - p[3]);
    const [x, y] = lens.see([p[0] * near4, p[1] * near4, p[2] * near4]);
    assert.ok(discs.some((m) => Math.hypot(m.at[0] - x, m.at[1] - y) < 1e-3), `corner ${i}`);
  }
  // A convex solid: every face is seen from the front or from behind, and the front ones cover each other nowhere.
  const solid = sliceMarks(result.slice!, lens, style);
  const filled = solid.filter((m) => m.kind === "path" && m.fill);
  const outlines = solid.filter((m) => m.kind === "path" && !m.fill).map((m) => (m.kind === "path" ? m.lines.length : 0));
  assert.deepEqual([filled.length, outlines[0] + outlines[1]], [outlines[1], 8]);
});

// Files --------------------------------------------------------------------------------------------

/** Edges that do not belong to exactly two triangles in opposite directions, and the volume. */
function solidity(corners: readonly Triple[], triangles: ArrayLike<number>) {
  const names = new Map<string, number>();
  const same = corners.map((p) => {
    const key = p.map((v) => Math.fround(v)).join();
    if (!names.has(key)) names.set(key, names.size);
    return names.get(key)!;
  });
  const edges = new Map<string, number>();
  let volume = 0;
  for (let i = 0; i < triangles.length; i += 3) {
    const [a, b, c] = [triangles[i], triangles[i + 1], triangles[i + 2]];
    for (const [p, q] of [[a, b], [b, c], [c, a]]) {
      const [u, v] = [same[p], same[q]];
      edges.set(`${Math.min(u, v)},${Math.max(u, v)}`, (edges.get(`${Math.min(u, v)},${Math.max(u, v)}`) ?? 0) + (u < v ? 1 : -1));
    }
    const [p, q, r] = [corners[a], corners[b], corners[c]];
    volume += (p[0] * (q[1] * r[2] - q[2] * r[1]) + p[1] * (q[2] * r[0] - q[0] * r[2]) + p[2] * (q[0] * r[1] - q[1] * r[0])) / 6;
  }
  return { open: [...edges.values()].filter((n) => n !== 0).length, volume };
}

function readStl(bytes: Uint8Array<ArrayBuffer>): Mesh {
  const data = new DataView(bytes.buffer);
  const count = data.getUint32(80, true);
  assert.equal(bytes.length, 84 + 50 * count);
  const corners: Triple[] = [];
  for (let i = 0; i < count; i++) for (let k = 1; k <= 3; k++) corners.push([0, 1, 2].map((d) => data.getFloat32(84 + 50 * i + 12 * k + 4 * d, true)) as unknown as Triple);
  return { corners, triangles: corners.map((_, i) => i) };
}

test("STL and OBJ hold the closed surface with its outside outside, also if the function is positive inside", () => {
  for (const equation of ["x^2 + y^2 + z^2 = 1", "1 = x^2 + y^2 + z^2"]) {
    const ball = surface(equation);
    const mesh = meshOf(ball);
    const file = readStl(stl(mesh, "Ball"));
    const { open, volume } = solidity(file.corners, file.triangles);
    assert.equal(open, 0, equation);
    near(volume, Math.abs(ball.facts.volume!), 1e-5);
    const text = new TextDecoder().decode(obj(mesh, "Ball\nsecond line"));
    assert.match(text, /^# Ball\n# second line\nv /);
    const lines = text.split("\n");
    const read = (kind: string) => lines.filter((l) => l.startsWith(`${kind} `)).map((l) => l.split(" ").slice(1));
    const corners = read("v").map((p) => p.map(Number) as unknown as Triple);
    const faces = read("f").flat().map((c) => Number(c.split("//")[0]) - 1);
    assert.deepEqual([corners.length, read("vn").length, faces.length], [mesh.corners.length, mesh.corners.length, ball.triangles.length]);
    near(solidity(corners, faces).volume, volume, 1e-5);
    const [n, p] = [read("vn")[5].map(Number), corners[5]];
    assert.ok(n[0] * p[0] + n[1] * p[1] + n[2] * p[2] > 0.9, "normals point outwards");
  }
  const { slice, sliceVolume } = shapeResult({ kind: "120-cell", dimension: 4, circumradius: 2, slices: [0.3], turns: [{ from: 0, to: 3, angle: 0.4 }] });
  const solid = meshOfSolid(slice!);
  const { open, volume } = solidity(solid.corners, solid.triangles);
  assert.equal(open, 0);
  near(volume, sliceVolume!, 1e-5);
});

test("words about a surface round to the safe side and name what may be missing", () => {
  assert.deepEqual([atMost(0.00441), atMost(0.0044), atMost(0), atMost(123.4), atMost(9.99)], ["0.0045", "0.0044", "0", "130", "10"]);
  assert.deepEqual([number(-2.21e-16, 2), number(3e12), number(-0.5), degrees(35.26439)], ["\u22122.2 \u00d7 10\u207b\u00b9\u2076", "3 \u00d7 10\u00b9\u00b2", "\u22120.5", "35.26\u00b0"]);
  assert.deepEqual([[-37.5, 30], [10, -14], [0, 0]].map(([direction, elevation]) => seenFrom({ direction, elevation })), ["from \u221237.5\u00b0, 30\u00b0 above", "from 10\u00b0, 14\u00b0 below", "from 0\u00b0, level"]);
  const ball = "x^2 + y^2 + z^2 = 1";
  const measured = surface(ball, { measure: true });
  // The measured distance holds at the test points and nowhere else.
  assert.match(inShort(measured), /^At most 0\.\d+ from the formula at the test points\. Parts can be missing only in and beside the cells with triangles\.$/);
  assert.ok(Number(/most (\S+)/.exec(inShort(measured))![1]) >= measured.facts.largestDeviation!);
  // Not only small parts: this holds for every text that does not rest on the search.
  assert.match(inShort(surface(ball)), /^Small parts can be missing, and large ones on which the sign does not change\.$/);
  assert.match(inShort(surface(ball.replace("1", "9"), { measure: true })), /^No part of the surface was found in the box\. Interval arithmetic excludes every cell\.$/);
  assert.equal(missing(surface(ball)), "Parts smaller than a cell of 0.087 can be missing, and larger ones on which the sign does not change.");
  assert.match(inShort(surface("(x^2 + y^2 + z^2 - 1)^2 (x^2 + y^2 + z^2 - 0.1) = 0", { measure: true })), /from the formula at the test points\. Parts of any size can be missing: [\d,]+ cells without triangles are not excluded\.$/);
  assert.match(inShort(surface("z = x y", { measure: true, cells: [30, 30, 2] })), /Whatever is narrower than a cell of 0\.087 can be missing\.$/);
  assert.match(inShort(surface("z = x/2 + y/4", { measure: true, cells: [30, 30, 2] })), /^At the test points the formula holds up to rounding errors\./);
});

test("far from the origin OBJ keeps every digit, and STL is refused silence", () => {
  const at = (x: number, half = 1.3): Box => ({ xMin: x - half, xMax: x + half, yMin: -half, yMax: half, zMin: -half, zMax: half });
  const far = surface("(x - 100000)^2 + y^2 + z^2 = 1", { box: at(1e5) });
  const mesh = meshOf(far);
  const lines = new TextDecoder().decode(obj(mesh, "Far")).split("\n");
  const corners = lines.filter((l) => l.startsWith("v ")).map((l) => l.split(" ").slice(1).map(Number) as unknown as Triple);
  assert.deepEqual(corners, mesh.corners);
  near(solidity(corners, mesh.triangles).volume, far.facts.volume!, 1e-4);
  assert.deepEqual([tooFarForStl(far), tooFarForStl(surface("x^2 + y^2 + z^2 = 1"))], [true, false]);
  const area = ({ corners: c, triangles: t }: Mesh) => {
    let sum = 0;
    for (let i = 0; i < t.length; i += 3) {
      const [a, b, d] = [c[t[i]], c[t[i + 1]], c[t[i + 2]]];
      const [p, q] = [b.map((v, k) => v - a[k]), d.map((v, k) => v - a[k])];
      sum += Math.hypot(p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]) / 2;
    }
    return sum;
  };
  assert.ok(Math.abs(area(readStl(stl(mesh, "Far"))) / far.facts.area - 1) > 3e-3, "the reason for the warning");
  near(area(readStl(stl(moved(mesh, middleOf(far.settings.box)), "Near"))), far.facts.area, 1e-5);
});

test("a long formula is divided before signs of the outermost sum, and between brackets", () => {
  const parts = (text: string) => {
    const call = readCall(text, "space");
    return partsOf((call.unpack(module.run(call.request).answer, run) as Formula).tree).map((nodes) => lineOf(["row", ...nodes]).trim());
  };
  assert.deepEqual(parts("x^4 + y^4 + z^4 - 5(x^2 + y^2 + z^2) + 11.8 = 0"), ["x\u2074", "+ y\u2074", "+ z\u2074", "\u2212 5(x\u00b2 + y\u00b2 + z\u00b2)", "+ 11.8", "= 0"].map((t) => t.replace("\u2212 ", "\u22125").replace("\u221255", "\u22125").replace(/^([+=]) /, "$1")));
  assert.deepEqual(parts("(x^2 + 1)^2 (y - 1) = 0").length, 3);
  assert.deepEqual(parts("z = -x + y").length, 2, "neither z = nor the sign of -x stands alone");
  assert.deepEqual(parts("y = 3 sin(x) cos(5x) - 1"), ["y = 3 sin(x)", "cos(5x)", "\u22121"], "and between two functions");
  assert.deepEqual(parts("y = 3 x sin(x + 1)"), ["y = 3x sin(x + 1)"], "a letter stays with its function");
  assert.deepEqual(parts("z = (x^2 + 3y^2) e^(1 - x^2 - y^2)").length, 2, "and before a power with a long exponent");
  assert.deepEqual(parts("z = (x + 3) e^x").length, 1);
});

test("a function stands apart from the factor beside it, also where a formula is divided", () => {
  const tree = (text: string) => {
    const call = readCall(text);
    return (call.unpack(module.run(call.request).answer, run) as Formula).tree;
  };
  /** The pieces with a bar at every thin space. */
  const spaces = (text: string) => partsOf(tree(text)).map((nodes) => [...nodes.keys(), nodes.length].map((i) => `${isApart(nodes, i) ? "|" : ""}${nodes[i] ? lineOf(nodes[i]) : ""}`).join("").trim());
  assert.deepEqual(spaces("y = a sin(3x) + 2 cos(x)"), ["y = a|sin(3x)", "+ 2|cos(x)"]);
  assert.deepEqual(spaces("y = sin(x) cos(x) x"), ["y = sin(x)|", "cos(x)|x"]);
  assert.deepEqual(spaces("y = a (x + 1)"), ["y = a(x + 1)"]);
  const high = (text: string) => isHigh(tree(`y = ${text}`));
  assert.deepEqual(["x^2 + y^2 - 9", "sin(3x)", "x/2", "sqrt(x)", "x^(1/2)", "e^(x^2)"].map(high), [false, false, true, true, true, true]);
});

test("the section has a colour that no surface has, and a figure is as high as its box needs", () => {
  let p: Project = { ...newProject([]), picture: "space" };
  p = addEquation(p, "x^2 + y^2 + z^2 = 4").project;
  p = changeSpace(p, { section: { normal: [0, 0, 1], offset: 0, hide: "above", hatch: true, colour: 2 } });
  assert.equal(sectionColour(p), 2);
  p = addEquation(p, "z = x").project;
  assert.deepEqual([p.equations.map((e) => e.colour), sectionColour(p)], [[1, 2], 3]);
  assert.equal(sectionColour(changeEquation(p, p.equations[1].id, { shown: false })), 2);

  const style = { size: { width: 325, height: 325 }, colours: palettes.standard.light, fontSize: 9, measure: (text: string) => 5 * text.length };
  const low = { ...p, space: { ...p.space, box: { ...cube(5), zMin: -1, zMax: 1 }, section: null } };
  const height = heightFor(low, [], style);
  assert.ok(height < 0.65 * 325 && height >= 0.4 * 325, String(height));
  const { lens } = surfacePicture(low, [], [], { ...style, size: { width: 325, height }, fit: "this view" });
  const ys = cornersOf(low.space.box).map((c) => lens.see(c)[1]);
  assert.ok(Math.min(...ys) > 5 && Math.min(...ys) < 20 && Math.max(...ys) > height - 45 && Math.max(...ys) < height - 5, `${ys} of ${height}`);
  // Enlarged, no number is left, and a bar gives a length instead.
  const words = (zoom: number) => surfacePicture({ ...p, space: { ...p.space, camera: { ...firstSpaceCamera, zoom } } }, [], [], style).front.flatMap((m) => (m.kind === "text" ? [m.text] : []));
  const bar = (zoom: number) => {
    const { front } = surfacePicture({ ...p, space: { ...p.space, camera: { ...firstSpaceCamera, zoom } } }, [], [], style);
    const at = front.findIndex((m) => m.kind === "path" && m.lines.length === 1 && m.lines[0].length === 8 && m.lines[0][1] === m.lines[0][7] && m.lines[0][1] === m.lines[0][3] - 6);
    const text = front[at + 1];
    return at < 0 || text?.kind !== "text" ? null : text.text;
  };
  assert.equal(bar(1), null);
  assert.match(bar(40) ?? "", /^0\.\d+$/);
  // Beside the handle stand the letters of a formula and the digits of the field in the list.
  const handle = words(1).slice(-2).join("");
  assert.equal(handle, "z = 0.00");
});

test("the picture of a projection is large enough in every number of dimensions", () => {
  for (const dimension of [4, 5, 7, 10]) {
    const shape = newShape("cross", dimension);
    const turns = planesOf(dimension).map(([from, to], i) => ({ from, to, angle: 20 + 13 * i }));
    const { body } = shapeResult(requestOf({ ...shape, turns }));
    const most = Math.max(...Array.from({ length: body.positions.length / 3 }, (_, i) => Math.hypot(...body.positions.subarray(3 * i, 3 * i + 3))));
    assert.ok(most <= reachOf(shape.size, shape.eye, dimension) * (1 + 1e-6), `${dimension}: ${most}`);
  }
});

test("lines and texts of a figure cannot leave their attributes", () => {
  const [text] = toSvg([{ kind: "text", at: [1, 2], text: `<b a="1">&`, size: 10, fill: "#000000" }]);
  assert.ok(text.includes("&lt;b a=&quot;1&quot;&gt;&amp;</text>"));
  const [path] = toSvg([{ kind: "path", lines: [[0, 0, 1.23456, 2]], stroke: "#000000", dotted: true }]);
  assert.match(path, /d="M0 0L1\.23 2" .*stroke-dasharray="1 2"/);
});

// Project ------------------------------------------------------------------------------------------

function spatial(): Project {
  let p: Project = { ...newProject(["y = x"], "Both"), picture: "space" };
  p = addEquation(p, "x^2 + y^2 + z^2 = a").project;
  p = addEquation(p, "", turned({ ...newShape("simplex", 6), slices: [0.1, -0.25, 1 / 3], chosen: [[1, 5], [0, 3]] }, [2, 4], 12.5)).project;
  p = changeEquation(p, p.equations[1].id, { look: { colouring: "height", opacity: 40, lines: "triangles", contourStep: 0.1 + 0.2, cells: 111 }, colour: 4 });
  return changeSpace(p, {
    box: { ...cube(1 / 3), zMax: 7 },
    autoZ: false,
    camera: { direction: 12.25, elevation: -3, zoom: 1.5, right: 0.1, down: -0.2, perspective: false },
    axes: "cross",
    scale: "fit",
    section: { normal: [1, -0.5, 0.1], offset: 0.2, hide: "below", hatch: false, colour: 5 },
  });
}
const versions = { application: "1.2.3", engine: "0.1.0" };
const bare = (p: Project) => ({ ...p, document: 0, camera: null, range: null, tilesOf: p.equations.findIndex((e) => e.id === p.tilesOf), equations: p.equations.map((e) => ({ ...e, id: 0 })) });

test("a project with space survives saving and opening; one without space keeps version 1", () => {
  const text = writeProject(spatial(), null, versions);
  assert.match(text, /^cartesian-project 2\n/);
  const { project, notes } = readProject(text);
  assert.deepEqual(notes, []);
  assert.deepEqual(bare(project), bare(spatial()));
  assert.equal(writeProject(project, null, versions), text);
  const plain = writeProject(newProject(["y = x"]), null, versions);
  assert.match(plain, /^cartesian-project 1\n/);
  assert.ok(!/space|place|picture/.test(plain));
  // Files of version 1 open in the plane as before.
  const old = readProject("cartesian-project 1\n[equation 1]\nformula = z = x y\n[parameter z]\nvalue = 2").project;
  assert.deepEqual([old.picture, old.equations[0].place, old.space], ["plane", "plane", firstSpace]);
});

test("wrong entries about space are named and left out", () => {
  const { project, notes } = readProject(
    ["cartesian-project 2", "[view]", "picture = hall", "[space]", "x = 2 to 1", "z = 0 to 1", "elevation = 91", "zoom = 0", "shift = 1", "axes = 3", "scale = none", "[section]", "normal = 0 0 0", "offset = nan", "hide = left", "colour = 9",
      "[equation 1]", "formula = z = x", "place = space", "opacity = 55", "lines = dashed", "cells = 7", "contour-step = -1", "[shape 2]", "kind = 24-cell", "dimension = 5", "turns = 1-2 30", "slices = 1 2", "eye = 0.5", "size = -3"].join("\n"),
  );
  assert.equal(notes.length, 9, notes.join("\n"));
  assert.match(notes.at(-1)!, /^\d+ more lines were skipped/);
  const [e, s] = project.equations;
  assert.deepEqual([project.picture, e.look.opacity, e.look.cells, project.space.camera, project.space.box.zMax], ["space", 100, null, firstSpaceCamera, 1]);
  assert.deepEqual([s.shape!.kind, s.shape!.dimension, s.shape!.turns, s.shape!.slices], ["24-cell", 4, [], [0]]);
  assert.ok(s.shape!.eye > s.shape!.size);
  assert.throws(() => readProject("cartesian-project 2\n[space]\nx = 0 to 1"), FileError);
});

test("damaged projects with space never crash the reader, and what is read can be written again", () => {
  const source = writeProject(spatial(), null, versions);
  let seed = 7;
  const random = (n: number) => ((seed = (seed * 1103515245 + 12345) % 2147483648), seed % n);
  const pieces = ["\n", " ", "=", "[", "]", "nan", "1e999", "-", "0", ",", "to", "[shape 3]", "[section]", "\u0000", "9".repeat(30)];
  for (let round = 0; round < 4000; round++) {
    let text = source;
    for (let i = 0; i <= random(4); i++) {
      const at = 20 + random(text.length - 20);
      text = text.slice(0, at) + pieces[random(pieces.length)] + text.slice(at + random(12));
    }
    try {
      const { project } = readProject(text);
      const { box: b, camera } = project.space;
      assert.ok(b.xMin < b.xMax && b.yMin < b.yMax && b.zMin < b.zMax && Math.abs(camera.elevation) <= 90 && camera.zoom > 0);
      for (const e of project.equations) {
        if (!e.shape) continue;
        assert.ok(e.place === "space" && e.shape.slices.length === e.shape.dimension - 3 && (e.shape.eye === 0 || e.shape.eye > e.shape.size));
      }
      readProject(writeProject(project, null, versions));
    } catch (error) {
      assert.ok(error instanceof FileError, String(error));
    }
  }
});

test("both pictures have lists of their own, and an equation can go to the other one", () => {
  let p = newProject(["y = x", "z = x"]);
  const [line, plane] = p.equations.map((e) => e.id);
  p = sendEquation(p, plane, "space")!;
  assert.deepEqual([p.picture, entriesOf(p, "plane").map((e) => e.id), entriesOf(p, "space").map((e) => [e.id, e.colour])], ["space", [line], [[plane, 1]]]);
  assert.equal(sendEquation(p, plane, "space"), null);
  for (let i = 0; i < 8; i++) p = addEquation(p, `z = ${i}`).project;
  assert.equal(entriesOf(p, "space").length, MOST_EQUATIONS);
  assert.equal(sendEquation(p, line, "space"), null, "space is full");
  assert.equal(p.tilesOf, "selected");
  const [, second] = entriesOf(p, "space");
  p = moveEquation(p, second.id, -1);
  assert.equal(entriesOf(p, "space")[0].id, second.id);
  // The equation of the plane that lies between them in the list stays where it is.
  assert.deepEqual(entriesOf(p, "plane").map((e) => e.id), [line]);
  const back = sendEquation(p, plane, "plane")!;
  assert.deepEqual(entriesOf(back, "plane").map((e) => e.id), [line, plane]);
});

test("the text at the handle of a section is inside the picture as a whole, or not there", () => {
  const measure = (text: string) => 6.5 * text.length;
  let [there, left] = [0, 0];
  for (const width of [390, 360, 250, 120]) {
    for (let direction = -180; direction < 180; direction += 15) {
      for (const offset of [0, 1.25, -2]) {
        const project = changeSpace({ ...newProject([]), picture: "space" }, { section: { normal: [-0.125, 0.333, -1.5], offset, hide: "above", hatch: true, colour: 2 }, camera: { ...firstSpaceCamera, direction } });
        const style = { size: { width, height: 300 }, colours: palettes.standard.light, fontSize: 13, measure };
        const { front } = surfacePicture(project, [], [], { ...style, margin: [0, 56, 0, 0] });
        const pieces = front.flatMap((m) => (m.kind === "text" ? [m] : []));
        const from = pieces.findIndex((m) => /\u22120\.125/.test(m.text));
        if (from < 0) {
          left++;
          continue;
        }
        there++;
        const own = pieces.slice(from, from + 7);
        assert.equal(own.map((m) => m.text).join("").split(" = ")[0], "\u22120.125x + 0.333y \u2212 1.5z");
        const last = own.at(-1)!;
        assert.ok(own[0].at[0] >= 0 && last.at[0] + measure(last.text) <= width && own.every((m) => m.at[1] > 8 && m.at[1] < 300), `${width}, ${direction}, ${offset}: ${own[0].at} to ${last.at}`);
      }
    }
  }
  assert.ok(there > 150 && left > 50, `${there} and ${left}`);
});

test("names of axes are the mathematical letters on a canvas, and plain letters in a file", () => {
  assert.equal(italics("z = 1.50, h, A"), "\u{1d467} = 1.50, \u210e, \u{1d434}");
  const written = toSvg([{ kind: "text", at: [1, 2], text: "x", size: 14, fill: "#000000", font: "name" }])[0];
  assert.match(written, /font-family="'STIX Two Text', 'STIX Two Math', serif" font-style="italic".*>x<\/text>$/);
});
