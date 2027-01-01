import { plotCall, readCall, signTestCall, tileCall, type Bytes, type Call } from "./packed.ts";
import { derivativeCall, simplifyCall } from "./packed-algebra.ts";
import { lawsCall } from "./packed-laws.ts";
import { arrowsCall, closeCall, moreCall, openCall, restoreCall, saveCall, systemCall } from "./packed-run.ts";
import { cutCall, polytopeCall, surfaceCall } from "./packed-space.ts";
import {
  PlotError,
  type ArrowsRequest,
  type Coordinates,
  type Engine,
  type LawsRequest,
  type Plane,
  type PlotRequest,
  type PolytopeRequest,
  type RunRequest,
  type SurfaceRequest,
  type Tile,
  type Watch,
} from "./types.ts";

/** Time in milliseconds between two questions for the progress. */
const ASK = 100;

export type Invoke = (command: string, args: Record<string, unknown>) => Promise<unknown>;

/**
 * The engine as compiled code of the application. The commands are in src-tauri/src/engine.rs. The
 * answer starts with the time in the engine in milliseconds as `f64` and the length of the version
 * as `u32`; the version and the packed answer follow.
 */
export class NativeEngine implements Engine {
  readonly place = "Native code on this device";
  readonly #invoke: Invoke;
  #nextId = 1;

  constructor(invoke: Invoke) {
    this.#invoke = invoke;
  }

  read = async (text: string, coordinates?: Coordinates) => this.#run(readCall(text, coordinates));
  plot = async (request: PlotRequest, signal?: AbortSignal) => this.#run(plotCall(request), { signal });
  tileBounds = async (request: PlotRequest, tile: Tile) => this.#run(tileCall(request, tile));
  signTest = async (request: PlotRequest, cells: number, signal?: AbortSignal) =>
    this.#run(signTestCall(request, cells), { signal });
  surface = async (request: SurfaceRequest, watch?: Watch) => this.#run(surfaceCall(request), watch);
  cut = async (request: SurfaceRequest, plane: Plane, watch?: Watch) => this.#run(cutCall(request, plane), watch);
  polytope = async (request: PolytopeRequest, watch?: Watch) => this.#run(polytopeCall(request), watch);
  simplify = async (text: string, coordinates?: Coordinates, signal?: AbortSignal) => this.#run(simplifyCall(text, coordinates), { signal });
  derivative = async (text: string, variable: number, coordinates?: Coordinates, signal?: AbortSignal) =>
    this.#run(derivativeCall(text, variable, coordinates), { signal });
  laws = async (request: LawsRequest, watch?: Watch) => this.#run(lawsCall(request), watch);
  readSystem = async (text: string) => this.#run(systemCall(text));
  openRun = async (request: RunRequest) => this.#run(openCall(request));
  continueRun = async (run: number, from: number, budget: number, signal?: AbortSignal) => this.#run(moreCall(run, from, budget), { signal });
  closeRun = async (run: number) => this.#run(closeCall(run));
  saveRun = async (run: number) => this.#run(saveCall(run));
  restoreRun = async (bytes: Bytes, request: RunRequest) => this.#run(restoreCall(bytes, request));
  arrows = async (request: ArrowsRequest) => this.#run(arrowsCall(request));

  dispose(): void {}

  async #run<T>(call: Call<T>, { signal, onProgress }: Watch = {}): Promise<T> {
    signal?.throwIfAborted();
    const id = this.#nextId++;
    // As a list of numbers, because Android does not pass bytes to commands.
    const answer = this.#invoke("compute", { id, request: Array.from(call.request) });
    const done = signal ? this.#unlessAborted(answer, id, signal) : answer;
    const bytes = toBytes(await (onProgress ? this.#watched(done, id, onProgress) : done));
    if (bytes.length < 12) throw new PlotError("internal", "The answer of the engine is incomplete.");
    const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const end = 12 + data.getUint32(8, true);
    return call.unpack(bytes.subarray(end), {
      engineVersion: new TextDecoder().decode(bytes.subarray(12, end)),
      place: this.place,
      engineMilliseconds: data.getFloat64(0, true),
    });
  }

  /** Asks for the progress until the answer is there. */
  async #watched(answer: Promise<unknown>, id: number, report: (share: number) => void): Promise<unknown> {
    let running = true;
    const timer = setInterval(async () => {
      const share = await this.#invoke("progress", { id }).catch(() => null);
      if (running && typeof share === "number") report(share);
    }, ASK);
    try {
      return await answer;
    } finally {
      running = false;
      clearInterval(timer);
    }
  }

  #unlessAborted(answer: Promise<unknown>, id: number, signal: AbortSignal): Promise<unknown> {
    return new Promise((resolve, reject) => {
      const abort = () => {
        // Ends the job, whether it waits or runs.
        this.#invoke("cancel", { id }).catch(() => {});
        reject(signal.reason);
      };
      signal.addEventListener("abort", abort, { once: true });
      answer.then(resolve, reject).finally(() => signal.removeEventListener("abort", abort));
    });
  }
}

/** Depending on the system, the bytes arrive as a buffer or as a list of numbers. */
function toBytes(received: unknown): Uint8Array<ArrayBuffer> {
  if (received instanceof ArrayBuffer) return new Uint8Array(received);
  if (ArrayBuffer.isView(received)) {
    return new Uint8Array(received.buffer as ArrayBuffer, received.byteOffset, received.byteLength);
  }
  if (Array.isArray(received)) return Uint8Array.from(received as number[]);
  throw new PlotError("internal", "The answer of the engine has an unknown form.");
}
