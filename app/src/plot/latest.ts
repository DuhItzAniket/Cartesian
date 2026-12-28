import type { Engine, PlotRequest, PlotResult } from "../engine/types.ts";

export type Outcome = { result: PlotResult } | { error: unknown };

/**
 * Keeps the engine at the newest request.
 *
 * A request for another equation or depth makes the running one worthless, so it is aborted. A
 * request for another part of the same plot waits until the running one is done, because its
 * picture is still useful while the user moves; of the waiting ones only the newest is kept.
 */
export class LatestPlot {
  readonly #engine: Engine;
  readonly #show: (outcome: Outcome) => void;
  #running: { request: PlotRequest; controller: AbortController } | null = null;
  #waiting: PlotRequest | null = null;

  constructor(engine: Engine, show: (outcome: Outcome) => void) {
    this.#engine = engine;
    this.#show = show;
  }

  request(request: PlotRequest): void {
    const running = this.#running;
    if (running?.request.equation === request.equation && running.request.depth === request.depth) {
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
    const job = { request, controller: new AbortController() };
    this.#running = job;
    const outcome: Outcome = await this.#engine
      .plot(request, job.controller.signal)
      .then((result) => ({ result }), (error: unknown) => ({ error }));
    if (this.#running !== job) return;
    this.#running = null;
    const next = this.#waiting;
    this.#waiting = null;
    this.#show(outcome);
    // `show` may have asked for something else.
    if (next && !this.#running) void this.#run(next);
  }
}
