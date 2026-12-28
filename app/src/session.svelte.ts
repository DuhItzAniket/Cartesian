import { files } from "#files";
import { settings } from "./appearance/settings.svelte.ts";
import { PlotError, type Engine, type Formula, type FormulaNode, type PlotRequest, type PlotResult, type Problem, type Reading, type Tile, type TileBounds } from "./engine/types.ts";
import { addRecent, keep, load, recentFiles, type Recent } from "./files/store.ts";
import { lineOf } from "./formula/text.ts";
import { boundsOf } from "./plot/cells.ts";
import type { Curve } from "./plot/draw.ts";
import { cameraOnAll, extent } from "./plot/fit.ts";
import { LatestPlot } from "./plot/latest.ts";
import { cameraOn, endsOf, firstCamera, sameView, viewOf, type Camera, type Size } from "./plot/view.ts";
import { readProject, writeProject } from "./project/format.ts";
import { History } from "./project/history.ts";
import {
  addEquation, changeEquation, changeParameter, MOST_EQUATIONS, moveEquation, newEquation, newProject, parameterOf,
  removeEquation, type Equation, type Parameter, type Project,
} from "./project/project.ts";

/** What the page knows about an equation at this moment. */
export type State =
  | { readonly kind: "empty" }
  | { readonly kind: "reading" }
  | { readonly kind: "hidden"; readonly formula: Formula }
  /** The text cannot be read. */
  | { readonly kind: "problem"; readonly problem: Problem }
  /** The engine refused the plot. */
  | { readonly kind: "refused"; readonly formula: Formula; readonly message: string }
  /** No result yet for this equation. */
  | { readonly kind: "plotting"; readonly formula: Formula }
  | { readonly kind: "stopped"; readonly formula: Formula }
  /** The result belongs to the equation; `moved` if the view is already another one. */
  | { readonly kind: "enclosed"; readonly formula: Formula; readonly result: PlotResult; readonly moved: boolean };

interface Answer {
  readonly request: PlotRequest;
  readonly result: PlotResult | null;
  readonly error: PlotError | null;
}

export type Tool = "select" | "pan" | "zoom" | "trace";
export interface Notice {
  readonly text: string;
  readonly lines?: readonly string[];
  readonly undo?: boolean;
  readonly wrong?: boolean;
}

/** Answers faster than this are shown without a word about waiting; the page would flicker otherwise. */
const NOTICEABLE = 100;
/** Pause in typing after which an error is shown. */
const TYPING_PAUSE = 700;

/** Equation, values, method and depth: two requests with the same content differ in the view only. */
const contentOf = (r: PlotRequest) => JSON.stringify([r.equation, r.parameters, r.method, r.depth]);

export class Session {
  readonly engine: Engine;
  readonly #history: History<Project>;
  project = $state.raw<Project>(newProject());
  canUndo = $state(false);
  canRedo = $state(false);
  /** The first page with examples is shown instead of the project. */
  start = $state(true);
  selected = $state<number | null>(null);
  /** The equation whose text field is open. */
  editing = $state<number | null>(null);
  /** Line for a new equation; it enters the project with its first letter. */
  draft = $state.raw<Equation | null>(null);
  typing = $state<number | null>(null);
  tool = $state<Tool>("select");
  size = $state.raw<Size | null>(null);
  tile = $state.raw<{ id: number; content: string; tile: Tile; bounds: TileBounds } | null>(null);
  trace = $state.raw<{ id: number; tile: Tile } | null>(null);
  notice = $state.raw<Notice | null>(null);
  dialog = $state<"export" | "settings" | "help" | "commands" | "details" | null>(null);
  /** False if the explanation of the tiles has no free corner; the status line shows it then. */
  legendInPlot = $state(false);
  recent = $state.raw<Recent[]>(recentFiles());
  fileName = $state<string | null>(null);
  engineVersion = $state("unknown");
  #saved = $state.raw<Project | null>(null);
  /** The project that `fileName` belongs to. */
  #fileOf = 0;

