// Short words for the warnings and ends of a run. The second sentence is what a press shows.
import type { RunEnd, RunPart, RunWarning } from "../engine/types.ts";

export const warningWords: Readonly<Record<RunWarning, { readonly word: string; readonly more: string }>> = {
  stiff: { word: "Stiff", more: "Stability sets the steps. The implicit method needs far fewer." },
  "ill-posed": { word: "Ill-posed", more: "The shortest waves grow fastest, so the grid decides." },
  boundary: { word: "Reflection at an end", more: "Something moves through an end that keeps its value." },
  degenerate: { word: "Diffusion vanishes", more: "Write it as a flux." },
  "fixed-step": { word: "Long step", more: "The step is too long for this system." },
  slow: { word: "Slow", more: "More than ten million steps are left at the present pace." },
};

/**
 * How a run ended, or null if it reached its end. "Near" and "found" are deliberate: the engine gives a diagnosis and no
 * proof. `time` and `state` are printed by the caller.
 */
export function endWords({ ended, failed }: Pick<RunPart, "ended" | "failed">, time: string, state: (index: number) => string): string | null {
  const name = failed === null ? "The solution" : state(failed);
  const words: Record<RunEnd, string | null> = {
    finished: null,
    condition: `Stops at ${time}`,
    "step-too-small": `No solution found beyond ${time}`,
    "blow-up": `${name} grows without bound near ${time}`,
    undefined: `${name} has no value at ${time}`,
    "out-of-memory": "Not enough memory",
    overflow: `${name} is too large for the numbers of a computer from ${time}`,
  };
  return ended && words[ended];
}

/** What "Measured" and "Preview" mean for a run. */
export const evidenceWords = {
  Measured: "A second run with a hundredth of the tolerance agrees. The difference is no bound of the error: both runs can miss something shorter than a step.",
  Preview: "No second run confirms this one all the way.",
} as const;
