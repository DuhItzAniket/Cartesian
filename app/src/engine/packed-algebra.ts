// Simplified and derived equations, jobs 10 and 11. The other side is bridge/src/packed.rs and bridge/src/algebra.rs.
import { opened, packText, type Bytes, type Call, type Run } from "./packed.ts";
import type { Coordinates, Derivative, Provenance, Simplified } from "./types.ts";

type Facts = keyof Provenance;

/** Behind the two words of every packed answer stands JSON with the names of the types. */
function unpack<T>(answer: Bytes): T {
  opened(answer);
  return JSON.parse(new TextDecoder().decode(answer.subarray(8)));
}

/** In the lane of the plots: nothing else can end a call in WebAssembly. */
export const simplifyCall = (text: string, coordinates?: Coordinates): Call<Simplified> => ({
  request: packText(10, text, coordinates),
  lane: "plots",
  unpack: (answer: Bytes, run: Run) => ({
    ...unpack<Omit<Simplified, Facts>>(answer),
    method: "abscissa::simplify_with_report",
    ...run,
  }),
});

/** `variable` is an index in `slopes` of the reading. */
export const derivativeCall = (text: string, variable: number, coordinates?: Coordinates): Call<Derivative> => ({
  request: packText(11, text, coordinates, variable),
  lane: "plots",
  unpack(answer: Bytes, run: Run) {
    const derivative = unpack<Omit<Derivative, Facts>>(answer);
    return {
      ...derivative,
      evidence: derivative.largest === null ? "Preview" : "Measured",
      method: "abscissa::differentiate",
      ...run,
    };
  },
});
