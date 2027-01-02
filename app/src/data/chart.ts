// What the picture of the data shows at this moment, for the screen and for figures.
import { settings } from "../appearance/settings.svelte.ts";
import type { PlotResult, View } from "../engine/types.ts";
import type { Size } from "../plot/view.ts";
import { newEquation } from "../project/project.ts";
import type { Session } from "../session.svelte.ts";
import { extentOf } from "./data.ts";
import type { Chart } from "./marks.ts";

interface Seen {
  readonly size: Size;
  readonly view: View;
  readonly strip: number;
  /** The curve of the chosen law, or null while there is none. */
  readonly curve: PlotResult | null;
  readonly fontSize: number;
}

/** Of the screen only. */
type Live = Pick<Chart, "live" | "covered" | "finer">;

export function chartOf({ project, laws }: Session, { size, view, strip, curve, fontSize }: Seen, live: Live = {}): Chart {
  const { data } = project;
  const { law, state, picture } = laws;
  const ends = data && extentOf(data);
  return {
    ...live,
    size,
    view,
    strip,
    columns: data?.columns ?? [],
    names: [data?.labels[0] ?? "", data?.labels[1] ?? ""],
    residuals: law?.residuals ?? null,
    suspect: state.kind === "found" ? (state.result.suspect?.index ?? null) : null,
    picked: picture.picked,
    grid: project.grid,
    numbers: true,
    fontSize,
    curve: curve && ends && {
      result: curve,
      // The colour that the law will have as an equation of the plane.
      colour: newEquation("", project.equations).colour,
      width: settings.choices.curveWidth,
      former: laws.closest,
      from: ends.xMin,
      to: ends.xMax,
    },
  };
}
