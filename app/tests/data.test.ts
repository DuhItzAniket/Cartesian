// The picture of data: what it shows of the plane, its list of marks, and its files.
import assert from "node:assert/strict";
import test from "node:test";
import { extentOf, newData, type Data } from "../src/data/data.ts";
import { boyle } from "../src/data/examples.ts";
import { chartSvg, tableCsv } from "../src/data/figure.ts";
import { between, panned, pointAt, viewOn, zoomed } from "../src/data/frame.ts";
import { marksOf, roomFor, roundUp, stripIn, viewOfPoints, type Chart, type Mark } from "../src/data/marks.ts";
import { readTable } from "../src/data/table.ts";
import { pointsBelow } from "../src/data/underlay.ts";
import { figureSvg } from "../src/plot/figure.ts";
import { mark, Occupancy } from "../src/plot/raster.ts";
import { palettes } from "../src/appearance/palettes.ts";
import type { Law } from "../src/engine/types.ts";
import { wasmEngine } from "./helpers.ts";

const size = { width: 800, height: 400 };
const near = (a: number, b: number, by = 1e-9) => assert.ok(Math.abs(a - b) <= by * Math.max(1, Math.abs(b)), `${a}, ${b}`);

test("each axis of the data has a scale of its own, with room for the numbers", () => {
  const view = viewOn({ xMin: 12, xMax: 48, yMin: 1e5, yMax: 3e5 }, size, { left: 60, right: 20, top: 30, bottom: 40 });
  const at = (x: number, y: number) => [((x - view.xMin) / (view.xMax - view.xMin)) * 800, ((view.yMax - y) / (view.yMax - view.yMin)) * 400];
  [[12, 1e5, 60, 360], [48, 3e5, 780, 30]].forEach(([x, y, px, py]) => (near(at(x, y)[0], px), near(at(x, y)[1], py)));
  // A single value has a place as well, and so has one that differs in its last digits only.
  for (const [lo, hi] of [[5, 5], [0, 0], [-3, -3], [1e9, 1e9 + 1e-3]]) {
    const { xMin, xMax } = viewOn({ xMin: lo, xMax: hi, yMin: 0, yMax: 1 }, size, { left: 60, right: 20, top: 30, bottom: 40 });
    assert.ok(xMin < lo && xMax > hi && xMax - xMin > 1e-9 * Math.abs(lo));
  }
  // In a tiny picture the room gives way, and not the data.
  const tiny = viewOn({ xMin: 0, xMax: 1, yMin: 0, yMax: 1 }, { width: 40, height: 40 }, { left: 60, right: 20, top: 30, bottom: 40 });
  near(tiny.xMax - tiny.xMin, 2);

  const zoom = zoomed(view, size, 3, 200, 100);
  pointAt(zoom, size, 200, 100).forEach((v, i) => near(v, pointAt(view, size, 200, 100)[i]));
  near((view.xMax - view.xMin) / (zoom.xMax - zoom.xMin), 3);
  near((view.yMax - view.yMin) / (zoom.yMax - zoom.yMin), 3);
  pointAt(panned(view, size, 30, -20), size, 130, 80).forEach((v, i) => near(v, pointAt(view, size, 100, 100)[i]));
  const part = between(view, size, 500, 300, 100, 50);
  assert.deepEqual([...pointAt(view, size, 100, 50), ...pointAt(view, size, 500, 300)], [part.xMin, part.yMax, part.xMax, part.yMin]);
  // The engine could not plot finer than its numbers, so the view stays.
  let deep = view;
  for (let i = 0; i < 200; i++) deep = zoomed(deep, size, 2);
  assert.ok(deep.xMax - deep.xMin > 1e-9 * 30);
  assert.equal(zoomed(deep, size, 2), deep);
});

const measure = (text: string, fontSize: number) => 0.5 * fontSize * text.length;
const chart = (data: Data, more: Partial<Chart> = {}): Chart => ({
  size, view: viewOn(extentOf(data), size, roomFor(13)), strip: 0, columns: data.columns, names: [data.labels[0], data.labels[1]], residuals: null, suspect: null, picked: null, grid: false, numbers: true, fontSize: 13, curve: null, ...more,
});
type Of<K> = Extract<Mark, { kind: K }>;
const only = <K extends Mark["kind"]>(marks: readonly Mark[], kind: K) => marks.filter((m): m is Of<K> => m.kind === kind);

