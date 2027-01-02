import { faultClaim, lawsClaim, zoomClaim, type Claim } from "../claims.ts";
import { PlotError, type Engine, type Law, type LawsResult } from "../engine/types.ts";
import type { LineContent } from "../line.ts";
import { entriesOf, MOST_EQUATIONS } from "../project/project.ts";
import { addLaw } from "./add-law.ts";
import { extentOf, type Data } from "./data.ts";
import { viewOn } from "./frame.ts";
import { PictureState, pointClaim } from "./picture.svelte.ts";
import { RowsWork, type RowsHost } from "./rows.svelte.ts";

type Columns = Data["columns"];

/** What the search needs of a session. */
export interface LawsHost extends RowsHost {
  readonly engine: Pick<Engine, "laws">;
  /** The letters that the formulas of the project use. */
  readonly usedLetters: Iterable<string>;
  /** The next answer in the line is read out once. */
  announce?(): void;
}

export type LawsState =
  | { readonly kind: "empty" }
  | { readonly kind: "ready" }
  /** `share` is null where the engine does not report it, as in the browser. */
  | { readonly kind: "searching"; readonly share: number | null }
  /** `row` is counted from 0. */
  | { readonly kind: "refused"; readonly message: string; readonly row: number | null }
  | { readonly kind: "found"; readonly result: LawsResult };

/** Undo brings a former table back, and its laws with it. */
const KEPT = 5;
const LAWS = 10;

/**
 * The search for laws in the data of the project. It begins only when it is asked for. A result belongs to its columns,
 * which are never changed in place, so it is gone as soon as one number of the table is another one.
 */
export class LawsWork {
  readonly #host: LawsHost;
  #answers = $state.raw<ReadonlyMap<Columns, LawsResult | PlotError>>(new Map());
  #running = $state.raw<{ readonly columns: Columns; readonly stop: AbortController } | null>(null);
  #share = $state.raw<number | null>(null);
  /** The table to which the two choices below belong. */
  #chosenFor: Columns | null = null;
  /** The law whose curve is shown, by its place in the list, or -1 for none. */
  chosen = $state(0);
  /** The laws that do not describe the data were asked for. */
  closest = $state(false);

  readonly table: RowsWork;
  readonly picture = new PictureState();

  constructor(host: LawsHost) {
    this.#host = host;
    this.table = new RowsWork(host);
  }

