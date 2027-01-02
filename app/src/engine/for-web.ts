import wasmUrl from "../generated/engine.wasm?url";
import type { Engine } from "./types.ts";
import { WasmEngine } from "./wasm-engine.ts";

export function createEngine(): Engine {
  const load = async () => {
    const response = await fetch(wasmUrl);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    // From the bytes and not from the stream, so that any static server will do, whatever type it
    // reports for .wasm files.
    return WebAssembly.compile(await response.arrayBuffer());
  };
  return new WasmEngine(load, () => new Worker(new URL("./wasm-worker.ts", import.meta.url), { type: "module" }), undefined, true);
}
