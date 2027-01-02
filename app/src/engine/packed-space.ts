// Surfaces, sections and polytopes. The other side is bridge/src/packed.rs, which describes the layouts.
import { checked, incomplete, opened, packedParameters, type Bytes, type Call } from "./packed.ts";
import {
  polytopeKinds,
  type Box,
  type CutResult,
  type DrawnPolytope,
  type Plane,
  type PolytopeRequest,
  type PolytopeResult,
  type SurfaceRequest,
  type SurfaceResult,
} from "./types.ts";

const REQUEST_HEAD = 112;
const SURFACE_HEAD = 240;
/** Stands for "nobody looked", as 2^63 - 1. */
const NOT_TESTED = Number.MAX_SAFE_INTEGER;
const CUT_HEAD = 40;
const POLYTOPE_HEAD = 88;

export const surfaceCall = (request: SurfaceRequest): Call<SurfaceResult> => ({
  request: packSurface(5, request),
  lane: "shapes",
  unpack(answer, run) {
    const read = new Reader(answer);
    const [, , flags, vertices, triangleCount, noteLength] = read.words(8);
    if (answer.length !== SURFACE_HEAD + 24 * vertices + 12 * triangleCount + noteLength) throw incomplete();
    const [edges, components, euler, border, innerBorder, nonManifold, misoriented, degenerate, samples, undefinedSamples] =
      read.integers(10);
    const [undefinedParts, jumpTriangles, testPoints, unresolvedPoints, pointsBeyondEdge, missed] = read.integers(6);
    const [deviation, area, volume, xMin, yMin, zMin, xMax, yMax, zMax] = read.numbers(9);
    const fingerprint = read.fingerprint();
    const closed = (flags & 1) !== 0;
    const height = (flags & 4) !== 0;
    return {
      evidence: flags & 8 ? "Measured" : "Preview",
      method: height
        ? "heights at the points of a grid, joined by triangles"
        : "marching tetrahedra: signs at the points of a grid",
      ...run,
      settings: request,
      form: height ? "height" : "surface",
      positions: read.singles(3 * vertices),
      normals: read.singles(3 * vertices),
      triangles: read.indices(3 * triangleCount),
      facts: {
        edges,
        components,
        eulerCharacteristic: euler,
        closed,
        holes: closed ? (2 * components - euler) / 2 : null,
        borderEdges: border,
        innerBorderEdges: innerBorder,
        nonManifoldEdges: nonManifold,
        misorientedEdges: misoriented,
        degenerateTriangles: degenerate,
        samples,
        undefinedSamples,
        undefinedParts,
        jumpTriangles,
        testPoints,
        unresolvedPoints,
        pointsBeyondEdge,
        missedCells: missed > NOT_TESTED ? null : missed,
        largestDeviation: known(deviation),
        area,
        volume: known(volume),
        bounds: vertices > 0 ? { xMin, xMax, yMin, yMax, zMin, zMax } : null,
        fingerprint,
      },
      usesLibraryFunctions: (flags & 2) !== 0,
      notes: read.text(noteLength).split("\n"),
    };
  },
});

export const cutCall = (request: SurfaceRequest, plane: Plane): Call<CutResult> => ({
  request: packSurface(6, request, plane),
  lane: "shapes",
  unpack(answer, run) {
    const read = new Reader(answer);
    const [, , segments, coplanarTriangles] = read.words(6);
    if (answer.length !== CUT_HEAD + 24 * segments) throw incomplete();
    const [length, area] = read.numbers(2);
    return {
      evidence: "Preview",
      method: "section of the triangles",
      ...run,
      settings: request,
      plane,
      segments: read.singles(6 * segments),
      coplanarTriangles,
      length,
      area: known(area),
    };
  },
});

export const polytopeCall = (request: PolytopeRequest): Call<PolytopeResult> => ({
  request: packPolytope(request),
  lane: "shapes",
  unpack(answer, run) {
    const read = new Reader(answer);
    const [, , noteLength, hasSlice] = read.words(4);
    const sizes = [read.words(6), read.words(6)];
    const lengths = sizes.map(([, counts, vertices, edges, polygons, corners], i) => {
      return 8 * counts + 4 * ((i === 0 ? 4 : 3) * vertices + 2 * edges + polygons + corners);
    });
    if (answer.length !== POLYTOPE_HEAD + lengths[0] + lengths[1] + noteLength) throw incomplete();
    const [largestError, area, volume] = read.numbers(3);
    let last = new Float32Array();
    const [body, slice] = sizes.map(([dimension, counts, vertices, edges, polygons, corners], i): DrawnPolytope => {
      const faces = read.numbers(counts);
      const positions = read.singles(3 * vertices);
      if (i === 0) last = read.singles(vertices);
      return {
        dimension: dimension - 1,
        counts: faces,
        positions,
        edges: read.indices(2 * edges),
        polygonLengths: read.indices(polygons),
        polygonCorners: read.indices(corners),
      };
    });
    return {
      evidence: "Measured",
      method: "faces from the structure of the body, corners by rotation and projection",
      ...run,
      settings: request,
      body,
      last,
      largestError,
      slice: hasSlice ? slice : null,
      sliceRefused: noteLength > 0 ? read.text(noteLength) : null,
      sliceArea: known(area),
      sliceVolume: known(volume),
    };
  },
});

