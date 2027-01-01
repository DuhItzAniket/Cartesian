// Systems and their runs, jobs 20 to 26. The other side is bridge/src/packed_run.rs.
import { incomplete, opened, packWords, unpackReading, type Bytes, type Call } from "./packed.ts";
import type { Arrows, ArrowsRequest, RunOpened, RunPart, RunRequest, SystemReading } from "./types.ts";

/** So far the engine answers with an error that says so, and `opened` throws it. */
function unpack(answer: Bytes): never {
  opened(answer);
  throw incomplete();
}

export const systemCall = (_text: string): Call<SystemReading> => ({
  request: packWords(20),
  lane: "quick",
  unpack: (answer) => unpackReading<SystemReading>(answer),
});

export const openCall = (_request: RunRequest): Call<RunOpened> => ({ request: packWords(21), lane: "runs", unpack });

export const moreCall = (run: number, from: number, budget: number): Call<RunPart> => ({
  request: packWords(22, run, from, 0, budget),
  lane: "runs",
  unpack,
});

export const closeCall = (run: number): Call<void> => ({ request: packWords(23, run), lane: "runs", unpack });

export const arrowsCall = (_request: ArrowsRequest): Call<Arrows> => ({ request: packWords(24), lane: "quick", unpack });

export const saveCall = (run: number): Call<Bytes> => ({ request: packWords(25, run), lane: "runs", unpack });

export const restoreCall = (_bytes: Bytes): Call<RunOpened> => ({ request: packWords(26), lane: "runs", unpack });
