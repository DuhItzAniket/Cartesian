import { files } from "#files";
import { AlgebraWork } from "./algebra/work.svelte.ts";
import { settings } from "./appearance/settings.svelte.ts";
import { NOT_LOADED, PlotError, type Box, type Engine, type Formula, type FormulaNode, type PlotRequest, type PlotResult, type PolytopeKind, type PolytopeResult, type Problem, type Reading, type SurfaceResult, type Tile, type TileBounds, type View } from "./engine/types.ts";
import { addRecent, keep, load, recentFiles, type Recent } from "./files/store.ts";
import { changeData, extentOf, type Data } from "./data/data.ts";
import { LawsWork } from "./data/work.svelte.ts";
import { lineOf } from "./formula/text.ts";
import { shownPicture } from "./pictures.ts";
import { boundsOf, nearestCell } from "./plot/cells.ts";
import type { Curve } from "./plot/draw.ts";
import { cameraOnAll, extent } from "./plot/fit.ts";
import { LatestPlot, type Outcome } from "./plot/latest.ts";
import { cameraOn, endsOf, firstCamera, sameView, viewOf, type Camera, type Size } from "./plot/view.ts";
import { readProject, writeProject } from "./project/format.ts";
import { History } from "./project/history.ts";
import { keepHistory, readHistory } from "./project/kept.ts";
import {
  addEquation, changeEquation, changeParameter, changeSpace, entriesOf, isEmpty, MOST_DEPTH, MOST_EQUATIONS, moveEquation, newEquation, newProject,
  parameterOf, placeOf, removeEquation, sendEquation, tilesFor, type Equation, type Parameter, type Picture as OpenPicture, type Project,
} from "./project/project.ts";
import { firstSpace, firstSpaceCamera, newShape, shapeTitle, type Look, type Place, type Section, type Shape, type Space, type SpaceCamera } from "./project/space.ts";
import { sameCamera } from "./space/camera.ts";
import { roundBox } from "./space/heights.ts";
import { offsets } from "./space/section.ts";
import { SimulationWork } from "./simulate/work.svelte.ts";
import { SpaceWork } from "./space/work.svelte.ts";

/** What the page knows about an equation at this moment. */
export type State =
  | { readonly kind: "empty" }
  | { readonly kind: "reading" }
  /** A shape has no formula, here and below. */
  | { readonly kind: "hidden"; readonly formula: Formula | null }
  /** The text cannot be read. */
  | { readonly kind: "problem"; readonly problem: Problem }
  /** The engine refused the plot. */
  | { readonly kind: "refused"; readonly formula: Formula | null; readonly message: string; /** Memory that would be enough. */ readonly megabytes?: number | null }
  /** No result yet for this equation. */
  | { readonly kind: "plotting"; readonly formula: Formula | null }
  | { readonly kind: "stopped"; readonly formula: Formula }
  /**
   * The result belongs to the equation and its values. `moved` if the view is already another one,
   * `rough` if a plot of another depth, method or tiling is on its way.
   */
  | { readonly kind: "enclosed"; readonly formula: Formula; readonly result: PlotResult; readonly moved: boolean; readonly rough: boolean }
  /**
   * In space. `moved` if the box is already another one, `coarse` for the first quick mesh, `final` if nothing finer or
   * measured is on its way. `needs`: the wanted grid needs so many megabytes, and the user has not agreed yet.
   */
  | { readonly kind: "surface"; readonly formula: Formula; readonly result: SurfaceResult; readonly moved: boolean; readonly coarse: boolean; readonly final: boolean; readonly needs: number | null }
  | { readonly kind: "shape"; readonly result: PolytopeResult };

interface Answer {
  readonly request: PlotRequest;
  /** Not only a first quick picture. */
  readonly final: boolean;
  readonly result: PlotResult | null;
  readonly error: PlotError | null;
}

/** What the pixels of the plot show. */
export interface Picture {
  readonly curves: readonly Curve[];
  readonly tiles: PlotResult | null;
  /** Both axes have numbers. */
  readonly scaled: boolean;
}

/** `select` and `turn`: no tool is pressed. Dragging moves the plane, and turns space. */
export type Tool = "select" | "zoom" | "trace";
export type SpaceTool = "turn" | "pan" | "zoom";
export interface Notice {
  readonly text: string;
  readonly lines?: readonly string[];
  /** The message offers to go back to this state. */
  readonly undoTo?: Project;
  readonly wrong?: boolean;
}

/** A picture may lag behind the values by this many milliseconds before it is dotted; the page would flicker otherwise. */
const NOTICEABLE = 100;
/** After a movement the page waits this long before it speaks about the view again. */
const REST = 180;
/** Pause in typing after which an error is shown, a former curve is dotted, and new letters get their sliders. */
const TYPING_PAUSE = 600;

/** Equation and values. A result is true for its view whatever depth and method it was computed with. */
const contentOf = (r: PlotRequest) => JSON.stringify([r.equation, r.parameters]);
/** Both results say the same about the plane, apart from their detail. */
const sameStatement = (a: PlotResult, b: PlotResult) => a === b || (contentOf(a.settings) === contentOf(b.settings) && sameView(a.settings.view, b.settings.view));
const keyOf = (r: PlotRequest) => JSON.stringify([r.equation, r.parameters, r.method, r.depth, r.tiles, r.view]);

export class Session {
  readonly engine: Engine;
  readonly #history: History<Project>;
  project = $state.raw<Project>(newProject());
  canUndo = $state(false);
  canRedo = $state(false);
  selected = $state<number | null>(null);
  /** The equation whose text field is open. */
  editing = $state<number | null>(null);
  /** Line for a new equation; it enters the project with its first letter. */
  draft = $state.raw<Equation | null>(null);
  /**
   * The equation into which somebody types, until a pause. Meanwhile the picture and the sliders stay as they were, or they
   * would come and go with every letter; the line and the signs are empty at once, so nothing is stated about them.
   */
  typing = $state<number | null>(null);
  tool = $state<Tool>("select");
  spaceTool = $state<SpaceTool>("turn");
  /** Size of the picture in space. */
  spaceSize = $state.raw<Size | null>(null);
  /** The section is chosen in place of an entry of the list. */
  atSection = $state(false);
  /** The user has switched the section on, and Back takes it away again. One that came with a file stays. */
  sectionOpened = $state(false);
  /** On phones one of the two pictures of a shape is seen. */
  shapePicture = $state<"projection" | "slice">("projection");
  /** The shape turns by itself. */
  playing = $state(false);
  /** Degrees per second. */
  speed = $state(30);
  /** Dragging turns the shape itself instead of the view. */
  dragsShape = $state(false);
  readonly space = new SpaceWork(this);
  /** The shorter form or the derivative that stands below one of the equations. */
  readonly algebra = new AlgebraWork(this);
  /** The system of the project and its run, and the search for laws in its data. */
  readonly simulation: SimulationWork;
  readonly laws: LawsWork;
  /** A field for formulas is open in a view of its own, so the keys for formulas are wanted there as well. */
  fieldOpen = $state(false);
  size = $state.raw<Size | null>(null);
  tile = $state.raw<{ id: number; content: string; tile: Tile; bounds: TileBounds } | null>(null);
  /** The curve and the point of the plane next to which a cell is shown. */
  trace = $state.raw<{ id: number; x: number; y: number } | null>(null);
  notice = $state.raw<Notice | null>(null);
  dialog = $state<"export" | "settings" | "help" | "commands" | "details" | "examples" | null>(null);
  /** Somebody has used a key that only a real keyboard has, so the help names the keys. */
  keyboard = $state(false);
  /** The arrangement of the page has a place for the details beside the picture. */
  detailsBeside = $state(false);
  /** They stand there, so nothing has to be opened to read them. */
  readonly detailsInSight = $derived(this.detailsBeside && settings.choices.details);
  /** The picture on the screen has a coarse mesh in place of the computed surface, because it moves on a slow device. */
  lightPicture = $state(false);
  /** The box of a tile or a traced cell has no free place in the plot; the line below shows its values then. */
  cellInLine = $state(false);
  /** An entry that was finished, or a run or a search of the open view: its answer is read out once to those who cannot see it. */
  awaited = $state<number | "view" | null>(null);
  recent = $state.raw<Recent[]>(recentFiles());
  engineVersion = $state("unknown");
  /**
   * What is known about the files of the projects that were open since the start, by `document`: the name, or null for
   * an example, and the state that needs no saving. Undo can lead back to any of them.
   */
  #files = $state.raw<ReadonlyMap<number, { readonly name: string | null; readonly saved: Project }>>(new Map());