const known = (number: number) => (Number.isNaN(number) ? null : number);

function packSurface(job: number, request: SurfaceRequest, plane?: Plane): Bytes {
  const equation = new TextEncoder().encode(checked(request.equation));
  const { parameters, names } = packedParameters(request.parameters);
  const start = REQUEST_HEAD + 8 * parameters.length;
  const bytes = new Uint8Array(start + names.length + equation.length);
  const data = new DataView(bytes.buffer);
  const [x, y, z] = request.cells;
  const head = [job, x, request.measure ? 1 : 0, parameters.length, y, z, request.megabytes ?? 0, names.length];
  head.forEach((word, i) => data.setUint32(4 * i, word, true));
  const { xMin, xMax, yMin, yMax, zMin, zMax }: Box = request.box;
  const { normal, offset } = plane ?? { normal: [0, 0, 0], offset: 0 };
  const numbers = [xMin, xMax, yMin, yMax, zMin, zMax, ...normal, offset, ...parameters.map(([, value]) => value)];
  numbers.forEach((number, i) => data.setFloat64(32 + 8 * i, number, true));
  bytes.set(names, start);
  bytes.set(equation, start + names.length);
  return bytes;
}

function packPolytope(request: PolytopeRequest): Bytes {
  const { kind, dimension, circumradius, turns = [], eye = 0, slices = [], polygons, megabytes = 0 } = request;
  const bytes = new Uint8Array(48 + 16 * turns.length + 8 * slices.length);
  const data = new DataView(bytes.buffer);
  const head = [7, polytopeKinds[kind], polygons ? 1 : 0, 0, dimension, turns.length, megabytes, slices.length];
  head.forEach((word, i) => data.setUint32(4 * i, word, true));
  [circumradius, eye].forEach((number, i) => data.setFloat64(32 + 8 * i, number, true));
  turns.forEach(({ from, to, angle }, i) => {
    data.setUint32(48 + 16 * i, from, true);
    data.setUint32(52 + 16 * i, to, true);
    data.setFloat64(56 + 16 * i, angle, true);
  });
  slices.forEach((position, i) => data.setFloat64(48 + 16 * turns.length + 8 * i, position, true));
  return bytes;
}

/** Reads an answer from its start to its end. The constructor throws the error that it may contain. */
export class Reader {
  readonly #bytes: Bytes;
  readonly #data: DataView;
  #at = 0;

  constructor(bytes: Bytes) {
    this.#bytes = bytes;
    this.#data = opened(bytes);
  }

  words = (count: number) => this.#each(count, 4, (at) => this.#data.getUint32(at, true));
  numbers = (count: number) => this.#each(count, 8, (at) => this.#data.getFloat64(at, true));
  /** Whole numbers of 64 bits. All of them are far below 2^53. */
  integers = (count: number) => this.#each(count, 8, (at) => Number(this.#data.getBigInt64(at, true)));
  fingerprint = () => this.#each(1, 8, (at) => this.#data.getBigUint64(at, true))[0].toString(16).padStart(16, "0");
  // Copies, because a view must start at a multiple of 4 or 8. Every platform is little-endian, like the answer.
  singles = (count: number) => new Float32Array(this.#copy(4 * count).buffer);
  doubles = (count: number) => new Float64Array(this.#copy(8 * count).buffer);
  indices = (count: number) => new Uint32Array(this.#copy(4 * count).buffer);
  text = (length: number) => new TextDecoder().decode(this.#copy(length));

  #each<T>(count: number, size: number, read: (at: number) => T): T[] {
    if (this.#at + count * size > this.#bytes.length) throw incomplete();
    return Array.from({ length: count }, () => {
      this.#at += size;
      return read(this.#at - size);
    });
  }

  #copy(length: number): Bytes {
    if (this.#at + length > this.#bytes.length) throw incomplete();
    this.#at += length;
    return this.#bytes.slice(this.#at - length, this.#at);
  }
}
