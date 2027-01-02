// What the page may say about a result: one sign, one word, its limits, and the whole sentences behind them. The
// sentences of evidence stand in this file and in the answers of the engines, nowhere else.
//
// The line below the picture shows `word` and `rest`; its box and Details show `sentences` as well. A limit that changes the
// meaning of the word stands in `rest`. It may be shorter there than in the sentence, but not missing and not stronger.
import { NOT_LOADED } from "./engine/types.ts";
import type { Derivative, Evidence, Law, LawSign, LawsResult, RunPart, Simplified, SurfaceResult, System, TileBounds } from "./engine/types.ts";
import { lineOf } from "./formula/text.ts";
import { count, emptyShare } from "./plot/words.ts";
import type { State } from "./session.svelte.ts";
import { endWords, warningWords } from "./simulate/words.ts";
import { atMost, cellOf, number, onlyRounding } from "./space/words.ts";

export type SignKind =
  | "enclosed" | "measured" | "preview"
  /** A limit that is easily overlooked, and a fault. */
  | "warning" | "error"
  | "hidden" | "stopped" | "working"
  /** Of left minus right side on a tile. */
  | "positive" | "negative" | "undefined";

/** What a button of the line does. Whoever gives the claim says how. */
export type Action = "resume" | "agree" | "compare" | "closest" | "end";

/** The entry of the list that a claim is about, shown as its disc. */
export interface Subject {
  readonly number: number;
  readonly colour: number;
}

export interface Claim {
  readonly sign: SignKind | null;
  /** Null if there is one entry only, and for a section, a run and laws. */
  readonly subject: Subject | null;
  /** "Enclosed", "Measured", "Preview", or what there is in place of a result. */
  readonly word: string;
  /** Short parts beside the word. No part is ever cut off or broken. */
  readonly rest: readonly string[];
  /** In the order of their weight. The first one is the tooltip. */
  readonly sentences: readonly string[];
  /** Waits for an answer, in front of the button. */
  readonly question?: string;
  readonly action?: { readonly kind: Action; readonly label: string };
}

/** The part of the rest that comes with the sign of hatched tiles. */
export const NO_VALUE = "no value";

/** The parts of the rest in one line. A part that ends with a semicolon says what the word belongs to. */
export const restText = (rest: readonly string[]) => rest.map((part, i) => (i === rest.length - 1 ? part : `${part}${part.endsWith(";") ? " " : ", "}`)).join("");

/** "Equation 1: Enclosed, 99.79 % empty", as it is read out. */
export function spoken(about: string, { word, rest, question }: Claim): string {
  const said = [word, restText(rest), question ?? ""].filter((text) => text !== "").join(", ");
  return about === "" ? said : `${about}: ${said}`;
}

const claim = (sign: SignKind | null, word: string, rest: readonly string[], sentences: readonly string[], more: Partial<Claim> = {}): Claim => ({
  subject: null, ...more, sign, word, rest, sentences,
});

/** What stays the same wherever an equation stands. */
interface About {
  readonly subject: Subject | null;
  /** Number of the entry. */
  readonly n: number;
  /** No answer for a noticeable time. */
  readonly late: boolean;
  /** The finer result was stopped; a quick one may be there. */
  readonly stopped: boolean;
}

// The plane ------------------------------------------------------------------------------------------

interface InPlane extends About {
  /** Something moves, or the picture of the result is not on the screen yet. */
  readonly changing: boolean;
  /** Whose empty tiles are shown, and whether there are curves of other equations. */
  readonly tiles: { readonly number: number; readonly others: boolean } | null;
  /** Ends of the view, if the axes have no numbers. */
  readonly view: { readonly x: readonly [string, string]; readonly y: readonly [string, string] } | null;
}

