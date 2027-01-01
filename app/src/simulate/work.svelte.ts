import { faultClaim, runClaim, UNREAD, type Claim } from "../claims.ts";
import { PlotError, type Engine, type FormulaNode, type RunRequest, type System, type SystemReading } from "../engine/types.ts";
import type { LineContent, Work } from "../line.ts";
import { parameterOf, type Parameter, type Project } from "../project/project.ts";
import { RunFollower, type FollowedRun } from "./follower.ts";
import { newSystem, requestOf, type SystemEntry } from "./system.ts";

/** What a run needs of a session. */
export interface SimulationHost {
  readonly engine: Engine;
  readonly project: Project;
  /** Makes one step for Undo; changes of the same group are one step. */
  change(project: Project, group?: string | null): void;
  say(notice: { readonly text: string; readonly wrong?: boolean }): void;
  /** The next answer in the line is read out once. */
  announce(): void;
}

/** Waits that are longer have a sign, in milliseconds. */
const NOTICEABLE = 150;
/** Pause in typing after which an error is shown. As in the session. */
const TYPING_PAUSE = 700;
const READINGS = 50;

/** A comparison is part of how a run is checked and not of what it is. */
const contentOf = (r: RunRequest) => JSON.stringify([r.system, r.parameters, r.end, r.rows, r.method, r.tolerance, r.absoluteTolerance, r.longestStep]);
const textOf = (r: RunRequest) => contentOf({ ...r, parameters: {} });

/**
 * The system of the project, its run, and how the picture shows it. The project holds the text and the values; nothing here
 * is saved, apart from the state of the run if the project is saved into a file. It computes nothing itself.
 */
export class SimulationWork {
  readonly #host: SimulationHost;
  readonly #follower: RunFollower;
  #readings = $state.raw<ReadonlyMap<string, SystemReading>>(new Map());
  readonly #asked = new Set<string>();
  #run = $state.raw<FollowedRun | null>(null);
  /** What the engine was asked for last. Null while there is nothing to compute. */
  #wanted = $state.raw<RunRequest | null>(null);
  #fault = $state.raw<string | null>(null);
  #late = $state(false);
  #halted = $state(false);
  #saved: Uint8Array<ArrayBuffer> | null = null;
  #open = false;
  #lateTimer: ReturnType<typeof setTimeout> | undefined;
  #typingTimer: ReturnType<typeof setTimeout> | undefined;

  /** The line of the system whose field is open. `lines.length` stands for the empty one at the end. */
  editing = $state<number | null>(null);
  typing = $state(false);
  /** The clock of the picture goes. */
  playing = $state(false);
  /** The row that is shown as the present moment. */
  at = $state(0);
  /** Seconds of the run per second of the clock. */
  speed = $state(1);
  /** Columns of the rows on both axes: 0 is the time, then states and quantities. Null: chosen by the picture. */
  across = $state<number | null>(null);
  upwards = $state<number | null>(null);
  trail = $state(true);
  arrows = $state(false);

