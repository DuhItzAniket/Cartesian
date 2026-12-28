/**
 * The only way from the page to an engine. Two implementations exist: WebAssembly in workers
 * (`wasm-engine.ts`, web version) and native commands (`native-engine.ts`, application). A server can
 * become a third one without a change of the page.
 */
export interface Engine {
  /** Where and how the engine runs, for display beside a result. */
  readonly place: string;
  /** Reads a typed equation. An equation that cannot be read is an answer, not a failure. */
  read(text: string): Promise<Reading>;
  /**
   * Plots an equation. Rejects with a `PlotError` if the request is refused, and with the reason
   * of the signal if it is aborted; an aborted request never resolves.
   */
  plot(request: PlotRequest, signal?: AbortSignal): Promise<PlotResult>;
  /** Bounds of left minus right side on an empty tile of a plot with the same request. */
  tileBounds(request: PlotRequest, tile: Tile): Promise<TileBounds>;
  /** The method of the comparison on the first page, on a grid of `cells` by `cells`. */
  signTest(request: PlotRequest, cells: number, signal?: AbortSignal): Promise<SignTest>;
  dispose(): void;
}

/** A printed formula as nested lists; the parts are described in `abscissa::notation::typeset`. */
export type FormulaNode =
  | readonly ["number", string]
  | readonly ["scientific", string, string]
  | readonly ["name", string, string | null]
  | readonly ["sign", string]
  | readonly ["times", boolean]
  | readonly ["row", ...FormulaNode[]]
  | readonly ["fraction", FormulaNode, FormulaNode]
  | readonly ["power", FormulaNode, FormulaNode]
  | readonly ["root", FormulaNode | null, FormulaNode]
  | readonly ["brackets", FormulaNode]
  | readonly ["bars", FormulaNode]
  | readonly ["call", string, FormulaNode | null, FormulaNode];

export type LibraryFunction = "sin" | "cos" | "exp" | "ln" | "powers";

/** An equation as the engine read it. Places are counted from 0 in UTF-16 units. */
export interface Formula {
  readonly ok: true;
  readonly statement: "function" | "equation" | "inequality";
  readonly text: string;
  readonly latex: string;
  readonly tree: FormulaNode;
  /** Left side minus right side, the function whose zeros are drawn. */
  readonly difference: FormulaNode;
  /** The letters other than x and y. */
  readonly parameters: readonly string[];
  /** The same letters as they are printed. */
  readonly letters: readonly FormulaNode[];
  /** Functions of the system library that the plot uses. */
  readonly library: readonly LibraryFunction[];
  readonly warnings: readonly { readonly position: number; readonly message: string }[];
  readonly rewrites: readonly { readonly function: string; readonly formula: string; readonly domain: string }[];
}

export interface Proposal {
  readonly text: string;
  readonly note: string;
  readonly tree: FormulaNode;
}

/** Why an equation cannot be read. */
export interface Problem {
  readonly ok: false;
  readonly kind: ErrorKind;
  readonly position: number | null;
  /** Place of a bracket that is not closed. */
  readonly opening: number | null;
  readonly message: string;
  readonly advice: string;
  readonly proposals: readonly Proposal[];
}

export type Reading = Formula | Problem;

export interface View {
  readonly xMin: number;
  readonly xMax: number;
  readonly yMin: number;
  readonly yMax: number;
}

export type Method = "interval" | "affine";

export interface PlotRequest {
  readonly equation: string;
  /** Values of the letters other than x and y. */
  readonly parameters?: Readonly<Record<string, number>>;
  readonly view: View;
  /** The finest cells form a grid of 2^depth by 2^depth. */
  readonly depth: number;
  /** `interval` if it is missing. */
  readonly method?: Method;
  /** Also return the empty tiles. */
  readonly tiles?: boolean;
  /** Also compute the fingerprint of all cells. For tests and the device check. */
  readonly fingerprint?: boolean;
}

/**
 * What a result may claim.
 * - Enclosed: the true curve lies inside the marked cells.
 * - Measured: an error was measured.
 * - Preview: only sampled, or out of date.
 */
export type Evidence = "Enclosed" | "Measured" | "Preview";

/** Facts that belong to every result, whatever was computed. */
export interface Provenance {
  readonly evidence: Evidence;
  readonly method: string;
  readonly engineVersion: string;
  readonly place: string;
  /** Time inside the engine, without transport and drawing. */
  readonly engineMilliseconds: number;
}

/** A field of the grid of 2^level by 2^level, counted from the left and from below. */
export interface Tile {
  readonly level: number;
  readonly column: number;
  readonly row: number;
}

export interface PlotResult extends Provenance {
  readonly evidence: "Enclosed";
  /** The request that was answered. */
  readonly settings: PlotRequest;
  /** Column (from the left) and row (from below) of every marked cell, alternating. */
  readonly cells: Uint16Array;
  readonly markedCells: number;
  /**
   * Column, row and label of every empty tile: the level, plus 256 for a positive sign and 512 if the
   * formula has no value there. `signOf` reads it. Empty if not requested.
   */
  readonly tiles: Uint16Array;
  /** All tiles without a point of the curve. */
  readonly excludedTiles: number;
  /** Those of them on which the formula has no value. */
  readonly undefinedTiles: number;
  /** Marked cells in which a pole or the border of the domain may lie. They are the last ones in `cells`. */
  readonly uncertainCells: number;
  readonly evaluations: number;
  /** Additional evaluations of the affine method. */
  readonly affineEvaluations: number;
  /** Share of the area of the view that is marked, between 0 and 1. */
  readonly markedShare: number;
  /** The enclosure also rests on the sampled error bound of sin, cos, exp and ln. */
  readonly usesLibraryFunctions: boolean;
  /** 16 hexadecimal digits, or null if it was not requested. */
  readonly fingerprint: string | null;
}

/** Sign of left minus right side on a tile, from its label: 1, -1, or 0 if there is no value. */
export const signOf = (label: number): 1 | 0 | -1 => (label & 512 ? 0 : label & 256 ? 1 : -1);

export interface TileBounds {
  readonly view: View;
  /** Left minus right side lies between these numbers on the tile. Both are NaN if it has no value there. */
  readonly low: number;
  readonly high: number;
}

/** Signs at sampled points. It states nothing about the curve between them. */
export interface SignTest extends Provenance {
  readonly evidence: "Preview";
  readonly settings: PlotRequest;
  readonly cellsPerSide: number;
  readonly points: number;
  readonly undefinedPoints: number;
  /** Column and row of every cell whose corners have both signs, alternating. */
  readonly changes: Uint16Array;
}

export const errorKinds = [
  "none",
  "empty",
  "too-long",
  "syntax",
  "expression",
  "too-large",
  "parameter",
  "view",
  "depth",
  "internal",
] as const;
export type ErrorKind = Exclude<(typeof errorKinds)[number], "none">;

export class PlotError extends Error {
  readonly kind: ErrorKind;
  /** Place in the equation, counted from 0 in UTF-16 units, or null. */
  readonly position: number | null;

  constructor(kind: ErrorKind, message: string, position: number | null = null) {
    super(message);
    this.name = "PlotError";
    this.kind = kind;
    this.position = position;
  }
}