/** An equation of the plane. Null: nothing is stated. */
export function planeClaim(state: State, { subject, n, late, stopped, changing, tiles, view }: InPlane): Claim | null {
  const about = { subject };
  if (changing && (state.kind === "enclosed" || state.kind === "plotting")) return null;
  switch (state.kind) {
    case "enclosed": {
      const { result } = state;
      const thin = result.uncertainCells > 0;
      const tinted = tiles?.number === n;
      const rest: string[] = [];
      const sentences: string[] = [];
      if (result.markedCells === 0) {
        rest.push("no point in view");
        sentences.push(`This view contains no point of equation ${n}.`);
      } else {
        if (thin) rest.push("thin: may have no value");
        if (view) rest.push(...rangeOf(view));
        else if (tinted && result.undefinedTiles > 0) rest.push(NO_VALUE);
        else rest.push(`${emptyShare(result).replace("more than", ">")} empty`);
        sentences.push("Every point of the curve in this view lies inside the line.");
      }
      if (tiles && (!tinted || result.markedCells > 0)) sentences.push(`The tinted tiles contain no point of equation ${tiles.number}.${tiles.others ? " They say nothing about the others." : ""}`);
      if (tinted && result.undefinedTiles > 0) sentences.push("In the hatched tiles the formula has no value.");
      if (thin) {
        const cells = result.uncertainCells;
        sentences.push(`Where the line is thin, the formula may have no value, for example at a pole. ${count(cells, "undecided cell")} ${cells === 1 ? "is" : "are"} of this kind.`);
      }
      if (stopped) return claim("enclosed", "Enclosed", rest, [...sentences, "The finer plot was stopped."], { ...about, action: { kind: "resume", label: "Go on" } });
      if (late) sentences.push("A finer plot is being computed.");
      return claim("enclosed", "Enclosed", rest, sentences, about);
    }
    case "plotting":
      if (!late) return null;
      return claim("working", "", [], [`The engine has not finished equation ${n}. A dotted line is a former curve; nothing is stated about it.`], about);
    default:
      return without(state, "Equation", n, "Plot again", about);
  }
}

const interval = (ends: readonly [string, string]) => `[${ends.join(", ")}]`;
/** "x ∈ [−5, 5]", "y ∈ [−4.5, 4.5]" */
const rangeOf = ({ x, y }: { readonly x: readonly [string, string]; readonly y: readonly [string, string] }) => [`x \u2208 ${interval(x)}`, `y \u2208 ${interval(y)}`];

/** What failed for want of a connection can be asked for again. */
const again = (message: string): Partial<Claim> => (message === NOT_LOADED ? { action: { kind: "resume", label: "Try again" } } : {});

/** An entry that has no result, in the plane as in space. */
function without(state: State, what: string, n: number, anew: string, about: Pick<Claim, "subject">): Claim | null {
  switch (state.kind) {
    case "problem":
      return claim("error", "No result", [], [`Equation ${n} is not computed until it can be read.`], about);
    case "refused":
      return claim("error", "No result", [state.message], [], { ...about, ...again(state.message) });
    case "hidden":
      return claim("hidden", "Hidden", [], [`${what} ${n} is not drawn and not computed.`], about);
    case "stopped":
      return claim("stopped", "Stopped", [], [`There is no result for equation ${n}.`], { ...about, action: { kind: "resume", label: anew } });
    default:
      return null;
  }
}

/** The tile that was pressed. `x`, `y` and `f` are its bounds as text, rounded outward. */
export function tileClaim(subject: Subject, bounds: TileBounds, ends: InPlane["view"] & {}, f: readonly [string, string]): Claim {
  const has = !Number.isNaN(bounds.low);
  const about = { subject, action: { kind: "end", label: "Close" } } as const;
  if (!has) return claim("undefined", "Empty", [NO_VALUE, ...rangeOf(ends)], [`Equation ${subject.number} has no value here: the formula is defined at no point of this tile.`], about);
  const sign = bounds.low > 0 ? "positive" : bounds.high < 0 ? "negative" : null;
  return claim(sign, "Empty", [`F \u2208 ${interval(f)}`, ...rangeOf(ends)], [`This tile contains no point of equation ${subject.number}. F, its left minus right side, lies between ${f.join(" and ")} on it.`], about);
}

/** The cell beside the traced point, or the tool that waits for its first point. */
export function traceClaim(subject: Subject, ends: InPlane["view"]): Claim {
  const about = { subject, action: { kind: "end", label: "End trace" } } as const;
  if (!ends) return claim(null, "Trace", [], [], about);
  return claim(null, "Undecided", rangeOf(ends), ["If the curve has a point in this cell, it lies between these bounds."], about);
}

/** The tool that waits for a rectangle. */
export const zoomClaim: Claim = claim(null, "Zoom box", [], [], { action: { kind: "end", label: "End zoom box" } });

/** The tool that moves the picture in space. No button shows that it is chosen. */
export const moveClaim: Claim = claim(null, "Move", [], [], { action: { kind: "end", label: "End moving" } });

