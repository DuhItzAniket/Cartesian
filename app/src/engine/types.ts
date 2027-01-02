import type { Derivative, Simplified } from "./types-algebra.ts";
import type { LawsRequest, LawsResult } from "./types-laws.ts";
import type { Arrows, ArrowsRequest, RunOpened, RunPart, RunRequest, SystemReading } from "./types-run.ts";

export type * from "./types-algebra.ts";
export type * from "./types-laws.ts";
export type * from "./types-run.ts";

/**
 * The only way from the page to an engine. Two implementations exist: WebAssembly in workers
 * (`wasm-engine.ts`, web version) and native commands (`native-engine.ts`, application). A server can
 * become a third one without a change of the page.
 */
export interface Engine {
  /** Where and how the engine runs, for display beside a result. */
  readonly place: string;
  /**
   * Reads a typed equation of the plane, or of space, where z is a coordinate too. An equation that cannot be read is
   * an answer, not a failure.
   */
  read(text: string, coordinates?: Coordinates): Promise<Reading>;
  /**
   * Plots an equation. Rejects with a `PlotError` if the request is refused, and with the reason
   * of the signal if it is aborted; an aborted request never resolves.
   */
  plot(request: PlotRequest, signal?: AbortSignal): Promise<PlotResult>;
  /** Bounds of left minus right side on an empty tile of a plot with the same request. */
  tileBounds(request: PlotRequest, tile: Tile): Promise<TileBounds>;
  /** The method of the comparison in the help, on a grid of `cells` by `cells`. */
  signTest(request: PlotRequest, cells: number, signal?: AbortSignal): Promise<SignTest>;
  /** Computes a surface in space. Rejects like `plot`. */
  surface(request: SurfaceRequest, watch?: Watch): Promise<SurfaceResult>;
  /**
   * Cuts the mesh of a surface with a plane. If the surface of the same request was computed a moment ago, it is not
   * computed again.
   */
  cut(request: SurfaceRequest, plane: Plane, watch?: Watch): Promise<CutResult>;
  /** Turns, projects and slices a regular polytope. */
  polytope(request: PolytopeRequest, watch?: Watch): Promise<PolytopeResult>;
  /** Simplifies an equation and returns the steps. Rejects like `plot`. */
  simplify(text: string, coordinates?: Coordinates, signal?: AbortSignal): Promise<Simplified>;
  /** Derives the function of an equation by the letter with this index in `slopes` of its reading. Rejects like `plot`. */
  derivative(text: string, variable: number, coordinates?: Coordinates, signal?: AbortSignal): Promise<Derivative>;
  /** Looks for laws that describe measured pairs. Rejects like `plot`; the kind `data` has the row as its position. */
  laws(request: LawsRequest, watch?: Watch): Promise<LawsResult>;
  /** Reads a system of differential equations, one statement per line. As with `read`, a text that cannot be read is an answer. */
  readSystem(text: string): Promise<SystemReading>;
  /** Opens a run. Nothing is computed before `continueRun` asks for it. */
  openRun(request: RunRequest): Promise<RunOpened>;
  /**
   * Works for about `budget` thousand evaluations and returns the rows from `from` on. With budget 0 it only reads. An
   * aborted call loses nothing: the run stays open and keeps what it has.
   */
  continueRun(run: number, from: number, budget: number, signal?: AbortSignal): Promise<RunPart>;
  closeRun(run: number): Promise<void>;
  saveRun(run: number): Promise<Uint8Array<ArrayBuffer>>;
  /** Opens a run that was saved by the same version on the same system. */
  restoreRun(bytes: Uint8Array<ArrayBuffer>, request: RunRequest): Promise<RunOpened>;
  /** Rates of a system on a grid. */
  arrows(request: ArrowsRequest): Promise<Arrows>;
  dispose(): void;
}

export type Coordinates = "plane" | "space";

/** Follows and ends a computation. */
export interface Watch {
  readonly signal?: AbortSignal;
  /** Receives the share that is done, from 0 to 1, a few times per second. */
  onProgress?(share: number): void;
}

/** A printed formula as nested lists; the parts are described in `abscissa::notation::typeset`. */
export type FormulaNode =
  | readonly ["number", string]
  | readonly ["scientific", string, string]
  | readonly ["name", string, string | null]
  | readonly ["sign", string]
  | readonly ["times", boolean]
  | readonly ["row", ...FormulaNode[]]
  | readonly ["fraction", FormulaNode, FormulaNode]
  | readonly ["power", FormulaNode, FormulaNode]
  | readonly ["root", FormulaNode | null, FormulaNode]
  | readonly ["brackets", FormulaNode]
  | readonly ["bars", FormulaNode]
  | readonly ["call", string, FormulaNode | null, FormulaNode];

