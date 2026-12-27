// Unit tests of the numerical parts of app.js.  Run: node --test studio/tests/test_app.cjs
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const app = require("../app.js");

// Exact rational arithmetic on doubles: value = num / 2^shift with BigInt numerator.
const SHIFT = 1100n;
function toFixedPoint(v) {
  const buf = new DataView(new ArrayBuffer(8));
  buf.setFloat64(0, v);
  const bits = buf.getBigUint64(0);
  const exp = (bits >> 52n) & 0x7ffn;
  const frac = bits & 0xfffffffffffffn;
  const mant = exp === 0n ? frac : frac | (1n << 52n);
  const scaled = mant << (SHIFT - 1075n + (exp === 0n ? 1n : exp));
  return bits >> 63n ? -scaled : scaled;
}
const product = (a, b) => toFixedPoint(a) * toFixedPoint(b); // scale 2^(2*SHIFT)
// 50 decimals of pi, truncated and incremented: PI_DOWN < pi < PI_UP.
const PI_DIGITS = 314159265358979323846264338327950288419716939937510n;
const PI_DOWN = (PI_DIGITS << (2n * SHIFT)) / 10n ** 50n;
const PI_UP = ((PI_DIGITS + 1n) << (2n * SHIFT)) / 10n ** 50n + 1n;

function lcg(seed) {
  let s = seed;
  return () => (s = (s * 48271) % 2147483647) / 2147483647;
}

test("a tile crossed by x*y = pi is never excluded for sin(x*y) = 0", () => {
  const F = app.INTERVAL_PRESETS["sin-xy"].evalInterval;
  // Audit case: plain double arithmetic gave a lower bound of 1.2e-16 > 0 here.
  const audit = F([1.5001380514788434, 1.5101380514788434], [2.070334741921975, 2.0803347419219747]);
  assert.ok(audit[0] <= 0 && audit[1] >= 0, String(audit));

  const rnd = lcg(11);
  let crossed = 0;
  for (let i = 0; i < 40000; i++) {
    const x1 = 0.5 + 4 * rnd();
    const y1 = (Math.PI / x1) * (1 + (Math.floor(rnd() * 7) - 3) * 2 ** -53);
    const [x0, y0] = [x1 - 0.01, y1 - 0.01];
    if (product(x1, y1) >= PI_UP && product(x0, y0) <= PI_DOWN) {
      crossed += 1;
      const [lo, hi] = F([x0, x1], [y0, y1]);
      assert.ok(lo <= 0 && hi >= 0, `${x1}, ${y1}: [${lo}, ${hi}]`);
    }
  }
  assert.ok(crossed > 5000, `only ${crossed} relevant tiles`);
});

test("interval operations contain the exact results", () => {
  const rnd = lcg(5);
  const pick = () => (rnd() - 0.5) * 10 ** Math.floor(rnd() * 12 - 6);
  const leq = (a, b) => toFixedPoint(a) <= b;
  for (let i = 0; i < 20000; i++) {
    const [a, b] = [pick(), pick()];
    const sum = toFixedPoint(a) + toFixedPoint(b);
    const [s0, s1] = app.IA.add([a, a], [b, b]);
    assert.ok(leq(s0, sum) && sum <= toFixedPoint(s1));
    const diff = toFixedPoint(a) - toFixedPoint(b);
    const [d0, d1] = app.IA.sub([a, a], [b, b]);
    assert.ok(leq(d0, diff) && diff <= toFixedPoint(d1));
    const prod = product(a, b);
    const [p0, p1] = app.IA.mul([a, a], [b, b]);
    assert.ok(toFixedPoint(p0) << SHIFT <= prod && prod <= toFixedPoint(p1) << SHIFT);
    const square = product(a, a);
    const [q0, q1] = app.IA.sq([a, a]);
    assert.ok(toFixedPoint(q0) << SHIFT <= square && square <= toFixedPoint(q1) << SHIFT);
  }
  assert.deepEqual(app.IA.sq([-1, 2])[0], 0);
});