  constructor(host: SimulationHost) {
    this.#host = host;
    this.#follower = new RunFollower(
      host.engine,
      (run) => this.#show(run),
      (error) => this.#fail(error),
    );
  }

  // The system ---------------------------------------------------------------------------------------

  get entry(): SystemEntry | null {
    return this.#host.project.system;
  }
  get lines(): readonly string[] {
    return this.entry?.lines ?? [];
  }
  /** How the engine reads the text. Null while it does, and without a text. */
  get reading(): SystemReading | null {
    return this.#readings.get(this.lines.join("\n")) ?? null;
  }
  get system(): System | null {
    const { reading } = this;
    return reading?.ok ? reading : null;
  }

  /** The letters of the system with their values, for sliders. Those of `starts` are start values, such as x'(0). */
  get letters(): readonly { readonly parameter: Parameter; readonly letter: FormulaNode }[] {
    const { system } = this;
    return system ? system.parameters.map((name, i) => ({ parameter: parameterOf(this.#host.project, name), letter: system.letters[i] })) : [];
  }
  get starts(): ReadonlySet<string> {
    return new Set((this.system?.states ?? []).flatMap((s) => s.letter ?? []));
  }

  /** Changes the text of the system. Without any text there is no system. */
  setLines(lines: readonly string[], group: string | null = null): void {
    const { project } = this.#host;
    const system = lines.some((line) => line.trim() !== "") ? { ...(project.system ?? newSystem()), lines } : null;
    this.#host.change({ ...project, system }, group);
  }

  /** The same for a line that somebody types in: an error waits for a pause, and the letters are one step of Undo. */
  type(line: number, text: string): void {
    this.typing = true;
    clearTimeout(this.#typingTimer);
    this.#typingTimer = setTimeout(() => (this.typing = false), TYPING_PAUSE);
    this.setLines(line < this.lines.length ? this.lines.map((l, i) => (i === line ? text : l)) : [...this.lines, text], `system ${line}`);
  }

  /** End, rows, method and tolerances. */
  adjust(change: Partial<Omit<SystemEntry, "lines">>, group: string | null = null): void {
    const { project } = this.#host;
    if (project.system) this.#host.change({ ...project, system: { ...project.system, ...change } }, group);
  }

  // The run ------------------------------------------------------------------------------------------

  /** The run of the present system and values, as far as it is computed. */
  get run(): FollowedRun | null {
    return this.#isPresent ? this.#run : null;
  }
  /** The run before the last change. It may be shown dotted and grey, and nothing is stated about it. */
  get former(): FollowedRun | null {
    return this.#isPresent ? null : this.#run;
  }
  get #isPresent(): boolean {
    return this.#run !== null && this.#wanted !== null && contentOf(this.#run.request) === contentOf(this.#wanted);
  }

  /**
   * Called after every change of the project. Reads a new text and starts a new run from its beginning if anything about
   * it is another one. `open`: the picture is seen; otherwise nothing is computed.
   */
  follow(open: boolean): void {
    this.#open = open;
    const text = this.lines.join("\n");
    if (!open || text.trim() === "") {
      this.playing = false;
      this.#follower.pause();
      if (text.trim() === "") this.#forget();
      return;
    }
    const { entry, reading } = this;
    if (!reading) return void this.#read(text);
    if (!reading.ok) return this.#forget();
    const wanted = requestOf(entry!, Object.fromEntries(reading.parameters.map((n) => [n, parameterOf(this.#host.project, n).value])));
    const before = this.#wanted;
    if (before && contentOf(before) === contentOf(wanted)) {
      if (!this.#halted) this.#follower.resume();
      return;
    }
    this.#wanted = wanted;
    this.#begin();
    const saved = this.#saved;
    this.#saved = null;
    if (saved) {
      this.#follower.restore(wanted, saved).catch((error) => {
        if (error instanceof PlotError) this.#host.say({ text: `${error.message} It is computed again.` });
      });
    }
    // The same system with another value: the run follows the slider, and it is compared when the slider rests.
    const moving = before !== null && textOf(before) === textOf(wanted);
    if (!saved) this.#follower.start(wanted, moving);
    this.#follower.resume();
    if (!moving) this.#host.announce();
  }

  /** The comparison that was left out because it takes long. */
  compare(): void {
    if (!this.#wanted) return;
    this.#begin();
    this.#follower.start({ ...this.#wanted, compare: "always" });
    this.#host.announce();
  }

  /** Halts the computation. What is there stays, and `goOn` continues it. */
  halt(): void {
    this.#halted = true;
    this.#follower.pause();
    this.#onTime();
  }
  goOn(): void {
    this.#begin();
    this.#follower.resume();
  }

  /** Another project is shown. `saved` is the state of its run, which then goes on where it was. */
  reset(saved: Uint8Array<ArrayBuffer> | null = null): void {
    this.#forget();
    this.#run = null;
    this.#saved = saved;
    this.editing = this.across = this.upwards = null;
    this.playing = false;
    this.at = 0;
    this.speed = 1;
  }

  /** The state of the present run for a project file, or null if there is none or it is too large. */
  async save(): Promise<Uint8Array<ArrayBuffer> | null> {
    if (!this.run) return null;
    return this.#follower.save().catch(() => null);
  }

  // The line -----------------------------------------------------------------------------------------

  /** What the line below the picture says. */
  get line(): LineContent {
    return {
      claim: this.#claim(),
      about: "",
      work: this.#work(),
      passing: !this.run?.part.done || this.run.moving,
      act: (action) => {
        if (action === "compare") this.compare();
        else if (action === "resume") this.goOn();
      },
    };
  }

  #claim(): Claim | null {
    const { reading, system, run } = this;
    if (reading && !reading.ok) return this.typing || reading.kind === "empty" ? null : UNREAD;
    if (this.#fault !== null) return faultClaim(this.#fault);
    // Of a former run nothing is stated.
    if (!system || !run) return null;
    const claim = runClaim(run.part, { system, moving: run.moving });
    return this.#halted && !run.part.done ? { ...claim, action: { kind: "resume", label: "Go on" } } : claim;
  }

  #work(): Work | null {
    if (!this.#late || this.#halted) return null;
    const part = this.run?.part;
    return { name: part?.phase === "comparing" ? "Comparing with a finer run" : "Computing", share: part?.share ?? null, stop: () => this.halt() };
  }

  #begin(): void {
    this.#fault = null;
    this.#halted = false;
    if (this.#late || this.#lateTimer !== undefined) return;
    this.#lateTimer = setTimeout(() => {
      this.#lateTimer = undefined;
      this.#late = true;
    }, NOTICEABLE);
  }
  #onTime(): void {
    clearTimeout(this.#lateTimer);
    this.#lateTimer = undefined;
    this.#late = false;
  }

  #show(run: FollowedRun): void {
    this.#run = run;
    if (run.part.done) this.#onTime();
  }
  #fail(error: unknown): void {
    this.#fault = error instanceof Error ? error.message : String(error);
    this.#onTime();
  }
  /** There is nothing to compute. The run that was there stays as a former one. */
  #forget(): void {
    if (this.#wanted) this.#follower.stop();
    this.#wanted = null;
    this.#fault = null;
    this.#halted = false;
    this.#onTime();
  }

  async #read(text: string): Promise<void> {
    if (this.#asked.has(text)) return;
    this.#asked.add(text);
    let reading: SystemReading;
    try {
      reading = await this.#host.engine.readSystem(text);
    } catch (error) {
      const kind = error instanceof PlotError ? error.kind : "internal";
      reading = { ok: false, kind, position: null, opening: null, line: null, message: error instanceof Error ? error.message : String(error), advice: "", proposals: [] };
    }
    this.#asked.delete(text);
    this.#readings = new Map([...[...this.#readings].filter(([t]) => t !== text).slice(1 - READINGS), [text, reading]]);
    this.follow(this.#open);
  }
}