export type LibraryFunction = "sin" | "cos" | "exp" | "ln" | "powers";

/** An equation as the engine read it. Places are counted from 0 in UTF-16 units. */
export interface Formula {
  readonly ok: true;
  readonly statement: "function" | "equation" | "inequality";
  /** In space: `height` if the equation says z = f(x, y), else `surface`. In the plane always `curve`. */
  readonly form: "curve" | "height" | "surface";
  readonly text: string;
  readonly latex: string;
  readonly tree: FormulaNode;
  /** Left side minus right side, the function whose zeros are drawn. */
  readonly difference: FormulaNode;
  /** The letters other than the coordinates. */
  readonly parameters: readonly string[];
  /** The same letters as they are printed. */
  readonly letters: readonly FormulaNode[];
  /** Functions of the system library that the plot uses. */
  readonly library: readonly LibraryFunction[];
  readonly warnings: readonly { readonly position: number; readonly message: string }[];
  /** The letters by which the function of the equation can be derived: one for y = f(x), two for z = f(x, y), or none. */
  readonly slopes: readonly string[];
  readonly rewrites: readonly { readonly function: string; readonly formula: string; readonly domain: string }[];
}

export interface Proposal {
  readonly text: string;
  readonly note: string;
  readonly tree: FormulaNode;
}

/** Why an equation cannot be read. */
export interface Problem {
  readonly ok: false;
  readonly kind: ErrorKind;
  readonly position: number | null;
  /** Place of a bracket that is not closed. */
  readonly opening: number | null;
  readonly message: string;
  readonly advice: string;
  readonly proposals: readonly Proposal[];
}

export type Reading = Formula | Problem;

export interface View {
  readonly xMin: number;
  readonly xMax: number;
  readonly yMin: number;
  readonly yMax: number;
}

export type Method = "interval" | "affine";

export interface PlotRequest {
  readonly equation: string;
  /** Values of the letters other than x and y. */
  readonly parameters?: Readonly<Record<string, number>>;
  readonly view: View;
  /** The finest cells form a grid of 2^depth by 2^depth. */
  readonly depth: number;
  /** `interval` if it is missing. */
  readonly method?: Method;
  /** Also return the empty tiles. */
  readonly tiles?: boolean;
  /** Also compute the fingerprint of all cells. For tests and the device check. */
  readonly fingerprint?: boolean;
  /** The equation is one of space, and its section with this plane is plotted. */
  readonly section?: SectionPlane;
}

/** A plane in space: the point (x, y) of the plot is `origin + x u + y v`. */
export interface SectionPlane {
  readonly origin: Triple;
  readonly u: Triple;
  readonly v: Triple;
}
export type Triple = readonly [number, number, number];

/**
 * What a result may claim.
 * - Enclosed: the true curve lies inside the marked cells.
 * - Measured: an error was measured.
 * - Preview: only sampled, or out of date.
 */
export type Evidence = "Enclosed" | "Measured" | "Preview";

/** Facts that belong to every result, whatever was computed. */
export interface Provenance {
  readonly evidence: Evidence;
  readonly method: string;
  readonly engineVersion: string;
  readonly place: string;
  /** Time inside the engine, without transport and drawing. */
  readonly engineMilliseconds: number;
}

/** A field of the grid of 2^level by 2^level, counted from the left and from below. */
export interface Tile {
  readonly level: number;
  readonly column: number;
  readonly row: number;
}

export interface PlotResult extends Provenance {
  readonly evidence: "Enclosed";
  /** The request that was answered. */
  readonly settings: PlotRequest;
  /** Column (from the left) and row (from below) of every marked cell, alternating. */
  readonly cells: Uint16Array;
  readonly markedCells: number;
  /**
   * Column, row and label of every empty tile: the level, plus 256 for a positive sign and 512 if the
   * formula has no value there. `signOf` reads it. Empty if not requested.
   */
  readonly tiles: Uint16Array;
  /** All tiles without a point of the curve. */
  readonly excludedTiles: number;
  /** Those of them on which the formula has no value. */
  readonly undefinedTiles: number;
  /** Marked cells in which a pole or the border of the domain may lie. They are the last ones in `cells`. */
  readonly uncertainCells: number;
  readonly evaluations: number;
  /** Additional evaluations of the affine method. */
  readonly affineEvaluations: number;
  /** Share of the area of the view that is marked, between 0 and 1. */
  readonly markedShare: number;
  /** The enclosure also rests on the sampled error bound of sin, cos, exp and ln. */
  readonly usesLibraryFunctions: boolean;
  /** 16 hexadecimal digits, or null if it was not requested. */
  readonly fingerprint: string | null;
}

