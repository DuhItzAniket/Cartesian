import { faultClaim, runClaim, UNREAD, type Claim } from "../claims.ts";
import { NOT_LOADED, PlotError, type Engine, type FormulaNode, type RunRequest, type System, type SystemReading } from "../engine/types.ts";
import type { LineContent, Work } from "../line.ts";
import type { Covered } from "../plot/annotations.ts";
import { gridStep, type Size } from "../plot/view.ts";
import { parameterOf, type Parameter, type Project } from "../project/project.ts";
import { cameraIn, cameraOn, contains, firstCamera, rangeOf, resized, sameCamera, viewOf, type Range, type RunCamera } from "./camera.ts";
import { axesOf, choose, speedsOf, type Axes, type Column } from "./columns.ts";
import { RunFollower, type FollowedRun } from "./follower.ts";
import type { Path } from "./paint.ts";
import { firstRunView, newSystem, requestOf, type RunView, type SystemEntry } from "./system.ts";
import { usualSpeed } from "./time.ts";

/** What a run needs of a session. */
export interface SimulationHost {
  readonly engine: Engine;
  readonly project: Project;
  /** Makes one step for Undo; changes of the same group are one step. */
  change(project: Project, group?: string | null, patient?: boolean): void;
  /** The same for a change that nobody made, so there is nothing to undo. */
  amend(project: Project): void;
  /** The next change is a step of its own. */
  endGroup?(): void;
  say(notice: { readonly text: string; readonly wrong?: boolean }): void;
  /** The next answer in the line is read out once. */
  announce(): void;
}

/** Waits that are longer have a sign, in milliseconds. */
const NOTICEABLE = 150;
/** What the first line of an empty system proposes. */
export const PROPOSAL = "x'' = -x";
/** Pause in typing after which an error is shown, a former path is dotted, and new letters get their sliders. As in the session. */
const TYPING_PAUSE = 600;
const READINGS = 50;
/** A path may lag behind a value by so many milliseconds before it is dotted. As in the session. */
const LAGS = 100;
/** While a value moves, one run follows the other within a moment, and all that holds for each of them is this. */
const MOVING: Claim = { sign: "preview", subject: null, word: "Preview", rest: [], sentences: [] };

/** Counts the paths of all projects. */
let paths = 0;

