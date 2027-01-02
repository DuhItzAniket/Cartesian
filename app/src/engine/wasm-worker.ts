import { WasmModule } from "./wasm-module.ts";

export type ToWorker =
  | { module: WebAssembly.Module }
  | { id: number; request: Uint8Array<ArrayBuffer> }
  /** Gives up the job with this number, if it still runs. */
  | { cancel: number };
export type FromWorker =
  | { id: number; answer: Uint8Array<ArrayBuffer>; milliseconds: number; version: string }
  | { id: number; progress: number }
  | { id: number; failure: string };

const scope = globalThis as unknown as DedicatedWorkerGlobalScope;
/** Time in milliseconds between two reports, and between two looks at the messages that wait. */
const REPORT = 50;
let compiled: WebAssembly.Module;
let engine: WasmModule | null = null;
/** The job that is wanted. A newer one takes the place of the one before. */
let wanted = 0;

/** Lets messages that wait be handled. Unlike a timer, this takes no noticeable time. */
const pause = new MessageChannel();
const messages = () =>
  new Promise<void>((resolve) => {
    pause.port1.onmessage = () => resolve();
    pause.port2.postMessage(null);
  });

scope.onmessage = async ({ data }: MessageEvent<ToWorker>) => {
  if ("module" in data) {
    compiled = data.module;
    return;
  }
  if ("cancel" in data) {
    if (wanted === data.cancel) wanted = 0;
    return;
  }
  const { id, request } = data;
  wanted = id;
  try {
    engine ??= new WasmModule(compiled);
    const steps = engine.steps(request);
    let last = performance.now();
    let step = steps.next();
    while (!step.done) {
      const now = performance.now();
      if (now - last > REPORT) {
        last = now;
        scope.postMessage({ id, progress: step.value } satisfies FromWorker);
        await messages();
        if (wanted === 0) engine.drop();
        if (wanted !== id) return;
      }
      step = steps.next();
    }
    const { answer, milliseconds } = step.value;
    const message: FromWorker = { id, answer, milliseconds, version: engine.version };
    scope.postMessage(message, [answer.buffer]);
  } catch (error) {
    // After a trap the memory of the module is not reliable. The next request gets a new one.
    engine = null;
    const message: FromWorker = { id, failure: error instanceof Error ? error.message : String(error) };
    scope.postMessage(message);
  }
};
