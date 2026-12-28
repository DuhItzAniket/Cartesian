import type { Engine, PlotRequest, PlotResult } from "../engine/types.ts";

/** `final` if this is the answer in the wanted depth, and not a first quick picture. */
export type Outcome = { request: PlotRequest; final: boolean } & ({ result: PlotResult } | { error: unknown });

/** Depth of the first quick picture. A deeper plot takes at least twice as long with every level. */
export const QUICK_DEPTH = 8;
/** A plot that takes longer than this many milliseconds is preceded by a quick picture. */
const FAST = 60;
/** Rest in milliseconds after a quick picture before the slow plot begins, so that a movement does not start one after the other. */
const REST = 120;
/** Most undecided cells that a depth chosen by the application may lead to. */
const MOST_CELLS = 3_000_000;

/** A request as the page makes it: with `free` the depth is a wish that very full pictures need not reach. */
export interface Wish {
  readonly request: PlotRequest;
  readonly free: boolean;
}

/**
 * Keeps the engine at the newest request for one equation.
 *
 * A slow plot has two steps: a quick picture of little depth, then the wanted one. While the user moves the
 * view or a slider, new requests come faster than slow plots end. A quick picture always runs to its end, so
 * that the page never stays without news; of the requests that arrive meanwhile only the newest is kept. The
 * second step is given up as soon as something else is wanted, unless it is about to end. Hence there is
 * never more than one running plot per equation.
 */
export class LatestPlot {
  readonly #engine: Engine;
  readonly #show: (outcome: Outcome) => void;
  readonly #now: () => number;
  readonly #rest: number;
  #running: { wish: Wish; controller: AbortController; since: number; quick: boolean; resting?: boolean } | null = null;
  #waiting: Wish | null = null;
  /** The equation that was plotted last and whether its plots are fast. */
  #known: { equation: string; fast: boolean } | null = null;

  constructor(engine: Engine, show: (outcome: Outcome) => void, now = () => performance.now(), rest = REST) {
    this.#engine = engine;
    this.#show = show;
    this.#now = now;
    this.#rest = rest;
  }

  request(request: PlotRequest, free = false): void {
    const wish = { request, free };
    const running = this.#running;
    if (running && running.wish.request.equation === request.equation) {
      if (!running.resting && (running.quick || this.#now() - running.since < FAST)) {
        this.#waiting = wish;
        return;
      }
      this.#known = { equation: request.equation, fast: false };
    }
    this.cancel();
    void this.#run(wish);
  }

  cancel(): void {
    this.#waiting = null;
    this.#running?.controller.abort();
    this.#running = null;
  }

  async #run(wish: Wish): Promise<void> {
    const { request, free } = wish;
    let { depth } = request;
    const known = this.#known?.equation === request.equation ? this.#known : null;
    if (depth > QUICK_DEPTH && !known?.fast) {
      const quick = await this.#step(wish, QUICK_DEPTH, false);
      if (!quick) return;
      if (!("result" in quick)) return this.#end(quick);
      const { result } = quick;
      const levels = depth - QUICK_DEPTH;
      // Undecided cells double with every level along a curve; where nothing can be decided there are four times as many.
      if (free) while (depth > QUICK_DEPTH && result.markedCells * 4 ** (depth - QUICK_DEPTH) > MOST_CELLS && result.markedShare > 0.05) depth--;
      const guess = result.engineMilliseconds * 2 ** levels * (1 + 3 * result.markedShare);
      const job = this.#running;
      if (guess > FAST || this.#waiting) this.#show(quick);
      // `show` may have asked for something else.
      if (this.#running !== job || this.#next()) return;
      if (depth === QUICK_DEPTH) return this.#end({ ...quick, final: true });
      if (guess > FAST) {
        const resting = { ...job!, resting: true };
        this.#running = resting;
        await new Promise((resolve) => setTimeout(resolve, this.#rest));
        if (this.#running !== resting) return;
      }
    }
    const outcome = await this.#step(wish, depth, true);
    if (!outcome) return;
    if ("result" in outcome) this.#known = { equation: request.equation, fast: outcome.result.engineMilliseconds < FAST };
    this.#end(outcome);
  }

  /** One plot. Returns `null` if it was given up meanwhile. */
  async #step(wish: Wish, depth: number, final: boolean): Promise<Outcome | null> {
    const { request } = wish;
    const job = { wish, controller: new AbortController(), since: this.#now(), quick: depth <= QUICK_DEPTH };
    this.#running = job;
    const outcome: Outcome = await this.#engine
      .plot({ ...request, depth }, job.controller.signal)
      .then((result) => ({ request, final, result }), (error: unknown) => ({ request, final: true, error }));
    return this.#running === job ? outcome : null;
  }

  #end(outcome: Outcome): void {
    this.#running = null;
    this.#show(outcome);
    this.#next();
  }

  /** Goes on with the request that waits, if there is one. */
  #next(): boolean {
    const next = this.#waiting;
    if (!next) return false;
    this.#waiting = null;
    this.#running = null;
    void this.#run(next);
    return true;
  }
}
