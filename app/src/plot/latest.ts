import type { Engine, PlotRequest, PlotResult } from "../engine/types.ts";

export type Outcome = { request: PlotRequest } & ({ result: PlotResult } | { error: unknown });

/** After this many milliseconds the picture of a former view is no longer worth waiting for. */
const PATIENCE = 1000;

/**
 * Keeps the engine at the newest request.
 *
 * A request for another equation, depth or method makes the running one worthless, so it is aborted. A
 * request with another view or other values of the parameters waits until the running one is done,
 * because its picture is still useful while the user moves the plot or a slider; of the waiting ones
 * only the newest is kept. A slow plot is the exception: it is aborted as well, so that the user need
 * not wait for two.
 */
export class LatestPlot {
  readonly #engine: Engine;
  readonly #show: (outcome: Outcome) => void;
  readonly #now: () => number;
  #running: { request: PlotRequest; controller: AbortController; since: number } | null = null;
  #waiting: PlotRequest | null = null;

  constructor(engine: Engine, show: (outcome: Outcome) => void, now = () => performance.now()) {
    this.#engine = engine;
    this.#show = show;
    this.#now = now;
  }

  request(request: PlotRequest): void {
    const running = this.#running;
    const { equation, depth, method } = running?.request ?? {};
    const samePlot = equation === request.equation && depth === request.depth && method === request.method;
    if (running && samePlot && this.#now() - running.since < PATIENCE) {
      this.#waiting = request;
      return;
    }
    this.cancel();
    void this.#run(request);
  }

  cancel(): void {
    this.#waiting = null;
    this.#running?.controller.abort();
    this.#running = null;
  }

  async #run(request: PlotRequest): Promise<void> {
    const job = { request, controller: new AbortController(), since: this.#now() };
    this.#running = job;
    const outcome: Outcome = await this.#engine
      .plot(request, job.controller.signal)
      .then((result) => ({ request, result }), (error: unknown) => ({ request, error }));
    if (this.#running !== job) return;
    this.#running = null;
    const next = this.#waiting;
    this.#waiting = null;
    this.#show(outcome);
    // `show` may have asked for something else.
    if (next && !this.#running) void this.#run(next);
  }
}
