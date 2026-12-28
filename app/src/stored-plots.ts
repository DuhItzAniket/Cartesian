import type { Engine, PlotRequest } from "./engine/types.ts";

export interface StoredPlot {
  readonly request: PlotRequest;
  readonly markedCells: number;
  readonly excludedTiles: number;
  readonly evaluations: number;
  readonly fingerprint: string;
}

/** Reads `testdata/plots.txt`; the format is described there. */
export function readStoredPlots(text: string): StoredPlot[] {
  const lines = text.split(/\r?\n/).filter((line) => line.trim() && !line.startsWith("#"));
  return lines.map((line) => {
    const [equation, view, depth, expected] = line.split("|").map((field) => field.trim());
    const [xMin, xMax, yMin, yMax] = view.split(/\s+/).map(Number);
    const [marked, excluded, evaluations, fingerprint] = expected.split(/\s+/);
    return {
      request: { equation, view: { xMin, xMax, yMin, yMax }, depth: Number(depth), fingerprint: true },
      markedCells: Number(marked),
      excludedTiles: Number(excluded),
      evaluations: Number(evaluations),
      fingerprint,
    };
  });
}

/** Plots the stored set and returns the entries that this device computes differently. */
export async function compareStoredPlots(engine: Engine, stored: StoredPlot[]): Promise<StoredPlot[]> {
  const different: StoredPlot[] = [];
  for (const entry of stored) {
    const result = await engine.plot(entry.request).catch(() => null);
    const equal =
      result?.fingerprint === entry.fingerprint &&
      result.markedCells === entry.markedCells &&
      result.excludedTiles === entry.excludedTiles &&
      result.evaluations === entry.evaluations;
    if (!equal) different.push(entry);
  }
  return different;
}

/** The request whose time decides about the application on phones (docs/APPLICATION_PLAN.md, 5.1). */
export const timedRequest: PlotRequest = {
  equation: "sin(x*y) = 0",
  view: { xMin: -5.5, xMax: 5.5, yMin: -5.5, yMax: 5.5 },
  depth: 8,
};

/** Median time in the engine of `runs` plots of `timedRequest`, in milliseconds. */
export async function medianTime(engine: Engine, runs: number): Promise<number> {
  const times: number[] = [];
  for (let i = 0; i < runs; i++) times.push((await engine.plot(timedRequest)).engineMilliseconds);
  return times.sort((a, b) => a - b)[Math.floor(runs / 2)];
}
