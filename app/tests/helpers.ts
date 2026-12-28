import { readFileSync } from "node:fs";
import { plotCall } from "../src/engine/packed.ts";
import type { PlotRequest, PlotResult } from "../src/engine/types.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";

const file = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url));

export const storedText = file("testdata/plots.txt").toString("utf8");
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
