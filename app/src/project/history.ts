/** A change of the same group within this time joins the one before, such as letters of one word. */
const PAUSE = 1200;

/**
 * Undo and redo for immutable states. Every state is kept as a whole; unchanged parts are shared.
 */
export class History<T> {
  static readonly LONGEST = 300;
  #past: T[] = [];
  #future: T[] = [];
  #present: T;
  #group: string | null = null;
  #last = 0;
  readonly #now: () => number;

  constructor(present: T, now = () => performance.now(), past: readonly T[] = [], future: readonly T[] = []) {
    this.#present = present;
    this.#now = now;
    this.#past = [...past];
    this.#future = [...future];
  }

  /** The states nearest to the present one, at most `most` in each direction; the last one is the next step. */
  around(most: number): { past: readonly T[]; future: readonly T[] } {
    return { past: this.#past.slice(-most), future: this.#future.slice(-most) };
  }

  get present(): T {
    return this.#present;
  }
  get canUndo(): boolean {
    return this.#past.length > 0;
  }
  get canRedo(): boolean {
    return this.#future.length > 0;
  }

  /**
   * `group` names a gesture; its changes are undone together. With `patient` a pause between them does not matter, only
   * another change or the end of the group.
   */
  change(next: T, group: string | null = null, patient = false): void {
    if (next === this.#present) return;
    const time = this.#now();
    const joins = group !== null && group === this.#group && (patient || time - this.#last < PAUSE);
    if (!joins) {
      this.#past.push(this.#present);
      if (this.#past.length > History.LONGEST) this.#past.shift();
    }
    this.#present = next;
    this.#future = [];
    this.#group = group;
    this.#last = time;
  }

  /** Changes that nobody made, such as the first view after opening. They cannot be undone. */
  amend(next: T): void {
    this.#present = next;
  }

  /** The next change starts a new step, also in the same group. */
  endGroup(): void {
    this.#group = null;
  }

  undo(): void {
    this.#move(this.#past, this.#future);
  }

  /** Undoes every change since `state`, or nothing if it is not among the former states. */
  undoTo(state: T): void {
    if (!this.#past.includes(state)) return;
    while (this.#present !== state) this.undo();
  }

  redo(): void {
    this.#move(this.#future, this.#past);
  }

  reset(present: T): void {
    this.#past = [];
    this.#future = [];
    this.#present = present;
    this.#group = null;
  }

  #move(from: T[], to: T[]): void {
    if (from.length === 0) return;
    to.push(this.#present);
    this.#present = from.pop()!;
    this.#group = null;
  }
}