/** Sign of left minus right side on a tile, from its label: 1, -1, or 0 if there is no value. */
export const signOf = (label: number): 1 | 0 | -1 => (label & 512 ? 0 : label & 256 ? 1 : -1);

export interface TileBounds {
  readonly view: View;
  /** Left minus right side lies between these numbers on the tile. Both are NaN if it has no value there. */
  readonly low: number;
  readonly high: number;
}

/** Signs at sampled points. It states nothing about the curve between them. */
export interface SignTest extends Provenance {
  readonly evidence: "Preview";
  readonly settings: PlotRequest;
  readonly cellsPerSide: number;
  readonly points: number;
  readonly undefinedPoints: number;
  /** Column and row of every cell whose corners have both signs, alternating. */
  readonly changes: Uint16Array;
}

export interface Box extends View {
  readonly zMin: number;
  readonly zMax: number;
}

export interface SurfaceRequest {
  /** F(x, y, z) = 0 in any form, or z = f(x, y). */
  readonly equation: string;
  /** Values of the letters other than x, y and z. */
  readonly parameters?: Readonly<Record<string, number>>;
  readonly box: Box;
  /** Cells of the grid along x, y and z. The third number is not used for z = f(x, y), but must be at least 2. */
  readonly cells: readonly [number, number, number];
  /**
   * Also measure how far the triangles lie from the formula, and look for cells in which a part may have been missed. It
   * takes longer than the surface.
   */
  readonly measure?: boolean;
  /** Memory that the engine may take. 1024 if it is missing. */
  readonly megabytes?: number;
}

/** What is known about a mesh of triangles. */
export interface SurfaceFacts {
  readonly edges: number;
  /** Connected parts. */
  readonly components: number;
  readonly eulerCharacteristic: number;
  /** Closed, consistently oriented and without triangles of area 0. */
  readonly closed: boolean;
  /** Handles of a closed surface, added over its parts: 1 for a torus. `null` for an open one. */
  readonly holes: number | null;
  /** Edges at which the mesh ends, and those of them inside the box. */
  readonly borderEdges: number;
  readonly innerBorderEdges: number;
  readonly nonManifoldEdges: number;
  readonly misorientedEdges: number;
  readonly degenerateTriangles: number;
  /** Points of the grid, and those at which the formula has no value. */
  readonly samples: number;
  readonly undefinedSamples: number;
  /** Tetrahedra of the grid that were left out for that reason, or triangles that were left out or end early. */
  readonly undefinedParts: number;
  /** Triangles that were left out because the formula jumps there, as at a pole. */
  readonly jumpTriangles: number;
  /** Test points on the triangles, and those for which no nearby zero was found. Both 0 if nothing was measured. */
  readonly testPoints: number;
  readonly unresolvedPoints: number;
  /** Test points without a value, on triangles at the curved edge of the domain of z = f(x, y). */
  readonly pointsBeyondEdge: number;
  /**
   * Cells away from all triangles from which interval arithmetic cannot exclude the equation: parts of any size may be
   * missing there. 0 if it excludes all of them. `null` if nobody looked, and for z = f(x, y).
   */
  readonly missedCells: number | null;
  /** Over the other test points: distance to the equation, or difference in height. `null` if nothing was measured. */
  readonly largestDeviation: number | null;
  readonly area: number;
  /** Negative if the function is positive inside. `null` for an open surface. */
  readonly volume: number | null;
  /** Smallest box around the mesh, or `null` if there is none. */
  readonly bounds: Box | null;
  /** 16 hexadecimal digits over vertices, normals and triangles, to compare systems. */
  readonly fingerprint: string;
}

/**
 * A surface as triangles. It comes from samples on a grid, and parts can be missing; `notes` says so in plain words. It is
 * therefore never "Enclosed".
 */
export interface SurfaceResult extends Provenance {
  readonly evidence: "Measured" | "Preview";
  readonly settings: SurfaceRequest;
  readonly form: "height" | "surface";
  /** Three numbers per vertex, as shares of the box: 0 at its lower, 1 at its upper end. */
  readonly positions: Float32Array;
  /** Three numbers per vertex, length 1, in the coordinates of the equation, towards larger values of left minus right side. */
  readonly normals: Float32Array;
  /** Three vertices per triangle, counter-clockwise seen from the tip of the normal. */
  readonly triangles: Uint32Array;
  readonly facts: SurfaceFacts;
  readonly usesLibraryFunctions: boolean;
  /** Sentences to show beside the picture. */
  readonly notes: readonly string[];
}