  #readings = $state.raw<ReadonlyMap<string, Reading>>(new Map());
  #answers = $state.raw<ReadonlyMap<number, Answer>>(new Map());
  /** Equations whose shown curve belongs to a former equation or value, for longer than NOTICEABLE. */
  #outdated = $state.raw<ReadonlySet<number>>(new Set());
  /** Equations that have been without a final answer for longer than NOTICEABLE. */
  #late = $state.raw<ReadonlySet<number>>(new Set());
  /** The view or a value is changing. See also `changing`. */
  restless = $state<"view" | "value" | null>(null);
  #picture = $state.raw<Picture | null>(null);
  #fitting = $state.raw<AbortController | null>(null);
  #stopped = $state.raw<ReadonlySet<number>>(new Set());
  /** An equation that was finished and will open the picture in space if it has a z, and those that did so once. */
  #finished: number | null = null;
  readonly #opened = new Set<number>();
  /** What was selected last in each picture, so that the tiles of the plane are still there after a look into space. */
  readonly #chosen = new Map<Place, number | null>();
  /** The plane of the last section, for switching it off and on. */
  #lastSection: Section | null = null;
  /** The copy of the last project on this device could not be read. It stays as it is until there is another project. */
  #unread = false;
  /** Something was done here since everything was kept on the device. Another window may have kept newer work meanwhile. */
  #touched = false;
  /** Text of every equation when it could be read last. */
  readonly #readable = new Map<number, string>();
  readonly #plots = new Map<number, LatestPlot>();
  readonly #wanted = new Map<number, PlotRequest>();
  /** When a content stopped being wanted, by equation and content. */
  readonly #left = new Map<number, Map<string, number>>();
  readonly #timers = new Map<string, ReturnType<typeof setTimeout>>();
  #restTimer: ReturnType<typeof setTimeout> | undefined;
  #typingTimer: ReturnType<typeof setTimeout> | undefined;
  #noticeTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(engine: Engine) {
    this.engine = engine;
    this.simulation = new SimulationWork(this);
    this.laws = new LawsWork(this);
    const last = load("project");
    const kept = last === null ? null : readHistory(load("history"), last);
    let project = kept?.present ?? newProject();
    if (!kept && last !== null) {
      try {
        ({ project } = readProject(last));
      } catch {
        this.#unread = true;
      }
    }
    this.#history = new History(project, undefined, kept?.past, kept?.future);
    this.#take();
    this.#trust();
    this.selected = this.entries[0]?.id ?? null;
    files.forget();
    if (kept?.saved) this.#file(null);
    this.#touched = false;
    try {
      const rows = load("rows");
      if (rows !== null) this.laws.table.bring(JSON.parse(rows));
    } catch {
      // Damaged rows are no reason not to start.
    }
  }

  // Changes ------------------------------------------------------------------------------------------

  change(next: Project, group: string | null = null, patient = false): void {
    this.#history.change(made(next), group, patient);
    this.#touched = true;
    this.#take();
  }

  /** A change that nobody made, such as a view that follows a result. There is nothing to undo. */
  amend(next: Project): void {
    this.#history.amend(next);
    this.#take();
  }

  endGroup = () => this.#history.endGroup();

  undo(): void {
    this.#history.undo();
    this.#afterJump();
  }

  /** Undoes every change since a state, for the button of a message that may be older than the last change. */
  undoTo(state: Project): void {
    this.#history.undoTo(state);
    this.#afterJump();
  }

  redo(): void {
    this.#history.redo();
    const { present } = this.#history;
    if (present.began) this.#history.amend({ ...made(present), picture: present.began });
    this.#afterJump();
  }

  #afterJump(): void {
    this.#touched = true;
    const { document } = this.project;
    this.#take();
    if (this.project.document !== document) {
      this.simulation.reset();
      this.#trust();
      this.sectionOpened = false;
    }
    this.notice = null;
    this.typing = null;
    if (this.draft?.place !== this.place) this.draft = null;
    this.#reselect();
    if (!this.lines.some((e) => e.id === this.editing)) this.editing = null;
    if (!this.project.space.section) this.atSection = false;
    this.playing = false;
  }

  #take(): void {
    this.project = this.#history.present;
    this.canUndo = this.#history.canUndo;
    this.canRedo = this.#history.canRedo;
    // Undo can bring an equation back whose line is still open as a new one.
    if (this.draft && this.project.equations.some((e) => e.id === this.draft!.id)) this.draft = null;
  }

  // Equations ----------------------------------------------------------------------------------------

  /** The equations of the plane, and those of the picture that is open. */
  readonly plane = $derived<readonly Equation[]>(entriesOf(this.project, "plane"));
  /** The picture that is seen. */
  readonly picture = $derived<OpenPicture>(shownPicture(this.project.picture));
  /** Where new entries belong, and whose are in the list. */
  readonly place = $derived<Place>(placeOf(this.project.picture));
  readonly entries = $derived<readonly Equation[]>(entriesOf(this.project, this.place));
  readonly inSpace = $derived(this.place === "space");
  /** These and the line that is being filled in. */
  readonly lines = $derived<readonly Equation[]>(this.draft ? [...this.entries, this.draft] : this.entries);
  /** Nothing is in the project: the list has an open line and examples. */
  readonly blank = $derived(isEmpty(this.project));
  /** What the empty line of an empty list proposes. Enter takes it over. */
  readonly proposal = $derived(this.lines.every((e, i) => i === 0 && !e.shape && e.text.trim() === "") ? (this.inSpace ? "z = x y" : "y = sin x") : null);
  readonly full = $derived(this.entries.length >= MOST_EQUATIONS);
  /** How much there is in a picture, for its tab while another one is open. */
  countIn = (picture: OpenPicture): number =>
    picture === "plane" || picture === "space" ? entriesOf(this.project, picture).length : Number((picture === "data" ? this.project.data : this.project.system) !== null);

  numberOf = (id: number) => this.lines.findIndex((e) => e.id === id) + 1;
  /** The entry that the line and the details speak about. A new line that is still empty leaves it at the one before. */
  readonly subject = $derived(this.entries.find((e) => e.id === this.selected) ?? (this.draft ? this.entries.at(-1) : this.entries[0]) ?? null);
  equation = (id: number | null) => this.lines.find((e) => e.id === id) ?? null;
  widthOf = (e: Equation) => e.width ?? settings.choices.curveWidth;

  openDraft(): void {
    if (this.full) {
      this.say({ text: `${this.inSpace ? "Space" : "The plane"} holds ${MOST_EQUATIONS} equations. Delete one to add another.` });
      return;
    }
    this.draft ??= newEquation("", this.project.equations, this.place);
    this.editing = this.selected = this.draft.id;
    this.atSection = false;
  }

  type(id: number, text: string): void {
    if (this.draft?.id === id) {
      if (text.trim() === "") return;
      const equation = { ...this.draft, text };
      this.draft = null;
      this.change({ ...this.project, equations: [...this.project.equations, equation] }, `text ${id}`);
    } else {
      this.change(changeEquation(this.project, id, { text }), `text ${id}`);
    }
    this.typing = id;
    clearTimeout(this.#typingTimer);
    this.#typingTimer = setTimeout(() => this.#pause(id), TYPING_PAUSE);
  }

  #pause(id: number): void {
    if (this.typing === id) this.typing = null;
    // Nothing is there any more, so a new text does not begin with the curve of the former one.
    if (this.equation(id)?.text.trim() === "") this.#forget(id);
  }

  /** The text field was left. An equation without text disappears. */
  leave(id: number): void {
    this.#pause(id);
    this.endGroup();
    if (this.editing === id) this.editing = null;
    if (this.draft?.id === id) {
      // The line of an empty project stays open.
      if (!this.blank) this.draft = null;
      if (this.selected === id) this.selected = this.entries.at(-1)?.id ?? null;
    } else if (this.equation(id)?.shape === null && this.equation(id)?.text.trim() === "") this.remove(id, false);
  }

  /** An empty line takes what it proposes. */
  fill(id: number): void {
    if (this.proposal !== null && this.lines[0]?.id === id) this.type(id, this.proposal);
  }

  /** Enter keeps the equation and opens the next line. */
  finish(id: number): void {
    this.fill(id);
    const last = this.entries.at(-1)?.id === id;
    this.leave(id);
    this.awaited = id;
    if (last && !this.full) this.openDraft();
    this.keep(id);
  }

  /** An equation is complete. The first one of a project goes into space if it has a z; `follow` waits for its reading. */
  keep(id: number): void {
    if (this.inSpace || this.#opened.has(id)) return;
    this.#finished = id;
    this.#openSpace();
  }

  /** With other equations in the plane nobody loses his picture: the page only offers the other one. */
  #openSpace(): void {
    const e = this.plane.find((p) => p.id === this.#finished);
    const reading = e && this.reading(e.text);
    if (e && !reading) return;
    this.#finished = null;
    if (this.inSpace || !e || !reading?.ok || !reading.parameters.includes("z") || this.plane.length > 1) return;
    const typing = this.draft !== null;
    const before = this.project;
    this.#opened.add(e.id);
    this.send(e.id, "space");
    if (typing) this.openDraft();
    this.say({ text: "z is the third coordinate, so the surface is drawn in space.", undoTo: before });
  }

  select(id: number): void {
    this.selected = id;
    this.atSection = false;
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
    const { project, id: copy } = addEquation(this.project, from.text, from.shape);
    if (copy === null) return this.openDraft();
    const { method, depth, width, look } = from;
    this.change(changeEquation(project, copy, { method, depth, width, look }));
    this.select(copy);
  }

  remove(id: number, tell = true): void {
    const [number, before] = [this.numberOf(id), this.project];
    const at = this.entries.findIndex((e) => e.id === id);
    const what = this.equation(id)?.shape ? "Shape" : "Equation";
    this.change(removeEquation(this.project, id));
    if (this.editing === id) this.editing = null;
    if (this.selected === id) this.selected = (this.entries[at] ?? this.entries.at(-1))?.id ?? null;
    if (tell) this.say({ text: `${what} ${number} was deleted.`, undoTo: before });
  }

  move(id: number, by: number): void {
    this.change(moveEquation(this.project, id, by));
  }

  adjust(id: number, change: Partial<Omit<Equation, "id">>, group: string | null = null): void {
    this.change(changeEquation(this.project, id, change), group);
  }

  // Parameters ---------------------------------------------------------------------------------------

  /** The letters of all equations that can be read, with their values. In an open line those of its last text that could be read. */
  readonly parameters = $derived.by<readonly { parameter: Parameter; letter: FormulaNode }[]>(() => {
    const letters = new Map<string, FormulaNode>();
    for (const e of this.entries) {
      const now = this.reading(e.text, e.place);
      if (now?.ok && this.typing !== e.id) this.#lettered.set(e.id, e.text);
      else if (this.typing !== e.id && this.editing !== e.id) continue;
      const reading = this.reading(this.#lettered.get(e.id) ?? "", e.place);
      if (reading?.ok) reading.parameters.forEach((name, i) => letters.set(name, reading.letters[i]));
    }
    return [...letters]
      .sort(([a], [b]) => a.localeCompare(b, "en"))
      .map(([name, letter]) => ({ parameter: parameterOf(this.project, name), letter }));
  });

  /** Text of every equation whose letters were shown last. */
  readonly #lettered = new Map<number, string>();

  /** Values of these letters. */
  valuesOf = (names: readonly string[]) => Object.fromEntries(names.map((n) => [n, parameterOf(this.project, n).value]));

  setParameter(name: string, change: Partial<Omit<Parameter, "name">>): void {
    this.change(changeParameter(this.project, name, change), `parameter ${name}`);
  }

  // View ---------------------------------------------------------------------------------------------

  readonly camera = $derived<Camera | null>(this.project.camera);
  readonly view = $derived(this.camera && this.size ? viewOf(this.camera, this.size) : null);
  /** Ends of the view as text. */
  readonly ends = $derived(this.view && { x: endsOf(this.view.xMin, this.view.xMax), y: endsOf(this.view.yMin, this.view.yMax) });

  /**
   * The part of the plane that a file asked for, and the camera that shows it. A message in the line can take some of the
   * height of the picture for a moment; the view belongs to the size without it.
   */
  #asked: { readonly range: View; readonly camera: Camera } | null = null;

  /** The plot got a size. The first one decides about the first view, which is no change of the user. */
  resize(size: Size): void {
    this.size = size;
    this.#pixelRatio = devicePixelRatio;
    const { camera, range } = this.project;
    if (this.#asked && camera === this.#asked.camera) {
      const again = cameraOn(this.#asked.range, size);
      this.#asked = this.notice ? { ...this.#asked, camera: again } : null;
      this.#history.amend({ ...this.project, camera: again });
      this.#take();
      return;
    }
    if (camera && !range) return;
    this.#history.amend({ ...this.project, camera: range ? cameraOn(range, size) : firstCamera(size), range: null });
    this.#take();
  }

  look(camera: Camera, group: string | null = "view"): void {
    this.#fitting?.abort();
    this.change({ ...this.project, camera, range: null }, group);
  }

  reset(): void {
    if (this.size) this.look(firstCamera(this.size), null);
  }

  /** Shows all visible curves as a whole. */
  async fit(): Promise<void> {
    if (!this.size) return;
    const requests = this.plane.flatMap((e) => (e.shown ? (this.#requestOf(e) ?? []) : []));
    const { data } = this.project;
    const around = data?.shown ? [extentOf(data)] : [];
    if (requests.length === 0) return around.length > 0 ? this.look(cameraOnAll(around, this.size), null) : this.reset();
    this.#fitting?.abort();
    const search = new AbortController();
    this.#fitting = search;
    const { equations, parameters } = this.project;
    try {
      const extents = await Promise.all(requests.map((r) => extent(this.engine, r, search.signal)));
      // The answer belongs to these curves only. A change of the view has ended the search.
      const same = this.project.equations === equations && this.project.parameters === parameters;
      if (same && !search.signal.aborted) this.look(cameraOnAll([...extents, ...around], this.size), null);
    } catch (error) {
      if (!search.signal.aborted) this.say({ text: messageOf(error), wrong: true });
      search.abort();
    } finally {
      if (this.#fitting === search) this.#fitting = null;
    }
  }

  /** The view on the whole curves is being looked for. */
  get searching(): boolean {
    return this.#fitting !== null;
  }

  // Reading and plotting -----------------------------------------------------------------------------

  /** Reads new texts and asks for plots. Called in an effect, so that it runs after every change. */
  follow(): void {
    // An empty project has a line that is open without being used. It goes with the first entry, wherever that comes from.
    if (!this.blank) {
      if (this.draft && this.draft.id !== this.editing) this.draft = null;
    } else if (this.picture === "plane" || this.picture === "space") this.draft ??= newEquation("", [], this.place);
    for (const { text, place } of this.lines) if (text.trim() !== "" && !this.#readings.has(readingKey(text, place))) void this.#read(text, place);
    if (this.#finished !== null) this.#openSpace();
    // An empty picture in space offers what is in the plane.
    if (this.inSpace && this.entries.length === 0) for (const { text } of this.plane) if (!this.#readings.has(readingKey(text, "plane"))) void this.#read(text, "plane");
    const present = new Set(this.plane.map((e) => e.id));
    for (const id of this.#plots.keys()) if (!present.has(id)) this.#forget(id);
    if (this.inSpace) this.space.follow(this.entries, this.project.space);
    else this.space.rest();
    if (this.picture === "plane") for (const e of this.plane) this.#plot(e);
    this.simulation.follow(this.picture === "simulate");
    this.laws.follow();
  }

  /** The next answer in the line of the open view is read out once. */
  announce(): void {
    this.awaited = "view";
  }
  /** Every letter that a formula of the project uses, in any picture. */
  get usedLetters(): string[] {
    const readings = this.project.equations.map((e) => this.reading(e.text, e.place));
    return [...readings.flatMap((r) => (r?.ok ? r.parameters : [])), ...(this.simulation.system?.parameters ?? [])];
  }
  setData(data: Data | null): void {
    this.change(changeData(this.project, data));
  }

  readonly #reading = new Set<string>();

  /** Reads a text that need not belong to the project. */
  async read(text: string, place: Place = "plane"): Promise<void> {
    if (!this.#readings.has(readingKey(text, place))) await this.#read(text, place);
  }

  async #read(text: string, place: Place): Promise<void> {
    const key = readingKey(text, place);
    if (this.#reading.has(key)) return;
    this.#reading.add(key);
    let reading: Reading;
    try {
      reading = await this.engine.read(text, place);
    } catch (error) {
      const kind = error instanceof PlotError ? error.kind : "internal";
      reading = { ok: false, kind, position: null, opening: null, message: messageOf(error), advice: "", proposals: [] };
    }
    this.#reading.delete(key);
    // Once the engine answers, what it could not read before is asked again.
    if (!hasFailed(reading)) this.#rereadFailed();
    this.#readings = new Map([...[...this.#readings].filter(([k]) => k !== key).slice(-200), [key, reading]]);
  }
  /** A failure of the engine is not a property of the text. */
  #rereadFailed(): void {
    if ([...this.#readings.values()].some(hasFailed)) this.#readings = new Map([...this.#readings].filter(([, r]) => !hasFailed(r)));
  }

  reading = (text: string, place: Place = "plane"): Reading | null => this.#readings.get(readingKey(text, place)) ?? null;

  #requestOf(e: Equation): PlotRequest | null {
    const reading = this.reading(e.text);
    if (!reading?.ok || !this.view) return null;
    const parameters = this.valuesOf(reading.parameters);
    // Half the work while something moves, when nobody sees the steps.
    const depth = this.depthOf(e) - Number(e.depth === null && this.restless !== null);
    return { equation: e.text, parameters, view: this.view, depth, method: e.method, tiles: this.tilesId === e.id };
  }

  /**
   * The chosen depth, or the one at which a cell is about half as wide as a pixel; the steps of wider cells
   * are seen at the edge of a line.
   */
  depthOf(e: Equation): number {
    if (e.depth !== null || !this.size) return e.depth ?? 11;
    const pixels = Math.max(this.size.width, this.size.height) * Math.min(this.#pixelRatio, 2);
    return Math.min(MOST_DEPTH, Math.max(9, Math.ceil(Math.log2(pixels / 1.1)) + 1));
  }
  #pixelRatio = $state(globalThis.devicePixelRatio ?? 1);

  #plot(e: Equation): void {
    const { id } = e;
    const request = e.shown ? this.#requestOf(e) : null;
    const plots = this.#plots.get(id) ?? new LatestPlot(this.engine, (o) => this.#receive(id, o));
    this.#plots.set(id, plots);
    if (request) this.#readable.set(id, e.text);
    const key = request ? keyOf(request) : "";
    const before = this.#wanted.get(id);
    if (key === (before ? keyOf(before) : "")) return;
    if (request) this.#wanted.set(id, request);
    else this.#wanted.delete(id);
    if (this.#stopped.has(id)) this.#stopped = without(this.#stopped, id);
    if (before && (!request || contentOf(before) !== contentOf(request))) {
      const left = this.#left.get(id) ?? new Map<string, number>();
      // Old entries belong to answers that have long been replaced.
      this.#left.set(id, new Map([...left, [contentOf(before), performance.now()] as const].slice(-100)));
    }
    if (before && request && before.equation === request.equation) {
      if (contentOf(before) !== contentOf(request)) this.#stir("value");
      else if (!sameView(before.view, request.view)) this.#stir("view");
    }
    this.#judge(id);
    if (!request) {
      plots.cancel();
      return;
    }
    if (this.#isFinal(id)) plots.cancel();
    else plots.request(request, e.depth === null);
  }

  /** The answer that is there is the one that is wanted. */
  #isFinal(id: number): boolean {
    const [answer, wanted] = [this.#answers.get(id), this.#wanted.get(id)];
    if (!answer?.final || !wanted) return false;
    return keyOf(answer.request) === keyOf(wanted) || keyOf(answer.request) === keyOf({ ...wanted, tiles: true });
  }

  #receive(id: number, outcome: Outcome): void {
    const { request, final } = outcome;
    const result = "result" in outcome ? outcome.result : null;
    const error = "error" in outcome ? asPlotError(outcome.error) : null;
    if (result) this.engineVersion = result.engineVersion;
    this.#answers = new Map([...this.#answers, [id, { request, final, result, error }]]);
    this.#judge(id);
  }

  /** Decides how long the page has been waiting, and whether the shown curve is a former one. */
  #judge(id: number): void {
    const [answer, wanted] = [this.#answers.get(id), this.#wanted.get(id)];
    const waits = wanted !== undefined && !this.#isFinal(id);
    if (!waits) {
      this.#clear(`late ${id}`);
      this.#late = without(this.#late, id);
    } else if (!this.#late.has(id) && !this.#timers.has(`late ${id}`)) {
      this.#later(`late ${id}`, NOTICEABLE, () => (this.#late = new Set([...this.#late, id])));
    }
    const former = answer && wanted && contentOf(answer.request) !== contentOf(wanted);
    this.#clear(`old ${id}`);
    if (!former) this.#outdated = without(this.#outdated, id);
    else if (!this.#outdated.has(id)) {
      // Counted from the moment at which the shown values were left, not from the last movement.
      const age = performance.now() - (this.#left.get(id)?.get(contentOf(answer.request)) ?? 0);
      const mark = () => (this.#outdated = new Set([...this.#outdated, id]));
      if (age >= NOTICEABLE) mark();
      else this.#later(`old ${id}`, NOTICEABLE - age, mark);
    }
    this.#rest();
  }

  #stir(what: "view" | "value"): void {
    if (this.restless !== "value") this.restless = what;
    this.#rest();
  }

  /** The plot tells what its pixels show, after every picture, and `null` when it goes. */
  shows(picture: Picture | null): void {
    const before = this.#picture;
    if (picture && before && picture.curves === before.curves && picture.tiles === before.tiles && picture.scaled === before.scaled) return;
    this.#picture = picture;
    this.#rest();
  }

  /** Ends the restless time when every equation has had its answer, and the screen its picture, for a moment. */
  #rest(): void {
    clearTimeout(this.#restTimer);
    if (this.restless === null) return;
    this.#restTimer = setTimeout(() => {
      const waits = [...this.#wanted].some(([id, wanted]) => {
        const answer = this.#answers.get(id);
        return !this.#stopped.has(id) && !(answer && contentOf(answer.request) === contentOf(wanted) && sameView(answer.request.view, wanted.view));
      });
      // `shows` comes back here with the picture.
      if (!waits && this.#seen) this.restless = null;
    }, REST);
  }

  #later(name: string, milliseconds: number, action: () => void): void {
    this.#timers.set(name, setTimeout(() => {
      this.#timers.delete(name);
      action();
    }, milliseconds));
  }

  #clear(name: string): void {
    clearTimeout(this.#timers.get(name));
    this.#timers.delete(name);
  }

  #forget(id: number): void {
    this.#plots.get(id)?.cancel();
    for (const map of [this.#plots, this.#wanted, this.#left]) map.delete(id);
    for (const name of ["late", "old"]) this.#clear(`${name} ${id}`);
    this.#late = without(this.#late, id);
    this.#outdated = without(this.#outdated, id);
    this.#answers = without(this.#answers, id);
    this.#rest();
  }

  /** Ends the running plots. They start again with the next change or with `resume`. */
  stop(): void {
    if (this.inSpace) return this.space.stop();
    this.#fitting?.abort();
    const stopped = new Set(this.#stopped);
    for (const id of this.#late) {
      this.#plots.get(id)?.cancel();
      stopped.add(id);
    }
    this.#stopped = stopped;
    this.#late = new Set();
    this.#rest();
  }

  get known(): unknown {
    return this.#readings;
  }

  resume(id: number): void {
    this.#rereadFailed();
    if (this.inSpace) return this.space.resume(id);
    this.#wanted.delete(id);
    this.#stopped = without(this.#stopped, id);
    this.follow();
  }

  /** What failed because a part of the engine did not come is asked for again as soon as there is a connection, and when its picture is opened. */
  retry = (): void => {
    for (const { id } of this.entries) {
      const state = this.states.get(id);
      if (state?.kind === "refused" && state.message === NOT_LOADED) this.resume(id);
    }
    this.#rereadFailed();
    this.simulation.retry();
  };

  state(e: Equation): State {
    if (e.shape) return this.space.state(e);
    if (e.text.trim() === "") return { kind: "empty" };
    const reading = this.reading(e.text, e.place);
    if (!reading) return { kind: "reading" };
    if (hasFailed(reading)) return { kind: "refused", formula: null, message: reading.message };
    if (!reading.ok) return { kind: "problem", problem: reading };
    if (e.place === "space") return this.space.state(e);
    const formula = reading;
    if (!e.shown) return { kind: "hidden", formula };
    const answer = this.#answers.get(e.id);
    const wanted = this.#requestOf(e);
    const former = !answer || !wanted || contentOf(answer.request) !== contentOf(wanted);
    const moved = former || !sameView(answer.request.view, wanted.view);
    // A quick picture of this view stays true, also if the deeper plot was stopped.
    if (this.#stopped.has(e.id) && moved) return { kind: "stopped", formula };
    if (former) return { kind: "plotting", formula };
    if (answer.error) return { kind: "refused", formula, message: answer.error.message };
    const { request } = answer;
    const rough = !answer.final || request.depth !== wanted.depth || request.method !== wanted.method || (wanted.tiles === true && !request.tiles);
    return { kind: "enclosed", formula, result: answer.result!, moved, rough };
  }

  readonly states = $derived<ReadonlyMap<number, State>>(new Map(this.lines.map((e) => [e.id, this.state(e)])));
  /** The same for the words of the page: a result in space counts from the moment at which its picture is on the screen. */
  readonly told = $derived<ReadonlyMap<number, State>>(
    this.inSpace ? new Map(this.entries.map((e) => [e.id, this.space.seen(e, this.states.get(e.id)!)])) : this.states,
  );
  /** An answer is taking so long that the page must say so. */
  readonly busy = $derived(this.inSpace ? this.space.busy : this.#late.size > 0 || this.#fitting !== null);
  /** Every equation has its answer for the present view. For the tests and for descriptions. */
  readonly settled = $derived(
    this.lines.every((e) => {
      const state = this.states.get(e.id)!;
      const waits =
        (state.kind === "enclosed" && (state.moved || state.rough) && !this.#stopped.has(e.id)) ||
        // The picture of a former text stays until the pause.
        (state.kind === "problem" && this.typing === e.id) ||
        (state.kind === "surface" && (state.moved || !state.final || this.#cutting(e, state.result)) && !this.space.isStopped(e.id));
      return state.kind !== "reading" && state.kind !== "plotting" && !waits;
    }),
  );
  /** The curve of the section is on its way. */
  #cutting(e: Equation, result: SurfaceResult): boolean {
    if (!this.project.space.section || result.triangles.length === 0 || this.space.refused(e)) return false;
    return this.space.cutOf(e).enclosed === null;
  }
  isLate = (id: number) => (this.inSpace ? this.space.isLate(id) : this.#late.has(id));
  /** The plot of an equation in the wanted depth was stopped; a quick picture may be there. */
  isStopped = (id: number) => (this.inSpace ? this.space.isStopped(id) : this.#stopped.has(id));
  /** An equation has no result, and its plot takes time. */
  readonly waiting = $derived(this.entries.some((e) => this.states.get(e.id)?.kind === "plotting" && this.isLate(e.id)));

  /** The curves in the picture. A former result is dotted as soon as it lags behind by a noticeable time. */
  readonly curves = $derived.by<readonly Curve[]>(() =>
    this.plane.flatMap((e, i): Curve[] => {
      const state = this.states.get(e.id);
      const result = this.#answers.get(e.id)?.result;
      const typed = this.typing === e.id;
      if (!result || !state || !e.shown || (state.kind === "empty" && !typed)) return [];
      // A plot of a new text gets a moment of its own, however long the text could not be read before.
      const old = (state.kind === "problem" && !typed) || state.kind === "refused" || state.kind === "stopped" || (state.kind === "plotting" && (typed ? this.#late : this.#outdated).has(e.id));
      return [{ number: i + 1, colour: e.colour, width: this.widthOf(e), result, stale: old }];
    }),
  );

  /** What the dotted lines are, or null if there is none. */
  readonly former = $derived.by(() => {
    const old = this.curves.filter((c) => c.stale).map((c) => c.number);
    if (old.length === 0) return null;
    return `${old.length === 1 ? "Equation" : "Equations"} ${old.join(", ")} before the last change`;
  });

  /** The result whose empty tiles are tinted. Until a new owner has its tiles, those of the former one stay. */
  readonly tiles = $derived.by<{ id: number; number: number; result: PlotResult } | null>(() => {
    if (this.tilesId === null) return null;
    const waits = ["plotting", "enclosed"].includes(this.states.get(this.tilesId)?.kind ?? "");
    for (const id of waits ? [this.tilesId, this.#lastTiles] : [this.tilesId]) {
      const curve = id !== null && this.curves.find((c) => c.number === this.numberOf(id));
      if (!curve || curve.stale || !curve.result.settings.tiles) continue;
      this.#lastTiles = id;
      return { id, number: curve.number, result: curve.result };
    }
    return null;
  });
  #lastTiles: number | null = null;

  /**
   * Every curve and the tiles of the picture on the screen belong to the present results. A new picture may take a
   * while, and until then the former one is seen; the words about it would be false.
   */
  readonly #seen = $derived.by(() => {
    const [picture, tiles] = [this.#picture, this.tiles];
    if (!picture || this.#unseen.size > 0) return false;
    return !tiles || (picture.tiles !== null && sameStatement(picture.tiles, tiles.result));
  });
  /** Numbers of the equations whose present curve is not on the screen yet. */
  readonly #unseen = $derived(
    new Set(
      this.curves
        .filter((c) => !c.stale && !this.#picture?.curves.some((p) => !p.stale && p.number === c.number && sameStatement(p.result, c.result)))
        .map((c) => c.number),
    ),
  );
  isSeen = (id: number) => !this.#unseen.has(this.numberOf(id));
  /** Nothing is stated about "this view" while this is not null: something moves, or its picture is not there yet. */
  readonly changing = $derived(this.restless ?? (this.#seen ? null : "picture"));
  /** The axes have too few numbers, because curves are everywhere; the page says which part of the plane it shows. */
  readonly unscaled = $derived(this.#picture?.scaled === false);

  lastReadable = (id: number) => this.#readable.get(id) ?? null;
  hasOldCurve = (id: number) => this.curves.some((c) => c.stale && c.number === this.numberOf(id));

  // Tiles --------------------------------------------------------------------------------------------

  /** The equation to which the tiles belong, or would belong if they were switched on. */
  readonly tilesTarget = $derived.by(() => {
    this.#lastOwner = tilesFor(this.project, this.selected, this.#lastOwner, (e) => {
      const reading = this.reading(e.text);
      // While somebody types, a text that cannot be read for a moment does not send the tiles to and fro.
      return reading?.ok || (this.typing === e.id ? this.#readable.has(e.id) : !reading && e.text.trim() !== "");
    });
    return this.#lastOwner;
  });
  #lastOwner: number | null = null;
  readonly tilesId = $derived(this.project.tilesOf === null ? null : this.tilesTarget);

  showTilesOf(tilesOf: Project["tilesOf"]): void {
    if (tilesOf !== this.project.tilesOf) this.change({ ...this.project, tilesOf });
  }

  toggleTiles(): void {
    this.showTilesOf(this.project.tilesOf === null ? "selected" : null);
  }

  /** Opens or closes the details, beside the picture or over the page. */
  toggleDetails(open = !this.detailsInSight): void {
    if (this.detailsBeside) settings.change({ details: open });
    else this.dialog = "details";
  }

  useTool(tool: Tool): void {
    this.tool = tool;
    this.tile = null;
    if (tool !== "trace") this.trace = null;
  }

  /** Ends what the line shows in place of the evidence: the values of a tile, tracing, or the choice of a rectangle. */
  endTool(): void {
    if (this.inSpace) this.spaceTool = "turn";
    else if (this.shownTile) this.tile = null;
    else this.useTool("select");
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
    if (!chosen || !shown || chosen.id !== shown.id || this.states.get(shown.id)?.kind !== "enclosed") return null;
    const { settings: request } = shown.result;
    return JSON.stringify([contentOf(request), request.view]) === chosen.content ? { ...chosen, number: shown.number } : null;
  });

  /**
   * The undecided cell next to the traced point, always one of the result that is shown: after a change of the
   * view or a value the cell is looked for again, and there is none if the point has left the view.
   */
  readonly traced = $derived.by(() => {
    const at = this.trace;
    const state = at && this.states.get(at.id);
    if (!at || state?.kind !== "enclosed" || !this.view) return null;
    const { xMin, xMax, yMin, yMax } = this.view;
    if (at.x < xMin || at.x > xMax || at.y < yMin || at.y > yMax) return null;
    const tile = nearestCell(state.result, at.x, at.y);
    if (!tile) return null;
    return { id: at.id, number: this.numberOf(at.id), bounds: boundsOf(state.result.settings.view, tile), result: state.result, tile };
  });

  /** Moves the trace to a cell of the traced curve. */
  traceCell(id: number, result: PlotResult, tile: Tile): void {
    const { xMin, xMax, yMin, yMax } = boundsOf(result.settings.view, tile);
    this.trace = { id, x: (xMin + xMax) / 2, y: (yMin + yMax) / 2 };
  }

  // Space --------------------------------------------------------------------------------------------

  /** Opens the other picture of the project. */
  goTo(picture: OpenPicture): void {
    if (picture === this.picture) return;
    this.#leavePicture();
    // Looking is no work: Undo leads back to the last change, and to the picture in which it was made.
    this.amend({ ...this.project, picture, began: this.project.began ?? this.project.picture });
    this.#touched = true;
    this.#reselect();
    this.retry();
  }

  /** Draws an equation in the other picture and opens that one. */
  send(id: number, place: Place): void {
    const next = sendEquation(this.project, id, place);
    if (!next) {
      this.say({ text: `${place === "space" ? "Space" : "The plane"} holds ${MOST_EQUATIONS} equations. Delete one there first.` });
      return;
    }
    this.#leavePicture();
    this.change(next);
    this.select(id);
  }

  #leavePicture(): void {
    this.#fitting?.abort();
    this.endGroup();
    this.#chosen.set(this.place, this.selected);
    this.draft = null;
    this.editing = null;
    this.tile = null;
    this.trace = null;
    this.playing = false;
    this.atSection = false;
    this.fieldOpen = false;
    // An answer of the picture that is left must not be looked for in the line of the next one.
    this.awaited = null;
  }

  changeSpace(change: Partial<Space>, group: string | null = null, patient = false): void {
    this.change(changeSpace(this.project, change), group, patient);
  }

  /** Views that follow each other are one step of undo, so that looking around does not bury the last change. */
  gaze(camera: SpaceCamera): void {
    if (sameCamera(this.project.space.camera, camera)) return;
    this.#history.change(made(changeSpace(this.project, { camera })), "gaze", true);
    this.#touched = true;
    this.#take();
  }

  resetSpace(): void {
    this.gaze({ ...firstSpaceCamera, perspective: this.project.space.camera.perspective });
  }

  /** Equations of the plane with a z, which an empty picture in space offers to draw. */
  readonly drawable = $derived.by<readonly Equation[]>(() => {
    if (!this.inSpace || this.entries.length > 0) return [];
    return this.plane.filter((e) => {
      const reading = this.reading(e.text);
      return reading?.ok && reading.parameters.includes("z");
    });
  });

  /** The heights that the application found. Nobody chose them, so there is nothing to undo. */
  setHeights(heights: Pick<Box, "zMin" | "zMax">): void {
    const { space } = this.project;
    this.amend(changeSpace(this.project, { box: { ...space.box, ...heights } }));
    this.follow();
  }

  adjustLook(id: number, change: Partial<Look>, group: string | null = null): void {
    const e = this.equation(id);
    if (e) this.adjust(id, { look: { ...e.look, ...change } }, group);
  }

  adjustShape(id: number, change: (shape: Shape) => Shape, group: string | null = null): void {
    const shape = this.equation(id)?.shape;
    if (shape) this.adjust(id, { shape: change(shape) }, group);
  }

  addShape(shape: Shape | PolytopeKind): void {
    const { project, id } = addEquation(this.project, "", typeof shape === "string" ? newShape(shape) : shape);
    if (id === null) return this.openDraft();
    this.editing = null;
    this.change(project);
    this.select(id);
  }

  /** The equation says what a ready shape is; the shape takes its place. */
  makeShape(id: number, shape: Shape): void {
    this.editing = null;
    this.adjust(id, { text: "", shape });
  }

  /** The shape that the picture shows, or null for the surfaces. Both together would have no common size. */
  readonly shapeShown = $derived.by<Equation | null>(() => {
    if (!this.inSpace) return null;
    const chosen = this.entries.find((e) => e.id === this.selected);
    if (chosen && !this.atSection) return chosen.shape ? chosen : null;
    return this.entries.every((e) => e.shape) ? (this.entries.find((e) => e.shape) ?? null) : null;
  });

  toggleSection(): void {
    const { box, section } = this.project.space;
    this.sectionOpened = !section;
    if (section) {
      this.atSection = false;
      this.#lastSection = section;
      return this.changeSpace({ section: null });
    }
    // The plane as it was, so that the whole and the cut surface can be shown in turn.
    const last = this.#lastSection;
    if (last) {
      const [low, high] = offsets(last.normal, box);
      if (last.offset >= low && last.offset <= high) {
        this.changeSpace({ section: last });
        this.atSection = true;
        return;
      }
    }
    const used = this.entries.map((e) => e.colour);
    const colour = [2, 3, 4, 5, 6, 1].find((c) => !used.includes(c)) ?? 2;
    const middle = Number(((box.zMin + box.zMax) / 2).toPrecision(6));
    this.changeSpace({ section: { normal: [0, 0, 1], offset: middle, hide: "above", hatch: true, colour } });
    this.atSection = true;
  }

  /** Changes the section. Its plane stays in the box. `patient`: one drag of the hand is one step of undo, however slow it is. */
  cutAt(change: Partial<Section>, group: string | null = null, patient = false): void {
    const { box, section } = this.project.space;
    if (!section) return;
    const next = { ...section, ...change };
    const [low, high] = offsets(next.normal, box);
    this.changeSpace({ section: { ...next, offset: Math.min(high, Math.max(low, next.offset)) } }, group, patient);
  }

  /** The curve of a section z = offset as an equation of the plane, where z is a letter with this value. */
  openInPlane(id: number): void {
    const from = this.equation(id);
    const { section } = this.project.space;
    if (!from || !section) return;
    if (this.plane.length >= MOST_EQUATIONS) return this.say({ text: `The plane holds ${MOST_EQUATIONS} equations. Delete one there first.` });
    this.#leavePicture();
    const { project, id: copy } = addEquation({ ...this.project, picture: "plane" }, from.text);
    this.change(changeParameter(project, "z", { value: section.offset }));
    if (copy !== null) this.select(copy);
  }

  /**
   * The box around all visible surfaces, with round ends, or the first one. A surface z = f(x, y) fills every x and y, so
   * only the heights are looked for again.
   */
  boxOnSurfaces(whole: boolean): void {
    if (whole && this.entries.some((e) => e.shown && this.space.meshOf(e.id)?.result?.form === "height")) {
      this.space.trust(false);
      return this.changeSpace({ autoZ: true });
    }
    const bounds = whole ? this.entries.flatMap((e) => (e.shown ? (this.space.meshOf(e.id)?.result?.facts.bounds ?? []) : [])) : [];
    if (bounds.length === 0) return this.changeSpace({ box: firstSpace.box, autoZ: true });
    const box = roundBox(bounds);
    this.changeSpace({ box, autoZ: false });
  }

  // Files --------------------------------------------------------------------------------------------

  /** The heights of a project that was there before are kept until something else is typed, if it has a picture in space. */
  #trust(known = true): void {
    this.space.trust(known && entriesOf(this.project, "space").length > 0);
  }

  /** The selected entry, or the one that was selected last in the open picture, or its first one. */
  #reselect(): void {
    const entry = (id: number | null | undefined) => this.entries.find((e) => e.id === id);
    this.selected = (entry(this.selected) ?? entry(this.#chosen.get(this.place)) ?? this.entries[0])?.id ?? null;
  }

  readonly #versions = () => ({ application: __APP_VERSION__, engine: this.engineVersion });
  text = (run: Uint8Array | null = null) => writeProject(this.project, this.view ?? this.project.range, this.#versions(), run);
  /** Name of the file into which the next saving goes. */
  readonly fileName = $derived(this.#files.get(this.project.document)?.name ?? null);
  /** The view does not count: looking around is no work that could be lost. */
  readonly unsaved = $derived.by(() => {
    const [now, saved] = [this.project, this.#files.get(this.project.document)?.saved];
    if (isEmpty(now) || now === saved) return false;
    if (!saved || (["title", "equations", "parameters", "grid", "tilesOf", "system", "data"] as const).some((k) => now[k] !== saved[k])) return true;
    return (["axes", "scale", "section", "autoZ"] as const).some((k) => now.space[k] !== saved.space[k]) || (!now.space.autoZ && now.space.box !== saved.space.box);
  });

  /** Keeps a copy on the device, so that the next start continues here. */
  autosave(): void {
    if (this.blank && this.#unread) return;
    this.#unread = false;
    keep("project", this.blank ? null : this.text());
  }

  /** The application goes into the background, where the system may end it. Keeps the steps for Undo as well. */
  rest(): void {
    const { table } = this.laws;
    table.settle?.();
    if (table.touched || this.#touched) keep("rows", table.unfinished && JSON.stringify(table.unfinished));
    table.touched = false;
    if ((this.blank && this.#unread) || !this.#touched) return;
    this.#touched = false;
    this.autosave();
    const text = load("project");
    // Steps that no longer fit make room for the project.
    if (text === null || !keep("history", keepHistory(this.#history, text, !this.unsaved))) keep("history", null);
  }

  async save(again = true): Promise<void> {
    try {
      // What is written is the project of this moment, also if it is changed while the dialog is open.
      const { project } = this;
      const alone = this.text();
      const view = this.view ?? project.range;
      const former = this.fileName;
      // A run goes into the file, so that it goes on where it was. The copy on the device has none; it is computed again.
      const run = await this.simulation.save();
      const text = run ? writeProject(project, view, this.#versions(), run) : alone;
      const name = await files.saveProject(project.document, project.title, text, again && former !== null);
      if (name === null) return;
      const shown = name || former || project.title;
      this.#file(shown, project);
      addRecent(shown, text);
      this.recent = recentFiles();
      this.say({ text: files.keepsFile ? `Saved as ${shown}.` : `${shown} was handed to the browser as a download.` });
    } catch (error) {
      this.say({ text: messageOf(error), wrong: true });
    }
  }

  async open(): Promise<void> {
    try {
      const file = await files.open("cartesian");
      // A file that was refused must not become the one into which the next saving goes.
      if (file && this.load(file.name, file.text)) await files.accept(this.project.document);
    } catch (error) {
      this.say({ text: messageOf(error), wrong: true });
    }
  }

  #file(name: string | null, project = this.project): void {
    this.#touched = true;
    this.#files = new Map([...this.#files, [project.document, { name, saved: project }]]);
  }

  openRecent(file: Recent): void {
    this.load(file.name, file.text, false);
  }

  /**
   * Shows a project from a file, or from the copy of one on the device, which is not the file. Returns `false`
   * if it was refused; then nothing changes, and the reason is said.
   */
  load(name: string, text: string, isFile = true): boolean {
    let read: ReturnType<typeof readProject>;
    try {
      read = readProject(text);
    } catch (error) {
      this.say({ text: `${name || "The file"} was not opened. ${messageOf(error)}`, wrong: true });
      return false;
    }
    const { project, notes, versions, run } = read;
    const left = this.#show(project, true, run);
    if (isFile) this.#file(name || project.title);
    addRecent(name || project.title, text);
    this.recent = recentFiles();
    const other = versions.engine && this.engineVersion !== "unknown" && versions.engine !== this.engineVersion;
    const more = left ? [left.text] : [];
    if (notes.length > 0) this.say({ ...left, text: "The file was opened, but parts of it were skipped.", lines: [...notes, ...more], wrong: true });
    else if (other) this.say({ ...left, text: `The file was made with engine ${versions.engine}. The plots shown now are computed with engine ${this.engineVersion}.`, lines: more });
    else if (left) this.say(left);
    return true;
  }

  /** Shows a new project that belongs to no file, such as an example. */
  begin(project: Project): void {
    const left = this.#show(project);
    // Nothing is lost if it is left again without a change.
    this.#file(null);
    if (left) this.say(left);
  }

  /**
   * Replaces the project. Undo leads back to the former one with its file and everything in it, so there is no
   * question before; if it had changes that are in no file, the message for the user is returned.
   */
  #show(project: Project, fromFile = false, run: Uint8Array<ArrayBuffer> | null = null): Notice | null {
    const [before, unsaved] = [this.project, this.unsaved];
    const disturbed = this.notice !== null;
    this.notice = null;
    this.#lastSection = null;
    this.#fitting?.abort();
    const size = this.size;
    const camera = size && (project.range ? cameraOn(project.range, size) : firstCamera(size));
    this.draft = null;
    this.editing = null;
    this.tile = null;
    this.trace = null;
    this.simulation.reset(run);
    this.change(size ? { ...project, camera, range: null } : project);
    this.#asked = disturbed && camera && project.range ? { range: project.range, camera } : null;
    this.#trust(fromFile);
    this.playing = false;
    this.sectionOpened = false;
    this.atSection = project.picture === "space" && project.space.section !== null;
    this.spaceTool = "turn";
    this.#chosen.clear();
    this.selected = this.entries[0]?.id ?? null;
    return unsaved ? { text: `The project \u201c${before.title}\u201d was closed. It has changes that are not saved.`, undoTo: before } : null;
  }

  newFile(): void {
    this.begin(newProject());
    this.openDraft();
  }

  // Words --------------------------------------------------------------------------------------------

  say(notice: Notice): void {
    this.notice = notice;
    clearTimeout(this.#noticeTimer);
    // It takes the place of the evidence, so it goes soon, if it does not offer a way back.
    if (!notice.wrong) this.#noticeTimer = setTimeout(() => (this.notice = null), notice.undoTo ? 10_000 : 6000);
  }

  async copyLatex(id: number): Promise<void> {
    const e = this.equation(id);
    const reading = e && this.reading(e.text, e.place);
    if (!reading?.ok) return;
    this.say(await copied(reading.latex));
  }

  /** The equation in one line, for descriptions. */
  lineOf(e: Equation): string {
    if (e.shape) return shapeTitle(e.shape);
    const reading = this.reading(e.text, e.place);
    return reading?.ok ? lineOf(reading.tree) : e.text;
  }
}

/** A state as it is when it is made. */
function made(project: Project): Project {
  if (project.began === undefined) return project;
  const { began: _, ...rest } = project;
  return rest;
}

const hasFailed = (reading: Reading): reading is Reading & { readonly ok: false } => !reading.ok && reading.kind === "internal";
const readingKey = (text: string, place: Place) => `${place} ${text}`;

/** A copy without one entry, or the same map or set if it is not in it. */
function without<T extends ReadonlySet<number> | ReadonlyMap<number, unknown>>(all: T, id: number): T {
  if (!all.has(id)) return all;
  const copy = new (all.constructor as new (from: T) => Set<number>)(all);
  copy.delete(id);
  return copy as unknown as T;
}

/** Copies a text and says so, or why not. */
export const copied = async (text: string): Promise<Notice> =>
  (await copy(text)) ? { text: `Copied: ${text}` } : { text: "The system refused access to the clipboard.", wrong: true };

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Some web views know only the old way. It takes the focus.
    const before = document.activeElement as HTMLElement | null;
    const field = document.body.appendChild(document.createElement("textarea"));
    field.value = text;
    field.select();
    const done = document.execCommand("copy");
    field.remove();
    before?.focus();
    return done;
  }
}

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error));
const asPlotError = (error: unknown) => (error instanceof PlotError ? error : new PlotError("internal", messageOf(error)));