// Space ----------------------------------------------------------------------------------------------

/** While the picture moves on a slow device it shows a coarser mesh than the one that was measured. */
export const lightClaim: Claim = claim("preview", "Preview", ["fewer triangles"], ["The picture has fewer triangles while it moves."]);

/** What was measured, and what the grid can miss. */
function limitsOf(result: SurfaceResult): string[] {
  const { facts, form, evidence } = result;
  const parts: string[] = [];
  if (facts.bounds === null) parts.push("nothing found");
  else if (evidence === "Measured") parts.push(onlyRounding(result) ? "rounding only" : `max ${atMost(facts.largestDeviation!)}`);
  else if (facts.testPoints > 0) parts.push(`${count(facts.unresolvedPoints, "point")} unknown`);
  if (form === "height") parts.push(`may miss < ${cellOf(result)}`);
  else if (facts.missedCells !== 0) parts.push("may miss any size");
  else parts.push(facts.bounds === null ? "every cell excluded" : "may miss only near triangles");
  return parts;
}

interface InSpace extends About {
  /** Cells of the wanted grid along its longest side. */
  readonly cells: number;
}

/** A surface or a shape. */
export function spaceClaim(state: State, { subject, n, late, stopped, cells }: InSpace): Claim | null {
  const about = { subject };
  switch (state.kind) {
    case "surface": {
      const { result, needs, moved, final, coarse } = state;
      if (moved) return claim("preview", "Preview", ["former box"], ["The picture belongs to the box before the last change."], about);
      const { facts, evidence, form } = result;
      const open = form === "surface" && (facts.missedCells === null ? final : facts.missedCells > 0);
      const sign = open ? "warning" : evidence === "Measured" ? "measured" : "preview";
      const rest = limitsOf(result);
      if (needs !== null) return claim(sign, evidence, rest, [asking(cells, needs), ...result.notes], { ...about, question: megabytes(needs), action: { kind: "agree", label: "Compute" } });
      if (stopped) return claim(sign, evidence, rest, [...result.notes, "The finer surface was stopped."], { ...about, action: { kind: "resume", label: "Go on" } });
      const next = final ? [] : [coarse || result.settings.measure ? "A finer surface is being computed." : "Its distance to the formula is being measured."];
      return claim(sign, evidence, rest, [...result.notes, ...next], about);
    }
    case "shape": {
      const { slice, sliceRefused, largestError } = state.result;
      const solid = slice?.dimension === 3;
      // Counts of the slice follow from its structure. What was measured is the shape, so the word stands before it.
      const rest = solid
        ? ["shape;", `slice: ${count(slice.counts[0], "corner")}`, count(slice.counts[1], "edge"), count(slice.counts[2], "face")]
        : ["shape;", sliceRefused ? "no slice" : "no solid slice"];
      return claim("measured", "Measured", rest, [
        ...(sliceRefused ? [`There is no slice. ${sliceRefused}`] : []),
        `Corners, edges and faces come from the structure of the shape. The computed distance of every corner from the centre was compared with the exact one: ${largestError === 0 ? "no difference was found" : `the largest error is ${number(largestError, 2)} of it`}.`,
        "Corners nearer to the plane of the slice than 0.0000003 of the size count as lying in it, because angles and positions are rounded.",
        "Area and volume of the slice are computed from its corners. Their error is not measured.",
      ], about);
    }
    case "refused":
      if (!state.megabytes) return without(state, "Surface", n, "", about);
      return claim("error", "No result", [], [state.message, asking(cells, state.megabytes)], { ...about, question: megabytes(state.megabytes), action: { kind: "agree", label: "Compute" } });
    case "plotting":
      return late ? claim("working", "", [], ["A grey surface is a former one; nothing is stated about it."], about) : null;
    case "hidden":
      return without(state, state.formula ? "Surface" : "Shape", n, "", about);
    default:
      return without(state, "Surface", n, "Compute again", about);
  }
}

const megabytes = (most: number) => `${most.toLocaleString("en")} MB`;
const asking = (cells: number, most: number) => `With ${count(cells, "cell")} along the longest side, the surface needs about ${megabytes(most)} of memory. It is not computed before you agree.`;

