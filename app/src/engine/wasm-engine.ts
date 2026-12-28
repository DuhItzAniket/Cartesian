import { packRequest, unpackAnswer } from "./packed.ts";
import { PlotError, type Engine, type PlotRequest, type PlotResult } from "./types.ts";
import type { FromWorker, ToWorker } from "./wasm-worker.ts";

interface Job {
  readonly id: number;
  readonly request: PlotRequest;
  readonly packed: Uint8Array<ArrayBuffer>;
  readonly settle: (outcome: PlotResult | Error) => void;
}

/** What this class needs of a worker, so that the tests can replace it. */
export type WorkerLike = Pick<Worker, "postMessage" | "terminate" | "onmessage" | "onerror">;

/**
 * The engine as WebAssembly in a worker. Requests run one after the other. A running computation
 * cannot be interrupted from outside, so aborting it ends the worker and starts a new one.
 */
export class WasmEngine implements Engine {
  readonly place = "WebAssembly on this device";
  readonly #load: () => Promise<WebAssembly.Module>;
  readonly #createWorker: () => WorkerLike;
  #module: Promise<WebAssembly.Module> | null = null;
  #worker: WorkerLike | null = null;
  #running: Job | null = null;
  #waiting: Job[] = [];
  #nextId = 1;

  /** `load` is called for the first request, and again for the next one if it failed. */
  constructor(load: () => Promise<WebAssembly.Module>, createWorker: () => WorkerLike) {
    this.#load = load;
    this.#createWorker = createWorker;
  }

  async plot(request: PlotRequest, signal?: AbortSignal): Promise<PlotResult> {
    signal?.throwIfAborted();
    const packed = packRequest(request);
    return new Promise((resolve, reject) => {
      const abort = () => this.#abort(job, signal!.reason);
      const settle = (outcome: PlotResult | Error) => {
        signal?.removeEventListener("abort", abort);
        if (outcome instanceof Error) reject(outcome);
        else resolve(outcome);
      };
      const job: Job = { id: this.#nextId++, request, packed, settle };
      signal?.addEventListener("abort", abort, { once: true });
      this.#waiting.push(job);
      void this.#next();
    });
  }

  dispose(): void {
    const jobs = [...(this.#running ? [this.#running] : []), ...this.#waiting];
    this.#waiting = [];
    this.#stopWorker();
    for (const job of jobs) job.settle(new PlotError("internal", "The engine was closed."));
  }

  async #next(): Promise<void> {
    if (this.#running || this.#waiting.length === 0) return;
    const job = this.#waiting.shift()!;
    this.#running = job;
    try {
      const worker = this.#worker ?? this.#startWorker(await this.#loaded());
      // The job may have been aborted while the module was compiled.
      if (this.#running !== job) return;
      worker.postMessage({ id: job.id, request: job.packed } satisfies ToWorker, [job.packed.buffer]);
    } catch (error) {
      this.#finish(job.id, new PlotError("internal", `The engine could not be loaded: ${String(error)}`));
    }
  }

  #loaded(): Promise<WebAssembly.Module> {
    this.#module ??= this.#load().catch((error: unknown) => {
      this.#module = null;
      throw error;
    });
    return this.#module;
  }

  #startWorker(module: WebAssembly.Module): WorkerLike {
    if (this.#worker) return this.#worker;
    const worker = this.#createWorker();
    worker.onmessage = ({ data }: MessageEvent<FromWorker>) => this.#receive(data);
    worker.onerror = (event) => {
      const id = this.#running?.id;
      this.#stopWorker(false);
      if (id !== undefined) this.#finish(id, new PlotError("internal", `The engine stopped: ${event.message}`));
    };
    worker.postMessage({ module } satisfies ToWorker);
    this.#worker = worker;
    return worker;
  }

  #stopWorker(forget = true): void {
    this.#worker?.terminate();
    this.#worker = null;
    if (forget) this.#running = null;
  }

  #receive(message: FromWorker): void {
    const job = this.#running;
    if (!job || job.id !== message.id) return;
    if ("failure" in message) {
      this.#finish(job.id, new PlotError("internal", `The engine stopped: ${message.failure}`));
      return;
    }
    let outcome: PlotResult | Error;
    try {
      outcome = unpackAnswer(message.answer, job.request, {
        engineVersion: message.version,
        place: this.place,
        engineMilliseconds: message.milliseconds,
      });
    } catch (error) {
      outcome = error as Error;
    }
    this.#finish(job.id, outcome);
  }

  #finish(id: number, outcome: PlotResult | Error): void {
    const job = this.#running;
    if (!job || job.id !== id) return;
    this.#running = null;
    job.settle(outcome);
    void this.#next();
  }

  #abort(job: Job, reason: unknown): void {
    if (this.#running === job) this.#stopWorker();
    else this.#waiting = this.#waiting.filter((other) => other !== job);
    job.settle(reason instanceof Error ? reason : new DOMException("Aborted", "AbortError"));
    void this.#next();
  }
}
