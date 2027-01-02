// What stands in the line below the picture, for the plane and for space. The views of runs and data make the same
// object themselves (src/views.ts).
import { lightClaim, moveClaim, planeClaim, sectionClaim, spaceClaim, tileClaim, traceClaim, zoomClaim, type Action, type Claim } from "./claims.ts";
import { outward } from "./plot/words.ts";
import type { Equation } from "./project/project.ts";
import type { Session } from "./session.svelte.ts";
import { normalCells } from "./space/heights.ts";
import { axisOf } from "./space/section.ts";

/** Something that takes a noticeable time. */
export interface Work {
  /** For screen readers and tooltips, such as "Plotting". */
  readonly name: string;
  /** From 0 to 1, or null if nobody knows. */
  readonly share: number | null;
  /** Without it there is no button. */
  stop?(): void;
}

export interface LineContent {
  /** Null while nothing may be stated. */
  readonly claim: Claim | null;
  /** What the claim is about, in front of it for screen readers: "Equation 1". Empty for a run and laws. */
  readonly about: string;
  readonly work: Work | null;
  /** Another claim follows soon, as while a run is computed. The line keeps its number of rows until then. */
  readonly passing?: boolean;
  /** The button of the claim was pressed. */
  act?(action: Action): void;
}

/** A new line counts as soon as it is open: on a phone it stands right below the claim, which must not seem to be about it. */
const isMany = (session: Session) => session.lines.length > 1;
export const nameOf = (session: Session, e: Equation) => `${e.shape ? "Shape" : session.inSpace ? "Surface" : "Equation"} ${session.numberOf(e.id)}`;

/** What may be said about an entry of the list, or null. */
export function claimOf(session: Session, e: Equation): Claim | null {
  // While somebody types, a text is no fault yet, and the words would come and go with every letter. That a slow plot is being
  // computed has no words.
  const state = session.told.get(e.id);
  if (!state || (session.typing === e.id && state.kind !== "plotting")) return null;
  const n = session.numberOf(e.id);
  const about = { subject: isMany(session) ? { number: n, colour: e.colour } : null, n, late: session.isLate(e.id), stopped: session.isStopped(e.id) };
  if (session.inSpace) {
    if (session.space.moving && (state.kind === "surface" || state.kind === "plotting")) return null;
    if (session.lightPicture && state.kind === "surface") return { ...lightClaim, subject: about.subject };
    const form = state.kind === "surface" ? state.result.form : "formula" in state ? (state.formula?.form ?? "surface") : "surface";
    return spaceClaim(state, { ...about, cells: e.look.cells ?? normalCells(form) });
  }
  const { tiles, ends } = session;
  const shown = tiles && { number: tiles.number, others: session.curves.length > 1 };
  return planeClaim(state, { ...about, changing: session.changing !== null, tiles: shown, view: session.unscaled ? ends : null });
}

/** What may be said about the curves of the section, or null if it cuts nothing. */
export function claimOfSection(session: Session): Claim | null {
  const { section } = session.project.space;
  if (session.space.moving) return null;
  if (session.lightPicture) return lightClaim;
  const cut = session.entries.flatMap((e) => {
    const state = session.told.get(e.id);
    return state?.kind === "surface" ? [{ e, state }] : [];
  });
  if (!section || cut.length === 0) return null;
  return sectionClaim({
    enclosed: cut.every(({ e }) => session.space.isEnclosed(e)),
    refused: cut.some(({ e }) => session.space.refused(e)),
    surface: cut.every(({ state }) => !state.moved && state.result.evidence === "Measured") ? "Measured" : "Preview",
    axis: axisOf(section),
  });
}

/** The tile that was pressed, or the cell beside the traced point, with its bounds rounded outward. Null without one. */
export function claimOfCell(session: Session): Claim | null {
  const { shownTile: tile, traced } = session;
  const cell = tile ?? traced;
  if (!cell) return null;
  const subject = { number: cell.number, colour: session.equation(cell.id)?.colour ?? 1 };
  const { xMin, xMax, yMin, yMax } = tile ? tile.bounds.view : traced!.bounds;
  // A cell is hardly wider than a pixel; more than two digits of its width say nothing.
  const digits = tile ? 4 : 2;
  const short = (ends: [string, string]) => ends.map((v) => v.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "")) as [string, string];
  const ends = { x: short(outward(xMin, xMax, digits)), y: short(outward(yMin, yMax, digits)) };
  const claim = tile ? tileClaim(subject, tile.bounds, ends, outward(tile.bounds.low, tile.bounds.high)) : traceClaim(subject, ends);
  return isMany(session) ? claim : { ...claim, subject: null };
}

/**
 * The line of the open picture. `beside`: tools show their state beside the picture, and a box in the plot shows the
 * values of a tile. Without room for both the line takes them over.
 */
export function lineOf(session: Session, beside: boolean): LineContent {
  const entry = session.subject;
  const about = entry ? nameOf(session, entry) : "";
  const { inSpace } = session;
  const work: Work | null = !session.busy
    ? null
    : inSpace
      ? { name: "Computing", share: session.space.progress, stop: () => session.stop() }
      : { name: session.searching ? "Searching for the whole curve" : "Plotting", share: null, stop: () => session.stop() };
  const act = (action: Action) => {
    if (action === "end") session.endTool();
    else if (entry && action === "agree") session.space.agree(entry.id);
    else if (entry && action === "resume") session.resume(entry.id);
  };
  const line = (claim: Claim | null, subject = about): LineContent => ({ claim, about: subject, work, act });

  const cell = !inSpace && (!beside || session.cellInLine) ? claimOfCell(session) : null;
  if (cell) return line(cell);
  if (!beside) {
    if ((inSpace ? session.spaceTool : session.tool) === "zoom") return line(zoomClaim, "");
    if (!inSpace && session.tool === "trace" && entry) return line(traceClaim({ number: session.numberOf(entry.id), colour: entry.colour }, null));
  }
  if (inSpace && session.spaceTool === "pan") return line(moveClaim, "");
  // While a value moves the words would come and go with every step, and so would the share of a work that begins anew.
  if (inSpace && session.space.moving) return { ...line(null), work: null };
  if (inSpace && session.lightPicture && !session.shapeShown) return line(lightClaim, "");
  if (inSpace && session.atSection) {
    const claim = claimOfSection(session);
    if (claim) return line(claim, "Section");
  }
  return line(entry && claimOf(session, entry));
}
