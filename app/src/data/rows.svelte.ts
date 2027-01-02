import type { Notice } from "../session.svelte.ts";
import { isEmpty, type Project } from "../project/project.ts";
import { changeData, MOST_PAIRS, newData, type Data } from "./data.ts";
import { isAmbiguous, readNumber, readTable, TableError, takeColumns, type Table } from "./table.ts";

type Columns = Data["columns"];
/** x, y and the uncertainty of y as they were typed. */
export type Row = readonly [string, string, string];
const BLANK: Row = ["", "", ""];

export interface Unfinished {
  readonly rows: readonly Row[];
  readonly weighted: boolean;
}

export interface RowsHost {
  readonly project: Project;
  /** Makes one step for Undo. */
  change(project: Project): void;
  say?(notice: Notice): void;
}

/** A table that waits for an answer: which columns are meant, and what a comma means. */
export interface Asked {
  readonly name: string;
  readonly text: string;
  readonly table: Table;
  /** A number of the table whose comma could part thousands as well. */
  readonly sample: string | null;
}

export const cellText = (value: number) => String(value).replaceAll("-", "\u2212");
/** A number stands in the table as it was read, with a point, so that nobody takes 1,234 for more than a thousand. */
const asRead = (text: string) => (readNumber(text) === null ? text : text.trim().replace(",", "."));
/** Words in a file are missing values if at least so many rows are whole without them, and at least half of all. */
const LEAST_WHOLE = 3;
/** Nothing typed, all numbers there, or one missing or not readable. */
export type RowState = "blank" | "whole" | "short";

const same = (a: Columns, b: Columns | undefined) => b !== undefined && a.length === b.length && a.every((c, k) => c.length === b[k].length && c.every((v, i) => Object.is(v, b[k][i])));

/**
 * The table as it is typed, pasted or opened. The project has its whole rows only, so a row that lacks a number stands in
 * the table and is no point. Uncertainties belong to the data as soon as every row has one.
 */
export class RowsWork {
  readonly #host: RowsHost;
  /** The table is seen in place of the laws. */
  open = $state(false);
  rows = $state.raw<readonly Row[]>([]);
  /** There is a column for uncertainties. */
  weighted = $state(false);
  asked = $state.raw<Asked | null>(null);
  /** A cell that gets the focus. */
  wanted = $state.raw<{ readonly row: number; readonly column: number } | null>(null);
  /** Shows the dialog for files. The page sets it, because only the page has one. */
  choose: (() => Promise<{ readonly name: string; readonly text: string } | null>) | null = null;
  /** The columns from which `rows` were made, or that were made from them. */
  #own: Columns | null = null;
  #document = -1;
  /** The rows as they were typed, by the columns that were made of them, or by the project as long as no row is whole. Undo and Redo bring them back. */
  readonly #typed = new WeakMap<Columns, Unfinished>();
  readonly #loose = new Map<number, Unfinished>();
  /** Something was typed here since the copy on the device. */
  touched = false;
  /** Takes what stands in the cell that is open. The table sets it. */
  settle: (() => void) | null = null;
  /** Lines of a file that were left out, by the columns that were taken from it. */
  readonly #left = new WeakMap<Columns, readonly number[]>();

  constructor(host: RowsHost) {
    this.#host = host;
  }

