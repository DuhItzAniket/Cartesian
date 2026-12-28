// Both implementations of `Engine` against the same expectations, and the limits.
import assert from "node:assert/strict";
import test from "node:test";
import { NativeEngine, type Invoke } from "../src/engine/native-engine.ts";
import { PlotError, type Engine, type ErrorKind, type PlotRequest } from "../src/engine/types.ts";
import { WasmEngine, type WorkerLike } from "../src/engine/wasm-engine.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import type { FromWorker, ToWorker } from "../src/engine/wasm-worker.ts";
import { ask, plotDirectly, wasmModule } from "./helpers.ts";

/** A worker in the same thread. It answers when `release` is called, or at once. */
class FakeWorker implements WorkerLike {
  static all: FakeWorker[] = [];
  onmessage: Worker["onmessage"] = null;
  onerror: Worker["onerror"] = null;
  terminated = false;
  readonly received: number[] = [];
  readonly #hold: boolean;
  #pending: (() => void)[] = [];
  #module: WasmModule | null = null;

  constructor(hold: boolean) {
    this.#hold = hold;
    FakeWorker.all.push(this);
  }

  postMessage(message: ToWorker): void {
    if ("module" in message) {
      this.#module = new WasmModule(message.module);
      return;
    }
    this.received.push(message.id);
    const reply = () => {
      if (this.terminated) return;
      const module = this.#module!;
      const { answer, milliseconds } = module.run(message.request);
      const data: FromWorker = { id: message.id, answer, milliseconds, version: module.version };
      this.onmessage?.call(this as unknown as Worker, { data } as MessageEvent);
    };
    if (this.#hold) this.#pending.push(reply);
    else queueMicrotask(reply);
  }

  release(): void {
    for (const reply of this.#pending.splice(0)) reply();
  }

  terminate(): void {
    this.terminated = true;
  }
}

function wasmEngine(hold = false, plotters = 1) {
  FakeWorker.all = [];
  return new WasmEngine(async () => wasmModule, () => new FakeWorker(hold), plotters);
}

/** Answers like src-tauri/src/engine.rs, with the WebAssembly module in place of the native code. */
function fakeInvoke(form: (bytes: Uint8Array) => unknown = (bytes) => bytes.buffer) {
  const calls: { command: string; args: Record<string, unknown> }[] = [];
  const module = new WasmModule(wasmModule);
  const invoke: Invoke = async (command, args) => {
    calls.push({ command, args });
    if (command === "cancel") return null;
    const { answer } = module.run(Uint8Array.from(args.request as number[]));
    const bytes = new Uint8Array(12 + 5 + answer.length);
    const data = new DataView(bytes.buffer);
    data.setFloat64(0, 1.5, true);
    data.setUint32(8, 5, true);
    bytes.set(new TextEncoder().encode(module.version), 12);
    bytes.set(answer, 17);
    return form(bytes);
  };
  return { calls, invoke };
}

const settled = () => new Promise((resolve) => setTimeout(resolve, 0));
const kind = (expected: ErrorKind) => (error: unknown) => error instanceof PlotError && error.kind === expected;

const engines: [string, () => Engine][] = [
  ["WebAssembly", () => wasmEngine()],
  ["native, answer as a buffer", () => new NativeEngine(fakeInvoke().invoke)],
  ["native, answer as numbers", () => new NativeEngine(fakeInvoke((bytes) => [...bytes]).invoke)],
];

for (const [name, create] of engines) {
  test(`${name}: a result carries method, settings, version and kind of evidence`, async () => {
    const engine = create();
    const request = ask("sin(x*y) = 0", { fingerprint: true });
    const result = await engine.plot(request);
    assert.equal(result.evidence, "Enclosed");
    assert.equal(result.method, "ordinate::certified_plot_2d");
    assert.equal(result.settings, request);
    assert.match(result.engineVersion, /^\d+\.\d+\.\d+$/);
    assert.equal(result.place, engine.place);
    assert.ok(result.engineMilliseconds > 0);
    assert.ok(result.usesLibraryFunctions);
    assert.match(result.fingerprint!, /^[0-9a-f]{16}$/);
    assert.ok(result.cells instanceof Uint16Array);
    assert.equal(result.cells.length, 2 * result.markedCells);
    assert.equal(result.markedShare, result.markedCells / 64 ** 2);
    assert.ok(result.cells.every((index) => index < 64));
    engine.dispose();
  });

  test(`${name}: refusals are typed and say where`, async () => {
    const engine = create();
    await assert.rejects(engine.plot(ask("")), kind("empty"));
    await assert.rejects(engine.plot(ask("x + ")), kind("syntax"));
    await assert.rejects(engine.plot(ask("x = y", { depth: 12 })), kind("depth"));
    await assert.rejects(engine.plot(ask("x+".repeat(600))), kind("too-long"));
    await assert.rejects(engine.plot(ask("(".repeat(400) + "x" + ")".repeat(400))), kind("syntax"));
    await assert.rejects(engine.plot(ask("y = a x")), kind("parameter"));
    const error = await engine.plot(ask("x + ? = y")).catch((e: PlotError) => e);
    assert.ok(error instanceof PlotError);
    assert.deepEqual([error.kind, error.position], ["syntax", 4]);
    // The engine is still usable.
    assert.equal((await engine.plot(ask("x^2 = -1"))).markedCells, 0);
    engine.dispose();
  });

  test(`${name}: formulas are read, with proposals if that fails`, async () => {
    const engine = create();
    const formula = await engine.read("y = 2x sin(ax)/3");
    assert.ok(formula.ok);
    assert.deepEqual([formula.text, formula.parameters, formula.library], ["y = 2*x*sin(a*x)/3", ["a"], ["sin"]]);
    assert.deepEqual(formula.tree.slice(0, 3), ["row", ["name", "y", null], ["sign", "="]]);
    const problem = await engine.read("(x^2 + y^2 - 9^2 = 0");
    assert.ok(!problem.ok);
    assert.deepEqual([problem.kind, problem.opening, problem.position], ["syntax", 0, 17]);
    assert.deepEqual(problem.proposals.map((p) => p.note), ["close after 9", "close before ="]);
    const empty = await engine.read(" ");
    assert.ok(!empty.ok && empty.kind === "empty");
    engine.dispose();
  });

  test(`${name}: parameters, method, tiles and the bounds of a tile`, async () => {
    const engine = create();
    const request = ask("y = a x + b", { parameters: { a: 0.5, b: 1 }, tiles: true, method: "affine" });
    const result = await engine.plot(request);
    assert.equal(result.method, "ordinate::certified_plot_2d_affine");
    assert.ok(result.affineEvaluations > 0);
    assert.equal(result.tiles.length, 3 * result.excludedTiles);
    const area = (level: number) => 4 ** -level;
    let empty = 0;
    for (let i = 0; i < result.tiles.length; i += 3) {
      const [column, row, label] = result.tiles.subarray(i, i + 3);
      const level = label & 255;
      empty += area(level);
      const { view, low, high } = await engine.tileBounds(request, { level, column, row });
      assert.ok(label >> 8 ? low > 0 : high < 0);
      assert.ok(view.xMin >= -5 && view.xMax <= 5 && Math.abs(view.xMax - view.xMin - 10 / 2 ** level) < 1e-9);
    }
    assert.ok(Math.abs(empty + result.markedShare - 1) < 1e-12);
    engine.dispose();
  });

  test(`${name}: the sign test is a preview and misses the circle that is only touched`, async () => {
    const engine = create();
    const view = { xMin: -4.5, xMax: 4.5, yMin: -4.5, yMax: 4.5 };
    const touched = await engine.signTest(ask("(x^2 + y^2 - 9)^2 = 0", { view }), 1024);
    assert.equal(touched.evidence, "Preview");
    assert.deepEqual([touched.points, touched.changes.length], [1_050_625, 0]);
    const crossed = await engine.signTest(ask("x^2 + y^2 = 9", { view }), 64);
    assert.ok(crossed.changes.length > 100 && crossed.changes.every((i) => i < 64));
    engine.dispose();
  });

  test(`${name}: an aborted request never resolves`, async () => {
    const engine = create();
    await assert.rejects(engine.plot(ask("x = y"), AbortSignal.abort()), { name: "AbortError" });
    const controller = new AbortController();
    const answer = engine.plot(ask("x = y"), controller.signal);
    controller.abort();
    await assert.rejects(answer, { name: "AbortError" });
    assert.ok((await engine.plot(ask("x = y"))).markedCells > 0);
    engine.dispose();
  });
}

test("WebAssembly: aborting a running request ends its worker, aborting a waiting one does not", async () => {
  const engine = wasmEngine(true);
  const [first, second] = [new AbortController(), new AbortController()];
  const outcomes = [
    engine.plot(ask("x = 1"), first.signal),
    engine.plot(ask("x = 2"), second.signal),
    engine.plot(ask("x = 3")),
  ].map((p) => p.then((r) => r.settings.equation, (e: Error) => e.name));
  await settled();
  assert.deepEqual(FakeWorker.all.map((w) => w.received), [[1]]);
  second.abort();
  await settled();
  assert.equal(FakeWorker.all[0].terminated, false);
  first.abort();
  await settled();
  assert.equal(FakeWorker.all[0].terminated, true);
  assert.deepEqual(FakeWorker.all.map((w) => w.received), [[1], [3]]);
  FakeWorker.all[1].release();
  assert.deepEqual(await Promise.all(outcomes), ["AbortError", "AbortError", "x = 3"]);
});

test("WebAssembly: a formula is read while plots run, and several plots run at the same time", async () => {
  const engine = wasmEngine(true, 2);
  const plots = [engine.plot(ask("x = 1")), engine.plot(ask("x = 2")), engine.plot(ask("x = 3"))];
  const reading = engine.read("y = x");
  await settled();
  // Three workers: the third plot waits for a free one, the formula does not.
  assert.deepEqual(FakeWorker.all.map((w) => w.received).sort(), [[1], [2], [4]]);
  FakeWorker.all.find((w) => w.received[0] === 4)!.release();
  assert.ok((await reading).ok);
  for (let i = 0; i < 3; i++) {
    FakeWorker.all.forEach((w) => w.release());
    await settled();
  }
  assert.deepEqual((await Promise.all(plots)).map((r) => r.settings.equation), ["x = 1", "x = 2", "x = 3"]);
  assert.equal(FakeWorker.all.length, 3);
});

test("WebAssembly: a module that could not be loaded is loaded again for the next request", async () => {
  let attempts = 0;
  const load = async () => {
    if (++attempts === 1) throw new Error("HTTP 503");
    return wasmModule;
  };
  const engine = new WasmEngine(load, () => new FakeWorker(false));
  await assert.rejects(engine.plot(ask("x = y")), /could not be loaded: Error: HTTP 503/);
  assert.ok((await engine.plot(ask("x = y"))).markedCells > 0);
  await engine.plot(ask("x = 1"));
  assert.equal(attempts, 2);
});

test("the limit on the length counts characters, in the page as in the engine", async () => {
  const engine = wasmEngine();
  await assert.rejects(engine.plot(ask("\u{1d465}".repeat(1001))), kind("too-long"));
  await assert.rejects(engine.plot(ask("\u{1d465}".repeat(1000))), kind("expression"));
  await assert.rejects(engine.plot(ask("\u00e9".repeat(600))), kind("syntax"));
});

test("native: the application hears of an aborted request, and bounds keep every bit", async () => {
  const { calls, invoke } = fakeInvoke();
  const engine = new NativeEngine(invoke);
  const controller = new AbortController();
  const view = { xMin: -0.1, xMax: 0.1 + 0.2, yMin: -1e-7, yMax: 1e21 };
  const answer = engine.plot(ask("x = y", { view }), controller.signal);
  controller.abort();
  await assert.rejects(answer, { name: "AbortError" });
  assert.deepEqual(calls.map((c) => [c.command, c.args.id]), [["compute", 1], ["cancel", 1]]);
  const packed = new DataView(Uint8Array.from(calls[0].args.request as number[]).buffer);
  assert.deepEqual([0, 1, 2, 3].map((i) => packed.getFloat64(32 + 8 * i, true)), Object.values(view));
});

test("the deepest admitted equations do not stop the WebAssembly module", () => {
  const module = new WasmModule(wasmModule);
  const nested = (open: string, close: string, n: number) => `${open.repeat(n)}x${close.repeat(n)} = y`;
  for (const [open, close] of [["(", ")"], ["sin(", ")"], ["-", ""], ["2^", ""], ["sqrt(", ")"], ["(x+1)/(", ")"]]) {
    let deepest = 0;
    for (let n = 1; n <= 100; n++) {
      try {
        plotDirectly(module, ask(nested(open, close, n), { depth: 1 }));
        deepest = n;
      } catch (error) {
        assert.ok(kind("syntax")(error), String(error));
        break;
      }
    }
    assert.ok(deepest >= 45, `${open}: ${deepest}`);
    assert.throws(() => plotDirectly(module, ask(nested(open, close, 120))), kind("syntax"));
  }
  plotDirectly(module, ask(`x${"+y".repeat(497)} = 1`, { depth: 2 }));
  plotDirectly(module, ask(`${"x".repeat(990)} = 1`, { depth: 2 }));
});