interface Cut {
  /** The plotter has enclosed the curve of this plane, and the curve is on the screen. */
  readonly enclosed: boolean;
  /** The plotter cannot do it. */
  readonly refused: boolean;
  /** The weakest word of the surfaces that are cut. */
  readonly surface: Evidence;
  /** Axis of the normal, or null for a slanted plane, and the letters of the plane. */
  readonly axis: number | null;
  readonly names: readonly string[];
}

/** The curves in the plane of the section. The word of the surface stays beside them, because it is weaker. */
export function sectionClaim({ enclosed, refused, surface, axis }: Omit<Cut, "names">): Claim {
  if (!enclosed) return claim("preview", "Preview", ["section"], ["The dotted line is the cut of the triangles.", refused ? "The plotter cannot enclose this section." : "The plotter encloses the curve when the plane is at rest."]);
  return claim("enclosed", "Enclosed", ["section", `surface ${surface}`], [
    `Every point of the section in the box lies inside the solid line${axis === null ? ", apart from the rounding of the slanted plane, about 1e\u221216 of its size" : ""}.`,
    `The surface itself is ${surface === "Preview" ? "a Preview" : surface}.`,
  ]);
}

/** On what this rests, in front of the sentences about the arithmetic. */
export const basisOfSection = ({ axis, names }: Pick<Cut, "axis" | "names">): string[] => [
  axis === null
    ? "Every point of the plane has two coordinates, s and t. The directions in which they are measured are rounded."
    : `With ${"xyz"[axis]} fixed, the equation has only ${names.join(" and ")}.`,
  "The plotter excludes every tinted tile. The solid line in space shows the cells that are left.",
];

// Runs -----------------------------------------------------------------------------------------------

/** What the engine refused, in its words. */
export const faultClaim = (message: string): Claim => claim("error", "No result", [message], [], again(message));
/** A system that cannot be read. The reason stands at its line. */
export const UNREAD: Claim = claim("error", "No result", [], ["The system is not computed until it can be read."]);

/** Three digits, rounded towards the start: a moment later the runs may differ. */
function notAfter(time: number, from: number): string {
  const near = Number(time.toPrecision(3));
  const ahead = Math.sign(time - from);
  if (ahead * (near - time) <= 0) return number(near);
  return number(Number((near - ahead * 10 ** (Math.floor(Math.log10(Math.abs(time))) - 2)).toPrecision(3)));
}

/** As `FINER` in bridge/src/run.rs. The engine calls no other run Measured. */
const isFiner = ({ counts, finerCounts }: RunPart) => finerCounts.steps >= 1.5 * counts.steps;

interface OfRun {
  readonly system: Pick<System, "states" | "quantities" | "from" | "independent">;
  /** A value still moves, so this run is not compared. */
  readonly moving: boolean;
  /** Somebody has stopped the work on it. */
  readonly halted?: boolean;
}

