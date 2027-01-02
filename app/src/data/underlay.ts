// The points of the data in the plane, below the curves, so that somebody who moves the sliders of a law sees what it is for.
import type { Underlay } from "../plot/draw.ts";
import { drawPoints } from "./paint.ts";
import { markSvg } from "./figure.ts";
import type { Data } from "./data.ts";
import { MOST_KEEPING_AWAY, pointsOf } from "./marks.ts";

/** Distance that the numbers of the axes keep from a point. */
const BESIDE = 7;

export function pointsBelow({ columns }: Data, fontSize: number): Underlay {
  const all = (view: Parameters<Underlay["places"]>[0], size: Parameters<Underlay["places"]>[1]) => ({ size, view, columns, fontSize, suspect: null, picked: null });
  return {
    draw: (g, view, size, ratio, colours) => drawPoints(g, all(view, size), colours, ratio),
    svg: (view, size, colours) => pointsOf(all(view, size)).marks.map((m) => markSvg(m, colours)),
    places(view, size) {
      const { points } = pointsOf(all(view, size));
      return points.length > MOST_KEEPING_AWAY ? [] : points.map(({ x, y }) => ({ left: x - BESIDE, top: y - BESIDE, width: 2 * BESIDE, height: 2 * BESIDE }));
    },
  };
}
