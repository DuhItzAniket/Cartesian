// Simplified and derived equations. What the engine does is described in bridge/src/algebra.rs.
import type { FormulaNode, Provenance } from "./types.ts";

/** One step of a simplification that changes the printed formula. */
export interface Step {
  readonly rule: string;
  /** The expression after the step. */
  readonly tree: FormulaNode;
  /** The rule in the direction of the step, or null for arithmetic. */
  readonly identity: FormulaNode | null;
}

interface Algebra {
  /** The new equation as it can be typed, or null if it cannot. A derivative is the function there: y = 2*x. */
  readonly text: string | null;
  readonly latex: string;
  readonly tree: FormulaNode;
  /** What the former expression needed to have a value and the new one does not. Under these conditions, such as x ≠ 0, and where both sides have a value, they are equal. */
  readonly conditions: readonly FormulaNode[];
}

/**
 * Every step was replayed by this application, not by Lean. That is no kind of evidence of its own: the page shows the
 * number of steps.
 */
export interface Simplified extends Algebra, Omit<Provenance, "evidence"> {
  readonly changed: boolean;
  /** Left minus right side was simplified, not the function of y = f(x). */
  readonly difference: boolean;
  /** Why the search ended: all rules applied, the limit of the search or of the steps, or an unsupported part. */
  readonly stop: "saturated" | "limit" | "proof" | "unsupported";
  readonly steps: readonly Step[];
  readonly certificateSteps: number;
  /** For `axioma-check`, or empty if nothing changed. */
  readonly certificate: string;
}

/** dy/dx, compared with a second method at test points. Preview if fewer than 8 of them could be compared. */
export interface Derivative extends Algebra, Provenance {
  readonly evidence: "Measured" | "Preview";
  readonly points: number;
  /** Points at which both methods have a value that is not mostly rounding. */
  readonly compared: number;
  /** Points at which only the second method has a value. */
  readonly withoutValue: number;
  /** Largest difference, as a share of the larger value or of 1. Null if too few points were compared. */
  readonly largest: number | null;
}
