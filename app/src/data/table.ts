// Reads tables of numbers that other programs wrote or that were pasted. It reads and computes nothing.
import { oneLine } from "../files/lines.ts";
import { MOST_PAIRS, newData, type Data } from "./data.ts";

export type Decimal = "point" | "comma";

export interface Table {
  /** One per column, empty if unknown. A unit stands in brackets, as in "V (ml)". */
  readonly labels: readonly string[];
  /** Null: empty or missing. */
  readonly columns: readonly (readonly (number | null)[])[];
  /** Line in the text of every row, counted from 1. */
  readonly lines: readonly number[];
  readonly decimal: Decimal;
  /** Every comma could also part thousands, as in 1,234. `readTable` takes the other meaning if it is asked to. */
  readonly ambiguous: boolean;
  /** Lines before the numbers that were not used. Comments do not count. */
  readonly skipped: number;
}

export class TableError extends Error {
  /** Counted from 1, or null if it is not about one line. */
  readonly line: number | null;
  constructor(message: string, line: number | null = null) {
    super(line === null ? message : `Line ${line}: ${message}`);
    this.name = "TableError";
    this.line = line;
  }
}

/** As in `files/lines.ts` and src-tauri/src/files.rs. */
const LONGEST = 4_194_304;
/** The numbers begin within so many lines. */
const MOST_HEADER = 50;

/** In this order. White space comes last, because it can stand beside each of the others. */
const dividers = [";", "\t", ",", " "] as const;
type Divider = (typeof dividers)[number];

interface Line {
  readonly number: number;
  readonly fields: readonly string[];
}

const exponent = "(?:[eE][+-]?\\d+)?";
const withSign = (sign: string) => new RegExp(`^[+-]?(?:\\d+(?:${sign}\\d*)?|${sign}\\d+)${exponent}$`);
const plain: Record<Decimal, RegExp> = { point: withSign("\\."), comma: withSign(",") };
/** Thousands are parted by the sign that is not the decimal one. */
const grouped: Record<Decimal, RegExp> = {
  point: new RegExp(`^[+-]?[1-9]\\d{0,2}(?:,\\d{3})+(?:\\.\\d*)?${exponent}$`),
  comma: new RegExp(`^[+-]?[1-9]\\d{0,2}(?:\\.\\d{3})+(?:,\\d*)?${exponent}$`),
};
/** Digits with both signs, in any order. */
const mixed = new RegExp(`^[+-]?(?=[\\d.,]*\\d)(?=[\\d.,]*,)(?=[\\d.,]*\\.)[\\d.,]+${exponent}$`);
/** Nothing, or one of the signs that programs and people put in place of a value that is not there. */
const missing = /^(?:|n\/?a|nan|null|[-–—]+|[.?*])$/i;

const isNumber = (field: string) => plain.point.test(field) || plain.comma.test(field) || mixed.test(field);
const numberOf = (field: string, decimal: Decimal) => Number(decimal === "comma" ? field.replaceAll(".", "").replace(",", ".") : field.replaceAll(",", ""));

/** Without quotes and the thin spaces between digits, and with the minus of the keyboard in place of a real one or a dash. */
function cleaned(raw: string): string {
  const field = raw.trim();
  const inside = /^"(.*)"$/s.exec(field)?.[1].replaceAll('""', '"') ?? /^'(.*)'$/s.exec(field)?.[1] ?? field;
  const number = inside.trim().replace(/[\u2212\u2013]/g, "-").replace(/(?<=\d)[\u00a0\u202f\u2009](?=\d)/g, "");
  return isNumber(number) ? number : inside.trim();
}

function split(line: string, divider: Divider): string[] {
  if (divider === " ") return line.trim().split(/[ \t]+/).map(cleaned);
  const fields: string[] = [];
  let [start, quoted] = [0, false];
  for (let i = 0; i < line.length; i++) {
    if (line[i] === '"') quoted = !quoted;
    else if (line[i] === divider && !quoted) {
      fields.push(line.slice(start, i));
      start = i + 1;
    }
  }
  return [...fields, line.slice(start)].map(cleaned);
}