  /** Called after every change of the project, such as Undo. */
  follow(): void {
    const { data, document } = this.#host.project;
    const columns = data?.columns ?? null;
    if (columns === this.#own && document === this.#document) return;
    if (document !== this.#document) {
      this.open = false;
      this.asked = null;
    }
    this.#document = document;
    this.#own = columns;
    const typed = columns ? this.#typed.get(columns) : this.#loose.get(document);
    if (typed) {
      this.rows = typed.rows;
      this.weighted = typed.weighted;
      return;
    }
    this.rows = columns ? columns[0].map((_, i): Row => [cellText(columns[0][i]), cellText(columns[1][i]), columns[2] ? cellText(columns[2][i]) : ""]) : [];
    this.weighted = columns?.length === 3;
  }

  stateOf(row: Row | undefined): RowState {
    if (!row || row.every((t) => t.trim() === "")) return "blank";
    return readNumber(row[0]) !== null && readNumber(row[1]) !== null ? "whole" : "short";
  }
  /** Rows with x and y, and how many of them have an uncertainty. */
  get counts(): { readonly whole: number; readonly short: number; readonly weighted: number } {
    const states = this.rows.map((r) => this.stateOf(r));
    return {
      whole: states.filter((s) => s === "whole").length,
      short: states.filter((s) => s === "short").length,
      weighted: this.rows.filter((r, i) => states[i] === "whole" && readNumber(r[2]) !== null).length,
    };
  }
  /** The row in which a point stands. Rows that lack a number have none. */
  rowOf(point: number): number {
    let left = point;
    return this.rows.findIndex((r) => this.stateOf(r) === "whole" && left-- === 0);
  }
  /** Lines of the file that were left out, as long as nothing was changed. */
  get leftOut(): readonly number[] {
    return (this.#own && this.#left.get(this.#own)) ?? [];
  }

  /** Returns what stands in the cell then. */
  type(row: number, column: number, typed: string): string {
    const text = asRead(typed);
    if ((this.rows[row]?.[column] ?? "") === text) return text;
    this.#write([[row, column, text]]);
    this.#tell([typed]);
    return text;
  }
  /** What a comma was taken for, where it could mean something else. */
  #tell(texts: readonly string[]): void {
    const commas = texts.filter((t) => t.includes(","));
    if (commas.length > 0 && commas.every(isAmbiguous)) this.#host.say?.({ text: `${commas[0].trim()} was read as ${asRead(commas[0])}.` });
  }

  /** Fills cells from this one on. Returns false if the text is a single value, which the field takes by itself. */
  paste(row: number, column: number, text: string): boolean {
    const lines = text.replace(/[\r\n]+$/, "").split(/\r\n|\r|\n/);
    // A column copied from a program for tables has no divider.
    if (lines.length > 1 && lines.every((l) => l.trim() === "" || readNumber(l) !== null)) {
      this.#write(lines.map((l, i) => [row + i, column, asRead(l.trim())] as const));
      this.#tell(lines);
      return true;
    }
    if (lines.length < 2 && !/[\t;]|\d\s+[-+\u2212.\d]/.test(text.trim())) return false;
    if (this.counts.whole === 0) return this.take("Data", text) || true;
    try {
      const table = readTable(text);
      if (table.ambiguous || column + table.columns.length > 3) {
        this.#say("The pasted columns do not fit here. Paste them into an empty table, where they can be chosen.");
        return true;
      }
      if (column + table.columns.length === 3) this.weighted = true;
      this.#write(table.columns.flatMap((c, k) => c.map((v, i) => [row + i, column + k, v === null ? "" : cellText(v)] as const)));
    } catch (error) {
      if (!(error instanceof TableError)) throw error;
      this.#say(error.message);
    }
    return true;
  }

  removeRow(row: number): void {
    this.rows = this.rows.filter((_, i) => i !== row);
    this.#commit();
  }

  /** Shows or removes the column of the uncertainties. */
  weigh(on: boolean): void {
    this.weighted = on;
    if (!on) this.rows = this.rows.map(([x, y]): Row => [x, y, ""]);
    else this.wanted = { row: 0, column: 2 };
    this.#commit();
  }
  /** Every empty uncertainty gets the one above it. */
  fillDown(): void {
    let last = "";
    this.#write(this.rows.flatMap((r, i) => {
      if (readNumber(r[2]) !== null) last = r[2];
      else if (r[2].trim() === "" && last !== "" && this.stateOf(r) === "whole") return [[i, 2, last] as const];
      return [];
    }));
  }

  name(column: number, label: string): void {
    const { project } = this.#host;
    const { data } = project;
    if (!data || data.labels[column] === label) return;
    this.#host.change(changeData(project, { ...data, labels: data.labels.map((l, i) => (i === column ? label : l)) }));
  }

  /** Rows that lack a number are in no project. This is what the copy on the device keeps of them, or null if there are none. */
  get unfinished(): Unfinished | null {
    const { rows, weighted } = this;
    const open = rows.some((r) => this.stateOf(r) === "short") || (weighted && this.#own?.length !== 3 && rows.some((r) => r[2].trim() !== ""));
    return open ? { rows, weighted } : null;
  }
  /** Brings them back, if the rows that are whole are still those of the project. */
  bring(kept: Unfinished): void {
    const { data, document } = this.#host.project;
    const areRows = Array.isArray(kept?.rows) && kept.rows.length <= MOST_PAIRS && kept.rows.every((r) => Array.isArray(r) && r.length === 3 && r.every((t) => typeof t === "string"));
    if (!areRows) return;
    const whole = kept.rows.filter((r) => this.stateOf(r) === "whole").map((r) => r.map(readNumber));
    const columns = (data?.columns ?? [[], []]).map((_, c) => whole.map((r) => r[c]!));
    if (!same(columns, data?.columns ?? [[], []])) return;
    this.rows = kept.rows;
    this.weighted = kept.weighted === true;
    this.open = true;
    [this.#own, this.#document] = [data?.columns ?? null, document];
    this.#remember();
  }
  #remember(): void {
    const typed = { rows: this.rows, weighted: this.weighted };
    if (this.#own) this.#typed.set(this.#own, typed);
    else this.#loose.set(this.#document, typed);
  }

  // Tables from elsewhere ----------------------------------------------------------------------------

  async openFile(): Promise<void> {
    try {
      const file = await this.choose?.();
      if (file) this.take(file.name, file.text);
    } catch (error) {
      this.#say(error instanceof Error ? error.message : String(error));
    }
  }

  /** Two columns that can be read in one way become the data at once; otherwise somebody has to choose. Returns whether the text is a table. */
  take(name: string, text: string): boolean {
    try {
      const table = readTable(text);
      const plain = table.columns.length === 2 && !table.ambiguous && table.columns.every((c) => c.every((v) => v !== null));
      if (plain) this.use(takeColumns(table, [0, 1], name));
      else {
        const sample = table.ambiguous ? (/\d{1,3}(?:,\d{3})+/.exec(text)?.[0] ?? null) : null;
        this.asked = { name, text, table, sample };
      }
      return true;
    } catch (error) {
      if (!(error instanceof TableError)) throw error;
      // Too many points are no matter of words.
      const table = error.line === null ? null : this.#withWords(text);
      if (table) this.asked = { name, text, table, sample: null };
      else this.#say(`${name}: ${error.message}`);
      return table !== null;
    }
  }
  /** A table with words in some of its cells. Somebody has to see the rows that are left out for them. Null if it is none. */
  #withWords(text: string): Table | null {
    try {
      const table = readTable(text, undefined, true);
      const whole = table.lines.filter((_, i) => table.columns.filter((c) => c[i] !== null).length >= 2).length;
      return !table.ambiguous && whole >= LEAST_WHOLE && 2 * whole >= table.lines.length ? table : null;
    } catch (error) {
      if (!(error instanceof TableError)) throw error;
      return null;
    }
  }

  use({ data, leftOut }: { readonly data: Data; readonly leftOut: readonly number[] }): void {
    const { project } = this.#host;
    const former = project.data;
    this.asked = null;
    this.open = false;
    if (leftOut.length > 0) this.#left.set(data.columns, leftOut);
    // Nothing but these data is in the project, so it gets their name.
    const title = isEmpty(project) && project.title === "Untitled" ? data.name.replace(/\.[^.]{1,4}$/, "") || project.title : project.title;
    this.#host.change({ ...changeData(project, data), title });
    if (former) this.#host.say?.({ text: `${data.name} replaced ${former.name === data.name ? "the former table" : former.name}.`, undoTo: project });
  }

  clear(): void {
    const { project } = this.#host;
    if (!project.data) return;
    this.open = false;
    this.#loose.delete(project.document);
    this.#host.change(changeData(project, null));
    this.#host.say?.({ text: `${project.data.name} was removed.`, undoTo: project });
  }

  // --------------------------------------------------------------------------------------------------

  #say(text: string): void {
    this.#host.say?.({ text, wrong: true });
  }

  #write(cells: readonly (readonly [row: number, column: number, text: string])[]): void {
    const rows = this.rows.map((r) => [...r] as [string, string, string]);
    for (const [row, column, text] of cells) {
      while (rows.length <= row) rows.push([...BLANK]);
      rows[row][column] = text;
    }
    while (rows.length > 0 && rows.at(-1)!.every((t) => t.trim() === "")) rows.pop();
    this.rows = rows;
    this.#commit();
  }

  /** The whole rows become the data of the project, if they are others than before. */
  #commit(): void {
    this.touched = true;
    this.#take();
    this.#remember();
  }
  #take(): void {
    const { project } = this.#host;
    const { data } = project;
    const points = this.rows.filter((r) => this.stateOf(r) === "whole").map((r) => r.map(readNumber));
    if (points.length > MOST_PAIRS) return this.#say(`At most ${MOST_PAIRS.toLocaleString("en")} points fit.`);
    const weighted = this.weighted && points.length > 0 && points.every((p) => p[2] !== null);
    const columns = Array.from({ length: weighted ? 3 : 2 }, (_, c) => points.map((p) => p[c]!));
    if (points.length === 0 ? data === null : same(columns, data?.columns)) return;
    this.open = true;
    this.#document = project.document;
    if (points.length === 0) {
      this.#own = null;
      this.#host.change(changeData(project, null));
      return;
    }
    this.#own = columns;
    const labels = columns.map((_, c) => data?.labels[c] ?? "");
    this.#host.change(changeData(project, data ? { ...data, columns, labels } : newData(columns, "Data", labels)));
  }
}
