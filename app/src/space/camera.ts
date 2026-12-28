// From places in space to places on the screen. The z axis always points up in the picture, so that dragging back leads
// back and no order of turns can tilt the view.
import type { Box, Triple } from "../engine/types.ts";
import type { Size } from "../plot/view.ts";
import { LEAST_ZOOM, MOST_ZOOM, standardView, wrapped, type SpaceCamera } from "../project/space.ts";

/** Distance of the eye in the perspective view, in units of half the diagonal of the box. */
const EYE = 3.4;

export const dot = (a: Triple, b: Triple) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const cross = (a: Triple, b: Triple): Triple => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
export function unit(a: Triple): Triple {
  const length = Math.hypot(...a) || 1;
  return [a[0] / length, a[1] / length, a[2] / length];
}

export const lowOf = (b: Box): Triple => [b.xMin, b.yMin, b.zMin];
export const highOf = (b: Box): Triple => [b.xMax, b.yMax, b.zMax];

/** For what the scale is chosen: so that every standard view shows the whole box, or for the present view alone. */
export type Fit = "every view" | "this view";

/** Room around the box for numbers and buttons, in pixels: top, right, bottom, left. */
export type Room = readonly [number, number, number, number];

/** Place on the screen in units of the page, and the depth: smaller is nearer to the eye. */
export type Seen = readonly [x: number, y: number, depth: number];

export class Lens {
  readonly size: Size;
  readonly box: Box;
  /** Unit vectors in stretched space: to the right and up in the picture, and towards the eye. */
  readonly right: Triple;
  readonly up: Triple;
  readonly eye: Triple;
  /** Stretching of the axes; half the diagonal of the box has the length 1 after it. */
  readonly stretch: Triple;
  readonly #centre: Triple;
  readonly #distance: number;
  /** Pixels per unit of stretched space at the centre of the box, and the place of the centre. */
  readonly scale: number;
  readonly #x: number;
  readonly #y: number;
  /** The same picture with another camera. */
  readonly with: (camera: SpaceCamera) => Lens;

  constructor(camera: SpaceCamera, size: Size, box: Box, fitted: boolean, room: Room, fit: Fit = "every view") {
    this.size = size;
    this.box = box;
    this.with = (other) => new Lens(other, size, box, fitted, room, fit);
    const [low, high] = [lowOf(box), highOf(box)];
    this.#centre = [0, 1, 2].map((d) => low[d] / 2 + high[d] / 2) as unknown as Triple;
    const sides = [0, 1, 2].map((d) => high[d] - low[d]);
    const drawn = fitted ? [1, 1, 1] : sides;
    const half = Math.hypot(...drawn) / 2;
    this.stretch = [0, 1, 2].map((d) => drawn[d] / sides[d] / half) as unknown as Triple;
    this.#distance = camera.perspective ? EYE : Infinity;

    const corners = cornersOf(box);
    /** Left, right, lower and upper end of the box in this view. */
    const ends = (direction: number, elevation: number) => {
      const seen = directions(direction, elevation);
      const places = corners.map((p) => this.#raw(p, seen));
      const [xs, ys] = [places.map((c) => c[0]), places.map((c) => c[1])];
      return [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)] as const;
    };
    const inner = { width: Math.max(20, size.width - room[1] - room[3]), height: Math.max(20, size.height - room[0] - room[2]) };
    let [x, y] = [room[3] + inner.width / 2, room[0] + inner.height / 2];
    let whole = Infinity;
    if (fit === "every view") {
      // The scale is the same for every direction, so that the picture keeps its size while it turns, and the middle of the
      // box stays in the middle.
      for (const [direction, elevation] of [[standardView.direction, standardView.elevation], [90, 0], [0, 0], [0, 90]]) {
        const [left, right, low2, high2] = ends(direction, elevation);
        whole = Math.min(whole, inner.width / 2 / Math.max(-left, right), inner.height / 2 / Math.max(-low2, high2));
      }
    } else {
      const [left, right, low2, high2] = ends(camera.direction, camera.elevation);
      whole = Math.min(inner.width / (right - left), inner.height / (high2 - low2));
      x -= (whole * (left + right)) / 2;
      y += (whole * (low2 + high2)) / 2;
    }
    const shorter = Math.min(size.width, size.height);
    this.scale = whole * camera.zoom;
    this.#x = size.width / 2 + camera.zoom * (x - size.width / 2) + camera.right * shorter;
    this.#y = size.height / 2 + camera.zoom * (y - size.height / 2) + camera.down * shorter;
    [this.right, this.up, this.eye] = directions(camera.direction, camera.elevation);
  }

