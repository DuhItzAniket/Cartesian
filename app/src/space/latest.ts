import type { Engine, SurfaceRequest, SurfaceResult } from "../engine/types.ts";

/**
 * `final` if nothing more follows for this request. A result before that is coarser than wanted, or its distance to the
 * formula is not measured yet; it is always a preview.
 */
export type SurfaceOutcome = { request: SurfaceRequest; final: boolean } & ({ result: SurfaceResult } | { error: unknown });

/** Most points of the first quick picture. */
const QUICK_POINTS = 40_000;
/** Rest in milliseconds after a quick picture before the slow work begins, so that a movement does not start it over and over. */
const REST = 120;

/** The same surface on a grid with at most about `points` points, or `null` if the wanted grid has no more. */
export function coarser(request: SurfaceRequest, form: SurfaceResult["form"], points = QUICK_POINTS): SurfaceRequest | null {
  const axes = form === "height" ? 2 : 3;
  const wanted = request.cells.slice(0, axes).reduce((product, n) => product * (n + 1), 1);
  if (wanted <= points) return null;
  const share = (points / wanted) ** (1 / axes);
  const [x, y, z] = request.cells.map((n) => Math.max(2, Math.floor(n * share)));
  return { ...request, cells: [x, y, z] };
}

/**
 * Keeps the engine at the newest request for one surface, like `LatestPlot` for curves.
 *
 * Three steps: a coarse mesh, which always runs to its end, so that the page follows a movement; the wanted mesh; and, if
 * it was asked for, the measured distance between mesh and formula. The last two are given up as soon as something else
 * is wanted. Of the requests that arrive during the first step only the newest is kept.
 */
export class LatestSurface {
  readonly #engine: Engine;
  readonly #show: (outcome: SurfaceOutcome) => void;
  readonly #onProgress: (share: number) => void;
  readonly #rest: number;
  #running: { controller: AbortController; quick: boolean } | null = null;
  #waiting: { request: SurfaceRequest; form: SurfaceResult["form"] } | null = null;

  constructor(engine: Engine, show: (outcome: SurfaceOutcome) => void, onProgress: (share: number) => void = () => {}, rest = REST) {
    this.#engine = engine;
    this.#show = show;
    this.#onProgress = onProgress;
    this.#rest = rest;
  }

  /** `form` is known from reading the equation. */
  request(request: SurfaceRequest, form: SurfaceResult["form"]): void {
    if (this.#running?.quick) {
      this.#waiting = { request, form };
      return;
    }
    this.cancel();
    void this.#run(request, form);
  }

  cancel(): void {
    this.#waiting = null;
    this.#running?.controller.abort();
    this.#running = null;
  }

  async #run(request: SurfaceRequest, form: SurfaceResult["form"]): Promise<void> {
    const quick = coarser(request, form);
    if (quick) {
      const first = await this.#step(request, { ...quick, measure: false }, true);
      if (!first) return;
      const failed = "error" in first;
      this.#running = null;
      this.#show({ ...first, final: failed });
      // `show` may have asked for something else.
      if (this.#running || this.#next() || failed) return;
      const resting = { controller: new AbortController(), quick: false };
      this.#running = resting;
      await new Promise((resolve) => setTimeout(resolve, this.#rest));
      if (this.#running !== resting) return;
    }
    const wanted = await this.#step(request, { ...request, measure: false }, false);
    if (!wanted) return;
    // Also without triangles: the engine then looks for cells in which something may have been missed.
    const last = !request.measure || "error" in wanted;
    if (last) this.#running = null;
    const { controller } = this.#running ?? {};
    this.#show({ ...wanted, final: last });
    if (last || this.#running?.controller !== controller) return;
    const measured = await this.#step(request, request, false);
    if (!measured) return;
    this.#running = null;
    this.#show({ ...measured, final: true });
  }

  /** One computation. Returns `null` if it was given up meanwhile. */
  async #step(request: SurfaceRequest, asked: SurfaceRequest, quick: boolean) {
    const job = { controller: new AbortController(), quick };
    this.#running = job;
    const watch = { signal: job.controller.signal, onProgress: quick ? undefined : this.#onProgress };
    const outcome = await this.#engine
      .surface(asked, watch)
      .then((result) => ({ request, result }), (error: unknown) => ({ request, error }));
    return this.#running === job ? outcome : null;
  }

  /** Goes on with the request that waits, if there is one. */
  #next(): boolean {
    const next = this.#waiting;
    if (!next) return false;
    this.#waiting = null;
    void this.#run(next.request, next.form);
    return true;
  }
}