  #readings = $state.raw<ReadonlyMap<string, Reading>>(new Map());
  #answers = $state.raw<ReadonlyMap<number, Answer>>(new Map());
  #late = $state.raw<ReadonlySet<number>>(new Set());
  #stopped = $state.raw<ReadonlyMap<number, string>>(new Map());
  /** Text of every equation when it could be read last. */
  readonly #readable = new Map<number, string>();
  readonly #plots = new Map<number, LatestPlot>();
  readonly #asked = new Map<number, string>();
  readonly #timers = new Map<number, ReturnType<typeof setTimeout>>();
  #typingTimer: ReturnType<typeof setTimeout> | undefined;
  #noticeTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(engine: Engine) {
    this.engine = engine;
    const last = load("project");
    let project = newProject();
    if (last) {
      try {
        ({ project } = readProject(last));
        this.start = false;
      } catch {
        // The copy is of no use; the first page is shown.
      }
    }
    this.#history = new History(project);
    this.#take();
    this.selected = project.equations[0]?.id ?? null;
    this.#saved = null;
  }

  // Changes ------------------------------------------------------------------------------------------

  change(next: Project, group: string | null = null): void {
    this.#history.change(next, group);
    this.#take();
  }

  endGroup = () => this.#history.endGroup();

  undo(): void {
    this.#history.undo();
    this.#afterJump();
  }

  redo(): void {
    this.#history.redo();
    this.#afterJump();
  }

  #afterJump(): void {
    this.#take();
    this.notice = null;
    // Undo can lead back to the project before. It must not be saved into the file of the other one.
    if (this.fileName !== null && this.project.document !== this.#fileOf) this.#unfile();
    if (!this.project.equations.some((e) => e.id === this.selected)) this.selected = this.project.equations[0]?.id ?? null;
    if (this.editing !== this.draft?.id && !this.project.equations.some((e) => e.id === this.editing)) this.editing = null;
  }

  #take(): void {
    this.project = this.#history.present;
    this.canUndo = this.#history.canUndo;
    this.canRedo = this.#history.canRedo;
    // Undo can bring an equation back whose line is still open as a new one.
    if (this.draft && this.project.equations.some((e) => e.id === this.draft!.id)) this.draft = null;
  }

  // Equations ----------------------------------------------------------------------------------------

  /** The equations of the project and the line that is being filled in. */
  readonly lines = $derived<readonly Equation[]>(this.draft ? [...this.project.equations, this.draft] : this.project.equations);
  readonly full = $derived(this.project.equations.length >= MOST_EQUATIONS);

  numberOf = (id: number) => this.lines.findIndex((e) => e.id === id) + 1;
  equation = (id: number | null) => this.lines.find((e) => e.id === id) ?? null;
  widthOf = (e: Equation) => e.width ?? settings.choices.curveWidth;

  openDraft(): void {
    if (this.full) {
      this.say({ text: `A project holds ${MOST_EQUATIONS} equations. Delete one to add another.` });
      return;
    }
    this.draft ??= newEquation("", this.project.equations);
    this.editing = this.selected = this.draft.id;
  }

  type(id: number, text: string): void {
    if (this.draft?.id === id) {
      if (text.trim() === "") return;
      const equation = { ...this.draft, text };
      this.draft = null;
      const tilesOf = this.project.equations.length === 0 ? id : this.project.tilesOf;
      this.change({ ...this.project, equations: [...this.project.equations, equation], tilesOf }, `text ${id}`);
    } else {
      this.change(changeEquation(this.project, id, { text }), `text ${id}`);
    }
    this.typing = id;
    clearTimeout(this.#typingTimer);
    this.#typingTimer = setTimeout(() => (this.typing = null), TYPING_PAUSE);
  }

  /** The text field was left. An equation without text disappears. */
  leave(id: number): void {
    if (this.typing === id) this.typing = null;
    this.endGroup();
    if (this.editing === id) this.editing = null;
    if (this.draft?.id === id) {
      this.draft = null;
      if (this.selected === id) this.selected = this.project.equations.at(-1)?.id ?? null;
    } else if (this.equation(id)?.text.trim() === "") this.remove(id, false);
  }

  /** Enter keeps the equation and opens the next line. */
  finish(id: number): void {
    const last = this.project.equations.at(-1)?.id === id;
    this.leave(id);
    if (last && !this.full) this.openDraft();
  }

  select(id: number): void {
    this.selected = id;
    if (this.trace && this.trace.id !== id) this.trace = null;
  }

  add(text: string): void {
    const { project, id } = addEquation(this.project, text);
    if (id === null) this.openDraft();
    else {
      this.change(project);
      this.select(id);
    }
  }

  duplicate(id: number): void {
    const from = this.equation(id);
    if (!from) return;
    const { project, id: copy } = addEquation(this.project, from.text);
    if (copy === null) return this.openDraft();
    const { method, depth, width } = from;
    this.change(changeEquation(project, copy, { method, depth, width }));
    this.select(copy);
  }

  remove(id: number, tell = true): void {
    const number = this.numberOf(id);
    const at = this.project.equations.findIndex((e) => e.id === id);
    this.change(removeEquation(this.project, id));
    if (this.editing === id) this.editing = null;
    if (this.selected === id) this.selected = (this.project.equations[at] ?? this.project.equations.at(-1))?.id ?? null;
    if (tell) this.say({ text: `Equation ${number} was deleted.`, undo: true });
  }

  move(id: number, by: number): void {
    this.change(moveEquation(this.project, id, by));
  }

  adjust(id: number, change: Partial<Omit<Equation, "id">>, group: string | null = null): void {
    this.change(changeEquation(this.project, id, change), group);
  }

  // Parameters ---------------------------------------------------------------------------------------

  /** The letters of all equations that can be read, with their values. */
  readonly parameters = $derived.by<readonly { parameter: Parameter; letter: FormulaNode }[]>(() => {
    const letters = new Map<string, FormulaNode>();
    for (const e of this.project.equations) {
      const reading = this.#readings.get(e.text);
      if (reading?.ok) reading.parameters.forEach((name, i) => letters.set(name, reading.letters[i]));
    }
    return [...letters]
      .sort(([a], [b]) => a.localeCompare(b, "en"))
      .map(([name, letter]) => ({ parameter: parameterOf(this.project, name), letter }));
  });

  setParameter(name: string, change: Partial<Omit<Parameter, "name">>): void {
    this.change(changeParameter(this.project, name, change), `parameter ${name}`);
  }

  // View ---------------------------------------------------------------------------------------------

  readonly camera = $derived<Camera | null>(this.project.camera);
  readonly view = $derived(this.camera && this.size ? viewOf(this.camera, this.size) : null);
  /** Ends of the view as text. */
  readonly ends = $derived(this.view && { x: endsOf(this.view.xMin, this.view.xMax), y: endsOf(this.view.yMin, this.view.yMax) });

  /** The plot got a size. The first one decides about the first view, which is no change of the user. */
  resize(size: Size): void {
    this.size = size;
    const { camera, range } = this.project;
    if (camera && !range) return;
    this.#history.amend({ ...this.project, camera: range ? cameraOn(range, size) : firstCamera(size), range: null });
    this.#take();
  }

  look(camera: Camera, group: string | null = "view"): void {
    this.change({ ...this.project, camera, range: null }, group);
  }

  reset(): void {
    if (this.size) this.look(firstCamera(this.size), null);
  }

  /** Shows all visible curves as a whole. */
  async fit(): Promise<void> {
    if (!this.size) return;
    const requests = this.project.equations.flatMap((e) => (e.shown ? (this.#requestOf(e) ?? []) : []));
    if (requests.length === 0) return this.reset();
    try {
      const extents = await Promise.all(requests.map((r) => extent(this.engine, r)));
      this.look(cameraOnAll(extents, this.size), null);
    } catch (error) {
      this.say({ text: messageOf(error), wrong: true });
    }
  }

  // Reading and plotting -----------------------------------------------------------------------------

  /** Reads new texts and asks for plots. Called in an effect, so that it runs after every change. */
  follow(): void {
    for (const { text } of this.lines) if (text.trim() !== "" && !this.#readings.has(text)) void this.#read(text);
    if (this.start) return;
    const present = new Set(this.project.equations.map((e) => e.id));
    for (const id of this.#plots.keys()) if (!present.has(id)) this.#forget(id);
    for (const e of this.project.equations) this.#plot(e);
  }

  readonly #reading = new Set<string>();

  /** Reads a text that need not belong to the project. */
  async read(text: string): Promise<void> {
    if (!this.#readings.has(text)) await this.#read(text);
  }

  async #read(text: string): Promise<void> {
    if (this.#reading.has(text)) return;
    this.#reading.add(text);
    let reading: Reading;
    try {
      reading = await this.engine.read(text);
    } catch (error) {
      const kind = error instanceof PlotError ? error.kind : "internal";
      reading = { ok: false, kind, position: null, opening: null, message: messageOf(error), advice: "", proposals: [] };
    }
    this.#reading.delete(text);
    // A failure of the engine is not a property of the text, so it is asked again next time.
    const known = [...this.#readings].filter(([t, r]) => t !== text && (r.ok || r.kind !== "internal")).slice(-200);
    this.#readings = new Map([...known, [text, reading]]);
  }

  reading = (text: string): Reading | null => this.#readings.get(text) ?? null;

  #requestOf(e: Equation): PlotRequest | null {
    const reading = this.#readings.get(e.text);
    if (!reading?.ok || !this.view) return null;
    const parameters = Object.fromEntries(reading.parameters.map((n) => [n, parameterOf(this.project, n).value]));
    const { method, depth } = e;
    return { equation: e.text, parameters, view: this.view, depth, method, tiles: this.project.tilesOf === e.id };
  }

  #plot(e: Equation): void {
    const request = e.shown ? this.#requestOf(e) : null;
    const plots = this.#plots.get(e.id) ?? new LatestPlot(this.engine, (o) => this.#receive(e.id, o));
    this.#plots.set(e.id, plots);
    if (request) this.#readable.set(e.id, e.text);
    const key = request ? JSON.stringify([contentOf(request), request.view, request.tiles]) : "";
    if (key === this.#asked.get(e.id)) return;
    this.#asked.set(e.id, key);
    if (this.#stopped.has(e.id)) {
      const stopped = new Map(this.#stopped);
      stopped.delete(e.id);
      this.#stopped = stopped;
    }
    this.#setLate(e.id, false);
    clearTimeout(this.#timers.get(e.id));
    if (!request) {
      plots.cancel();
      return;
    }
    const answered = this.#answers.get(e.id)?.request;
    const enough =
      answered && contentOf(answered) === contentOf(request) && sameView(answered.view, request.view) && (answered.tiles || !request.tiles);
    if (enough) {
      plots.cancel();
      return;
    }
    this.#timers.set(e.id, setTimeout(() => this.#setLate(e.id, true), NOTICEABLE));
    plots.request(request);
  }

  #receive(id: number, outcome: { request: PlotRequest } & ({ result: PlotResult } | { error: unknown })): void {
    const { request } = outcome;
    const result = "result" in outcome ? outcome.result : null;
    const error = "error" in outcome ? asPlotError(outcome.error) : null;
    if (result) this.engineVersion = result.engineVersion;
    this.#answers = new Map([...this.#answers, [id, { request, result, error }]]);
    if (JSON.stringify([contentOf(request), request.view, request.tiles]) === this.#asked.get(id)) {
      clearTimeout(this.#timers.get(id));
      this.#setLate(id, false);
    }
  }

  #setLate(id: number, late: boolean): void {
    if (this.#late.has(id) === late) return;
    const next = new Set(this.#late);
    if (late) next.add(id);
    else next.delete(id);
    this.#late = next;
  }

  #forget(id: number): void {
    this.#plots.get(id)?.cancel();
    this.#plots.delete(id);
    this.#asked.delete(id);
    clearTimeout(this.#timers.get(id));
    this.#setLate(id, false);
    const answers = new Map(this.#answers);
    answers.delete(id);
    this.#answers = answers;
  }

  /** Ends the running plots. They start again with the next change or with `resume`. */
  stop(): void {
    const stopped = new Map(this.#stopped);
    for (const id of this.#late) {
      this.#plots.get(id)?.cancel();
      stopped.set(id, "");
    }
    this.#stopped = stopped;
    this.#late = new Set();
  }

  get known(): unknown {
    return this.#readings;
  }

  resume(id: number): void {
    this.#asked.delete(id);
    const stopped = new Map(this.#stopped);
    stopped.delete(id);
    this.#stopped = stopped;
    this.follow();
  }

  state(e: Equation): State {
    if (e.text.trim() === "") return { kind: "empty" };
    const reading = this.#readings.get(e.text);
    if (!reading) return { kind: "reading" };
    if (!reading.ok) return { kind: "problem", problem: reading };
    const formula = reading;
    if (!e.shown) return { kind: "hidden", formula };
    if (this.#stopped.has(e.id)) return { kind: "stopped", formula };
    const answer = this.#answers.get(e.id);
    const wanted = this.#requestOf(e);
    if (!answer || !wanted || contentOf(answer.request) !== contentOf(wanted)) return { kind: "plotting", formula };
    if (answer.error) return { kind: "refused", formula, message: answer.error.message };
    const moved = !sameView(answer.request.view, wanted.view);
    return { kind: "enclosed", formula, result: answer.result!, moved };
  }

  readonly states = $derived<ReadonlyMap<number, State>>(new Map(this.lines.map((e) => [e.id, this.state(e)])));
  /** An answer is taking so long that the page must say so. */
  readonly busy = $derived(this.#late.size > 0);
  /** Every equation has its answer for the present view. For the tests and for descriptions. */
  readonly settled = $derived(
    this.lines.every((e) => {
      const state = this.states.get(e.id)!;
      return state.kind !== "reading" && state.kind !== "plotting" && !(state.kind === "enclosed" && state.moved);
    }),
  );
  isLate = (id: number) => this.#late.has(id);

  /** The curves in the picture. A former result is dotted as soon as it is clear that a new one takes time. */
  readonly curves = $derived.by<readonly Curve[]>(() =>
    this.project.equations.flatMap((e, i): Curve[] => {
      const state = this.states.get(e.id);
      const result = this.#answers.get(e.id)?.result;
      if (!result || !state || !e.shown || state.kind === "empty") return [];
      const old = state.kind === "problem" || state.kind === "refused" || state.kind === "stopped" || (state.kind === "plotting" && this.isLate(e.id));
      return [{ number: i + 1, colour: e.colour, width: this.widthOf(e), result, stale: old }];
    }),
  );

  /** What the dotted lines are, or null if there is none. */
  readonly former = $derived.by(() => {
    const old = this.curves.filter((c) => c.stale).map((c) => c.number);
    if (old.length === 0) return null;
    return `${old.length === 1 ? "Equation" : "Equations"} ${old.join(", ")} before the last change`;
  });

  /** The result whose empty tiles are tinted. */
  readonly tiles = $derived.by<{ id: number; number: number; result: PlotResult } | null>(() => {
    const id = this.project.tilesOf;
    const curve = this.curves.find((c) => c.number === (id === null ? 0 : this.numberOf(id)));
    if (!curve || curve.stale || !curve.result.settings.tiles) return null;
    return { id: id!, number: curve.number, result: curve.result };
  });

  lastReadable = (id: number) => this.#readable.get(id) ?? null;
  hasOldCurve = (id: number) => this.curves.some((c) => c.stale && c.number === this.numberOf(id));

  // Tiles --------------------------------------------------------------------------------------------

  showTilesOf(id: number | null): void {
    if (id !== this.project.tilesOf) this.change({ ...this.project, tilesOf: id });
  }

  toggleTiles(): void {
    const first = this.project.equations[0]?.id ?? null;
    const chosen = this.project.equations.some((e) => e.id === this.selected) ? this.selected : first;
    this.showTilesOf(this.project.tilesOf === null ? chosen : null);
  }

  useTool(tool: Tool): void {
    this.tool = tool;
    this.tile = null;
    if (tool !== "trace") this.trace = null;
  }

  async askTile(tile: Tile): Promise<void> {
    const shown = this.tiles;
    if (!shown) return;
    const { settings: request } = shown.result;
    try {
      const bounds = await this.engine.tileBounds(request, tile);
      this.tile = { id: shown.id, content: JSON.stringify([contentOf(request), request.view]), tile, bounds };
    } catch (error) {
      this.say({ text: messageOf(error), wrong: true });
    }
  }

  /** The chosen tile, as long as it belongs to the picture. */
  readonly shownTile = $derived.by(() => {
    const [chosen, shown] = [this.tile, this.tiles];
    if (!chosen || !shown || chosen.id !== shown.id) return null;
    const { settings: request } = shown.result;
    return JSON.stringify([contentOf(request), request.view]) === chosen.content ? { ...chosen, number: shown.number } : null;
  });

  readonly traced = $derived.by(() => {
    const at = this.trace;
    const state = at && this.states.get(at.id);
    if (!at || state?.kind !== "enclosed" || at.tile.level !== state.result.settings.depth) return null;
    return { id: at.id, number: this.numberOf(at.id), bounds: boundsOf(state.result.settings.view, at.tile), result: state.result, tile: at.tile };
  });

  // Files --------------------------------------------------------------------------------------------

  readonly #versions = () => ({ application: __APP_VERSION__, engine: this.engineVersion });
  text = () => writeProject(this.project, this.view, this.#versions());
  readonly unsaved = $derived(this.project !== this.#saved && this.project.equations.length > 0);

  /** Keeps a copy on the device, so that the next start continues here. */
  autosave(): void {
    if (this.start) return;
    keep("project", this.project.equations.length > 0 ? this.text() : null);
  }

  async save(again = true): Promise<void> {
    try {
      const text = this.text();
      const name = await files.save(this.project.title, "cartesian", text, again && this.fileName !== null);
      if (name === null) return;
      this.#file(name || this.fileName || this.project.title);
      addRecent(this.fileName!, text);
      this.recent = recentFiles();
      this.say({ text: files.keepsFile ? `Saved as ${this.fileName}.` : `${this.fileName} was handed to the browser as a download.` });
    } catch (error) {
      this.say({ text: messageOf(error), wrong: true });
    }
  }

  async open(): Promise<void> {
    try {
      const file = await files.open("cartesian");
      if (file) this.load(file.name, file.text);
    } catch (error) {
      this.say({ text: messageOf(error), wrong: true });
    }
  }

  #file(name: string): void {
    this.fileName = name;
    this.#fileOf = this.project.document;
    this.#saved = this.project;
  }

  #unfile(): void {
    files.forget();
    this.fileName = null;
    this.#saved = null;
  }

  openRecent(file: Recent): void {
    this.load(file.name, file.text);
    // The copy on the device is not the file.
    this.#unfile();
  }

  /** Shows a project from a file. Throws nothing: what is wrong is said. */
  load(name: string, text: string): void {
    let read: ReturnType<typeof readProject>;
    try {
      read = readProject(text);
    } catch (error) {
      this.say({ text: `${name || "The file"} was not opened. ${messageOf(error)}`, wrong: true });
      return;
    }
    const { project, notes, versions } = read;
    this.#show(project);
    this.#file(name || project.title);
    addRecent(name || project.title, text);
    this.recent = recentFiles();
    const other = versions.engine && this.engineVersion !== "unknown" && versions.engine !== this.engineVersion;
    if (notes.length > 0) this.say({ text: "The file was opened, but parts of it were skipped.", lines: notes, wrong: true });
    else if (other) this.say({ text: `The file was made with engine ${versions.engine}. The plots shown now are computed with engine ${this.engineVersion}.` });
  }

  /** Shows a new project that belongs to no file, such as an example. */
  begin(project: Project): void {
    this.#show(project);
    this.#unfile();
  }

  /** Replaces the project. Undo leads back to the former one. */
  #show(project: Project): void {
    const size = this.size;
    const camera = size && (project.range ? cameraOn(project.range, size) : firstCamera(size));
    this.draft = null;
    this.editing = null;
    this.tile = null;
    this.trace = null;
    this.start = false;
    this.change(size ? { ...project, camera, range: null } : project);
    this.selected = project.equations[0]?.id ?? null;
  }

  newFile(): void {
    this.begin(newProject());
    this.openDraft();
  }

  // Words --------------------------------------------------------------------------------------------

  say(notice: Notice): void {
    this.notice = notice;
    clearTimeout(this.#noticeTimer);
    if (!notice.wrong) this.#noticeTimer = setTimeout(() => (this.notice = null), 10_000);
  }

  async copyLatex(id: number): Promise<void> {
    const e = this.equation(id);
    const reading = e && this.#readings.get(e.text);
    if (!reading?.ok) return;
    this.say((await copy(reading.latex)) ? { text: `Copied: ${reading.latex}` } : { text: "The system refused access to the clipboard.", wrong: true });
  }

  /** The equation in one line, for descriptions. */
  lineOf(e: Equation): string {
    const reading = this.#readings.get(e.text);
    return reading?.ok ? lineOf(reading.tree) : e.text;
  }
}

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Some web views know only the old way.
    const field = document.body.appendChild(document.createElement("textarea"));
    field.value = text;
    field.select();
    const done = document.execCommand("copy");
    field.remove();
    return done;
  }
}

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));
const asPlotError = (error: unknown) => (error instanceof PlotError ? error : new PlotError("internal", messageOf(error)));
