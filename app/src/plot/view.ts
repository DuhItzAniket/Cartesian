import type { View } from "../engine/types.ts";

/** What the canvas shows: a centre and the length of one pixel, equal on both axes. */
export interface Camera {
  readonly x: number;
  readonly y: number;
  readonly unitsPerPixel: number;
}

export interface Size {
  readonly width: number;
  readonly height: number;
}

const NARROWEST = 1e-9;
const WIDEST = 1e9;

/** The view of a new project: x from -5 to 5 on a wide plot, from -4.2 to 4.2 on a phone. */
export function firstCamera({ width, height }: Size): Camera {
  const reach = width >= 500 ? 5 : 4.2;
  return { x: 0, y: 0, unitsPerPixel: (2 * reach) / Math.min(width, 1.25 * height) };
}

/** The camera that shows the whole rectangle, with a margin as a share of it. */
export function cameraOn(view: View, size: Size, margin = 0): Camera {
  const units = Math.max((view.xMax - view.xMin) / size.width, (view.yMax - view.yMin) / size.height) * (1 + 2 * margin);
  return {
    x: (view.xMin + view.xMax) / 2,
    y: (view.yMin + view.yMax) / 2,
    unitsPerPixel: Math.min(WIDEST / size.width, Math.max(NARROWEST / size.width, units)),
  };
}

export function viewOf(camera: Camera, size: Size): View {
  const halfWidth = (size.width / 2) * camera.unitsPerPixel;
  const halfHeight = (size.height / 2) * camera.unitsPerPixel;
  return {
    xMin: camera.x - halfWidth,
    xMax: camera.x + halfWidth,
    yMin: camera.y - halfHeight,
    yMax: camera.y + halfHeight,
  };
}

export function sameView(a: View, b: View): boolean {
  return a.xMin === b.xMin && a.xMax === b.xMax && a.yMin === b.yMin && a.yMax === b.yMax;
}

/** Both ends of a range with as many digits as its width needs. */
export function endsOf(lo: number, hi: number): [string, string] {
  const decimals = Math.min(20, Math.max(0, 2 - Math.floor(Math.log10(hi - lo))));
  const text = (v: number) => String(Number(v.toFixed(decimals)) + 0).replaceAll("-", "\u2212");
  return [text(lo), text(hi)];
}

/** The view in words. */
export function rangeText({ xMin, xMax, yMin, yMax }: View): string {
  const [x, y] = [endsOf(xMin, xMax), endsOf(yMin, yMax)];
  return `x from ${x[0]} to ${x[1]}, y from ${y[0]} to ${y[1]}`;
}

/** Moves the picture by a distance in pixels. */
export function pan(camera: Camera, dx: number, dy: number): Camera {
  return { ...camera, x: camera.x - dx * camera.unitsPerPixel, y: camera.y + dy * camera.unitsPerPixel };
}

/** Enlarges by `factor` and keeps the point under the pixel (`px`, `py`) where it is. */
export function zoom(camera: Camera, size: Size, factor: number, px = size.width / 2, py = size.height / 2): Camera {
  const wanted = camera.unitsPerPixel / factor;
  const units = Math.min(WIDEST / size.width, Math.max(NARROWEST / size.width, wanted));
  const change = camera.unitsPerPixel - units;
  return {
    x: camera.x + (px - size.width / 2) * change,
    y: camera.y - (py - size.height / 2) * change,
    unitsPerPixel: units,
  };
}

/** Distance of grid lines: 1, 2 or 5 times a power of ten, at least `minimum` pixels apart. */
export function gridStep(unitsPerPixel: number, minimum: number): number {
  const least = unitsPerPixel * minimum;
  const power = 10 ** Math.floor(Math.log10(least));
  return ([1, 2, 5].find((m) => m * power >= least) ?? 10) * power;
}

/** The multiples of `step` from `from` to `to`. */
export function gridLines(from: number, to: number, step: number): number[] {
  const lines: number[] = [];
  const first = Math.ceil(from / step);
  for (let k = first; k * step <= to && lines.length < 1000; k++) lines.push(k * step);
  return lines;
}

export function label(value: number, step: number): string {
  if (Math.abs(value) < step / 2) return "0";
  if (Math.abs(value) >= 1e6 || step < 1e-5) {
    const digits = Math.max(0, Math.floor(Math.log10(Math.abs(value))) - Math.floor(Math.log10(step)));
    return value.toExponential(Math.min(digits, 15)).replaceAll("-", "\u2212").replace("e+", "e");
  }
  const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
  return value.toFixed(decimals).replace("-", "\u2212");
}
