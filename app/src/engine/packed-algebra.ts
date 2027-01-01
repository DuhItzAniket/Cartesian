// Simplified and derived equations, jobs 10 and 11. The other side is bridge/src/packed.rs and bridge/src/algebra.rs.
import { incomplete, opened, packText, type Bytes, type Call } from "./packed.ts";
import type { Coordinates, Derivative, Simplified } from "./types.ts";

/** So far the engine answers with an error that says so, and `opened` throws it. */
function unpack(answer: Bytes): never {
  opened(answer);
  throw incomplete();
}

/** In the lane of the plots: nothing else can end a call in WebAssembly. */
export const simplifyCall = (text: string, coordinates?: Coordinates): Call<Simplified> => ({
  request: packText(10, text, coordinates),
  lane: "plots",
  unpack,
});

/** `variable` is an index in `slopes` of the reading. */
export const derivativeCall = (text: string, variable: number, coordinates?: Coordinates): Call<Derivative> => ({
  request: packText(11, text, coordinates, variable),
  lane: "plots",
  unpack,
});
