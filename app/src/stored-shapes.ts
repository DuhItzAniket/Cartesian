import type { Engine, Plane, PolytopeKind, PolytopeRequest, SurfaceRequest } from "./engine/types.ts";
import { polytopeKinds } from "./engine/types.ts";

/** As in bridge/src/stored_shapes.rs, where the number is explained. */
export const TOLERANCE = 1e-11;

export type StoredShape = {
  readonly text: string;
  readonly counts: readonly number[];
  /** NaN if there is none, for example the volume of an open surface. */
  readonly sizes: readonly number[];
  readonly fingerprint: string;
} & (
  | { readonly job: "surface"; readonly request: SurfaceRequest }
  | { readonly job: "cut"; readonly request: SurfaceRequest; readonly plane: Plane }
  | { readonly job: "polytope"; readonly request: PolytopeRequest }
);

/** Reads testdata/shapes.txt, which describes its lines. */
export function readStoredShapes(text: string): StoredShape[] {
  return text
    .split("\n")
    .filter((line) => line.trim() !== "" && !line.startsWith("#"))
    .map(readLine);
}

const numbers = (field: string) =>
  field
    .trim()
    .split(/\s+/)
    .filter((v) => v !== "-")
    .map((v) => (v === "NaN" ? NaN : Number(v)));

function readLine(line: string): StoredShape {
  const fields = line.split(" | ").map((field) => field.trim());
  const values = fields.at(-1)!.split(/\s+/);
  const fingerprint = values.pop()!;
  const [job, first] = fields;
  const expected = (counts: number) => ({
    text: fields.slice(0, -1).join(" | "),
    counts: values.slice(0, counts).map(Number),
    sizes: numbers(values.slice(counts).join(" ")),
    fingerprint,
  });
  if (job === "polytope") {
    const [number, dimension, circumradius] = numbers(first);
    const kind = Object.entries(polytopeKinds).find(([, n]) => n === number)![0] as PolytopeKind;
    const turns = fields[2] === "-" ? [] : fields[2].split(",").map(numbers);
    return {
      job,
      request: {
        kind,
        dimension,
        circumradius,
        turns: turns.map(([from, to, angle]) => ({ from, to, angle })),
        eye: numbers(fields[3])[0],
        slices: numbers(fields[4]),
        polygons: true,
        megabytes: 256,
      },
      ...expected(3),
    };
  }
  const [xMin, xMax, yMin, yMax, zMin, zMax] = numbers(fields[2]);
  const [nx, ny, nz] = numbers(fields[3]);
  const request: SurfaceRequest = {
    equation: first,
    box: { xMin, xMax, yMin, yMax, zMin, zMax },
    cells: [nx, ny, nz],
    measure: true,
    megabytes: 256,
  };
  if (job === "surface") return { job, request, ...expected(6) };
  if (job !== "cut") throw new Error(`Unknown kind of line: ${job}`);
  const [a, b, c, offset] = numbers(fields[4]);
  return { job, request, plane: { normal: [a, b, c], offset }, ...expected(1) };
}

/** Computes the stored set and returns the entries whose counts or size differ on this device. */
export async function compareStoredShapes(engine: Engine, stored: readonly StoredShape[], onProgress?: () => void): Promise<StoredShape[]> {
  const different: StoredShape[] = [];
  for (const entry of stored) {
    const answer = await numbersOf(engine, entry, onProgress).catch(() => null);
    const wanted = entry.sizes[0];
    const same = answer?.counts.every((n, i) => n === entry.counts[i]) && !(Math.abs(answer.size - wanted) > TOLERANCE * Math.max(1, wanted));
    if (!same) different.push(entry);
  }
  return different;
}

async function numbersOf(engine: Engine, entry: StoredShape, onProgress?: () => void): Promise<{ counts: number[]; size: number }> {
  if (entry.job === "surface") {
    const { positions, triangles, facts } = await engine.surface(entry.request, { onProgress });
    return { counts: [positions.length / 3, triangles.length / 3], size: facts.area };
  }
  if (entry.job === "cut") {
    const { segments, length } = await engine.cut(entry.request, entry.plane);
    return { counts: [segments.length / 6], size: length };
  }
  const { slice, sliceArea } = await engine.polytope(entry.request);
  return { counts: [(slice?.positions.length ?? 0) / 3], size: sliceArea ?? NaN };
}

/** The surface whose time is measured: 72 cells per side and 187,656 triangles, without the measured distance. */
export const timedSurface: SurfaceRequest = {
  equation: "x^4 + y^4 + z^4 - 5(x^2 + y^2 + z^2) + 11.8 = 0",
  box: { xMin: -2.5, xMax: 2.5, yMin: -2.5, yMax: 2.5, zMin: -2.5, zMax: 2.5 },
  cells: [72, 72, 72],
};
