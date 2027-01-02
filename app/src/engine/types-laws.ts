// Laws for measured pairs. `app/bridge/src/laws.rs` is the other side.
import type { FormulaNode, Provenance } from "./types.ts";

export interface LawsRequest {
  /** x, y and perhaps the standard uncertainties of y, all of one length: 5 to 10,000 rows in any order. */
  readonly columns: readonly (readonly number[])[];
  /** Most laws in the answer, up to 50. 10 if it is missing. */
  readonly keep?: number;
}

export interface Law {
  readonly structure: string;
  readonly origin: "training" | "terms" | "library" | "proposal";
  /** The equation y = f(x) with numbers of six digits, or of as many as the curve needs to stay where it is, printed and as text. */
  readonly tree: FormulaNode;
  readonly text: string;
  /** The equation of the plane that draws it, with constants that read back to the same numbers. */
  readonly equation: string;
  /** The same with {0}, {1} and so on for `constants`. */
  readonly letters: string;
  readonly constants: readonly number[];
  /** y - f(x) at every point, in the order of the rows; divided by its uncertainty if there is one. */
  readonly residuals: readonly number[];
  /** Root mean square of y - f(x) in the units of y, weighted with the uncertainties if there are any. No uncertainty itself. */
  readonly deviation: number;
  /** Share of the variation that it explains, at most 1. Below 0 the mean of y would lie closer to the points. */
  readonly explained: number;
  /** Per degree of freedom; null without uncertainties. */
  readonly chiSquared: number | null;
  /** Smaller is better. Only differences have a meaning. */
  readonly score: number;
  /** The data do not separate it from the first one. */
  readonly close: boolean;
  /** The data do not fix all of its constants: some can take very different values together, and it stays as good. */
  readonly loose: boolean;
}

export type LawSign =
  /** The first two: the first law does not describe the data. */
  | "beyond-uncertainty"
  | "pattern"
  | "no-uncertainty"
  | "little-explained"
  | "few-points"
  | "not-separated"
  | "suspect-point";

interface LawsFacts extends Provenance {
  readonly settings: LawsRequest;
  readonly signs: readonly LawSign[];
  /** Laws that the data do not separate, the first included; `atLeast` if there may be more. */
  readonly close: { readonly count: number; readonly atLeast: boolean };
  /** A point far from the laws, by its row, and the first law without it. It decides the result if `changesLaw`. Nothing was removed from the data. */
  readonly suspect: {
    readonly index: number;
    readonly x: number;
    readonly y: number;
    readonly changesLaw: boolean;
    readonly tree: FormulaNode;
    readonly equation: string;
  } | null;
  /** The variable of the laws is x minus this number. */
  readonly offset: number;
  /** Structures that were fitted. */
  readonly fitted: number;
  /** Of the trained statistics. */
  readonly state: string;
  /** Sentences of the engine, for Details. */
  readonly notice: string;
}

/** `closest` is no result. It may be shown only when asked for, and never beside a word of evidence. */
export type LawsResult =
  | (LawsFacts & { readonly outcome: "law" | "constant"; readonly evidence: "Measured"; readonly laws: readonly [Law, ...Law[]] })
  | (LawsFacts & { readonly outcome: "undescribed"; readonly evidence: "Preview"; readonly closest: readonly Law[] })
  | (LawsFacts & { readonly outcome: "none"; readonly evidence: "Preview" });