/** The sign that the numbers need. A file with both is refused, because one of them would be read wrongly. */
function decimalOf(rows: readonly Line[]): Decimal {
  let found: Decimal | null = null;
  for (const { number, fields } of rows) {
    for (const field of fields) {
      if (mixed.test(field)) throw new TableError(`"${field}" has a comma and a point.`, number);
      if (!isNumber(field) || !/[.,]/.test(field)) continue;
      const needed: Decimal = field.includes(",") ? "comma" : "point";
      if (found && needed !== found) throw new TableError(`"${field}" has a ${needed}, the numbers before have a ${found}.`, number);
      found = needed;
    }
  }
  return found ?? "point";
}

function unitIn(name: string, unit: string): string {
  const bare = unit.replace(/^[([](.*)[)\]]$/, "$1").trim();
  return bare === "" ? name : name === "" ? bare : `${name} (${bare})`;
}

/** Reads the lines with one divider. Null if no line holds two numbers then. */
function readWith(divider: Divider, content: readonly { number: number; text: string }[], forced: Decimal | undefined, lenient: boolean): Table | null {
  const all: Line[] = content.map(({ number, text }) => ({ number, fields: split(text, divider) })).filter((l) => l.fields.some((f) => f !== ""));
  let start = all.slice(0, MOST_HEADER).findIndex((l) => l.fields.filter(isNumber).length >= 2);
  if (start < 0) return null;
  const width = all[start].fields.length;
  // A line above with one number and otherwise missing values is a row that lacks something, and no name or unit.
  const incomplete = (l?: Line) => l?.fields.length === width && l.fields.some(isNumber) && l.fields.every((f) => isNumber(f) || missing.test(f));
  while (incomplete(all[start - 1])) start--;
  const rows = all.slice(start);
  // Up to the first line of another width or with a word, so that the error is about that line.
  const wrong = rows.findIndex((l) => l.fields.length !== width || (!lenient && l.fields.some((f) => !isNumber(f) && !missing.test(f))));
  const decimal = forced ?? decimalOf(wrong < 0 ? rows : rows.slice(0, wrong));
  const columns: (number | null)[][] = Array.from({ length: width }, () => []);
  for (const { number, fields } of rows) {
    if (fields.length !== width) throw new TableError(`${fields.length} ${fields.length === 1 ? "column" : "columns"}, but ${width} in the lines before.`, number);
    fields.forEach((field, c) => {
      const known = plain[decimal].test(field) || (forced !== undefined && grouped[decimal].test(field));
      if (!known && !missing.test(field) && !(lenient && !isNumber(field))) throw new TableError(`"${shown(field)}" is not a number${isNumber(field) ? ` with a decimal ${decimal}` : ""}.`, number);
      const value = known ? numberOf(field, decimal) : null;
      if (value !== null && !Number.isFinite(value)) throw new TableError(`"${shown(field)}" is too large.`, number);
      columns[c].push(value);
    });
  }
  const headers = [1, 2].map((back) => all[start - back]).map((l) => (l?.fields.length === width ? l.fields : null));
  const [last, before] = headers[0] ? headers : [null, null];
  const labels = columns.map((_, c) => (before && last ? unitIn(before[c], last[c]) : (last?.[c] ?? "")));
  // A divider at the end of every line makes a column without a name and without a number.
  const used = columns.map((column, c) => labels[c] !== "" || column.some((v) => v !== null));
  const commas = rows.flatMap((l) => l.fields).filter((f) => f.includes(","));
  return {
    labels: labels.filter((_, c) => used[c]).map(oneLine),
    columns: columns.filter((_, c) => used[c]),
    lines: rows.map((l) => l.number),
    decimal,
    ambiguous: forced === undefined && decimal === "comma" && commas.every((f) => grouped.point.test(f)),
    skipped: start - (before ? 2 : last ? 1 : 0),
  };
}

const shown = (field: string) => (field.length > 40 ? `${field.slice(0, 40)}…` : field);

