import { unpackAnswer } from "./packed.ts";
import { PlotError, type Engine, type PlotRequest, type PlotResult } from "./types.ts";

export type Invoke = (command: string, args: Record<string, unknown>) => Promise<unknown>;

/**
 * The engine as compiled code of the application. The commands are in src-tauri/src/lib.rs. The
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

  async plot(request: PlotRequest, signal?: AbortSignal): Promise<PlotResult> {
    signal?.throwIfAborted();
    const id = this.#nextId++;
    const { xMin, xMax, yMin, yMax } = request.view;
    const answer = this.#invoke("plot", {
      id,
      equation: request.equation,
      // As text, because the JSON reader of the application may change the last bit of a number.
      bounds: [xMin, xMax, yMin, yMax].map(String),
      depth: request.depth,
      fingerprint: request.fingerprint ?? false,
    });
    const received = await (signal ? this.#unlessAborted(answer, id, signal) : answer);
    return this.#unpack(toBytes(received), request);
  }

  dispose(): void {}

  #unlessAborted(answer: Promise<unknown>, id: number, signal: AbortSignal): Promise<unknown> {
    return new Promise((resolve, reject) => {
      const abort = () => {
        // Skips the job if it still waits. A running one goes on unheard, and the next one waits
        // for its end: the plotter has no means to stop.
        this.#invoke("cancel", { id }).catch(() => {});
        reject(signal.reason);
      };
      signal.addEventListener("abort", abort, { once: true });
      answer.then(resolve, reject).finally(() => signal.removeEventListener("abort", abort));
    });
  }

  #unpack(bytes: Uint8Array<ArrayBuffer>, request: PlotRequest): PlotResult {
    if (bytes.length < 12) throw new PlotError("internal", "The answer of the engine is incomplete.");
    const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const end = 12 + data.getUint32(8, true);
    return unpackAnswer(bytes.subarray(end), request, {
      engineVersion: new TextDecoder().decode(bytes.subarray(12, end)),
      place: this.place,
      engineMilliseconds: data.getFloat64(0, true),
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
