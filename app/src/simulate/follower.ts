import { PlotError, type Engine, type RunOpened, type RunPart, type RunRequest } from "../engine/types.ts";

/** A run as the page shows it. */
export interface FollowedRun {
  readonly request: RunRequest;
  readonly opened: RunOpened;
  /** The newest answer. Its own rows are only the last ones; `rows` has all. */
  readonly part: RunPart;
  /** All rows so far, one after the other. The next answer adds to the same memory. */
  readonly rows: Float64Array;
  readonly rowCount: number;
  /** A value still moves: this run is not compared, and one that is follows after a rest. */
  readonly moving: boolean;
}

/** Wanted time in milliseconds in the engine for one answer. */
const TARGET = 40;
/** Rest in milliseconds after the last movement before the run that is compared. As in the session. */
const REST = 180;
/** In thousands of evaluations. */
const [FIRST_BUDGET, LEAST_BUDGET, MOST_BUDGET] = [200, 10, 100_000];

const replaced = () => new DOMException("Another run took its place.", "AbortError");

interface Wanted {
  readonly request: RunRequest;
  readonly moving: boolean;
  readonly saved?: { readonly bytes: Uint8Array<ArrayBuffer>; opened(): void; refused(error: unknown): void };
}

/**
 * Keeps one run going and hands its rows to the page while they are computed. It computes nothing itself.
 *
 * The engine works for about 40 ms per answer, so pausing takes effect at once and the picture moves on. While a value is
 * dragged, every run gives at least one answer, and of the requests that arrive meanwhile only the newest is kept.
 */
export class RunFollower {
  readonly #engine: Engine;
  readonly #show: (run: FollowedRun) => void;
  readonly #fail: (error: unknown, request: RunRequest) => void;
  readonly #target: number;
  readonly #rest: number;
  #wanted: Wanted | null = null;
  #present: { readonly wanted: Wanted; readonly opened: RunOpened; rows: Float64Array; count: number; part: RunPart | null } | null = null;
  #budget = FIRST_BUDGET;
  /** Changes when `stop` is called, for a run that is being opened then. */
  #stops = 0;
  #paused = false;
  #busy = false;
  #timer: ReturnType<typeof setTimeout> | undefined;

  constructor(engine: Engine, show: (run: FollowedRun) => void, fail: (error: unknown, request: RunRequest) => void, { target = TARGET, rest = REST } = {}) {
    this.#engine = engine;
    this.#show = show;
    this.#fail = fail;
    this.#target = target;
    this.#rest = rest;
  }

  get paused(): boolean {
    return this.#paused;
  }

  /** Starts a run from its beginning in place of the present one. `moving`: a value is being dragged. */
  start(request: RunRequest, moving = false): void {
    clearTimeout(this.#timer);
    const compared = request.compare ?? true;
    this.#want({ request: moving ? { ...request, compare: false } : request, moving: moving && compared !== false });
    if (moving && compared !== false) this.#timer = setTimeout(() => this.start(request), this.#rest);
  }

  /** Goes on with a saved run. If it is refused, the promise says why and the same run starts from its beginning. */
  restore(request: RunRequest, bytes: Uint8Array<ArrayBuffer>): Promise<void> {
    clearTimeout(this.#timer);
    return new Promise((opened, refused) => this.#want({ request, moving: false, saved: { bytes, opened, refused } }));
  }

  /** The state of the present run as bytes for a project file. */
  save(): Promise<Uint8Array<ArrayBuffer>> {
    if (!this.#present) return Promise.reject(new PlotError("run", "There is no run."));
    return this.#engine.saveRun(this.#present.opened.run);
  }

  pause(): void {
    this.#paused = true;
  }

  resume(): void {
    this.#paused = false;
    void this.#work();
  }

  /** Closes the run. What was shown belongs to the page. */
  stop(): void {
    this.#stops++;
    clearTimeout(this.#timer);
    this.#replace(null);
    this.#close();
  }

  #want(wanted: Wanted): void {
    this.#replace(wanted);
    void this.#work();
  }

  #replace(wanted: Wanted | null): void {
    this.#wanted?.saved?.refused(replaced());
    this.#wanted = wanted;
  }

  #close(): void {
    // The run may be closed already, for example after the engine has stopped.
    if (this.#present) this.#engine.closeRun(this.#present.opened.run).catch(() => {});
    this.#present = null;
  }

  async #work(): Promise<void> {
    if (this.#busy) return;
    this.#busy = true;
    try {
      for (;;) {
        const wanted = this.#wanted;
        if (wanted) {
          this.#wanted = null;
          await this.#open(wanted);
          // Also if the next one waits, and also in a pause: otherwise nothing would be seen while a value is dragged.
          await this.#more();
        } else if (this.#paused || !this.#present || this.#isComplete()) {
          return;
        } else {
          await this.#more();
        }
      }
    } finally {
      this.#busy = false;
    }
  }

  async #open(wanted: Wanted): Promise<void> {
    this.#close();
    const { request, saved } = wanted;
    const stops = this.#stops;
    const stopped = () => this.#stops !== stops;
    try {
      let opened: RunOpened | null = null;
      if (saved) {
        try {
          opened = await this.#engine.restoreRun(saved.bytes, request);
          if (stopped()) saved.refused(replaced());
          else saved.opened();
        } catch (error) {
          saved.refused(error);
        }
      }
      if (!opened && stopped()) return;
      opened ??= await this.#engine.openRun(request);
      if (stopped()) {
        this.#engine.closeRun(opened.run).catch(() => {});
        return;
      }
      // One row for the start, and one for an end between two rows.
      const rows = new Float64Array((request.rows + 2) * (1 + opened.columns + opened.rates));
      this.#present = { wanted, opened, rows, count: 0, part: null };
    } catch (error) {
      if (!this.#wanted && !stopped()) this.#fail(error, request);
    }
  }

  #isComplete(): boolean {
    const { part, count } = this.#present!;
    return part !== null && part.done && count === part.rowsComputed;
  }

  async #more(): Promise<void> {
    const present = this.#present;
    if (!present) return;
    const { wanted, opened } = present;
    try {
      const part = await this.#engine.continueRun(opened.run, present.count, present.part?.done ? 0 : this.#budget);
      // Stopped meanwhile.
      if (this.#present !== present) return;
      present.rows.set(part.rows, part.firstRow * part.width);
      present.count = part.firstRow + part.rows.length / part.width;
      present.part = part;
      this.#adapt(part);
      this.#show({
        request: wanted.request,
        opened,
        part,
        rows: present.rows.subarray(0, present.count * part.width),
        rowCount: present.count,
        moving: wanted.moving,
      });
    } catch (error) {
      if (this.#present !== present) return;
      this.#close();
      // Another page, or a crash of the engine, closed the run. It is repeatable, so it starts again, once.
      const lost = error instanceof PlotError && error.kind === "run" && present.part !== null;
      if (lost && !this.#wanted) this.#wanted = { request: wanted.request, moving: wanted.moving };
      else if (!this.#wanted) this.#fail(error, wanted.request);
    }
  }

  /** The time of an answer shall come near the wanted one, on a phone as on a computer. */
  #adapt({ engineMilliseconds, done }: RunPart): void {
    if (done || !(engineMilliseconds > 0)) return;
    const factor = Math.min(4, Math.max(0.25, this.#target / engineMilliseconds));
    this.#budget = Math.round(Math.min(MOST_BUDGET, Math.max(LEAST_BUDGET, this.#budget * factor)));
  }
}
