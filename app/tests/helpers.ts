import { readFileSync } from "node:fs";
import { plotCall } from "../src/engine/packed.ts";
import type { Invoke } from "../src/engine/native-engine.ts";
import type { PlotRequest, PlotResult } from "../src/engine/types.ts";
import { WasmEngine, type WorkerLike } from "../src/engine/wasm-engine.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import type { FromWorker, ToWorker } from "../src/engine/wasm-worker.ts";

const file = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url));

export const storedText = file("testdata/plots.txt").toString("utf8");
export const storedShapesText = file("testdata/shapes.txt").toString("utf8");
export const wasmModule = new WebAssembly.Module(file("src/generated/engine.wasm"));

export const square = { xMin: -5, xMax: 5, yMin: -5, yMax: 5 };

export function ask(equation: string, more: Partial<PlotRequest> = {}): PlotRequest {
  return { equation, view: square, depth: 6, ...more };
}

/** Plots in this process, without a worker. */
export function plotDirectly(module: WasmModule, request: PlotRequest): PlotResult {
  const call = plotCall(request);
  const { answer, milliseconds } = module.run(call.request);
  return call.unpack(answer, {
    engineVersion: module.version,
    place: "test",
    engineMilliseconds: milliseconds,
  });
}

export const settled = () => new Promise((resolve) => setTimeout(resolve, 0));

/** A worker in the same thread. It answers when `release` is called, or at once. */
export class FakeWorker implements WorkerLike {
  static all: FakeWorker[] = [];
  onmessage: Worker["onmessage"] = null;
  onerror: Worker["onerror"] = null;
  terminated = false;
  readonly received: number[] = [];
  readonly cancelled: number[] = [];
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
    if ("cancel" in message) {
      this.cancelled.push(message.cancel);
      this.#pending = [];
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

export function wasmEngine(hold = false, plotters = 1) {
  FakeWorker.all = [];
  return new WasmEngine(async () => wasmModule, () => new FakeWorker(hold), plotters);
}

/** Answers like src-tauri/src/engine.rs, with the WebAssembly module in place of the native code. */
export function fakeInvoke(form: (bytes: Uint8Array) => unknown = (bytes) => bytes.buffer) {
  const calls: { command: string; args: Record<string, unknown> }[] = [];
  const module = new WasmModule(wasmModule);
  const invoke: Invoke = async (command, args) => {
    calls.push({ command, args });
    if (command === "cancel") return null;
    if (command === "progress") return 0.5;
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