  #raw(p: Triple, [right, up, eye]: readonly [Triple, Triple, Triple] = [this.right, this.up, this.eye]): Triple {
    const w = [0, 1, 2].map((d) => (p[d] - this.#centre[d]) * this.stretch[d]) as unknown as Triple;
    const towards = dot(w, eye);
    const near = 1 / (1 - towards / this.#distance);
    return [dot(w, right) * near, dot(w, up) * near, -0.5 * towards * near];
  }

  /** Place of a point given in the coordinates of the equation. */
  see(p: Triple): Seen {
    const [x, y, depth] = this.#raw(p);
    return [this.#x + this.scale * x, this.#y - this.scale * y, depth];
  }

  /** Pixels per unit of stretched space at the depth of this point. */
  scaleAt(p: Triple): number {
    const w = [0, 1, 2].map((d) => (p[d] - this.#centre[d]) * this.stretch[d]) as unknown as Triple;
    return this.scale / (1 - dot(w, this.eye) / this.#distance);
  }

  /**
   * The same as a matrix for the graphics card, by columns, from shares of a box to clip coordinates. The test compares
   * it with `see`.
   */
  matrix(box = this.box): Float32Array {
    const [low, high] = [lowOf(box), highOf(box)];
    const row = (direction: Triple, factor: number, more: number) => {
      const slope = [0, 1, 2].map((d) => direction[d] * this.stretch[d] * (high[d] - low[d]) * factor);
      const start = [0, 1, 2].reduce((sum, d) => sum + direction[d] * this.stretch[d] * (low[d] - this.#centre[d]) * factor, more);
      return [...slope, start];
    };
    const w = row(this.eye, -1 / this.#distance, 1);
    const { width, height } = this.size;
    const x = row(this.right, (2 * this.scale) / width, 0).map((v, i) => v + ((2 * this.#x) / width - 1) * w[i]);
    const y = row(this.up, (2 * this.scale) / height, 0).map((v, i) => v + (1 - (2 * this.#y) / height) * w[i]);
    const z = row(this.eye, -0.5, 0);
    return Float32Array.from([0, 1, 2, 3].flatMap((column) => [x[column], y[column], z[column], w[column]]));
  }

  /** Towards the lamp, above the left shoulder of the viewer, in stretched space. */
  get lamp(): Triple {
    return unit([0, 1, 2].map((d) => -0.45 * this.right[d] + 0.62 * this.up[d] + 0.72 * this.eye[d]) as unknown as Triple);
  }

  /** Direction of a normal of a surface in stretched space. */
  normal = (n: Triple): Triple => unit([n[0] / this.stretch[0], n[1] / this.stretch[1], n[2] / this.stretch[2]]);
}

function directions(direction: number, elevation: number): [Triple, Triple, Triple] {
  // Exact at the right angles, so that faces seen from the side are lines.
  const [ca, sa, ce, se] = [cosine(direction), cosine(direction - 90), cosine(elevation), cosine(elevation - 90)];
  return [[ca, sa, 0], [-se * sa, se * ca, ce], [ce * sa, -ce * ca, se]];
}

function cosine(degrees: number): number {
  const turn = ((degrees % 360) + 360) % 360;
  if (turn % 90 === 0) return [1, 0, -1, 0][turn / 90];
  return Math.cos((turn * Math.PI) / 180);
}

export function cornersOf({ xMin, xMax, yMin, yMax, zMin, zMax }: Box): Triple[] {
  return [0, 1, 2, 3, 4, 5, 6, 7].map((i): Triple => [i & 1 ? xMax : xMin, i & 2 ? yMax : yMin, i & 4 ? zMax : zMin]);
}

// Movements ------------------------------------------------------------------------------------------

/** Turns by a way of the pointer: the near side follows it. */
export function orbit(camera: SpaceCamera, dx: number, dy: number): SpaceCamera {
  const round = (angle: number) => Number(angle.toFixed(2));
  return tilted(camera, round(camera.direction - 0.4 * dx), round(camera.elevation + 0.4 * dy));
}

/** Shifts the picture so that this point of space is seen at this place. The box and the window are those of `lens`. */
export function holding(camera: SpaceCamera, lens: Lens, p: Triple, [x, y]: readonly [number, number]): SpaceCamera {
  const [px, py] = lens.with(camera).see(p);
  return shifted(camera, lens.size, x - px, y - py);
}

export const sameCamera = (a: SpaceCamera, b: SpaceCamera) => (Object.keys(a) as (keyof SpaceCamera)[]).every((k) => a[k] === b[k]);

/** Between two views, on the shorter way round. The kind of projection has nothing between. */
export function between(from: SpaceCamera, to: SpaceCamera, share: number): SpaceCamera {
  const mix = (a: number, b: number) => a + share * (b - a);
  return {
    ...to,
    direction: wrapped(from.direction + share * wrapped(to.direction - from.direction)),
    elevation: mix(from.elevation, to.elevation),
    zoom: from.zoom * (to.zoom / from.zoom) ** share,
    right: mix(from.right, to.right),
    down: mix(from.down, to.down),
  };
}

export function tilted(camera: SpaceCamera, direction: number, elevation: number): SpaceCamera {
  return { ...camera, direction: wrapped(direction), elevation: Number(Math.min(90, Math.max(-90, elevation)).toFixed(6)) };
}

const shorterSide = ({ width, height }: Size) => Math.min(width, height);

export function shifted(camera: SpaceCamera, size: Size, dx: number, dy: number): SpaceCamera {
  const side = shorterSide(size);
  const far = 3 * Math.max(1, camera.zoom);
  const within = (v: number) => Math.min(far, Math.max(-far, v));
  return { ...camera, right: within(camera.right + dx / side), down: within(camera.down + dy / side) };
}

/** Enlarges the picture and keeps what is under the pixel (`px`, `py`) where it is. */
export function closer(camera: SpaceCamera, size: Size, factor: number, px = size.width / 2, py = size.height / 2): SpaceCamera {
  const zoom = Math.min(MOST_ZOOM, Math.max(LEAST_ZOOM, camera.zoom * factor));
  const by = zoom / camera.zoom;
  const side = shorterSide(size);
  const [x, y] = [(px - size.width / 2) / side, (py - size.height / 2) / side];
  return { ...camera, zoom, right: x - by * (x - camera.right), down: y - by * (y - camera.down) };
}

/** Shows a rectangle of the picture as large as it fits. */
export function onto(camera: SpaceCamera, size: Size, from: readonly [number, number], to: readonly [number, number]): SpaceCamera {
  const factor = Math.min(size.width / Math.abs(to[0] - from[0]), size.height / Math.abs(to[1] - from[1]));
  const middle = [(from[0] + to[0]) / 2, (from[1] + to[1]) / 2];
  return closer(shifted(camera, size, size.width / 2 - middle[0], size.height / 2 - middle[1]), size, factor);
}

export type Look = "x" | "y" | "z" | "standard";
const looks: Record<Look, readonly [number, number]> = { x: [90, 0], y: [0, 0], z: [0, 90], standard: [standardView.direction, standardView.elevation] };

/** Looks along an axis; from there once more: from behind. */
export function lookAlong(camera: SpaceCamera, axis: Look, turnRound = true): SpaceCamera {
  let [direction, elevation] = looks[axis];
  if (turnRound && axis !== "standard" && camera.direction === direction && camera.elevation === elevation) {
    if (axis === "z") elevation = -90;
    else direction -= 180;
  }
  return tilted(camera, direction, elevation);
}

/** The standard view that the camera has, or null. */
export function lookOf({ direction, elevation }: SpaceCamera): Look | null {
  if (Math.abs(elevation) === 90 && direction === 0) return "z";
  if (elevation === 0 && Math.abs(direction) === 90) return "x";
  if (elevation === 0 && (direction === 0 || direction === 180)) return "y";
  return direction === standardView.direction && elevation === standardView.elevation ? "standard" : null;
}

/** The largest length of 1, 2 or 5 times a power of ten that is not longer than this. */
export function roundBelow(length: number): number {
  const power = 10 ** Math.floor(Math.log10(length));
  return Number(([5, 2, 1].find((m) => m * power <= length)! * power).toPrecision(3));
}

/** 1, 2 or 5 times a power of ten that divides a length into about so many parts, or fewer. */
export function stepFor(length: number, parts: number): number {
  const raw = length / parts;
  const power = 10 ** Math.floor(Math.log10(raw));
  return Number((([1, 2, 5].find((m) => m * power >= raw * 0.999) ?? 10) * power).toPrecision(3));
}
