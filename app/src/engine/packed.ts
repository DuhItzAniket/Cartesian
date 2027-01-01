// The other side of bridge/src/packed.rs, which describes the layouts.
import {
  errorKinds,
  PlotError,
  type Coordinates,
  type ErrorKind,
  type PlotRequest,
  type PlotResult,
  type Problem,
  type Reading,
  type SignTest,
  type Tile,
  type TileBounds,
} from "./types.ts";

const LAYOUT = 0x4350_0006;
const REQUEST_HEAD = 64;
const PLOT_HEAD = 96;
const SIGN_TEST_HEAD = 24;
/** As in bridge/src/limits.rs, where the limit is enforced. The check here only saves the transport. */
const MAX_EQUATION_LENGTH = 1000;

export type Bytes = Uint8Array<ArrayBuffer>;
export interface Run {
  readonly engineVersion: string;
  readonly place: string;
  readonly engineMilliseconds: number;
}

/** A packed request and the way to read its answer. */
export interface Call<T> {
  readonly request: Bytes;
  /**
   * Where the job waits. Reading a formula or the bounds of a tile is `quick`, takes no noticeable time and does not wait
   * for plots. Shapes in space have a worker of their own, which keeps the last surfaces for sections. So has the search
   * for `laws`, which is one long call, and so have `runs`, whose worker holds all that are open.
   */
  readonly lane: "quick" | "plots" | "shapes" | "laws" | "runs";
  unpack(answer: Bytes, run: Run): T;
}

export const readCall = (text: string, coordinates: Coordinates = "plane"): Call<Reading> => ({
  request: packText(1, text, coordinates),
  lane: "quick",
  unpack: (answer) => unpackReading<Reading>(answer),
});

export const plotCall = (request: PlotRequest): Call<PlotResult> => ({
  request: pack(request.section ? 8 : 2, request),
  lane: "plots",
  unpack: (answer, run) => unpackPlot(answer, request, run),
});

export const tileCall = (request: PlotRequest, tile: Tile): Call<TileBounds> => ({
  request: pack(3, request, tile),
  lane: "quick",
  unpack(answer) {
    const data = opened(answer);
    const [xMin, xMax, yMin, yMax, low, high] = [0, 1, 2, 3, 4, 5].map((i) => data.getFloat64(8 + 8 * i, true));
    return { view: { xMin, xMax, yMin, yMax }, low, high };
  },
});

export const signTestCall = (request: PlotRequest, cells: number): Call<SignTest> => ({
  request: pack(4, { ...request, depth: cells }),
  lane: "plots",
  unpack(answer, run) {
    const data = opened(answer);
    const changed = data.getUint32(20, true);
    if (answer.length !== SIGN_TEST_HEAD + 4 * changed) throw incomplete();
    return {
      evidence: "Preview",
      method: "sign test at the points of a regular grid",
      ...run,
      settings: request,
      cellsPerSide: data.getUint32(8, true),
      points: data.getUint32(12, true),
      undefinedPoints: data.getUint32(16, true),
      changes: shorts(answer, SIGN_TEST_HEAD, 2 * changed),
    };
  },
});

export function checked(equation: string): string {
  // Spread into characters, because the length of a string counts some of them twice.
  if (equation.length > MAX_EQUATION_LENGTH && [...equation].length > MAX_EQUATION_LENGTH) {
    throw new PlotError("too-long", `The equation is longer than ${MAX_EQUATION_LENGTH} characters.`);
  }
  return equation;
}

/** Names and values of the parameters, and the names as they are packed. */
export function packedParameters(given: Readonly<Record<string, number>> = {}) {
  const parameters = Object.entries(given);
  return { parameters, names: new TextEncoder().encode(parameters.map(([name]) => `${name}\n`).join("")) };
}

/** A request about a formula alone. `variable` is an index in `slopes` of its reading. */
export const packText = (job: number, text: string, coordinates: Coordinates = "plane", variable = 0): Bytes =>
  pack(
    job,
    { equation: text, depth: coordinates === "space" ? 1 : 0, view: { xMin: 0, xMax: 1, yMin: 0, yMax: 1 } },
    { level: variable, column: 0, row: 0 },
  );

/** A request of eight words; those that are not given are 0. */
export function packWords(...words: number[]): Bytes {
  const bytes = new Uint8Array(32);
  const data = new DataView(bytes.buffer);
  words.forEach((word, i) => data.setUint32(4 * i, word, true));
  return bytes;
}