test("points, uncertainties, and numbers that nothing covers", () => {
  const { picture, points, strip } = marksOf(chart(boyle), measure);
  assert.deepEqual(strip, []);
  // Over the curve, which would look as if it went through every ring.
  const rings = only(points, "ring");
  assert.equal(only(picture, "ring").length, 0);
  assert.equal(rings.length, 25);
  const texts = only(picture, "text");
  assert.ok(["x", "y", "(volume)", "pressure (inHg)", "20", "100"].every((t) => texts.some((m) => m.text === t)), texts.map((m) => m.text).join());
  const boxes = texts.map((m) => ({ l: m.x, r: m.x + measure(m.text, m.size), t: m.y - 0.5 * m.size, b: m.y + 0.5 * m.size }));
  for (const [i, a] of boxes.entries()) {
    assert.ok(a.l >= 0 && a.r <= 800 && a.t >= 0 && a.b <= 400);
    for (const b of boxes.slice(i + 1)) assert.ok(a.r <= b.l || b.r <= a.l || a.b <= b.t || b.b <= a.t, "two texts lie on each other");
    for (const { x, y } of rings) assert.ok(x + 3.5 < a.l || x - 3.5 > a.r || y + 3.5 < a.t || y - 3.5 > a.b, "a text lies on a point");
  }
  // Where a curve runs along a border there is no number either; they stand beside it, one below the other.
  const beside = only(marksOf(chart(boyle), measure, (l, _, r) => l > 30 || r < 20).picture, "text").filter((m) => /^\d+$/.test(m.text) && m.y < 360);
  assert.ok(beside.length >= 3 && beside.every((m) => m.x === beside[0].x && m.x > 30), beside.map((m) => m.x).join());
  // Two neighbours that give way to each other do not meet.
  const wide = (text: string, fontSize: number) => 1.4 * fontSize * text.length;
  const places = only(marksOf(chart(boyle), wide).picture, "text").filter((m) => /^\d+$/.test(m.text) && m.y > 360);
  const ticks = only(marksOf(chart(boyle), wide).picture, "line").filter((m) => m.x1 === m.x2 && m.y2 === 400).map((m) => m.x1);
  assert.ok(places.length >= 3);
  const moved = only(marksOf(chart(boyle), wide, (l, t, r) => t < 360 || !ticks.slice(0, 2).some((x) => l < x && r > x)).picture, "text").filter((m) => /^\d+$/.test(m.text) && m.y > 340);
  const spans = moved.map((m) => [m.x, m.x + wide(m.text, m.size)]).sort((a, b) => a[0] - b[0]);
  assert.ok(spans.length >= 2 && spans.every(([l], i) => i === 0 || l > spans[i - 1][1]), JSON.stringify(spans));

  const weighted = newData([[1, 2, 3], [5, 6, 7], [0.5, 0.25, 1]]);
  const bars = (data: Data) => only(marksOf(chart(data, { numbers: false }), measure).points, "line");
  assert.deepEqual(bars(newData(weighted.columns.slice(0, 2))), []);
  const [first] = bars(weighted);
  const { yMin, yMax } = chart(weighted).view;
  near(Math.abs(first.y2 - first.y1), (1 / (yMax - yMin)) * 400);
  // Many points are dots, and a crowd of bars would hide them.
  const many = Array.from({ length: 2001 }, (_, i) => i);
  const crowd = marksOf(chart(newData([many, many, many.map(() => 50)]), { numbers: false }), measure).picture;
  assert.ok(crowd.length > 2000 && only(crowd, "ring").every((m) => m.r < 2) && !only(crowd, "line").some((m) => m.x1 === m.x2 && m.x1 !== only(crowd, "line")[0].x1));
});

