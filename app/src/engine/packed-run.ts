// Systems and their runs, jobs 20 to 26. The other side is bridge/src/packed_run.rs, which describes the layouts.
import { incomplete, opened, packedParameters, packWords, unpackReading, type Bytes, type Call } from "./packed.ts";
import { Reader } from "./packed-space.ts";
import {
  PlotError,
  type Arrows,
  type ArrowsRequest,
  type ColumnFacts,
  type RunCounts,
  type RunEnd,
  type RunOpened,
  type RunPart,
  type RunRequest,
  type RunWarning,
  type SystemReading,
} from "./types.ts";

const OPENED_HEAD = 96;
const PART_HEAD = 224;
const FACTS = 72;
/** As in bridge/src/system.rs and bridge/src/run.rs, where the limits are enforced. The checks here only save the transport. */
const MOST_TEXT = 16_000;
const MOST_SAVED = 3_000_000;
const DEFAULT_TOLERANCE = 1e-8;
/** Stands for the independent variable. */
const NO_STATE = 0xffff_ffff;

/** In the order of the bits. */
const warnings: readonly RunWarning[] = ["stiff", "ill-posed", "boundary", "degenerate", "fixed-step", "slow"];
const ends: readonly (RunEnd | null)[] = [null, "finished", "condition", "step-too-small", "blow-up", "undefined", "out-of-memory", "overflow"];
const phases = ["locating", "running", "comparing", "done"] as const;
const methods = { explicit: "Dormand-Prince 5(4)", implicit: "Radau IIA, order 5" } as const;

export const systemCall = (text: string): Call<SystemReading> => ({
  request: join(packWords(20), new TextEncoder().encode(checkedSystem(text))),
  lane: "quick",
  unpack: (answer) => unpackReading<SystemReading>(answer),
});

export const openCall = (request: RunRequest): Call<RunOpened> => ({ request: packOpen(request), lane: "runs", unpack: unpackOpened });

export const moreCall = (run: number, from: number, budget: number): Call<RunPart> => ({
  request: packWords(22, run, from, 0, budget),
  lane: "runs",
  unpack(answer, { engineVersion, place, engineMilliseconds }) {
    const read = new Reader(answer);
    const [, , end, phase, ownWarnings, finerWarnings, rowsComputed, firstRow, rowCount, width, factCount, flags, failed, farthest] = read.words(16);
    if (answer.length !== PART_HEAD + FACTS * factCount + 8 * width * rowCount) throw incomplete();
    const [share, time, step, , finerTime, endedAt, finerEndedAt, agreesUntil, largestShare, interval, gap, gapAt] = read.numbers(12);
    const counts = (): RunCounts => {
      const [steps, rejected, evaluations, limitedSteps] = read.integers(4);
      return { steps, rejected, evaluations, limitedSteps };
    };
    const [own, finer] = [counts(), counts()];
    const facts = Array.from({ length: factCount }, (): ColumnFacts => {
      const [low, high, first, last, change, changeAt, difference, differenceAt, missingAt] = read.numbers(9);
      return { low, high, first, last, change, changeAt, difference: known(difference), differenceAt: known(differenceAt), missingAt: known(missingAt) };
    });
    return {
      evidence: flags & 2 ? "Measured" : "Preview",
      method: methods[flags & 32 ? "implicit" : "explicit"],
      engineVersion,
      place,
      engineMilliseconds,
      phase: phases[phase],
      ended: ends[end] ?? null,
      done: (flags & 1) !== 0,
      warnings: warningsOf(ownWarnings),
      finerWarnings: warningsOf(finerWarnings),
      share,
      time,
      step: known(step),
      finerTime: known(finerTime),
      endedAt: known(endedAt),
      finerEndedAt: known(finerEndedAt),
      agreesUntil: known(agreesUntil),
      largestShare: known(largestShare),
      comparisonLeftOut: (flags & 16) !== 0,
      interval: known(interval),
      offRaster: (flags & 8) !== 0,
      followed: (flags & 64) === 0,
      gap: known(gap),
      gapAt: known(gapAt),
      gapOf: farthest > 0 ? farthest - 1 : null,
      failed: failed > 0 ? failed - 1 : null,
      counts: own,
      finerCounts: finer,
      facts,
      rowsComputed,
      firstRow,
      width,
      rows: read.doubles(width * rowCount),
      usesLibraryFunctions: (flags & 4) !== 0,
    };
  },
});