test("sin and cos enclosures contain dense samples and reach the extrema", () => {
  const rnd = lcg(9);
  for (const [iv, fn] of [[app.IA.sin, Math.sin], [app.IA.cos, Math.cos]]) {
    for (let i = 0; i < 4000; i++) {
      const a = (rnd() - 0.5) * 60;
      const b = a + rnd() * 7;
      const [lo, hi] = iv([a, b]);
      for (let k = 0; k <= 40; k++) {
        const v = fn(Math.min(b, a + ((b - a) * k) / 40));
        assert.ok(lo <= v && v <= hi, `[${a}, ${b}]`);
      }
      assert.ok(lo >= -1 && hi <= 1);
    }
  }
  assert.equal(app.IA.sin([1.5, 1.6])[1], 1);
  assert.ok(app.IA.sin([1.5, 1.57])[1] < 1);
  assert.equal(app.IA.cos([-0.1, 0.1])[1], 1);
  assert.ok(app.IA.sin([0, 1])[1] < 0.8415, "enclosure must not be vacuous");
});

function section(kind, xy, xw, zw, w0) {
  const poly = app.buildPolytope4D(kind);
  return app.slicePolytope4D(poly, poly.verts.map((v) => app.rotateSO4(v, xy, xw, zw)), w0);
}

test("polytopes have the f-vectors of the 8-cell and 16-cell", () => {
  const f = (k) => {
    const p = app.buildPolytope4D(k);
    return [p.verts.length, p.edges.length, p.faces.length, p.cells.length];
  };
  assert.deepEqual(f("tesseract"), [16, 32, 24, 8]);
  assert.deepEqual(f("16cell"), [8, 24, 32, 16]);
});

test("known sections", () => {
  const counts = (s) => [s.sliceVerts.length, s.sliceEdges.length, s.faceCount, s.chi];
  assert.deepEqual(counts(section("tesseract", 0, 0, 0, 0)), [8, 12, 6, 2]); // cube
  assert.deepEqual(counts(section("tesseract", 0, 0, 0, 1)), [8, 12, 6, 2]); // facet in the hyperplane
  assert.deepEqual(counts(section("16cell", 0, 0, 0, 0)), [6, 12, 8, 2]); // octahedron through 6 vertices
  assert.deepEqual(counts(section("tesseract", 0, 0, 0, 1.2)), [0, 0, 0, 0]); // no intersection
  // Tangent along a 2-face: the section is a square (a disk), so V - E + F = 1.  The page used to print 2.
  const tangent = section("tesseract", 0, Math.PI / 4, 0, Math.SQRT2);
  assert.deepEqual(counts(tangent), [4, 4, 1, 1]);
  assert.equal(tangent.solid, false);
});

test("counted V, E and F describe a closed convex polyhedron at every slider setting tried", () => {
  const rnd = lcg(3);
  const step = (lo, hi) => Number((lo + 0.05 * Math.floor(rnd() * Math.round((hi - lo) / 0.05 + 1))).toFixed(2));
  const settings = [["tesseract", 1.46, -2.94, -1.94, 1.35]]; // merged vertices broke the topology here
  for (let i = 0; i < 20000; i++) {
    settings.push([i % 2 ? "tesseract" : "16cell", step(-3.14, 3.14), step(-3.14, 3.14), step(-3.14, 3.14), step(-1.4, 1.4)]);
  }
  let solids = 0;
  for (const s of settings) {
    const out = section(...s);
    if (!out.solid) continue;
    solids += 1;
    assert.equal(out.chi, 2, String(s));
    const degree = new Array(out.sliceVerts.length).fill(0);
    for (const e of out.sliceEdges) {
      assert.equal(e.length, 2, String(s));
      assert.notEqual(e[0], e[1], String(s));
      for (const v of e) degree[v] += 1;
    }
    assert.ok(degree.every((d) => d >= 3), String(s));
    assert.equal(new Set(out.sliceEdges.map((e) => [...e].sort().join())).size, out.sliceEdges.length, String(s));
  }
  assert.ok(solids > 15000);
});

test("constants use the token convention of CartesianMathTokenizer", () => {
  assert.equal(app.toImplicateNumTokens(2), "INT:2");
  assert.equal(app.toImplicateNumTokens(0), "INT:0");
  assert.equal(app.toImplicateNumTokens(-0), "INT:0");
  assert.equal(app.toImplicateNumTokens(2.005), "F:+ MH:20 ML:05 E:+0"); // used to be INT:2
  assert.equal(app.toImplicateNumTokens(-0.25), "F:- MH:25 ML:00 E:-1");
  assert.equal(app.toImplicateNumTokens(9.9996), "F:+ MH:10 ML:00 E:+1"); // used to be 9.999
  assert.equal(app.toImplicateNumTokens(1e-12), "INT:0");
  assert.equal(app.toImplicateNumTokens(17), "F:+ MH:17 ML:00 E:+1");
});

