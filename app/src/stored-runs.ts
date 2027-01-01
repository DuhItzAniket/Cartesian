import type { Engine, RunMethod, RunPart, RunRequest } from "./engine/types.ts";

/** As in bridge/src/stored_runs.rs, where the numbers are explained. */
export const TOLERANCE = 1e-9;
const STEPS = 0.01;

export interface StoredRun {
  readonly text: string;
  readonly request: RunRequest;
  readonly ended: string;
  readonly measured: boolean;
  readonly steps: number;
  /** Time, states and quantities in the last row. */
  readonly last: readonly number[];
}

/** Reads testdata/runs.txt, which describes its lines. */
export function readStoredRuns(text: string): StoredRun[] {
  return text
    .split("\n")
    .filter((line) => line.trim() !== "" && !line.startsWith("#"))
    .map(readLine);
}

function readLine(line: string): StoredRun {
  const [system, letters, control, outcome, last] = line.split(" | ").map((field) => field.trim());
  const pairs = letters === "-" ? [] : letters.split(",").map((l) => l.trim().split("="));
  const [end, rows, method, tolerance] = control.split(" ");
  const [ended, evidence, steps] = outcome.split(" ");
  return {
    text: system,
    request: {
      system,
      parameters: Object.fromEntries(pairs.map(([name, value]) => [name, Number(value)])),
      end: Number(end),
      rows: Number(rows),
      method: method as RunMethod,
      tolerance: Number(tolerance),
    },
    ended,
    measured: evidence === "measured",
    steps: Number(steps),
    last: last.split(/\s+/).map(Number),
  };
}

/** Lets a run go to its end and returns what is known about it then, with its last row. */
export async function runToEnd(engine: Engine, request: RunRequest): Promise<RunPart> {
  const { run } = await engine.openRun(request);
  try {
    let part = await engine.continueRun(run, 0, 10_000);
    while (!part.done) part = await engine.continueRun(run, part.rowsComputed, 10_000);
    return await engine.continueRun(run, part.rowsComputed - 1, 0);
  } finally {
    await engine.closeRun(run).catch(() => {});
  }
}

export function isAsStored(stored: StoredRun, { ended, evidence, counts, rows }: RunPart): boolean {
  const near = (v: number, i: number) => Math.abs(v - stored.last[i]) <= TOLERANCE * Math.max(1, Math.abs(stored.last[i]));
  return (
    ended === stored.ended &&
    (evidence === "Measured") === stored.measured &&
    Math.abs(counts.steps - stored.steps) <= Math.max(2, STEPS * stored.steps) &&
    rows.length === stored.last.length &&
    rows.every(near)
  );
}

/** Computes the stored set and returns the runs that end differently on this device. */
export async function compareStoredRuns(engine: Engine, stored: readonly StoredRun[]): Promise<StoredRun[]> {
  const different: StoredRun[] = [];
  for (const entry of stored) {
    const part = await runToEnd(engine, entry.request).catch(() => null);
    if (!part || !isAsStored(entry, part)) different.push(entry);
  }
  return different;
}