export const closeCall = (run: number): Call<void> => ({ request: packWords(23, run), lane: "runs", unpack: (answer) => void opened(answer) });

export const arrowsCall = (request: ArrowsRequest): Call<Arrows> => ({
  request: packArrows(request),
  lane: "quick",
  unpack(answer, run) {
    const read = new Reader(answer);
    const [, , columns, rows, undefinedPoints, flags] = read.words(6);
    return {
      evidence: "Preview",
      method: "rates in the middle of the cells of a grid",
      ...run,
      settings: request,
      arrows: read.singles(2 * columns * rows),
      undefinedPoints,
      usesLibraryFunctions: (flags & 4) !== 0,
    };
  },
});

export const saveCall = (run: number): Call<Bytes> => ({
  request: packWords(25, run),
  lane: "runs",
  unpack(answer) {
    const length = opened(answer).getUint32(8, true);
    if (answer.length !== 16 + length) throw incomplete();
    return answer.slice(16);
  },
});

/** Refused if the bytes do not belong to this request, whatever it says about the comparison. */
export const restoreCall = (bytes: Bytes, request: RunRequest): Call<RunOpened> => {
  if (bytes.length > MOST_SAVED) throw new PlotError("saved", "The saved run is damaged.");
  return { request: join(join(packWords(26, bytes.length).subarray(0, 8), bytes), packOpen(request)), lane: "runs", unpack: unpackOpened };
};

const known = (number: number) => (Number.isNaN(number) ? null : number);
const warningsOf = (bits: number) => warnings.filter((_, i) => bits & (1 << i));

function join(head: Uint8Array, rest: Uint8Array): Bytes {
  const bytes = new Uint8Array(head.length + rest.length);
  bytes.set(head);
  bytes.set(rest, head.length);
  return bytes;
}

function checkedSystem(text: string): string {
  if (text.length > MOST_TEXT && [...text].length > MOST_TEXT) {
    throw new PlotError("too-long", `The system is longer than ${MOST_TEXT} characters.`);
  }
  return text;
}

/** Words and numbers of a head, then values and names of the parameters and the text of the system. */
function pack(words: readonly number[], numbers: readonly number[], system: string, given?: Readonly<Record<string, number>>): Bytes {
  const { parameters, names } = packedParameters(given);
  const all = [...words];
  [all[3], all[7]] = [parameters.length, names.length];
  const values = [...numbers, ...parameters.map(([, value]) => value)];
  const head = new Uint8Array(4 * all.length + 8 * values.length);
  const data = new DataView(head.buffer);
  all.forEach((word, i) => data.setUint32(4 * i, word, true));
  values.forEach((value, i) => data.setFloat64(4 * all.length + 8 * i, value, true));
  return join(head, join(names, new TextEncoder().encode(checkedSystem(system))));
}

function packOpen(request: RunRequest): Bytes {
  const { system, parameters, end, rows, method, tolerance = DEFAULT_TOLERANCE, longestStep = 0, compare = true, rates, megabytes = 0 } = request;
  const { absoluteTolerance = tolerance / 100 } = request;
  const flags = (compare ? 1 : 0) | (rates ? 2 : 0) | (method === "implicit" ? 4 : 0) | (compare === "always" ? 8 : 0);
  // No result: it only keeps the numbers of a module that crashed apart from those of the next one.
  const first = Math.floor(Math.random() * 2 ** 32);
  const words = [21, rows, flags, 0, 0, 0, megabytes, 0, first, 0];
  return pack(words, [end, tolerance, absoluteTolerance, longestStep, 0, 0], system, parameters);
}

function unpackOpened(answer: Bytes): RunOpened {
  const read = new Reader(answer);
  const [, , run, , states, quantities, rates] = read.words(10);
  if (answer.length !== OPENED_HEAD) throw incomplete();
  const [from, end, , , bytes, finerBytes, evaluationsPerStep] = read.numbers(7);
  return { run, states, columns: states + quantities, rates, from, end, bytes: bytes + finerBytes, evaluationsPerStep };
}

function packArrows({ system, parameters, time, across, upwards, values, view, columns, rows }: ArrowsRequest): Bytes {
  const words = [24, columns, rows, 0, across ?? NO_STATE, upwards, values.length, 0];
  return pack(words, [time, view.xMin, view.xMax, view.yMin, view.yMax, ...values], system, parameters);
}
