// The search for laws, job 9. The other side is bridge/src/laws.rs; bridge/src/packed.rs describes the layout.
import { incomplete, opened, packWords, type Call } from "./packed.ts";
import type { LawsRequest, LawsResult } from "./types.ts";

export const lawsCall = (_request: LawsRequest): Call<LawsResult> => ({
  request: packWords(9),
  lane: "laws",
  /** So far the engine answers with an error that says so, and `opened` throws it. */
  unpack(answer) {
    opened(answer);
    throw incomplete();
  },
});
