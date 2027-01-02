import { PlotError, type CutResult, type Formula, type PlotRequest, type PlotResult, type PolytopeResult, type SurfaceRequest, type SurfaceResult } from "../engine/types.ts";
import type { Equation } from "../project/project.ts";
import type { Section, Space } from "../project/space.ts";
import type { Session, State } from "../session.svelte.ts";
import { axisOf, frameOf, planeOf } from "./section.ts";
import { ALLOWED, boxOnHeights, cellsFor, megabytesFor, PROBE, probeRequest, rangeOfHeights } from "./heights.ts";
import { coarser, LatestSurface, type SurfaceOutcome } from "./latest.ts";
import { requestOf } from "./polytope.ts";
import type { CutLine } from "./surface-gl.ts";

interface Answer {
  readonly request: SurfaceRequest;
  readonly final: boolean;
  readonly result: SurfaceResult | null;
  readonly error: PlotError | null;
  /** Small grid of the first quick picture, for turning on slow devices. */
  readonly rough: SurfaceResult | null;
  /** The wanted grid needs so many megabytes, more than was allowed. The result, if there is one, has a coarser grid. */
  readonly needs: number | null;
}

/** Longer waits are shown with their progress. */
const NOTICEABLE = 150;
/** Rest after a movement of the section before the plotter encloses its curve. */
const REST = 140;
/** Points of the surface that is shown while the user decides about the memory for a finer one. */
const POINTS = 2_000_000;
/** After a movement of a value the page waits this long before it speaks about the surface again, as in the plane. */
const QUIET = 180;
/** Halvings for the curve of a section: cells about as wide as a pixel of the picture. */
const DEPTH = 10;

const contentOf = (r: SurfaceRequest) => JSON.stringify([r.equation, r.parameters]);
const placeOf = (r: SurfaceRequest) => JSON.stringify([r.equation, r.parameters, r.box]);
const keyOf = (r: SurfaceRequest) => JSON.stringify([r.equation, r.parameters, r.box, r.cells]);
/** Both results are about the same surface in the same box, apart from their detail. */
const samePlace = (a: SurfaceResult, b: SurfaceResult) => a.form === b.form && placeOf(a.settings) === placeOf(b.settings);
const asError = (e: unknown) => (e instanceof PlotError ? e : new PlotError("internal", e instanceof Error ? e.message : String(e)));

/** Keeps the engine at the newest question of one kind and drops the ones in between. */
class Newest<Q, A> {
  #running = false;
  #waiting: { question: Q } | null = null;
  readonly #ask: (question: Q) => Promise<A>;
  readonly #show: (question: Q, answer: A | PlotError) => void;

  constructor(ask: (question: Q) => Promise<A>, show: (question: Q, answer: A | PlotError) => void) {
    this.#ask = ask;
    this.#show = show;
  }

  async want(question: Q): Promise<void> {
    if (this.#running) {
      this.#waiting = { question };
      return;
    }
    this.#running = true;
    this.#show(question, await this.#ask(question).catch(asError));
    this.#running = false;
    const next = this.#waiting;
    this.#waiting = null;
    if (next) void this.want(next.question);
  }
}

/** What the pixels of the picture in space show: results by equation, without grey surfaces, and curves of the section. */
export interface SpacePicture {
  readonly surfaces: ReadonlyMap<number, SurfaceResult>;
  readonly curves: ReadonlyMap<number, PlotResult>;
  readonly shape: { readonly id: number; readonly result: PolytopeResult } | null;
}

/** What the engine does for the picture in space. The project and the readings belong to the session. */
export class SpaceWork {
  readonly #session: Session;

  #answers = $state.raw<ReadonlyMap<number, Answer>>(new Map());
  #late = $state.raw<ReadonlySet<number>>(new Set());
  #stopped = $state.raw<ReadonlySet<number>>(new Set());
  #cuts = $state.raw<ReadonlyMap<number, CutResult>>(new Map());
  #plots = $state.raw<ReadonlyMap<number, PlotResult>>(new Map());
  #shapes = $state.raw<ReadonlyMap<number, { key: string; result: PolytopeResult | PlotError }>>(new Map());
  #picture = $state.raw<SpacePicture | null>(null);
  /** A value of a surface is changing. Nothing is stated about it meanwhile. */
  moving = $state(false);
  #movingTimer: ReturnType<typeof setTimeout> | undefined;
  #stirs = 0;
  /** Share of the running surface that is done. */
  progress = $state(0);

