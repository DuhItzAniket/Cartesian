/**
 * The only way from the page to an engine. Two implementations exist: WebAssembly in a worker
 * (`wasm-engine.ts`, web version) and a native command (`native-engine.ts`, application). A server
 * can become a third one without a change of the page.
 */
export interface Engine {
  /** Where and how the engine runs, for display beside a result. */
  readonly place: string;
  /**
   * Plots an equation. Rejects with a `PlotError` if the request is refused, and with the reason
   * of the signal if it is aborted; an aborted request never resolves.
   */
  plot(request: PlotRequest, signal?: AbortSignal): Promise<PlotResult>;
  dispose(): void;
}

export interface View {
  readonly xMin: number;
  readonly xMax: number;
  readonly yMin: number;
  readonly yMax: number;
}

export interface PlotRequest {
  readonly equation: string;
  readonly view: View;
  /** The finest cells form a grid of 2^depth by 2^depth. */
  readonly depth: number;
  /** Also compute the fingerprint of all cells. For tests and the device check. */
  readonly fingerprint?: boolean;
}

/**
 * What a result may claim.
 * - Enclosed: the true curve lies inside the marked cells.
 * - Measured: an error was measured.
 * - Preview: only sampled.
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

export interface PlotResult extends Provenance {
  readonly evidence: "Enclosed";
  /** The request that was answered. */
  readonly settings: PlotRequest;
  /** Column (from the left) and row (from below) of every marked cell, alternating. */
  readonly cells: Uint16Array;
  readonly markedCells: number;
  readonly excludedTiles: number;
  readonly evaluations: number;
  /** Share of the area of the view that is marked, between 0 and 1. */
  readonly markedShare: number;
  /** The enclosure also rests on the sampled error bound of sin, cos, exp and ln. */
  readonly usesLibraryFunctions: boolean;
  /** 16 hexadecimal digits, or null if it was not requested. */
  readonly fingerprint: string | null;
}

export const errorKinds = [
  "none",
  "empty",
  "too-long",
  "too-deeply-nested",
  "syntax",
  "unknown-name",
  "too-large",
  "view",
  "depth",
  "internal",
] as const;
export type ErrorKind = Exclude<(typeof errorKinds)[number], "none">;

export class PlotError extends Error {
  readonly kind: ErrorKind;
  /** Place in the equation, counted from 0 in UTF-16 units, or null. */
  readonly position: number | null;

  constructor(kind: ErrorKind, message: string, position: number | null = null) {
    super(message);
    this.name = "PlotError";
    this.kind = kind;
    this.position = position;
  }
}
