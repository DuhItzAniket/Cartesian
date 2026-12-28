import { plotCall, readCall, signTestCall, tileCall, type Call } from "./packed.ts";
import { cutCall, polytopeCall, surfaceCall } from "./packed-space.ts";
import {
  PlotError,
  type Coordinates,
  type Engine,
  type Plane,
  type PlotRequest,
  type PolytopeRequest,
  type SurfaceRequest,
  type Tile,
  type Watch,
} from "./types.ts";
import type { FromWorker, ToWorker } from "./wasm-worker.ts";

interface Job {
  readonly id: number;
  readonly call: Call<unknown>;
  onProgress?(share: number): void;
  settle(outcome: { value: unknown } | { error: unknown }): void;
}

type LaneName = Call<unknown>["lane"];
const laneNames: readonly LaneName[] = ["quick", "plots", "shapes"];

/** What this class needs of a worker, so that the tests can replace it. */
export type WorkerLike = Pick<Worker, "postMessage" | "terminate" | "onmessage" | "onerror">;

/** Plots that run at the same time, if the device has processors for them. */
const MOST_PLOTTERS = 3;

/**
 * The engine as WebAssembly in workers: one for short answers, which must not wait while somebody types,
 * up to three for plots, and one for shapes in space. A running plot cannot be interrupted, so aborting it ends
 * its worker and starts a new one. Surfaces are computed in steps; their worker is told to give up and keeps the
 * surfaces that it has.
 */
export class WasmEngine implements Engine {
  readonly place = "WebAssembly on this device";
  readonly #load: () => Promise<WebAssembly.Module>;
  readonly #createWorker: () => WorkerLike;
  #module: Promise<WebAssembly.Module> | null = null;
  readonly #lanes: Record<LaneName, Lane[]>;
  readonly #waiting: Record<LaneName, Job[]> = { quick: [], plots: [], shapes: [] };
  #nextId = 1;

  /** `load` is called for the first request, and again for the next one if it failed. */
  constructor(load: () => Promise<WebAssembly.Module>, createWorker: () => WorkerLike, plotters?: number) {
    this.#load = load;
    this.#createWorker = createWorker;
    const processors = globalThis.navigator?.hardwareConcurrency ?? 2;
    const count = plotters ?? Math.min(MOST_PLOTTERS, Math.max(1, processors - 1));
    const plots = Array.from({ length: count }, () => new Lane());
    this.#lanes = { quick: [new Lane()], plots, shapes: [new Lane()] };
  }

  read = async (text: string, coordinates?: Coordinates) => this.#run(readCall(text, coordinates));
  plot = async (request: PlotRequest, signal?: AbortSignal) => this.#run(plotCall(request), { signal });
  tileBounds = async (request: PlotRequest, tile: Tile) => this.#run(tileCall(request, tile));
  signTest = async (request: PlotRequest, cells: number, signal?: AbortSignal) =>
    this.#run(signTestCall(request, cells), { signal });
  surface = async (request: SurfaceRequest, watch?: Watch) => this.#run(surfaceCall(request), watch);
  cut = async (request: SurfaceRequest, plane: Plane, watch?: Watch) => this.#run(cutCall(request, plane), watch);
  polytope = async (request: PolytopeRequest, watch?: Watch) => this.#run(polytopeCall(request), watch);

  dispose(): void {
    const lanes = Object.values(this.#lanes).flat();
    const jobs = [...lanes.flatMap((lane) => lane.running ?? []), ...Object.values(this.#waiting).flat()];
    for (const name of laneNames) this.#waiting[name] = [];
    for (const lane of lanes) lane.stop();
    for (const job of jobs) job.settle({ error: new PlotError("internal", "The engine was closed.") });
  }

  async #run<T>(call: Call<T>, { signal, onProgress }: Watch = {}): Promise<T> {
    signal?.throwIfAborted();
    return new Promise((resolve, reject) => {
      const abort = () => this.#abort(job, signal!.reason);
      const job: Job = {
        id: this.#nextId++,
        call,
        onProgress,
        settle(outcome) {
          signal?.removeEventListener("abort", abort);
          if ("error" in outcome) reject(outcome.error);
          else resolve(outcome.value as T);
        },
      };
      signal?.addEventListener("abort", abort, { once: true });
      this.#waiting[call.lane].push(job);
      this.#next();
    });
  }

  #next(): void {
    for (const name of laneNames) {
      const waiting = this.#waiting[name];
      // A lane with a worker first, so that a single equation never needs a second one.
      const free = this.#lanes[name].filter((lane) => !lane.running).sort((a, b) => Number(!a.worker) - Number(!b.worker));
      for (const lane of free) {
        const job = waiting.shift();
        if (job) void this.#start(lane, job);
      }
    }
  }

  async #start(lane: Lane, job: Job): Promise<void> {
    lane.running = job;
    try {
      if (!lane.worker) {
        const module = await this.#loaded();
        // The job may have been aborted while the module was compiled.
        if (lane.running !== job) return;
        this.#open(lane, module);
      }
      const { request } = job.call;
      lane.worker!.postMessage({ id: job.id, request } satisfies ToWorker, [request.buffer]);
    } catch (error) {
      this.#finish(lane, job.id, { error: new PlotError("internal", `The engine could not be loaded: ${String(error)}`) });
    }
  }

  #loaded(): Promise<WebAssembly.Module> {
    this.#module ??= this.#load().catch((error: unknown) => {
      this.#module = null;
      throw error;
    });
    return this.#module;
  }

  #open(lane: Lane, module: WebAssembly.Module): void {
    const worker = this.#createWorker();
    worker.onmessage = ({ data }: MessageEvent<FromWorker>) => this.#receive(lane, data);
    worker.onerror = (event) => {
      const id = lane.running?.id;
      worker.terminate();
      lane.worker = null;
      const error = new PlotError("internal", `The engine stopped: ${event.message}`);
      if (id !== undefined) this.#finish(lane, id, { error });
    };
    worker.postMessage({ module } satisfies ToWorker);
    lane.worker = worker;
  }

  #receive(lane: Lane, message: FromWorker): void {
    const job = lane.running;
    if (!job || job.id !== message.id) return;
    if ("progress" in message) {
      job.onProgress?.(message.progress);
      return;
    }
    if ("failure" in message) {
      this.#finish(lane, job.id, { error: new PlotError("internal", `The engine stopped: ${message.failure}`) });
      return;
    }
    try {
      const run = { engineVersion: message.version, place: this.place, engineMilliseconds: message.milliseconds };
      this.#finish(lane, job.id, { value: job.call.unpack(message.answer, run) });
    } catch (error) {
      this.#finish(lane, job.id, { error });
    }
  }

  #finish(lane: Lane, id: number, outcome: { value: unknown } | { error: unknown }): void {
    const job = lane.running;
    if (!job || job.id !== id) return;
    lane.running = null;
    job.settle(outcome);
    this.#next();
  }

  #abort(job: Job, reason: unknown): void {
    const name = job.call.lane;
    const lane = this.#lanes[name].find((l) => l.running === job);
    if (!lane) this.#waiting[name] = this.#waiting[name].filter((other) => other !== job);
    else if (name === "shapes" && lane.worker) {
      lane.worker.postMessage({ cancel: job.id } satisfies ToWorker);
      lane.running = null;
    } else lane.stop();
    job.settle({ error: reason });
    this.#next();
  }
}

/** A worker and what it does. */
class Lane {
  worker: WorkerLike | null = null;
  running: Job | null = null;

  stop(): void {
    this.worker?.terminate();
    this.worker = null;
    this.running = null;
  }
}
