import { WasmModule } from "./wasm-module.ts";

export type ToWorker = { module: WebAssembly.Module } | { id: number; request: Uint8Array<ArrayBuffer> };
export type FromWorker =
  | { id: number; answer: Uint8Array<ArrayBuffer>; milliseconds: number; version: string }
  | { id: number; failure: string };

const scope = globalThis as unknown as DedicatedWorkerGlobalScope;
let compiled: WebAssembly.Module;
let engine: WasmModule | null = null;

scope.onmessage = ({ data }: MessageEvent<ToWorker>) => {
  if ("module" in data) {
    compiled = data.module;
    return;
  }
  const { id, request } = data;
  try {
    engine ??= new WasmModule(compiled);
    const { answer, milliseconds } = engine.run(request);
    const message: FromWorker = { id, answer, milliseconds, version: engine.version };
    scope.postMessage(message, [answer.buffer]);
  } catch (error) {
    // After a trap the memory of the module is not reliable. The next request gets a new one.
    engine = null;
    const message: FromWorker = { id, failure: error instanceof Error ? error.message : String(error) };
    scope.postMessage(message);
  }
};