function pack(job: number, request: PlotRequest, tile: Tile = { level: 0, column: 0, row: 0 }): Bytes {
  const encoder = new TextEncoder();
  const equation = encoder.encode(checked(request.equation));
  const { parameters, names } = packedParameters(request.parameters);
  const plane = request.section && job === 8 ? [...request.section.origin, ...request.section.u, ...request.section.v] : [];
  const start = REQUEST_HEAD + 8 * (plane.length + parameters.length);
  const bytes = new Uint8Array(start + names.length + equation.length);
  const data = new DataView(bytes.buffer);
  const flags = (request.fingerprint ? 1 : 0) | (request.method === "affine" ? 2 : 0) | (request.tiles ? 4 : 0);
  const head = [job, request.depth, flags, parameters.length, tile.level, tile.column, tile.row, names.length];
  head.forEach((word, i) => data.setUint32(4 * i, word, true));
  const { xMin, xMax, yMin, yMax } = request.view;
  const numbers = [xMin, xMax, yMin, yMax, ...plane, ...parameters.map(([, value]) => value)];
  numbers.forEach((number, i) => data.setFloat64(32 + 8 * i, number, true));
  bytes.set(names, start);
  bytes.set(equation, start + names.length);
  return bytes;
}

export const incomplete = () => new PlotError("internal", "The answer of the engine is incomplete.");

/** 16-bit numbers. Copied, because a view of them must start at an even address. */
function shorts(bytes: Bytes, start: number, count: number): Uint16Array {
  // Every platform on which the application runs is little-endian, like the packed answer.
  return new Uint16Array(bytes.slice(start, start + 2 * count).buffer);
}

interface PackedProblem extends Omit<Problem, "kind"> {
  readonly kind: number;
  /** Of a system. */
  readonly line: number | null;
  readonly megabytes?: number | null;
}

function problem(packed: PackedProblem): Problem & Pick<PackedProblem, "line"> {
  const { megabytes: _, ...rest } = packed;
  return { ...rest, kind: (errorKinds[packed.kind] ?? "internal") as ErrorKind };
}

/** An answer in JSON alone: what was read, or why it cannot be read. */
export function unpackReading<T>(bytes: Bytes): T | ReturnType<typeof problem> {
  const answer = JSON.parse(new TextDecoder().decode(bytes));
  // A request that cannot even be unpacked is answered in the packed form.
  return answer.ok ? answer : problem(answer);
}

/** Checks the start of an answer. Throws the error that it may contain. */
export function opened(bytes: Bytes): DataView {
  const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (bytes.length < 8 || data.getUint32(0, true) !== LAYOUT) {
    throw new PlotError("internal", "The engine and the page do not belong together.");
  }
  if (data.getUint32(4, true) !== 0) {
    const packed: PackedProblem = JSON.parse(new TextDecoder().decode(bytes.subarray(8)));
    const { kind, message, position } = problem(packed);
    throw new PlotError(kind, message, position, packed.megabytes ?? null, packed.line);
  }
  return data;
}

function unpackPlot(bytes: Bytes, settings: PlotRequest, run: Run): PlotResult {
  const data = opened(bytes);
  const word = (i: number) => data.getUint32(4 * i, true);
  const [markedCells, tiles] = bytes.length < PLOT_HEAD ? [0, 0] : [word(3), word(4)];
  if (bytes.length !== PLOT_HEAD + 4 * markedCells + 6 * tiles) throw incomplete();
  return {
    evidence: "Enclosed",
    method: settings.method === "affine" ? "ordinate::certified_plot_2d_affine" : "ordinate::certified_plot_2d",
    ...run,
    settings,
    cells: shorts(bytes, PLOT_HEAD, 2 * markedCells),
    markedCells,
    tiles: shorts(bytes, PLOT_HEAD + 4 * markedCells, 3 * tiles),
    excludedTiles: word(7),
    evaluations: word(5),
    affineEvaluations: word(8),
    undefinedTiles: word(9),
    uncertainCells: word(10),
    markedShare: data.getFloat64(80, true),
    usesLibraryFunctions: (word(6) & 1) === 1,
    fingerprint: settings.fingerprint ? data.getBigUint64(88, true).toString(16).padStart(16, "0") : null,
  };
}