test("a photon near the critical impact parameter is not called escaped before it has left", () => {
  assert.equal(app.traceKerrNullRay(4.5).captured, true);
  const far = app.traceKerrNullRay(8);
  assert.ok(far.escaped && !far.captured);
  assert.equal(app.traceKerrNullRay(5.2).escaped, true);
  const near = app.traceKerrNullRay(5.196); // below b_crit = 5.19615...
  assert.equal(near.escaped, false);
});

test("the sketch raster follows the pixel convention of the training data", () => {
  // Training rasters: pixel centres at -4 + (c + 1/2)/8, first row at the top, 255 exp(-(d / 1.15 px)^2).
  const f = (x) => 0.5 * x + 0.3;
  const raster = app.rasterizePolyline64([[-4, f(-4)], [0, f(0)], [4, f(4)]]);
  assert.equal(raster.length, 64 * 64);
  let bright = 0;
  for (let r = 0; r < 64; r++) {
    for (let c = 1; c < 63; c++) {
      const [x, y] = [-4 + (c + 0.5) / 8, 4 - (r + 0.5) / 8];
      const d = Math.abs(y - f(x)) / Math.sqrt(1.25); // perpendicular distance
      const want = Math.round(255 * Math.exp(-((d / (1.15 / 8)) ** 2)));
      if (want > 200) bright += 1;
      assert.ok(Math.abs(raster[64 * r + c] - want) <= 1, `row ${r}, column ${c}: ${raster[64 * r + c]}, expected ${want}`);
    }
  }
  assert.ok(bright > 60);
  assert.ok(app.rasterizePolyline64([]).every((v) => v === 0));
});

test("zeros and poles of the complex presets are counted once, at every zoom and aspect ratio", () => {
  const roots = (n, first) => Array.from({ length: n }, (_, k) => [Math.cos((first + 2 * k) * Math.PI / n), Math.sin((first + 2 * k) * Math.PI / n)]);
  const known = {
    "z3-minus-1": { zeros: roots(3, 0), poles: [] },
    mobius: { zeros: [[1, 0]], poles: [[-1, 0]] },
    "sin-z": { zeros: Array.from({ length: 21 }, (_, k) => [(k - 10) * Math.PI, 0]), poles: [] },
    "z4-plus-1": { zeros: roots(4, 1), poles: [] },
  };
  assert.deepEqual(Object.keys(app.COMPLEX_PRESETS).sort(), Object.keys(known).sort());
  for (const [key, truth] of Object.entries(known)) {
    for (let halfY = 1.5; halfY <= 6; halfY += 0.25) {
      for (const aspect of [0.7, 1, 1056 / 540, 2.3]) {
        const halfX = halfY * aspect;
        const box = { xMin: -halfX, xMax: halfX, yMin: -halfY, yMax: halfY };
        const cell = Math.max(2 * halfX, 2 * halfY) / 96;
        const found = app.locateZerosAndPoles(app.COMPLEX_PRESETS[key].evalC, box, 96);
        for (const kind of ["zeros", "poles"]) {
          const inside = truth[kind].filter(([x, y]) => Math.abs(x) < halfX - 2 * cell && Math.abs(y) < halfY - 2 * cell);
          const where = `${key} ${kind}, half-height ${halfY}, aspect ${aspect}`;
          const near = found[kind].filter((p) => Math.abs(p.re) < halfX - 2 * cell);
          assert.equal(near.length, inside.length, where);
          for (const [x, y] of inside) assert.ok(near.some((p) => Math.hypot(p.re - x, p.im - y) < 1.5 * cell), where);
        }
        assert.equal(found.totalWinding, found.zeros.length - found.poles.length);
      }
    }
  }
});

test("a zero on an edge or a node of the grid is counted once", () => {
  // The shift of the grid is undone by the choice of the box, so that lines pass through the zero.
  const n = 8, h = 0.25;
  for (const [ox, oy] of [[3, 3], [3, 3.5], [3.5, 3], [3.5, 3.5]]) {
    const box = { xMin: -(ox + 0.137) * h, yMin: -(oy + 0.137) * h };
    box.xMax = box.xMin + n * h;
    box.yMax = box.yMin + n * h;
    const zero = app.locateZerosAndPoles((x, y) => [x, y], box, n);
    assert.equal(zero.totalWinding, 1, `${ox} ${oy}`);
    assert.equal(zero.zeros.length - zero.poles.length, 1);
    const pole = app.locateZerosAndPoles((x, y) => [x, -y], box, n);
    assert.equal(pole.totalWinding, -1, `${ox} ${oy}`);
  }
});
