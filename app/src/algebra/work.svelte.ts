import { LONGEST_SEARCH, drawnBeyond } from "../claims.ts";
import type { Derivative, Engine, Simplified } from "../engine/types.ts";
import { lineOf } from "../formula/text.ts";
import type { Equation, Project } from "../project/project.ts";

/** What this work needs of a session. */
export interface AlgebraHost {
  readonly engine: Pick<Engine, "simplify" | "derivative">;
  readonly project: Project;
  /** The list has no room for another equation. */
  readonly full: boolean;
  /** Each of the two is one step of undo. `add` says so itself if there is no room. */
  adjust(id: number, change: { readonly text: string }): void;
  add(text: string): void;
  say(notice: { readonly text: string; readonly undoTo?: Project }): void;
}

export type Answer =
  /** The search takes a noticeable time. */
  | { readonly kind: "working" }
  | { readonly kind: "simplified"; readonly result: Simplified }
  | { readonly kind: "derivative"; readonly result: Derivative }
  /** The engine refused, or the search took too long. */
  | { readonly kind: "refused" | "stopped"; readonly message: string };

/** What stands below an equation. It belongs to this text in this picture, and not to the values of its letters. */
export interface Shown {
  readonly id: number;
  readonly text: string;
  readonly place: Equation["place"];
  readonly action: "simplify" | "derivative";
  readonly answer: Answer;
}

/** Nothing is shown for answers that come sooner. */
const NOTICEABLE = 100;

/**
 * The shorter form or the derivative of one equation at a time. It is no part of the project until it is taken over, and
 * it is gone for good as soon as the equation has another text.
 */
export class AlgebraWork {
  readonly #host: AlgebraHost;
  #shown = $state.raw<Shown | null>(null);
  /** The equation below which something stands. Svelte gives the former value of a signal to what is being taken away. */
  #owner: number | null = null;
  #search: AbortController | null = null;

  constructor(host: AlgebraHost) {
    this.#host = host;
  }

  simplify = (e: Equation): Promise<void> =>
    this.#ask(e, "simplify", async (signal) => ({ kind: "simplified", result: await this.#host.engine.simplify(e.text, e.place, signal) }));

  /** `variable` is an index in `slopes` of the reading. */
  derivative = (e: Equation, variable: number): Promise<void> =>
    this.#ask(e, "derivative", async (signal) => ({ kind: "derivative", result: await this.#host.engine.derivative(e.text, variable, e.place, signal) }));

  async #ask({ id, text, place }: Equation, action: Shown["action"], ask: (signal: AbortSignal) => Promise<Answer>): Promise<void> {
    // What stands below the same equation stays until there is something new, or the list would jump twice.
    const before = this.#shown;
    this.#search?.abort();
    if (before && before.id !== id) this.#shown = this.#owner = null;
    const search = new AbortController();
    this.#search = search;
    const show = (answer: Answer) => {
      if (this.#search !== search) return;
      if (this.#host.project.equations.some((e) => e.id === id && e.text === text && e.place === place)) {
        this.#shown = { id, text, place, action, answer };
        this.#owner = id;
      } else this.close();
    };
    const late = setTimeout(() => show({ kind: "working" }), NOTICEABLE);
    const limit = setTimeout(() => search.abort(), LONGEST_SEARCH * 1000);
    try {
      show(await ask(search.signal));
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      show(search.signal.aborted ? { kind: "stopped", message: `Stopped after ${LONGEST_SEARCH} seconds.` } : { kind: "refused", message });
    } finally {
      clearTimeout(late);
      clearTimeout(limit);
    }
  }

  /** What belongs to this equation as it is now. */
  shownFor = ({ id, text, place }: Equation): Shown | null => {
    const shown = this.#shown;
    return shown?.id === id && shown.text === text && shown.place === place ? shown : null;
  };

  /** Ends the search as well. */
  close(): void {
    this.#search?.abort();
    this.#search = null;
    this.#shown = this.#owner = null;
  }

  /** The place below this equation is gone: it has another text, was deleted, or its picture was left. */
  leave(id: number): void {
    if (this.#owner === id) this.close();
  }

  replace(): void {
    this.#take((text, id) => this.#host.adjust(id, { text }));
  }

  add(): void {
    // Without room nothing was taken over, and the result stays.
    if (this.#host.full) this.#host.add("");
    else this.#take((text) => this.#host.add(text));
  }

  #take(take: (text: string, id: number) => void): void {
    const shown = this.#shown;
    if (shown?.answer.kind !== "simplified" && shown?.answer.kind !== "derivative") return;
    const { text, conditions } = shown.answer.result;
    if (text === null) return;
    const undoTo = this.#host.project;
    this.close();
    take(text, shown.id);
    // The formula alone cannot carry its conditions.
    if (conditions.length > 0) this.#host.say({ text: drawnBeyond(shown.answer.kind, conditions.map(lineOf)), undoTo });
  }
}