/** A comparison is part of how a run is checked and not of what it is. */
const contentOf = (r: RunRequest) => JSON.stringify([r.system, r.parameters, r.end, r.rows, r.method, r.tolerance, r.absoluteTolerance, r.longestStep]);
const hasFailed = (reading: SystemReading) => !reading.ok && reading.kind === "internal";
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
  /** The last one that could be read. Its letters keep their places while somebody types. */
  #known = $state.raw<System | null>(null);
  #knownLines: readonly string[] = [];
  /** The one whose letters have sliders. Somebody who types would else see them come and go with every letter. */
  #lettered = $state.raw<System | null>(null);
  #run = $state.raw<FollowedRun | null>(null);
  /** The last one that has rows. While the end of a run is looked for it has none yet. */
  #seen = $state.raw<FollowedRun | null>(null);
  #path = $state.raw<Path | null>(null);
  #pathOf = "";
  /** The path is the one of a former system or value, for longer than LAGS. */
  stale = $state(false);
  #staleTimer: ReturnType<typeof setTimeout> | undefined;
  /** The system whose columns the path has. */
  #pathSystem: System | null = null;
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
  /** The moment that is shown, in the time of the run. Null: the last one that is computed. */
  time = $state<number | null>(null);
  /** Time of the run per second of the clock. Null: as its length needs it. */
  speed = $state<number | null>(null);

  size = $state.raw<Size | null>(null);
  /** The view that follows the run, as long as nobody has chosen another one. */
  #following = $state.raw<RunCamera | null>(null);
  get camera(): RunCamera | null {
    const { range } = this.#host.project.runView;
    return range && this.size ? cameraIn(range, this.size, this.axes?.equal ?? true) : this.#following;
  }
  /** The start is being dragged, so nothing moves below the hand. */
  holding = $state(false);
  /** The tools that lie over the picture on phones. What the view shows keeps out of their place. */
  tools = $state.raw<Covered | null>(null);
  #corner = $state.raw<Covered | null>(null);
  /** The button with the name of the axis to the right. No path ends under it. */
  get corner(): Covered | null {
    return this.#corner;
  }
  set corner(box: Covered | null) {
    if (JSON.stringify(box) === JSON.stringify(this.#corner)) return;
    this.#corner = box;
    // It is measured after the first picture.
    if (this.#framed) this.#framed = { ...this.#framed, complete: false };
  }
  /** What the view was made for, and whether the path was complete then. */
  #framed: { readonly axes: string; readonly text: string; readonly complete: boolean } | null = null;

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
    const known = this.#lettered;
    return known ? known.parameters.map((name, i) => ({ parameter: parameterOf(this.#host.project, name), letter: known.letters[i] })) : [];
  }
  get starts(): ReadonlySet<string> {
    return new Set((this.known?.states ?? []).flatMap((s) => s.letter ?? []));
  }
  /** The system, or the one before while its text is being typed or cannot be read. Nothing is computed for that one. */
  get known(): System | null {
    return (this.typing ? null : this.system) ?? this.#known;
  }

  /** Changes the text of the system. Without any text there is no system. */
  setLines(lines: readonly string[], group: string | null = null): void {
    const { project } = this.#host;
    const system = lines.some((line) => line.trim() !== "") ? { ...(project.system ?? newSystem()), lines } : null;
    this.#host.change({ ...project, system, runView: system ? project.runView : firstRunView }, group);
  }

  /** The same for a line that somebody types in: an error waits for a pause, and the letters are one step of Undo. */
  type(line: number, text: string): void {
    this.typing = true;
    clearTimeout(this.#typingTimer);
    this.#typingTimer = setTimeout(() => this.#pause(), TYPING_PAUSE);
    this.setLines(line < this.lines.length ? this.lines.map((l, i) => (i === line ? text : l)) : [...this.lines, text], `system ${line}`);
  }

  #pause(): void {
    clearTimeout(this.#typingTimer);
    this.typing = false;
    this.follow(this.#open);
  }

  /** The field of a line was left. One without text goes. */
  leave(line: number): void {
    this.#pause();
    this.#host.endGroup?.();
    const { lines } = this;
    if (this.editing === line) this.editing = null;
    if (lines[line]?.trim() === "") this.setLines(lines.filter((_, i) => i !== line));
  }
  /** Enter or the key Done: the open line is complete, and that of an empty system takes what it proposes. `next` opens a new one below the last. */
  finish(next = false): void {
    const { editing } = this;
    if (editing === null) return;
    if (this.lines.length === 0) this.type(0, PROPOSAL);
    this.#host.announce();
    this.leave(editing);
    if (next) this.editing = this.lines.length;
  }

  /** Moves a line up (-1) or down (1). */
  move(line: number, by: number): void {
    const lines = [...this.lines];
    const other = line + by;
    if (other < 0 || other >= lines.length) return;
    [lines[line], lines[other]] = [lines[other], lines[line]];
    if (this.editing === line) this.editing = other;
    this.setLines(lines);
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
  /** The lines from which `known` was read. */
  get knownLines(): readonly string[] {
    return this.system && !this.typing ? this.lines : this.#knownLines;
  }
  /** For numbers and the time: the present run, and for a moment the one before it, so that they do not flicker. */
  get shown(): FollowedRun | null {
    return this.#seen !== null && (this.#seen === this.run || !this.stale) ? this.#seen : null;
  }
  /** All rows that are computed, of the present or the former run. Under one number rows are only added. */
  get path(): Path | null {
    return this.#path;
  }
  get #isPresent(): boolean {
    // While a changed text is being read, or cannot be, its run is not wanted yet.
    return this.#run !== null && this.#wanted?.system === this.lines.join("\n") && contentOf(this.#run.request) === contentOf(this.#wanted);
  }

  /**
   * Called after every change of the project. Reads a new text and starts a new run from its beginning if anything about
   * it is another one. `open`: the picture is seen; otherwise nothing is computed.
   */
  follow(open: boolean): void {
    const opened = open && !this.#open;
    this.#open = open;
    if (opened) this.#rereadFailed();
    const text = this.lines.join("\n");
    if (!open || text.trim() === "") {
      this.playing = false;
      this.#follower.pause();
      if (text.trim() === "") {
        this.#forget();
        this.#known = this.#lettered = this.#run = this.#seen = this.#path = null;
      }
      return;
    }
    const { entry, reading } = this;
    if (!reading) return void this.#read(text);
    // Everything stays as it is until the pause, as while a slider moves. The line says nothing about it, because the text is
    // another one.
    if (this.typing) return;
    if (!reading.ok) return this.#forget(true);
    this.#known = this.#lettered = reading;
    this.#knownLines = this.lines;
    const wanted = requestOf(entry!, Object.fromEntries(reading.parameters.map((n) => [n, parameterOf(this.#host.project, n).value])));
    const before = this.#wanted;
    if (before && contentOf(before) === contentOf(wanted)) {
      if (opened && this.#fault === NOT_LOADED) return this.goOn();
      if (!this.#halted) this.#follower.resume();
      return;
    }
    this.#wanted = wanted;
    this.#lag();
    this.#begin();
    const saved = this.#saved;
    this.#saved = null;
    if (saved) {
      this.#follower.restore(wanted, saved).catch((error) => {
        if (error instanceof PlotError) this.#host.say({ text: `${error.message} It is computed again.` });
      });
    }
    // The same system with another value: the run follows the slider, and it is compared when the slider rests.
    const moving = before !== null && (this.holding || textOf(before) === textOf(wanted));
    if (!saved) this.#follower.start(wanted, moving);
    this.#follower.resume();
    if (!moving) this.#host.announce();
  }

  /** Nothing more comes without another change. */
  get settled(): boolean {
    const { lines, reading, run } = this;
    if (lines.length === 0) return true;
    // The picture of a former text stays until the pause.
    if (!reading || this.typing) return false;
    if (!reading.ok) return true;
    if (this.#fault !== null) return true;
    return run !== null && !run.moving && (run.part.done || this.#halted);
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
    if (this.#unheard !== null) {
      this.#rereadFailed();
      return this.follow(this.#open);
    }
    const [failed, wanted] = [this.#fault !== null, this.#wanted];
    this.#begin();
    if (failed && wanted) this.#follower.start(wanted);
    this.#follower.resume();
  }
  /** There is a connection again, for which the engine has waited. */
  retry(): void {
    if (this.#open && (this.#fault ?? this.#unheard) === NOT_LOADED) this.goOn();
  }
  /** Why the engine could not read the text, which says nothing about the text. */
  get #unheard(): string | null {
    const { reading } = this;
    return reading && !reading.ok && hasFailed(reading) ? reading.message : null;
  }
  #rereadFailed(): void {
    if ([...this.#readings.values()].some(hasFailed)) this.#readings = new Map([...this.#readings].filter(([, r]) => !hasFailed(r)));
  }

  /** Another project is shown. `saved` is the state of its run, which then goes on where it was. */
  reset(saved: Uint8Array<ArrayBuffer> | null = null): void {
    this.#forget();
    this.#run = this.#seen = this.#path = this.#known = this.#lettered = null;
    this.#pathOf = "";
    this.#framed = null;
    this.#saved = saved;
    this.editing = null;
    this.time = this.speed = this.#following = null;
    this.playing = this.stale = false;
    clearTimeout(this.#staleTimer);
    this.#staleTimer = undefined;
  }

  /** The state of the present run for a project file, or null if there is none or it is too large. One that came with a file and was not seen yet stays as it is. */
  async save(): Promise<Uint8Array<ArrayBuffer> | null> {
    if (!this.run) return this.#saved;
    return this.#follower.save().catch(() => null);
  }

  // The moment ---------------------------------------------------------------------------------------

  /** Where the track begins and ends, and how far the run is computed. Null without a run. */
  get span(): { readonly from: number; readonly to: number; readonly reached: number } | null {
    const { shown: run, path } = this;
    if (!run || !path) return null;
    const { from, end } = run.opened;
    return { from, to: run.part.endedAt ?? end, reached: path.count > 0 ? path.rows[(path.count - 1) * path.width] : from };
  }
  /** Time of the run per second of the clock. */
  get pace(): number {
    const { span, entry } = this;
    return this.speed ?? usualSpeed(span ? span.to - span.from : (entry?.end ?? 1));
  }

  /** Plays from the moment that is shown, or from the start if that is the last one. */
  play(): void {
    const { span } = this;
    if (!this.playing && span && (this.time === null || this.time === span.to)) this.time = span.from;
    this.playing = !this.playing;
  }
  /** The moment goes to `time`; the end and everything after it is the last row, also if more are computed later. */
  seek(time: number): void {
    const { span } = this;
    if (!span) return;
    const ahead = Math.sign(span.to - span.from);
    this.time = ahead * (time - span.to) >= 0 ? null : ahead * (time - span.from) <= 0 ? span.from : time;
  }
  /** By a share of the whole run. */
  step(share: number): void {
    const { span } = this;
    if (span) this.seek((this.time ?? span.reached) + share * (span.to - span.from));
  }
  /** The clock went on by so many seconds. Where the run is not computed yet, the moment waits. */
  tick(seconds: number): void {
    const { span, run } = this;
    if (!span || !run) return;
    const ahead = Math.sign(span.to - span.from);
    const next = (this.time ?? span.from) + ahead * this.pace * seconds;
    if (ahead * (next - span.reached) < 0) this.time = next;
    else if (run.part.ended !== null || run.part.done) {
      this.time = null;
      this.playing = false;
    } else if (!this.#halted) this.time = span.reached;
    else this.playing = false;
  }

  // The view -----------------------------------------------------------------------------------------

  /** The system of the path that is drawn, which may still be a former one. Its columns are those of the rows. */
  get drawn(): System | null {
    return (this.#path && this.#pathSystem) ?? this.known;
  }
  get axes(): Axes | null {
    const system = this.drawn;
    const { across, upwards } = this.#host.project.runView;
    return system && axesOf(system, across, upwards);
  }
  #view(change: Partial<RunView>, group: string | null = null, patient = false): void {
    const { project } = this.#host;
    this.#host.change({ ...project, runView: { ...project.runView, ...change } }, group, patient);
  }
  /** Other axes show the whole path again. */
  choose(axis: "across" | "upwards", column: Column): void {
    if (this.axes) this.#view({ ...choose(this.axes, axis, column), range: null });
  }
  get trail(): boolean {
    return this.#host.project.runView.path;
  }
  set trail(path: boolean) {
    this.#view({ path });
  }
  get arrows(): boolean {
    return this.#host.project.runView.directions;
  }
  set arrows(directions: boolean) {
    this.#view({ directions });
  }

  /** Views that follow each other are one step of Undo, as in space. */
  look(camera: RunCamera): void {
    if (this.size) this.#view({ range: viewOf(camera, this.size) }, "run view", true);
  }

  /** The ranges of both axes that hold the whole path. */
  #ranges(): readonly [Range, Range] | null {
    const { run, path, axes } = this;
    if (!run || !path || !axes) return null;
    const range = (c: Column): Range | null => {
      if (c.index > 0) return rangeOf(run.part, path, c.index);
      const ends = [run.opened.from, run.part.endedAt ?? run.opened.end];
      return [Math.min(...ends), Math.max(...ends)];
    };
    const ups = axes.upwards.flatMap((c) => [range(c) ?? []].filter((r): r is Range => r.length === 2));
    const x = range(axes.across);
    return x && ups.length > 0 ? [x, [Math.min(...ups.map((r) => r[0])), Math.max(...ups.map((r) => r[1]))]] : null;
  }

  /** Shows the whole path. The view follows the run again. */
  showAll(): void {
    if (this.#host.project.runView.range) this.#view({ range: null });
    this.#framed = null;
    if (this.size && !this.run) this.#following = firstCamera(this.size);
    this.frame();
  }

  /**
   * Called after every change of the run, the axes and the size. The view follows the first run of a system on these axes
   * until its path is complete. Later a value moves the path and not the view, unless the path leaves it and the value
   * rests. A view that the user has chosen stays.
   */
  frame(): void {
    const { size, run, axes } = this;
    if (!size) return;
    const camera = (this.#following ??= firstCamera(size));
    if (!run || run.rowCount === 0 || !axes) return;
    const shown = JSON.stringify([axes.across.name, axes.upwards.map((c) => c.name)]);
    if (this.holding) return;
    // Another start is a value, also if it stands in a line.
    const text = textOf({ ...run.request, system: this.drawn!.statements.filter((s) => s.role !== "start").map((s) => s.text).join("\n") });
    const { project } = this.#host;
    // A text with other unknowns has other axes, and the chosen part belongs to the former ones.
    if (this.#framed && this.#framed.axes !== shown && project.runView.range) this.#host.amend({ ...project, runView: { ...project.runView, range: null } });
    const ranges = this.#ranges();
    if (!ranges) return;
    const settled = this.#framed?.axes === shown && this.#framed.text === text && this.#framed.complete;
    if (!settled || (!run.moving && !contains(viewOf(camera, size), ...ranges))) {
      const roof = axes.across.kind === "time";
      let next = cameraOn(...ranges, size, axes.equal, { roof });
      const { tools, corner } = this;
      const aside = tools && this.#isUnder(tools, next, size, axes) ? size.width - tools.left + 8 : 0;
      if (aside > 0) next = cameraOn(...ranges, size, axes.equal, { roof, aside });
      if (corner && this.#isUnder(corner, next, size, axes, true)) next = cameraOn(...ranges, size, axes.equal, { roof, aside, below: size.height - corner.top + 8 });
      if (!sameCamera(next, camera)) this.#following = next;
    }
    this.#framed = { axes: shown, text, complete: settled || run.part.ended !== null };
  }

  /** The path, or of it only the `ends` with their rings, or the arrow of the speed at the start would lie under this box. */
  #isUnder(tools: Covered, camera: RunCamera, size: Size, axes: Axes, ends = false): boolean {
    const path = this.#path!;
    const px = (x: number) => size.width / 2 + (x - camera.x) / camera.across;
    const py = (y: number) => size.height / 2 - (y - camera.y) / camera.upwards;
    const ring = ends ? 8 : 0;
    const isIn = (x: number, y: number) => x > tools.left - ring && x < tools.left + tools.width + ring && y > tools.top - ring && y < tools.top + tools.height + ring;
    const at = (row: number, column: number) => path.rows[row * path.width + column];
    const { across, upwards } = axes;
    for (const c of upwards) for (let r = 0; r < path.count; r += ends ? Math.max(1, path.count - 1) : 1) if (isIn(px(at(r, across.index)), py(at(r, c.index)))) return true;
    const speeds = this.speeds;
    const time = speeds && this.arrowTime(camera);
    return speeds !== null && time !== null && isIn(px(at(0, across.index) + time * at(0, speeds[0])), py(at(0, upwards[0].index) + time * at(0, speeds[1])));
  }

  /** Columns of the speed, if the picture shows the place of a point. */
  get speeds(): readonly [number, number] | null {
    const { drawn, axes } = this;
    return drawn && axes && speedsOf(drawn, axes);
  }
  /** The time in which a point goes as far as its arrow is long: 1, 2 or 5 times a power of ten, for at most 100 pixels. */
  arrowTime(camera: RunCamera): number | null {
    const facts = this.shown?.part.facts;
    const { speeds } = this;
    if (!speeds || !facts) return null;
    const fastest = Math.max(...speeds.flatMap((c) => [Math.abs(facts[c - 1].low), Math.abs(facts[c - 1].high)]).filter(Number.isFinite));
    return fastest > 0 ? gridStep((100 * camera.across) / fastest / 2.5, 1) : 1;
  }

  /** The picture got a size. */
  resize(size: Size): void {
    const before = this.size;
    this.size = size;
    if (before && this.#following) this.#following = resized(this.#following, before, size, this.axes?.equal ?? true);
    if (this.#framed) this.#framed = { ...this.#framed, complete: false };
    this.frame();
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

  /** The same for a page on which values move: the word stays at its place until they rest, and goes while somebody types. */
  get calmLine(): LineContent {
    const { line, shown, reading } = this;
    // The words would come and go with every letter.
    if (this.typing) return { ...line, claim: null, passing: true };
    const moves = reading?.ok === true && this.#fault === null && shown !== null && (shown.moving || (!this.run && (this.holding || textOf(shown.request) === (this.#wanted && textOf(this.#wanted)))));
    return moves ? { ...line, claim: MOVING, passing: true } : line;
  }

  #claim(): Claim | null {
    const { reading, system, run } = this;
    if (this.#unheard !== null) return faultClaim(this.#unheard);
    if (reading && !reading.ok) return reading.kind === "empty" ? null : UNREAD;
    if (this.#fault !== null) return faultClaim(this.#fault);
    // Of a former run nothing is stated.
    if (!system || !run) return null;
    const claim = runClaim(run.part, { system, moving: run.moving, halted: this.#halted });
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
    this.#wait();
  }
  /** Something is computed. If it takes long, the line says so and offers to stop it. */
  #wait(): void {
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

  /** Something else is wanted now. If its path is not there soon, the present one is dotted. */
  #lag(): void {
    this.#staleTimer ??= setTimeout(() => {
      this.#staleTimer = undefined;
      this.stale = this.#path !== null && this.#seen !== this.run;
    }, LAGS);
  }

  #show(run: FollowedRun): void {
    this.#run = run;
    // A former run can answer after the change, and its end says nothing about the one that is waited for. The one that is
    // compared begins by itself when a value rests.
    if (this.#isPresent && run.part.done) this.#onTime();
    else if (this.#isPresent && !run.moving && !this.#halted) this.#wait();
    if (run.rowCount === 0) return;
    this.#seen = run;
    // While a value moves, every run is a little late when it comes. As long as they come, the picture follows.
    clearTimeout(this.#staleTimer);
    this.#staleTimer = undefined;
    this.stale = false;
    if (this.#seen !== this.run) this.#lag();
    // A run with the same content has the same rows. So the one that is compared goes on with the path of the one before it,
    // which was not, and nothing vanishes for a moment.
    const content = contentOf(run.request);
    const same = this.#path !== null && this.#pathOf === content;
    if (!same || run.rowCount > this.#path!.count) this.#path = { id: same ? this.#path!.id : ++paths, rows: run.rows, count: run.rowCount, width: run.part.width };
    this.#pathOf = content;
    const reading = this.#readings.get(run.request.system);
    if (reading?.ok) this.#pathSystem = reading;
  }
  #fail(error: unknown): void {
    this.#fault = error instanceof Error ? error.message : String(error);
    this.#onTime();
  }
  /** There is nothing to compute. The run that was there stays as a former one, and is dotted `atOnce` if the line says why. */
  #forget(atOnce = false): void {
    if (this.#wanted) this.#follower.stop();
    this.#wanted = null;
    if (atOnce) {
      clearTimeout(this.#staleTimer);
      this.#staleTimer = undefined;
      this.stale = this.#path !== null;
    } else this.#lag();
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
    if (!hasFailed(reading)) this.#rereadFailed();
    this.#readings = new Map([...[...this.#readings].filter(([t]) => t !== text).slice(1 - READINGS), [text, reading]]);
    this.follow(this.#open);
  }
}