test("the points in the plane lie below every curve, and no number of an axis lies on one", async () => {
  const engine = wasmEngine();
  const view = { xMin: 0, xMax: 60, yMin: 0, yMax: 30 };
  const near = { ...boyle, columns: [[10, 20, 40], [1, 15, 29]] };
  const below = pointsBelow(near, 13);
  assert.equal(below.places(view, size).length, 3);
  const figure = {
    view, size, tiles: null, grid: false, numbers: true, tagged: false, colours: palettes.standard.light, fontSize: 13, title: "", caption: "",
    curves: [{ number: 1, colour: 1, width: 2, stale: false, result: await engine.plot({ equation: "y = x/2", view, depth: 8, tiles: false }) }],
  };
  const plain = (text: string) => measure(text, 13);
  const svg = figureSvg({ ...figure, below }, plain);
  assert.equal(svg.match(/<circle/g)!.length, 3);
  assert.ok(svg.lastIndexOf("<circle") < svg.indexOf(`fill="${palettes.standard.light.curve1}"`), "the curve comes after the points and covers them");
  // The point (10, 1) lies where a number of the lower axis stands without it.
  for (const { left, top, width, height } of below.places(view, size)) {
    for (const [, x, y, text] of svg.matchAll(/<text x="([\d.]+)" y="([\d.]+)" text-anchor="middle">([^<]*)</g)) {
      const [l, r, t, b] = [Number(x) - plain(text) / 2, Number(x) + plain(text) / 2, Number(y) - 11, Number(y)];
      assert.ok(r <= left || l >= left + width || b <= top || t >= top + height, `${text} lies on a point`);
    }
  }
  engine.dispose();
});

test("names of columns are no factors, and the upright axis keeps its numbers beside x = 0", async () => {
  const names = (labels: string[]) => only(marksOf(chart(newData(boyle.columns, "", labels)), measure).picture, "text").filter((m) => !/^\d+$/.test(m.text)).map((m) => m.text);
  assert.deepEqual(names(["x", "y"]), ["x", "y"]);
  assert.deepEqual(names(["t", "T"]), ["x", "(t)", "y", "(T)"]);
  assert.deepEqual(names(["V (ml)", "P"]), ["x", ",", "V (ml)", "y", "(P)"]);

  // 40/x from 1 to 20: x = 0 and the pole of the law lie shortly before the points.
  const x = Array.from({ length: 20 }, (_, i) => i + 1);
  const data = newData([x, x.map((v) => 40 / v)]);
  const engine = wasmEngine();
  for (let width = 420; width <= 1120; width += 50) {
    const of = { width, height: 560 };
    const view = viewOfPoints(extentOf(data), of, 13);
    const zero = (-view.xMin / (view.xMax - view.xMin)) * width;
    const mask = new Uint8Array(width * 560);
    mark(mask, of, await engine.plot({ equation: "y = 40/x", view, depth: 10, tiles: false }), view, 1);
    const occupancy = new Occupancy(mask, of, 1);
    for (const live of ["rest", undefined] as const) {
      const texts = only(marksOf(chart(data, { size: of, view, live }), measure, occupancy.free.bind(occupancy)).picture, "text").filter((m) => /^\d+$/.test(m.text) && m.y < 520);
      assert.ok(texts.filter((m) => m.y < 280).length >= 2, `${width}, ${live}: ${texts.map((m) => `${m.text} at ${m.y}`)}`);
      for (const m of texts) assert.ok(m.x > zero + 4 || m.x + measure(m.text, m.size) < zero - 4, `${m.text} on the axis at ${width}`);
    }
  }
  engine.dispose();
});