  readonly #surfaces = new Map<number, LatestSurface>();
  readonly #wanted = new Map<number, SurfaceRequest>();
  /** Coarser requests that were sent in place of one that needs too much memory. */
  readonly #instead = new Map<number, { asked: string; wanted: SurfaceRequest; needs: number }>();
  /** Megabytes to which the user has agreed, for one surface. */
  readonly #agreed = new Map<number, number>();
  readonly #timers = new Map<number, ReturnType<typeof setTimeout>>();
  readonly #cutters = new Map<number, Newest<{ request: SurfaceRequest; section: Section }, CutResult>>();
  readonly #turners = new Map<number, Newest<Equation, PolytopeResult>>();
  /** Section and formulas for which the plotter was asked last. */
  readonly #plotted = new Map<number, string>();
  readonly #plotting = new Map<number, AbortController>();
  #restTimer: ReturnType<typeof setTimeout> | undefined;

  /** For which formulas and sides of the box the heights were looked for. */
  #probed = "";
  #probing = "";

  constructor(session: Session) {
    this.#session = session;
  }

  /** Another project is shown. The heights of a file are kept until something else is typed. */
  trust(fromFile: boolean): void {
    this.#probing = "";
    this.#probed = fromFile ? "file" : "";
  }

  // Asking -------------------------------------------------------------------------------------------

