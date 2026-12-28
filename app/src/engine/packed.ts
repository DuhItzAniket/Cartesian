import { errorKinds, PlotError, type PlotRequest, type PlotResult, type ErrorKind } from "./types.ts";

const LAYOUT = 0x4350_0001;
const REQUEST_HEAD = 40;
const RESULT_HEAD = 80;
/** As in bridge/src/limits.rs, where the limit is enforced. The check here only saves the transport. */
const MAX_EQUATION_LENGTH = 1000;

/** Request for the WebAssembly module; layout in wasm/src/lib.rs. */
export function packRequest(request: PlotRequest): Uint8Array<ArrayBuffer> {
  // Spread into characters, because the length of a string counts some of them twice.
  if ([...request.equation].length > MAX_EQUATION_LENGTH) {
    throw new PlotError("too-long", `The equation is longer than ${MAX_EQUATION_LENGTH} characters.`);
  }
  const equation = new TextEncoder().encode(request.equation);
  const bytes = new Uint8Array(REQUEST_HEAD + equation.length);
  const data = new DataView(bytes.buffer);
  const { xMin, xMax, yMin, yMax } = request.view;
  data.setUint32(0, request.depth, true);
  data.setUint32(4, request.fingerprint ? 1 : 0, true);
  [xMin, xMax, yMin, yMax].forEach((bound, i) => data.setFloat64(8 + 8 * i, bound, true));
  bytes.set(equation, REQUEST_HEAD);
  return bytes;
}

/** Reads the answer of `cartesian_bridge::encode`. Throws the `PlotError` that it may contain. */
export function unpackAnswer(
  bytes: Uint8Array<ArrayBuffer>,
  settings: PlotRequest,
  run: { engineVersion: string; place: string; engineMilliseconds: number },
): PlotResult {
  const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const word = (i: number) => data.getUint32(4 * i, true);
  if (bytes.length < 16 || word(0) !== LAYOUT) {
    throw new PlotError("internal", "The engine and the page do not belong together.");
  }
  if (word(1) !== 0) {
    const kind = (errorKinds[word(1)] ?? "internal") as ErrorKind;
    const message = new TextDecoder().decode(bytes.subarray(16, 16 + word(3)));
    throw new PlotError(kind, message, word(2) === 0xffff_ffff ? null : word(2));
  }
  const markedCells = word(3);
  if (bytes.length !== RESULT_HEAD + 4 * markedCells) {
    throw new PlotError("internal", "The answer of the engine is incomplete.");
  }
  // Copied, because a view of 16-bit numbers must start at an even address. Every platform on
  // which the application runs is little-endian, like the packed answer.
  const cells = new Uint16Array(bytes.slice(RESULT_HEAD).buffer);
  return {
    evidence: "Enclosed",
    method: "ordinate::certified_plot_2d",
    ...run,
    settings,
    cells,
    markedCells,
    excludedTiles: word(4),
    evaluations: word(5),
    markedShare: data.getFloat64(64, true),
    usesLibraryFunctions: (word(6) & 1) === 1,
    fingerprint: settings.fingerprint ? data.getBigUint64(72, true).toString(16).padStart(16, "0") : null,
  };
}