  get state(): LawsState {
    const columns = this.#host.project.data?.columns;
    if (!columns) return { kind: "empty" };
    if (this.#running?.columns === columns) return { kind: "searching", share: this.#share };
    const answer = this.#answers.get(columns);
    if (!answer) return { kind: "ready" };
    return answer instanceof PlotError ? { kind: "refused", message: answer.message, row: answer.kind === "data" ? answer.position : null } : { kind: "found", result: answer };
  }

  /** The laws that may be shown now: none that does not describe the data, unless somebody asked for them. */
  get shown(): readonly Law[] {
    const { state } = this;
    if (state.kind !== "found" || state.result.outcome === "none") return [];
    return state.result.outcome !== "undescribed" ? state.result.laws : this.closest ? state.result.closest : [];
  }

  /** The law whose curve is shown. */
  get law(): Law | null {
    return this.shown[this.chosen] ?? null;
  }

  /** What the line below the picture says: about the laws, or the numbers of a point, or that a rectangle is awaited. */
  get line(): LineContent {
    const { state, picture } = this;
    const { data } = this.#host.project;
    const claim = (): Claim | null => {
      if (picture.zooming) return zoomClaim;
      if (data && picture.picked !== null && picture.picked < data.columns[0].length) return pointClaim(data, picture.picked, this.law);
      if (state.kind === "found") {
        const claim = lawsClaim(state.result, this.chosen, this.closest);
        return this.law && picture.undrawn ? { ...claim, rest: [...claim.rest, "view too narrow for the curve"] } : claim;
      }
      return state.kind === "refused" ? faultClaim(state.row === null ? state.message : `Row ${state.row + 1}: ${state.message}`) : null;
    };
    return {
      claim: claim(),
      about: "",
      // The button that stops it stands in the sheet.
      work: state.kind === "searching" ? { name: "Searching for laws", share: state.share } : null,
      act: (action) => {
        if (action === "closest") this.askClosest();
        else if (action === "end") this.end();
        else if (action === "resume") void this.find();
      },
    };
  }

  /** Shows the laws that do not describe the data. None of them is drawn before somebody chooses it. */
  askClosest(): void {
    this.closest = true;
    this.chosen = -1;
  }
  /** Ends what the line shows in place of the laws. */
  end(): void {
    if (this.picture.zooming) this.picture.zooming = false;
    else this.picture.picked = null;
  }

  /** One search at a time; a new one ends the former. */
  async find(): Promise<void> {
    const columns = this.#host.project.data?.columns;
    if (!columns) return;
    this.stop();
    const running = { columns, stop: new AbortController() };
    this.#running = running;
    this.#share = null;
    this.#choose(columns);
    this.table.open = false;
    this.#host.announce?.();
    const watch = { signal: running.stop.signal, onProgress: (share: number) => void (this.#running === running && (this.#share = share)) };
    let answer: LawsResult | PlotError;
    try {
      answer = await this.#host.engine.laws({ columns, keep: LAWS }, watch);
    } catch (error) {
      if (running.stop.signal.aborted) return;
      answer = error instanceof PlotError ? error : new PlotError("internal", error instanceof Error ? error.message : String(error));
    }
    // An answer can arrive in the moment in which the search is stopped.
    if (this.#running !== running) return;
    this.#running = null;
    const others = [...this.#answers].filter(([c]) => c !== columns).slice(1 - KEPT);
    this.#answers = new Map([...others, [columns, answer]]);
  }

  /** A former result for the same data stays. */
  stop(): void {
    this.#running?.stop.abort();
    this.#running = null;
  }

  /** Called after every change of the project: nobody waits for the laws of another table. */
  follow(): void {
    const columns = this.#host.project.data?.columns ?? null;
    if (this.#running && this.#running.columns !== columns) this.stop();
    if (columns !== this.#chosenFor) this.#choose(columns);
    this.table.follow();
  }

  /** The first law of a table, and not the laws that do not describe it. */
  #choose(columns: Columns | null): void {
    this.#chosenFor = columns;
    this.chosen = 0;
    this.closest = false;
    this.picture.picked = null;
    this.picture.zooming = false;
  }

  /** Adds the law at this place of the list to the equations. Returns the number of the equation, or null if there is no room or no such law. */
  add(index: number): number | null {
    const added = this.#added(index);
    if (!added || added.id === null) return null;
    this.#host.change(added.project);
    return added.id;
  }

  /** As `add`, and opens the plane. If nothing else is there, it shows the place of the points. One step for Undo. */
  draw(index: number): number | null {
    const added = this.#added(index);
    if (!added) return null;
    const { data } = this.#host.project;
    if (added.id === null || !data) {
      this.#host.say?.({ text: `The plane holds ${MOST_EQUATIONS} equations. Delete one there first.` });
      return null;
    }
    const alone = entriesOf(this.#host.project, "plane").length === 0;
    // The plane has one scale for both axes; it fits this rectangle into the middle.
    const around = viewOn(extentOf(data), { width: 10, height: 10 }, { left: 1, right: 1, top: 1, bottom: 1 });
    this.#host.change({ ...added.project, picture: "plane", ...(alone ? { range: around } : {}) });
    return added.id;
  }

  #added(index: number): ReturnType<typeof addLaw> | null {
    const state = this.state;
    if (state.kind !== "found" || state.result.outcome === "none") return null;
    const { result } = state;
    const law = (result.outcome === "undescribed" ? result.closest : result.laws)[index];
    return law ? addLaw(this.#host.project, law, this.#host.usedLetters) : null;
  }
}