/**
 * Reads a table whose columns are parted by semicolons, tabs, commas or white space. The first divider counts with which
 * every line below the first numbers has equally many columns. `decimal` says how to read a table that is `ambiguous`.
 * Throws a `TableError` that names the line. `lenient`: a word among the numbers is a missing value.
 */
export function readTable(text: string, decimal?: Decimal, lenient = false): Table {
  if (text.length > LONGEST) throw new TableError("The table is too large.");
  const content = text
    .replace(/^\ufeff/, "")
    .split(/\r\n|\r|\n/)
    .map((line, i) => ({ number: i + 1, text: line.split("#", 1)[0] }))
    .filter((l) => l.text.trim() !== "");
  let failure: TableError | null = null;
  for (const divider of dividers) {
    try {
      const table = readWith(divider, content, decimal, lenient);
      if (table) return table;
    } catch (error) {
      if (!(error instanceof TableError)) throw error;
      // The divider that got furthest is the one that was meant.
      if (!failure || error.line! > failure.line!) failure = error;
    }
  }
  throw failure ?? new TableError("No line holds two numbers.");
}

/** A single number as it is typed into a field of the table, with either decimal sign, or null. */
export function readNumber(text: string): number | null {
  const field = cleaned(text);
  const decimal = (["point", "comma"] as const).find((d) => plain[d].test(field));
  const value = decimal ? numberOf(field, decimal) : Number.NaN;
  return Number.isFinite(value) ? value : null;
}

/** A number whose comma could part thousands as well, such as 1,234. Alone it is read with a decimal comma. */
export const isAmbiguous = (text: string) => grouped.point.test(cleaned(text)) && readNumber(text) !== null;

const uncertainty = /^(?:σ|sigma|s|sd|std|stderr|err|error|u|unc|uncertainty|±|d_?y|Δ_?y)(?![\p{L}\p{N}])/iu;

/** The first two columns with numbers, and a third as uncertainties if nothing speaks against it. The user can choose others. */
export function proposeColumns({ labels, columns }: Table): { x: number; y: number; sigma: number | null } {
  const filled = columns.map((_, c) => c).filter((c) => columns[c].some((v) => v !== null));
  const [x, y = x, third] = filled;
  const fits = filled.length === 3 && columns[third].every((v) => v === null || v > 0) && (labels[third] === "" || uncertainty.test(labels[third]));
  return { x, y, sigma: fits ? third : null };
}

/**
 * The chosen columns in the order x, y and perhaps uncertainties. Rows without one of the numbers are left out and named by
 * their lines; nothing else is changed. More rows than fit are refused and never thinned out.
 */
export function takeColumns(table: Table, chosen: readonly number[], name?: string): { data: Data; leftOut: readonly number[] } {
  const rows = table.lines.map((line, i) => ({ line, values: chosen.map((c) => table.columns[c][i]) }));
  const whole = rows.filter((r): r is { line: number; values: number[] } => r.values.every((v) => v !== null));
  if (whole.length === 0) throw new TableError("No row has a number in every chosen column.");
  if (whole.length > MOST_PAIRS) throw new TableError(`At most ${MOST_PAIRS.toLocaleString("en")} points fit. The table has ${whole.length.toLocaleString("en")}.`);
  const columns = chosen.map((_, c) => whole.map((r) => r.values[c]));
  return { data: newData(columns, name, chosen.map((c) => table.labels[c])), leftOut: rows.filter((r) => r.values.includes(null)).map((r) => r.line) };
}

/** The text of a file with a table. Programs write them as UTF-8, as UTF-16 with a mark at the start, or in an old encoding of one byte. */
export function decodeTable(bytes: Uint8Array): string {
  const utf16 = bytes[0] === 0xff && bytes[1] === 0xfe ? "utf-16le" : bytes[0] === 0xfe && bytes[1] === 0xff ? "utf-16be" : null;
  if (utf16) return new TextDecoder(utf16).decode(bytes);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    // Only labels can contain such letters.
    return new TextDecoder("windows-1252").decode(bytes);
  }
}
