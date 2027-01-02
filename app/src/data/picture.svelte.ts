import type { Law, PlotResult, View } from "../engine/types.ts";
import type { Claim } from "../claims.ts";
import type { Size } from "../plot/view.ts";
import { number } from "../space/words.ts";
import type { Data } from "./data.ts";

/** What the picture of the data shows apart from the project. */
export class PictureState {
  /** A rectangle is being drawn that will fill the picture. */
  zooming = $state(false);
  /** The point whose numbers stand in the line. */
  picked = $state<number | null>(null);
  /** The strip with the deviations is shown. */
  residuals = $state(true);
  /** The view is so narrow that the engine cannot plot the curve in it. */
  undrawn = $state(false);
  /** What is on the screen, for the commands and for figures. */
  seen = $state.raw<{ readonly size: Size; readonly view: View; readonly curve: PlotResult | null } | null>(null);
}

/** The numbers of a point in place of the evidence. They are data, so no word of evidence stands here. */
export function pointClaim({ columns: [x, y, sigma] }: Data, index: number, law: Law | null): Claim {
  return {
    sign: null,
    subject: null,
    word: `Point ${index + 1}`,
    rest: [
      `x ${number(x[index])}`,
      `y ${number(y[index])}`,
      ...(sigma ? [`\u03c3 ${number(sigma[index])}`] : []),
      ...(law ? [`${sigma ? "(y \u2212 f)/\u03c3" : "y \u2212 f"} ${number(law.residuals[index], 3)}`] : []),
    ],
    sentences: [],
    action: { kind: "end", label: "Close" },
  };
}