/** A run of a system. It is compared with a finer run and never called Enclosed. */
export function runClaim(part: RunPart, { system, moving, halted = false }: OfRun): Claim {
  const { evidence, done, ended, endedAt, warnings, finerWarnings, agreesUntil, comparisonLeftOut, followed } = part;
  const t = system.independent;
  const names = [...system.states, ...system.quantities].map((s) => lineOf(s.tree));
  const rest: string[] = [];
  const sentences: string[] = [];

  const end = endWords(part, endedAt === null ? "the end" : `${t} = ${number(endedAt, 4)}`, (i) => names[i]);
  if (end) rest.push(end.short);
  // The end that somebody asked for with a condition is no fault.
  const broken = end !== null && ended !== "condition";
  /** Both agree to the end, and yet it is no measurement. */
  const whole = evidence !== "Measured" && done && agreesUntil !== null && agreesUntil === endedAt;
  // The second one is no better than the first.
  const weak = whole && !isFiner(part);
  const warned = [...new Set([...warnings, ...finerWarnings])].map((w) => warningWords[w]);
  const missing = part.facts.flatMap(({ missingAt }, i) => (missingAt === null ? [] : [`${names[i]} has no value at ${t} = ${number(missingAt, 4)}`]));
  const differences = part.facts.map((f) => f.difference ?? 0);
  const largest = Math.max(0, ...differences);
  const difference = `Largest difference at the rows to a run with a hundredth of the tolerance: ${atMost(largest)}${largest > 0 ? `, in ${names[differences.indexOf(largest)]}` : ""}.`;

  if (part.gap === Infinity) {
    const unbounded = `${names[part.gapOf!]} may be unbounded near ${t} = ${number(part.gapAt!, 4)}`;
    rest.push(unbounded);
    sentences.push(`${unbounded}. Its lowest or highest value is that of one row.`);
  } else if (!followed) {
    const [what, whole] = part.gapOf === null ? ["the solution", "the length"] : [names[part.gapOf], "its range"];
    rest.push("rows too far apart");
    sentences.push(`The line joins the rows. Between them ${what} leaves it by ${number(100 * part.gap!, 2)} % of ${whole}, near ${t} = ${number(part.gapAt!, 3)}.`);
  }
  if (evidence === "Measured") {
    rest.push(`max \u0394 ${atMost(largest)}`);
    sentences.push(difference, "No bound of the error: both runs can miss something shorter than a step, or lose the same digits by rounding.");
  } else if (!done) {
    const comparing = part.phase === "comparing";
    if (!halted) sentences.push(comparing ? "The run is being compared with a finer one." : "The run is not finished.");
    else {
      rest.push(comparing ? "not compared" : "stopped");
      sentences.push(comparing ? "The comparison with a finer run was stopped. Nothing is known about the error." : part.phase === "locating" ? "The run was stopped." : `The run was stopped at ${t} = ${number(part.time, 4)}.`);
    }
  } else if (comparisonLeftOut) {
    if (!broken) rest.push("not compared");
    sentences.push("The comparison with a finer run would take very long and was not started. Nothing is known about the error.");
  } else if (weak) {
    rest.push("finer run hardly finer");
    sentences.push("The finer run agrees, but it took hardly more steps. The error can be much larger than the difference.");
  } else if (whole && (!followed || missing.length > 0 || warned.length > 0)) {
    if (warned.length > 0 && followed && missing.length === 0) rest.push("both runs agree");
    sentences.push(warned.length > 0 ? "Both runs agree to the end. Beside the warning their difference is no measure of the error." : `Both runs agree to the end. ${difference}`);
  } else if (agreesUntil !== null) {
    if (!broken) rest.push(`agrees to ${t} ${notAfter(agreesUntil, system.from)}`);
    sentences.push(`No second run confirms this one all the way. Both agree until ${t} = ${notAfter(agreesUntil, system.from)}; the line is dashed from there on.`);
  } else if (!moving) sentences.push("No second run confirms this one.");

  rest.push(...missing.slice(0, 1));
  if (missing.length > 0) sentences.push(`${missing.join(", ")}.`);
  rest.push(...warned.map((w) => w.word.toLowerCase()));
  sentences.push(...warned.map((w) => `${w.word}. ${w.more}`));
  if (end) sentences.unshift(`${end.whole}.`);
  const sign = broken || weak || !followed || warned.length > 0 ? "warning" : evidence === "Measured" ? "measured" : "preview";
  const compare = done && comparisonLeftOut ? ({ action: { kind: "compare", label: "Compare" } } as const) : {};
  return claim(sign, evidence, rest, sentences, compare);
}

// Laws -----------------------------------------------------------------------------------------------

/** As `kPoor` in engines/implicate-laws/src/laws.cpp. */
const LITTLE = 0.9;
/** What a law lacks is said of every law and not only of the first one, which is the one that `signs` is about. */
const isPoor = (law: Law) => law.structure !== "C" && law.explained < LITTLE;

/** "R² 0.9996": rounded down, 1 only if it is 1, and 0 up to rounding. Not a probability that the law is right. */
export function shareOf({ explained }: Pick<Law, "explained">): string {
  if (Math.abs(explained) < 1e-9) return "R\u00b2 0";
  const down = Math.floor(explained * 1e4) / 1e4;
  return `R\u00b2 ${explained === 1 ? "1" : Math.abs(down) < 100 ? down.toFixed(4).replace("-", "\u2212") : number(down, 3)}`;
}

type Found = Extract<LawsResult, { outcome: "law" | "constant" }>;

/** The sign of a law in its row. Without uncertainties even noise can come back as a law, so most laws carry a warning. */
export function lawSign(law: Law, { signs }: Pick<Found, "signs">): "warning" | "measured" {
  const grave: readonly LawSign[] = ["no-uncertainty", "not-separated", "few-points", "suspect-point"];
  return isPoor(law) || law.loose || grave.some((s) => signs.includes(s)) ? "warning" : "measured";
}

