// Both implementations of `Engine` against the same expectations, and the limits.
import assert from "node:assert/strict";
import test from "node:test";
import { NativeEngine, type Invoke } from "../src/engine/native-engine.ts";
import { packRequest } from "../src/engine/packed.ts";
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

function wasmEngine(hold = false) {
  FakeWorker.all = [];
  return new WasmEngine(async () => wasmModule, () => new FakeWorker(hold));
}

/** Answers like src-tauri/src/lib.rs, with the WebAssembly module in place of the native code. */
function fakeInvoke(form: (bytes: Uint8Array) => unknown = (bytes) => bytes.buffer) {
  const calls: { command: string; args: Record<string, unknown> }[] = [];
  const module = new WasmModule(wasmModule);
  const invoke: Invoke = async (command, args) => {
    calls.push({ command, args });
    if (command === "cancel") return null;
    const [xMin, xMax, yMin, yMax] = (args.bounds as string[]).map(Number);
    const request = { ...args, view: { xMin, xMax, yMin, yMax } } as unknown as PlotRequest;
    const { answer } = module.run(packRequest(request));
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
    await assert.rejects(engine.plot(ask("x = y", { depth: 11 })), kind("depth"));
    await assert.rejects(engine.plot(ask("x+".repeat(600))), kind("too-long"));
    await assert.rejects(engine.plot(ask("(".repeat(400) + "x" + ")".repeat(400))), kind("too-deeply-nested"));
    const error = await engine.plot(ask("x + ab = y")).catch((e: PlotError) => e);
    assert.ok(error instanceof PlotError);
    assert.deepEqual([error.kind, error.position], ["unknown-name", 4]);
    // The engine is still usable.
    assert.equal((await engine.plot(ask("x^2 = -1"))).markedCells, 0);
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
  await assert.rejects(engine.plot(ask("\u{1d465}".repeat(1000))), kind("syntax"));
  await assert.rejects(engine.plot(ask("\u00e9".repeat(600))), kind("syntax"));
});

test("native: the application hears of an aborted request, and bounds travel as text", async () => {
  const { calls, invoke } = fakeInvoke();
  const engine = new NativeEngine(invoke);
  const controller = new AbortController();
  const view = { xMin: -0.1, xMax: 0.1 + 0.2, yMin: -1e-7, yMax: 1e21 };
  const answer = engine.plot(ask("x = y", { view }), controller.signal);
  controller.abort();
  await assert.rejects(answer, { name: "AbortError" });
  assert.deepEqual(calls.map((c) => [c.command, c.args.id]), [["plot", 1], ["cancel", 1]]);
  assert.deepEqual(calls[0].args.bounds, ["-0.1", "0.30000000000000004", "-1e-7", "1e+21"]);
});

test("the deepest admitted equations do not stop the WebAssembly module", () => {
  const module = new WasmModule(wasmModule);
  const nested = (open: string, close: string, n: number) => open.repeat(n) + "x" + close.repeat(n);
  for (const [open, close] of [["(", ")"], ["sin(", ")"], ["-", ""], ["2^", ""]]) {
    plotDirectly(module, ask(nested(open, close, 64), { depth: 2 }));
    assert.throws(() => plotDirectly(module, ask(nested(open, close, 65))), kind("too-deeply-nested"));
  }
  plotDirectly(module, ask("x" + "+y".repeat(499), { depth: 2 }));
});
