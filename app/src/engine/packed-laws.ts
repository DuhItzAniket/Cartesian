// The search for laws, job 9. The other side is bridge/src/laws.rs; bridge/src/packed.rs describes the request.
import { MOST_PAIRS } from "../data/data.ts";
import { opened, packWords, type Bytes, type Call, type Run } from "./packed.ts";
import { PlotError, type FormulaNode, type Law, type LawSign, type LawsRequest, type LawsResult } from "./types.ts";

const HEAD = 32;

/** The bits of engines/implicate-laws/include/cartesian/laws.h that the page shows, the gravest first. */
const signBits: readonly (readonly [number, LawSign])[] = [
  [2, "beyond-uncertainty"],
  [16, "pattern"],
  [64, "little-explained"],
  [1024, "suspect-point"],
  [128, "few-points"],
  [256, "not-separated"],
];
const MORE_CLOSE = 512;
const SUSPECT_SAME = 2048;

interface PackedLaws {
  readonly outcome: LawsResult["outcome"];
  readonly weighted: boolean;
  readonly signs: number;
  readonly close: number;
  readonly fitted: number;
  readonly offset: number;
  readonly state: string;
  readonly notice: string;
  readonly laws: readonly Law[];
  readonly suspect: { readonly index: number; readonly x: number; readonly y: number; readonly tree: FormulaNode; readonly equation: string } | null;
}

/** In WebAssembly the search is one long call without a report of its progress; an aborted one ends its worker. */
export const lawsCall = (request: LawsRequest): Call<LawsResult> => ({
  request: pack(request),
  lane: "laws",
  unpack: (answer, run) => unpack(answer, request, run),
});

/** The engine checks the numbers; here only what cannot be packed is refused. */
function pack({ columns, keep = 0 }: LawsRequest): Bytes {
  const rows = columns[0]?.length ?? 0;
  if (columns.length < 2 || columns.length > 3) throw new PlotError("data", "Two columns are needed, or three with the uncertainties.");
  if (columns.some((c) => c.length !== rows)) throw new PlotError("data", "The columns differ in length.");
  if (rows > MOST_PAIRS) throw new PlotError("data", "At most 10,000 points fit.");
  const bytes = new Uint8Array(HEAD + 8 * rows * columns.length);
  bytes.set(packWords(9, 0, columns.length === 3 ? 1 : 0, keep, rows));
  // Every platform on which the application runs is little-endian, like the request.
  columns.forEach((column, i) => new Float64Array(bytes.buffer, HEAD + 8 * rows * i, rows).set(column));
  return bytes;
}

function unpack(answer: Bytes, settings: LawsRequest, run: Run): LawsResult {
  opened(answer);
  const { outcome, weighted, signs, close, laws, suspect, ...rest }: PackedLaws = JSON.parse(new TextDecoder().decode(answer.subarray(8)));
  const named = signBits.filter(([bit]) => signs & bit).map(([, sign]) => sign);
  const facts = {
    ...run,
    ...rest,
    method: `least squares over ${rest.fitted} structures, ranked by J`,
    settings,
    signs: weighted ? named : [...named, "no-uncertainty" as const],
    close: { count: close, atLeast: (signs & MORE_CLOSE) !== 0 },
    suspect: suspect && { ...suspect, changesLaw: (signs & SUSPECT_SAME) === 0 },
  };
  const [first, ...others] = laws;
  if (!first || outcome === "none") return { ...facts, outcome: "none", evidence: "Preview" };
  // A law that does not describe the data is no result. Its type has no `laws`, so that nobody shows it as one.
  if (outcome === "undescribed") return { ...facts, outcome, evidence: "Preview", closest: laws };
  return { ...facts, outcome, evidence: "Measured", laws: [first, ...others] };
}
