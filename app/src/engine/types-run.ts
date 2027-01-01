// Systems of ordinary differential equations and their runs. The engine does not compute them yet.
import type { Formula, FormulaNode, LibraryFunction, Problem, Provenance, View } from "./types.ts";

export type RunMethod = "explicit" | "implicit";
export type RunWarning = "stiff" | "ill-posed" | "boundary" | "degenerate" | "fixed-step" | "slow";
export type RunEnd = "finished" | "condition" | "step-too-small" | "blow-up" | "undefined" | "out-of-memory";

export interface SystemStatement {
  readonly role: "derivative" | "start" | "definition" | "condition";
  readonly name: string | null;
  readonly order: number;
  /** Line of the text, and its first character in the whole text, counted from 0 in UTF-16 units. */
  readonly line: number;
  readonly position: number;
  readonly tree: FormulaNode;
  readonly text: string;
  readonly latex: string;
  readonly warnings: Formula["warnings"];
}

export interface SystemState {
  readonly name: string;
  /** The unknown to which it belongs: x for x'. */
  readonly of: string;
  readonly order: number;
  readonly tree: FormulaNode;
  /** The parameter that gives the start value, such as x'(0), if no line does. */
  readonly letter: string | null;
}

export interface System {
  readonly ok: true;
  readonly kind: "equations";
  readonly independent: "t" | "x";
  readonly from: number;
  readonly statements: readonly SystemStatement[];
  readonly states: readonly SystemState[];
  readonly quantities: readonly { readonly name: string; readonly tree: FormulaNode }[];
  readonly conditions: number;
  readonly parameters: readonly string[];
  /** The same letters as they are printed. */
  readonly letters: readonly FormulaNode[];
  /** First values for the sliders: 1, and 0 for the start of a derivative. */
  readonly proposals: readonly number[];
  /** Names of the pairs or triples that are the place of a moving point. */
  readonly bodies: readonly (readonly string[])[];
  readonly library: readonly LibraryFunction[];
  readonly rewrites: Formula["rewrites"];
}
/** `line`: the line of the text that is wrong. */
export type SystemProblem = Problem & { readonly line: number | null };
export type SystemReading = System | SystemProblem;

export interface RunRequest {
  readonly system: string;
  readonly parameters?: Readonly<Record<string, number>>;
  readonly end: number;
  readonly rows: number;
  readonly method?: RunMethod;
  /** Relative. */
  readonly tolerance?: number;
  readonly absoluteTolerance?: number;
  /** No step is longer, so nothing that lasts longer is missed. Automatic if it is missing. */
  readonly longestStep?: number;
  /** Compare with a finer run. True if it is missing. */
  readonly compare?: boolean;
  /** Also return the rates of all columns, for arrows. */
  readonly rates?: boolean;
  readonly megabytes?: number;
}

export interface RunOpened {
  readonly run: number;
  /** Number of leading columns: states, then quantities. */
  readonly columns: number;
  readonly rates: number;
  readonly from: number;
  readonly end: number;
  readonly bytes: number;
  readonly evaluationsPerStep: number;
}

export interface ColumnFacts {
  readonly low: number;
  readonly high: number;
  readonly first: number;
  readonly last: number;
  /** Largest distance from the first value, for an energy its drift. */
  readonly change: number;
  readonly changeAt: number;
  /** To the finer run. Null before the comparison. Not an error bound. */
  readonly difference: number | null;
  readonly differenceAt: number | null;
}

export interface RunCounts {
  readonly steps: number;
  readonly rejected: number;
  readonly evaluations: number;
  readonly limitedSteps: number;
}

/** What is known about a run, and some of its rows. Never "Enclosed". */
export interface RunPart extends Provenance {
  readonly evidence: "Measured" | "Preview";
  readonly phase: "locating" | "running" | "comparing" | "done";
  readonly ended: RunEnd | null;
  readonly done: boolean;
  readonly warnings: readonly RunWarning[];
  readonly finerWarnings: readonly RunWarning[];
  readonly share: number;
  readonly time: number;
  readonly step: number;
  readonly endedAt: number | null;
  readonly finerEndedAt: number | null;
  /** Up to here both runs differ by less than 1 % of the range of every state. */
  readonly agreesUntil: number | null;
  readonly largestShare: number | null;
  readonly interval: number | null;
  /** Index of the state at which the run failed, or null. */
  readonly failed: number | null;
  readonly counts: RunCounts;
  readonly finerCounts: RunCounts;
  readonly facts: readonly ColumnFacts[];
  readonly rowsComputed: number;
  readonly firstRow: number;
  readonly width: number;
  /** Rows one after the other: time, leading columns, rates. */
  readonly rows: Float64Array;
  readonly usesLibraryFunctions: boolean;
}

export interface ArrowsRequest {
  readonly system: string;
  readonly parameters?: Readonly<Record<string, number>>;
  readonly time: number;
  /** Indices of states; null across for the independent variable. */
  readonly across: number | null;
  readonly upwards: number;
  /** One per state, for those that are on no axis. */
  readonly values: readonly number[];
  readonly view: View;
  readonly columns: number;
  readonly rows: number;
}

export interface Arrows extends Provenance {
  readonly evidence: "Preview";
  readonly settings: ArrowsRequest;
  /** Two rates per cell, row by row from below; NaN without a value. */
  readonly arrows: Float32Array;
  readonly undefinedPoints: number;
}