/** All points x with x · normal = offset. */
export interface Plane {
  readonly normal: Triple;
  readonly offset: number;
}

/** Section of a mesh. The exact curve of a section comes from `plot`. */
export interface CutResult extends Provenance {
  readonly evidence: "Preview";
  readonly settings: SurfaceRequest;
  readonly plane: Plane;
  /**
   * Start and end of every segment, six numbers, as shares of the box. Seen from the tip of the normal, the side where the
   * function is smaller lies on the left.
   */
  readonly segments: Float32Array;
  /** Triangles that lie in the plane. They give no segment. */
  readonly coplanarTriangles: number;
  readonly length: number;
  /** Area inside, if the surface is closed. */
  readonly area: number | null;
}

/** The last three exist in four dimensions only and are named by the number of their cells. */
export const polytopeKinds = { simplex: 0, cube: 1, cross: 2, "24-cell": 24, "120-cell": 120, "600-cell": 600 } as const;
export type PolytopeKind = keyof typeof polytopeKinds;

export interface Turn {
  /** Axes, counted from 0: the first turns towards the second. */
  readonly from: number;
  readonly to: number;
  /** In radians. */
  readonly angle: number;
}

export interface PolytopeRequest {
  readonly kind: PolytopeKind;
  readonly dimension: number;
  /** Distance of the corners from the centre. */
  readonly circumradius: number;
  /** One after the other. */
  readonly turns?: readonly Turn[];
  /** Distance of the eye on the fourth axis and every further one, or 0 to drop these coordinates. */
  readonly eye?: number;
  /** Position of a slice along the last axis, then of a slice of this slice along its last axis, and so on. */
  readonly slices?: readonly number[];
  /** Also return the 2-faces of the body. Those of the slice are always there. */
  readonly polygons?: boolean;
  readonly megabytes?: number;
}

export interface DrawnPolytope {
  /** -1 if it is empty. */
  readonly dimension: number;
  /** Numbers of the faces of dimension 0, 1 and so on: corners, edges, faces, cells. */
  readonly counts: readonly number[];
  /** Three numbers per corner, projected if there are more dimensions. */
  readonly positions: Float32Array;
  /** Two corners per edge. */
  readonly edges: Uint32Array;
  /** Number of corners of every 2-face, and the corners one face after the other, for a solid counter-clockwise from outside. */
  readonly polygonLengths: Uint32Array;
  readonly polygonCorners: Uint32Array;
}

export interface PolytopeResult extends Provenance {
  readonly evidence: "Measured";
  readonly settings: PolytopeRequest;
  readonly body: DrawnPolytope;
  /** The last coordinate of every corner of the body, which the projection hides. */
  readonly last: Float32Array;
  /** Largest error of the distance of a corner from the centre, as a share of it. */
  readonly largestError: number;
  readonly slice: DrawnPolytope | null;
  /** Why there is no slice although one was asked for. */
  readonly sliceRefused: string | null;
  /** Surface and volume of the slice, if it is a solid in three dimensions. */
  readonly sliceArea: number | null;
  readonly sliceVolume: number | null;
}

/** In the order of `ErrorKind` in bridge/src/lib.rs. */
export const errorKinds = [
  "none",
  "empty",
  "too-long",
  "syntax",
  "expression",
  "too-large",
  "parameter",
  "view",
  "depth",
  "internal",
  "memory",
  "shape",
  "position",
  "data",
  "system",
  "start",
  "run",
  "saved",
] as const;
export type ErrorKind = Exclude<(typeof errorKinds)[number], "none">;

/** A part of the engine is loaded when it is first needed, and that needs the place from which the page came. It can be tried again. */
export const NOT_LOADED = "The engine could not be loaded. Is there a connection?";

export class PlotError extends Error {
  readonly kind: ErrorKind;
  /** Place in the equation, counted from 0 in UTF-16 units, or null. For `data` the row, counted from 0. */
  readonly position: number | null;
  /** For `memory`: how many megabytes are needed, if a higher limit would help. */
  readonly megabytes: number | null;
  /** Line of a system, counted from 0, or null. */
  readonly line: number | null;

  constructor(kind: ErrorKind, message: string, position: number | null = null, megabytes: number | null = null, line: number | null = null) {
    super(message);
    this.name = "PlotError";
    this.kind = kind;
    this.position = position;
    this.megabytes = megabytes;
    this.line = line;
  }
}
