import { invoke } from "@tauri-apps/api/core";
import { NativeEngine } from "./native-engine.ts";
import type { Engine } from "./types.ts";

export function createEngine(): Engine {
  return new NativeEngine(invoke);
}