/** The chosen law, by its place in the list, or that there is none. `closest`: the laws that do not describe the data are shown. */
export function lawsClaim(result: LawsResult, index: number, closest = false): Claim {
  const notice = result.notice === "" ? [] : [result.notice];
  if (result.outcome === "none") return claim("warning", "No law found", [], notice);
  if (result.outcome === "undescribed") {
    return claim("warning", "No law found", closest ? ["these do not describe the data"] : [], notice, closest ? {} : { action: { kind: "closest", label: "Closest" } });
  }
  const { signs, close, suspect, settings, laws } = result;
  const law = laws[index] ?? laws[0];
  const weighted = law.chiSquared !== null;
  const points = settings.columns[0].length;
  const constant = law.structure === "C";
  const rest = [
    ...(constant ? ["no clear dependence on x"] : []),
    `rms ${number(law.deviation, 3)}`,
    weighted ? `\u03c7\u00b2/\u03bd ${number(law.chiSquared!, 3)}` : "\u03c3 unknown",
    ...(isPoor(law) ? [`little explained: ${shareOf(law)}`] : []),
    ...(signs.includes("not-separated") ? [`${close.atLeast ? "\u2265 " : ""}${close.count} laws alike`] : []),
    ...(law.loose ? ["constants not fixed"] : []),
    ...(signs.includes("few-points") ? ["few points"] : []),
    ...(suspect ? [`point ${suspect.index + 1} far off`] : []),
    ...(index > 0 && !law.close ? ["another law fits better"] : []),
  ];
  const sign = lawSign(law, result);
  // Nothing else in the line would say that the form is not known.
  if (sign === "measured" && !constant) rest.push("other forms can fit");
  return claim(sign, "Measured", rest, [
    ...notice,
    `The deviation at the ${count(points, "point")} is ${number(law.deviation, 3)}, a root mean square${weighted ? " weighted with the uncertainties" : ""}. Between the points nothing was measured. Another form, also one outside the list, can fit as well.`,
    ...(law.loose ? ["The data do not fix its constants: some can take very different values together, and it fits as well."] : []),
    ...(weighted ? [] : ["The points have no uncertainties. Nothing tells whether the deviations are too large for the law, so a wrong one can pass."]),
  ]);
}

// Algebra --------------------------------------------------------------------------------------------

/** A search for a shorter form or a derivative is given up after so many seconds. */
export const LONGEST_SEARCH = 10;

/** Nothing shorter was found. That is no claim that there is nothing: the engine knows no rule for sin, ln or a division. */
export const unchangedText = ({ stop }: Pick<Simplified, "stop">): string =>
  stop === "saturated" ? "No shorter form found by ring rules" : stop === "unsupported" ? "Not searched: a number in it is not finite" : "No shorter form found by ring rules, search stopped at its limit";

/** Steps are no evidence of their own kind. They have a number, which stands above, and this sentence, and no word. */
export const stepsSentence = ({ conditions, stop }: Pick<Simplified, "conditions" | "stop">) =>
  `Replayed by this application, not by Lean. Both forms are equal wherever both are defined${conditions.length > 0 ? " and the conditions beside the result hold" : ""}.${stop === "limit" || stop === "proof" ? " The search stopped at its limit." : ""}`;

/** The new equation takes the place of the former one or stands below it, and its formula cannot carry the conditions. */
export const drawnBeyond = (kind: "simplified" | "derivative", conditions: readonly string[]) =>
  `${kind === "simplified" ? "Equal" : "The derivative"} where ${conditions.join(", ")}; drawn elsewhere too.`;

export function derivativeClaim({ evidence, compared, points, withoutValue, largest }: Derivative): Claim {
  const only = count(withoutValue, "point");
  const without = withoutValue > 0 ? [`At ${only} only the second method has a value.`] : [];
  const rest = withoutValue > 0 ? [`no value at ${only}`] : [];
  if (evidence === "Preview" || largest === null) {
    return claim("preview", "Preview", [`compared at ${count(compared, "point")}`, ...rest], [`Only ${compared} of ${count(points, "point")} could be compared with a second method.`, ...without]);
  }
  return claim("measured", "Measured", [`max \u0394 ${atMost(largest)}`, count(compared, "point"), ...rest], [`Compared with a second method at ${count(compared, "point")}: the largest difference is ${atMost(largest)} of the larger value, or of 1 where the formula is 0. Elsewhere it can be larger.`, ...without]);
}