test("the strip shows the deviations of the engine, and the sign of a point is a second ring", () => {
  const residuals = boyle.columns[0].map((_, i) => (i === 3 ? -0.7 : 0.1));
  const { points, strip } = marksOf(chart(boyle, { strip: 100, residuals, suspect: 3, picked: 5 }), measure);
  const rings = only(points, "ring");
  assert.deepEqual([rings.length, rings.filter((m) => m.colour === "bad").length, rings.filter((m) => m.fill === "ink").length], [26, 1, 1]);
  const dots = only(strip, "ring").filter((m) => m.fill !== null);
  assert.equal(dots.length, 25);
  const reach = 50 - 0.6 * 13;
  near(dots[3].y, 50 + 0.7 * reach);
  near(dots[0].y, 50 - 0.1 * reach);
  dots.forEach((m, i) => near(m.x, rings[i].x));
  assert.deepEqual(only(strip, "text").map((m) => m.text), ["1", "\u22121", "y \u2212 f"]);
  const weighted = marksOf(chart(newData([...boyle.columns, boyle.columns[0].map(() => 1)]), { strip: 100, residuals }), measure);
  assert.ok(only(weighted.strip, "text").some((m) => m.text === "(y \u2212 f)/\u03c3"));
  // No scale is made up if there is no deviation at all.
  assert.deepEqual(only(marksOf(chart(boyle, { strip: 100, residuals: residuals.map(() => 0) }), measure).strip, "text").map((m) => m.text), ["y \u2212 f"]);
  // The name of the strip lies on no point: here the first deviation is the largest, and then all places but one are taken.
  const named = (residuals: number[], data = boyle, more: Partial<Chart> = {}) => only(marksOf(chart(data, { strip: 100, residuals, ...more }), measure).strip, "text").find((m) => m.math);
  const close = { ...chart(boyle).view, xMin: 11 };
  const px = (x: number) => ((x - close.xMin) / (close.xMax - close.xMin)) * size.width;
  for (const first of [-0.9, 0.9]) {
    const ends = boyle.columns[0].map((x) => (x <= 13 ? first : 0.01 * first));
    const name = named(ends, boyle, { view: close })!;
    // Each of the two long stems lies beside the name or on the other side of the line.
    for (const x of [12, 13].map(px)) assert.ok(x < name.x - 4 || x > name.x + measure(name.text, name.size) + 4 || (name.y - 50) * first > 0, `${first}: the name at ${name.x}, ${name.y}, a point at ${x}`);
  }
  const many = Array.from({ length: 60 }, (_, i) => 11.2 + i * 0.63);
  const crowded = newData([many, many.map(() => 60)]);
  const full = named(many.map((_, i) => (i % 2 ? 0.95 : -0.95)), crowded, { view: close });
  assert.equal(full, undefined, "without a free place it is left out");
  assert.deepEqual([0.7, 1, 0.21, 30, 1e-9].map(roundUp), [1, 1, 0.5, 50, 1e-9]);
  assert.deepEqual([150, 300, 900].map(stripIn), [0, 60, 120]);
});

test("the table as a file can be read again, and the figure is a drawing with the same marks", async () => {
  const engine = wasmEngine();
  const columns = [...boyle.columns.map((c) => c.slice(0, 8)), boyle.columns[0].slice(0, 8).map((_, i) => 0.1 + i / 30)];
  const data = newData(columns, "Air; #2", ['V, "ml"', "P #1", ""]);
  const result = await engine.laws({ columns });
  assert.ok(result.outcome === "law");
  const law: Law = result.laws[0];
  const text = tableCsv(data, law, data.name);
  const again = readTable(text);
  assert.deepEqual(again.columns, [...columns, law.residuals]);
  assert.deepEqual(again.labels, ['V, "ml"', "P  1", "\u03c3", "(y - f)/\u03c3"]);
  assert.deepEqual(readTable(tableCsv(data, null, "")).columns, columns);

  const view = viewOn(extentOf(data), size, roomFor(13));
  const curve = { result: await engine.plot({ equation: law.equation, view, depth: 9, tiles: false }), colour: 2, width: 2, former: false, from: 34, to: 48 };
  const figure = chart(data, { view, curve, strip: 60, residuals: law.residuals });
  const svg = chartSvg(figure, palettes.standard.light, measure, { title: 'A < B & "C"', caption: "c" });
  assert.match(svg, /<title>A &lt; B &amp; &quot;C&quot;<\/title>/);
  assert.match(svg, /viewBox="0 0 800 460"/);
  assert.equal(svg.match(/<circle/g)!.length, 16);
  assert.equal(svg.match(/<use href="#curve"\/>/g)!.length, 3);
  assert.equal(svg.match(/opacity="0\.4"/g)!.length, 2);
  // A law that does not describe the data is never a line.
  const former = chartSvg({ ...figure, curve: { ...curve, former: true } }, palettes.standard.light, measure, { title: "", caption: "" });
  assert.ok(!former.includes('id="curve"') && former.match(/r="1\.15"/g)!.length > 30);
  engine.dispose();
});