  /** Called after every change while the picture in space is open. */
  follow(entries: readonly Equation[], space: Space): void {
    const present = new Set(entries.map((e) => e.id));
    for (const id of [...this.#surfaces.keys(), ...this.#turners.keys()]) if (!present.has(id)) this.#forget(id);
    if (!this.#heights(entries, space)) return;
    for (const e of entries) {
      if (e.shape) this.#turn(e);
      else this.#surface(e, space);
    }
    this.#cutAll(entries, space);
  }

  /** Nothing is computed while another picture is open. */
  rest(): void {
    for (const [id, surface] of this.#surfaces) {
      surface.cancel();
      if (!this.#answers.get(id)?.final) this.#wanted.delete(id);
      this.#onTime(id);
    }
    clearTimeout(this.#restTimer);
    clearTimeout(this.#movingTimer);
    this.#stirs++;
    if (this.moving) this.moving = false;
  }

  #stir(): void {
    if (!this.moving) this.moving = true;
    clearTimeout(this.#movingTimer);
    const last = ++this.#stirs;
    const rest = () => {
      if (last === this.#stirs) this.moving = false;
    };
    // On a slow device the next step of the slider may already wait while the page works. It comes before the next refresh.
    this.#movingTimer = setTimeout(() => requestAnimationFrame(() => setTimeout(rest)), QUIET);
  }

  #requestOf(e: Equation, space: Space): SurfaceRequest | null {
    const reading = this.#session.reading(e.text, "space");
    if (!reading?.ok || e.shape) return null;
    const agreed = this.#agreed.get(e.id);
    return {
      equation: e.text, parameters: this.#session.valuesOf(reading.parameters), box: space.box, cells: cellsFor(reading.form, space.box, e.look.cells), measure: true,
      ...(agreed && { megabytes: agreed }),
    };
  }

  /**
   * Chooses the heights of the box from the surfaces z = f(x, y), if the user has not. Moving a slider does not change
   * them, so that the picture stays at rest. Returns false while they are being looked for.
   */
  #heights(entries: readonly Equation[], space: Space): boolean {
    if (!space.autoZ) return true;
    const formulas: Formula[] = [];
    const heights: SurfaceRequest[] = [];
    for (const e of entries) {
      const reading = e.shown && !e.shape ? this.#session.reading(e.text, "space") : null;
      if (!reading?.ok) continue;
      formulas.push(reading);
      const request = reading.form === "height" ? this.#requestOf(e, space) : null;
      if (request) heights.push(probeRequest(request));
    }
    const { xMin, xMax, yMin, yMax } = space.box;
    const key = JSON.stringify([formulas.map((f) => f.text), xMin, xMax, yMin, yMax]);
    if (this.#probed === "file" && formulas.length > 0) this.#probed = key;
    if (formulas.length === 0 || key === this.#probed) return true;
    if (key === this.#probing) return false;
    this.#probing = key;
    const only = heights.length === formulas.length;
    void Promise.all(heights.map((r) => this.#session.engine.surface(r).catch(() => null))).then((found) => {
      if (this.#probing !== key) return;
      this.#probed = key;
      this.#probing = "";
      const ranges = found.flatMap((r) => {
        const range = r && rangeOfHeights(r, PROBE);
        return range ? [range] : [];
      });
      this.#session.setHeights(boxOnHeights(space.box, ranges, only));
    });
    return false;
  }

  #surface(e: Equation, space: Space): void {
    const { id } = e;
    const reading = this.#session.reading(e.text, "space");
    const request = e.shown ? this.#requestOf(e, space) : null;
    const before = this.#wanted.get(id);
    if ((request ? keyOf(request) : "") === (before ? keyOf(before) : "")) return;
    const surface = this.#surfaces.get(id) ?? new LatestSurface(this.#session.engine, (o) => this.#receive(id, o), (share) => (this.progress = share));
    this.#surfaces.set(id, surface);
    if (before && request && before.equation === request.equation && contentOf(before) !== contentOf(request)) this.#stir();
    if (this.#stopped.has(id)) this.#stopped = new Set([...this.#stopped].filter((s) => s !== id));
    if (!request || !reading?.ok) {
      this.#wanted.delete(id);
      this.#onTime(id);
      surface.cancel();
      return;
    }
    this.#wanted.set(id, request);
    this.#waitFor(id);
    const form = reading.form === "height" ? "height" : "surface";
    const needs = Math.ceil(megabytesFor(form, request.cells));
    this.#instead.delete(id);
    if (needs > (request.megabytes ?? ALLOWED)) {
      // The need is known before the work: a coarser surface is shown, and the page asks.
      const less = coarser(request, form, POINTS) ?? request;
      this.#instead.set(id, { asked: keyOf(less), wanted: request, needs });
      surface.request(less, form);
    } else surface.request(request, form);
  }

  /** The user agrees to the memory that a surface needs, and to half as much again, because the need was estimated. */
  agree(id: number): void {
    const needs = this.#answers.get(id)?.needs;
    if (!needs) return;
    this.#agreed.set(id, Math.ceil(1.5 * needs));
    this.resume(id);
  }

  #receive(id: number, outcome: SurfaceOutcome): void {
    const { final } = outcome;
    const instead = this.#instead.get(id);
    const given = instead?.asked === keyOf(outcome.request);
    const request = given ? instead!.wanted : outcome.request;
    const before = this.#answers.get(id);
    let result = "result" in outcome ? outcome.result : null;
    let error = "error" in outcome ? asError(outcome.error) : null;
    let needs = given ? instead!.needs : null;
    if (error?.megabytes) {
      needs = error.megabytes;
      // The coarser surface that is there stays true.
      if (before?.result && placeOf(before.request) === placeOf(request)) [result, error] = [before.result, null];
    }
    const quick = !final && result !== null && result.settings.cells.join() !== request.cells.join();
    const rough = quick ? result : before && placeOf(before.request) === placeOf(request) ? before.rough : null;
    if (result) this.#session.engineVersion = result.engineVersion;
    this.#answers = new Map([...this.#answers, [id, { request, final, result, error, rough, needs }]]);
    if (final) this.#onTime(id);
    this.#session.follow();
  }

  #waitFor(id: number): void {
    if (this.#timers.has(id) || this.#late.has(id)) return;
    this.progress = 0;
    this.#timers.set(id, setTimeout(() => {
      this.#timers.delete(id);
      this.#late = new Set([...this.#late, id]);
    }, NOTICEABLE));
  }

  #onTime(id: number): void {
    clearTimeout(this.#timers.get(id));
    this.#timers.delete(id);
    if (this.#late.has(id)) this.#late = new Set([...this.#late].filter((l) => l !== id));
  }

  #turn(e: Equation): void {
    const key = JSON.stringify(requestOf(e.shape!));
    if (!e.shown || this.#shapes.get(e.id)?.key === key) return;
    let turner = this.#turners.get(e.id);
    if (!turner) {
      turner = new Newest(
        (q: Equation) => this.#session.engine.polytope(requestOf(q.shape!)),
        (q, result) => {
          if (!(result instanceof PlotError)) this.#session.engineVersion = result.engineVersion;
          this.#shapes = new Map([...this.#shapes, [q.id, { key: JSON.stringify(requestOf(q.shape!)), result }]]);
        },
      );
      this.#turners.set(e.id, turner);
    }
    void turner.want(e);
  }

  // Section ------------------------------------------------------------------------------------------

  #cutAll(entries: readonly Equation[], space: Space): void {
    clearTimeout(this.#restTimer);
    const { section } = space;
    if (!section) {
      if (this.#cuts.size > 0) this.#cuts = new Map();
      if (this.#plots.size > 0) this.#plots = new Map();
      this.#plotted.clear();
      return;
    }
    for (const e of entries) {
      const result = e.shown ? this.#answers.get(e.id)?.result : null;
      if (!result || result.triangles.length === 0) continue;
      const cut = this.#cuts.get(e.id);
      const plane = planeOf(section);
      if (cut && keyOf(cut.settings) === keyOf(result.settings) && JSON.stringify(cut.plane) === JSON.stringify(plane)) continue;
      let cutter = this.#cutters.get(e.id);
      if (!cutter) {
        cutter = new Newest(
          ({ request, section: s }) => this.#session.engine.cut(request, planeOf(s)),
          (_, answer) => {
            if (!(answer instanceof PlotError)) this.#cuts = new Map([...this.#cuts, [e.id, answer]]);
          },
        );
        this.#cutters.set(e.id, cutter);
      }
      void cutter.want({ request: result.settings, section });
    }
    this.#restTimer = setTimeout(() => this.#encloseAll(entries, space), REST);
  }

  /** The curve of the section as the plotter encloses it, for the section as it is now. */
  #plotRequest(e: Equation, space: Space): PlotRequest | null {
    const { section, box } = space;
    const surface = section && e.shown ? this.#requestOf(e, space) : null;
    const frame = surface && frameOf(section!, box);
    if (!surface || !frame?.view) return null;
    const method = axisOf(section!) === null ? "affine" : "interval";
    return { equation: surface.equation, parameters: surface.parameters, view: frame.view, depth: DEPTH, method, tiles: true, section: frame.plane };
  }

  #encloseAll(entries: readonly Equation[], space: Space): void {
    for (const e of entries) {
      const request = this.#plotRequest(e, space);
      const key = JSON.stringify(request);
      if (this.#plotted.get(e.id) === key) continue;
      this.#plotting.get(e.id)?.abort();
      this.#plotted.set(e.id, key);
      if (!request) continue;
      const controller = new AbortController();
      this.#plotting.set(e.id, controller);
      this.#session.engine.plot(request, controller.signal).then(
        (result) => (this.#plots = new Map([...this.#plots, [e.id, result]])),
        () => {
          // Stopped, or the section is too narrow for the plotter. The line of the mesh stays, as a preview.
          if (!controller.signal.aborted) this.#refused = key;
        },
      );
    }
  }
  #refused = $state("");

  #forget(id: number): void {
    this.#surfaces.get(id)?.cancel();
    this.#plotting.get(id)?.abort();
    this.#onTime(id);
    for (const map of [this.#surfaces, this.#wanted, this.#instead, this.#agreed, this.#cutters, this.#turners, this.#plotted, this.#plotting]) map.delete(id);
    const without = <T>(all: ReadonlyMap<number, T>) => (all.has(id) ? new Map([...all].filter(([k]) => k !== id)) : all);
    this.#answers = without(this.#answers);
    this.#cuts = without(this.#cuts);
    this.#plots = without(this.#plots);
    this.#shapes = without(this.#shapes);
  }

  // Answers ------------------------------------------------------------------------------------------

  /** Read inside `$derived`, so that it follows the answers. */
  state(e: Equation): State {
    if (e.shape) {
      if (!e.shown) return { kind: "hidden", formula: null };
      const answer = this.#shapes.get(e.id);
      if (!answer) return { kind: "plotting", formula: null };
      if (answer.result instanceof PlotError) return { kind: "refused", formula: null, message: answer.result.message };
      return { kind: "shape", result: answer.result };
    }
    const formula = this.#session.reading(e.text, "space") as Formula;
    if (!e.shown) return { kind: "hidden", formula };
    const answer = this.#answers.get(e.id);
    const wanted = this.#requestOf(e, this.#session.project.space);
    const former = !answer || !wanted || contentOf(answer.request) !== contentOf(wanted);
    const moved = former || placeOf(answer.request) !== placeOf(wanted);
    if (this.#stopped.has(e.id) && moved) return { kind: "stopped", formula };
    if (former) return { kind: "plotting", formula };
    if (answer.error) return { kind: "refused", formula, message: answer.error.message, megabytes: answer.needs };
    const coarse = answer.result!.settings.cells.join() !== answer.request.cells.join();
    return { kind: "surface", formula, result: answer.result!, moved, coarse, final: answer.final && keyOf(answer.request) === keyOf(wanted), needs: answer.needs };
  }

  /** The view tells what its pixels show, after every picture, and `null` when it goes. */
  shows(picture: SpacePicture | null): void {
    const same = <T>(a: ReadonlyMap<number, T>, b: ReadonlyMap<number, T>) => a.size === b.size && [...a].every(([id, r]) => b.get(id) === r);
    const before = this.#picture;
    if (picture && before && picture.shape?.id === before.shape?.id && picture.shape?.result === before.shape?.result && same(picture.surfaces, before.surfaces) && same(picture.curves, before.curves)) return;
    this.#picture = picture;
  }

  /**
   * What may be said about an entry. Until the picture of a new result is there, the words are those of the result
   * that is seen, if it belongs to the same surface and box; otherwise nothing is stated.
   */
  seen(e: Equation, state: State): State {
    if (state.kind === "shape") {
      const { shape } = this.#picture ?? {};
      return shape?.id === e.id ? { kind: "shape", result: shape.result } : { kind: "plotting", formula: null };
    }
    if (state.kind !== "surface") return state;
    const drawn = this.#picture?.surfaces.get(e.id);
    if (drawn === state.result) return state;
    if (!drawn || !samePlace(drawn, state.result)) return { kind: "plotting", formula: state.formula };
    return { ...state, result: drawn, coarse: true, final: false };
  }

  /** The last mesh of an equation, whether or not it still belongs to it, and the coarse one of the same surface. */
  meshOf = (id: number) => this.#answers.get(id) ?? null;
  shapeOf(id: number): PolytopeResult | null {
    const result = this.#shapes.get(id)?.result;
    return result instanceof PlotError ? null : (result ?? null);
  }

  /** The curve of the section that is on the screen is the enclosed one of the section as it is now. */
  isEnclosed(e: Equation): boolean {
    const { enclosed } = this.cutOf(e);
    return enclosed !== null && this.#picture?.curves.get(e.id) === enclosed;
  }

  /** The curves of the section. `enclosed` only if the plotter answered for exactly this section. */
  cutOf(e: Equation): CutLine {
    const request = this.#plotRequest(e, this.#session.project.space);
    const plot = this.#plots.get(e.id);
    const enclosed = request && plot && JSON.stringify(plot.settings) === JSON.stringify(request) ? plot : null;
    return { id: e.id, enclosed, cut: this.#cuts.get(e.id) ?? null };
  }

  /** The plotter refused the section as it is now. */
  refused = (e: Equation) => this.#refused !== "" && this.#refused === JSON.stringify(this.#plotRequest(e, this.#session.project.space));

  isLate = (id: number) => this.#late.has(id);
  isStopped = (id: number) => this.#stopped.has(id);
  get busy(): boolean {
    return this.#late.size > 0;
  }

  stop(): void {
    const stopped = new Set(this.#stopped);
    for (const id of this.#late) {
      this.#surfaces.get(id)?.cancel();
      stopped.add(id);
    }
    this.#stopped = stopped;
    for (const id of stopped) this.#onTime(id);
  }

  resume(id: number): void {
    this.#stopped = new Set([...this.#stopped].filter((s) => s !== id));
    this.#wanted.delete(id);
    if (this.#shapes.get(id)?.result instanceof PlotError) this.#shapes = new Map([...this.#shapes].filter(([s]) => s !== id));
    this.#session.follow();
  }
}

