import { PlotError, type Engine, type LawsResult } from "../engine/types.ts";
import type { Project } from "../project/project.ts";
import { addLaw } from "./add-law.ts";
import type { Data } from "./data.ts";

type Columns = Data["columns"];

/** What the search needs of a session. */
export interface LawsHost {
  readonly engine: Pick<Engine, "laws">;
  readonly project: Project;
  /** The letters that the formulas of the project use. */
  readonly usedLetters: Iterable<string>;
  /** Makes one step for Undo. */
  change(project: Project): void;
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

  constructor(host: LawsHost) {
    this.#host = host;
  }

  get state(): LawsState {
    const columns = this.#host.project.data?.columns;
    if (!columns) return { kind: "empty" };
    if (this.#running?.columns === columns) return { kind: "searching", share: this.#share };
    const answer = this.#answers.get(columns);
    if (!answer) return { kind: "ready" };
    return answer instanceof PlotError ? { kind: "refused", message: answer.message, row: answer.kind === "data" ? answer.position : null } : { kind: "found", result: answer };
  }

  /** One search at a time; a new one ends the former. */
  async find(): Promise<void> {
    const columns = this.#host.project.data?.columns;
    if (!columns) return;
    this.stop();
    const running = { columns, stop: new AbortController() };
    this.#running = running;
    this.#share = null;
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
    if (this.#running && this.#running.columns !== this.#host.project.data?.columns) this.stop();
  }

  /** Adds the law at this place of the list to the equations. Returns the number of the equation, or null if there is no room or no such law. */
  add(index: number): number | null {
    const state = this.state;
    if (state.kind !== "found" || state.result.outcome === "none") return null;
    const { result } = state;
    const law = (result.outcome === "undescribed" ? result.closest : result.laws)[index];
    if (!law) return null;
    const { project, id } = addLaw(this.#host.project, law, this.#host.usedLetters);
    if (id !== null) this.#host.change(project);
    return id;
  }
}
