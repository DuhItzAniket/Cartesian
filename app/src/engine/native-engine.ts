import { plotCall, readCall, signTestCall, tileCall, type Call } from "./packed.ts";
import { PlotError, type Engine, type PlotRequest, type Tile } from "./types.ts";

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

  read = async (text: string) => this.#run(readCall(text));
  plot = async (request: PlotRequest, signal?: AbortSignal) => this.#run(plotCall(request), signal);
  tileBounds = async (request: PlotRequest, tile: Tile) => this.#run(tileCall(request, tile));
  signTest = async (request: PlotRequest, cells: number, signal?: AbortSignal) =>
    this.#run(signTestCall(request, cells), signal);

  dispose(): void {}

  async #run<T>(call: Call<T>, signal?: AbortSignal): Promise<T> {
    signal?.throwIfAborted();
    const id = this.#nextId++;
    // As a list of numbers, because Android does not pass bytes to commands.
    const answer = this.#invoke("compute", { id, request: Array.from(call.request) });
    const bytes = toBytes(await (signal ? this.#unlessAborted(answer, id, signal) : answer));
    if (bytes.length < 12) throw new PlotError("internal", "The answer of the engine is incomplete.");
    const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const end = 12 + data.getUint32(8, true);
    return call.unpack(bytes.subarray(end), {
      engineVersion: new TextDecoder().decode(bytes.subarray(12, end)),
      place: this.place,
      engineMilliseconds: data.getFloat64(0, true),
    });
  }

  #unlessAborted(answer: Promise<unknown>, id: number, signal: AbortSignal): Promise<unknown> {
    return new Promise((resolve, reject) => {
      const abort = () => {
        // Skips the job if it still waits. A running one goes on unheard until its end: the plotter
        // has no means to stop.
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
