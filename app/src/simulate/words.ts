// Short words for the warnings and ends of a run. `src/claims.ts` makes sentences of them.
import type { RunEnd, RunPart, RunWarning } from "../engine/types.ts";

export const warningWords: Readonly<Record<RunWarning, { readonly word: string; readonly more: string }>> = {
  stiff: { word: "Stiff", more: "Stability sets the steps. The implicit method needs far fewer." },
  "ill-posed": { word: "Ill-posed", more: "The shortest waves grow fastest, so the grid decides." },
  boundary: { word: "Reflection at an end", more: "Something moves through an end that keeps its value." },
  degenerate: { word: "Diffusion vanishes", more: "Write it as a flux." },
  "fixed-step": { word: "Long step", more: "The step is too long for this system." },
  slow: { word: "Slow", more: "More than ten million steps are left at the present pace." },
};

/** The rate of an unknown: x′ for x, and x″ for x′. */
const rateOf = (state: string) => `${state}\u2032`.replace("\u2032\u2032", "\u2033");

/**
 * How a run ended, for the line and as a sentence, or null if it reached its end. "Near" and "found" are deliberate: the
 * engine gives a diagnosis and no proof. `time` and `state` are printed by the caller.
 */
export function endWords({ ended, failed }: Pick<RunPart, "ended" | "failed">, time: string, state: (index: number) => string): { readonly short: string; readonly whole: string } | null {
  const name = failed === null ? "The solution" : state(failed);
  // The unknown has a value there, and the run ends because its right side has none.
  const rate = failed === null ? "A right side" : rateOf(name);
  const words: Record<RunEnd, readonly [string, string] | null> = {
    finished: null,
    condition: [`ends at ${time}`, `A condition ends the run at ${time}`],
    "step-too-small": [`no solution found beyond ${time}`, `No solution found beyond ${time}`],
    "blow-up": [`unbounded near ${time}`, `${name} grows without bound near ${time}`],
    undefined: [`${rate} has no value at ${time}`, `${rate} has no value at ${time}`],
    "out-of-memory": ["not enough memory", "Not enough memory"],
    overflow: [`too large from ${time}`, `${name} is too large for the numbers of a computer from ${time}`],
  };
  const said = ended && words[ended];
  return said && { short: said[0], whole: said[1] };
}
