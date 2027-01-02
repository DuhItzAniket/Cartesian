// The picture of the data as a list of lines, rings and texts, in units of the page. The screen and the exported
// figures use the same list, so they show the same. The curve of a law comes from the plotter and is no part of it.
import type { ColourName } from "../appearance/palettes.ts";
import type { PlotResult, View } from "../engine/types.ts";
import { axesOfScales, stepFor, transform, unitOf, without, type Covered, type Free, type KeptScales } from "../plot/annotations.ts";
import { gridLines, label, type Size } from "../plot/view.ts";
import { viewOn, type Room } from "./frame.ts";

/** The curve of a law. Between the points nothing was measured, and outside of them even less: there it is paler. */
export interface LawCurve {
  readonly result: PlotResult;
  /** 1 to 6, the colour of the palette. */
  readonly colour: number;
  readonly width: number;
  /** The law does not describe the data: dotted, in the colour of hints. */
  readonly former: boolean;
  /** Smallest and largest x of the data. */
  readonly from: number;
  readonly to: number;
}

export interface Chart {
  /** Of the picture without the strip below it. */
  readonly size: Size;
  readonly view: View;
  /** Height of the strip with the deviations, or 0. */
  readonly strip: number;
  /** x, y and perhaps the uncertainties of y. */
  readonly columns: readonly (readonly number[])[];
  /** Names of the two axes, empty if there are none. */
  readonly names: readonly [string, string];
  /** y - f(x) at every point as the engine gives it, divided by the uncertainties if there are any. */
  readonly residuals: readonly number[] | null;
  /** The point far from the laws, and the one whose numbers are shown. */
  readonly suspect: number | null;
  readonly picked: number | null;
  readonly grid: boolean;
  /** Numbers and names of the axes. */
  readonly numbers: boolean;
  readonly fontSize: number;
  readonly curve: LawCurve | null;
  /**
   * On the screen every number stands at its tick or is left out, which is decided at rest; without it the numbers are those
   * of a figure, which give way to curve and points.
   */
  readonly live?: "rest" | "moving";
  /** Rectangles of the page over the picture, where no number is put. */
  readonly covered?: readonly Covered[];
  /** The curve is drawn this many times finer than the canvas, which smooths it on a screen with one pixel per unit. */
  readonly finer?: number;
}

/** What was decided about the texts of the screen at the last moment of rest. */
export interface KeptTexts {
  readonly scales: KeptScales;
  /** Left ends of the two names, or null if they had no place. */
  readonly names: readonly [number | null, number | null];
}

export type Mark =
  | { readonly kind: "line"; readonly x1: number; readonly y1: number; readonly x2: number; readonly y2: number; readonly colour: ColourName; readonly width: number }
  | { readonly kind: "ring"; readonly x: number; readonly y: number; readonly r: number; readonly colour: ColourName; readonly width: number; readonly fill: ColourName | null }
  | { readonly kind: "text"; readonly x: number; readonly y: number; readonly text: string; readonly anchor: "start" | "middle" | "end"; readonly colour: ColourName; readonly size: number; /** Letters of formulas. */ readonly math: boolean };

/** Width of a text in units of the page. */
export type Measure = (text: string, size: number, math: boolean) => number;

/** More points than this are drawn as small squares, without their uncertainties. */
export const MOST_RINGS = 2000;
/** Up to so many points also keep the numbers away. */
export const MOST_KEEPING_AWAY = 300;
const RING = 3.5;
/** A ring and the distance that texts keep from it. */
const BESIDE = 7;
/** Part of the height that the strip takes, and its largest height. */
const STRIP = 0.2;
const HIGHEST_STRIP = 120;

/** Height of the strip in a place of this height, or 0 if there is no room for two pictures. */
export const stripIn = (height: number): number => (height < 200 ? 0 : Math.round(Math.min(HIGHEST_STRIP, STRIP * height)));

/** An upright axis that keeps less than this share of its numbers beside a curve has them at the other border. */
const LEAST_NUMBERS = 0.6;

/**
 * All points with room for the numbers of the axes. An axis that would run through the numbers of the other one, as where x
 * begins shortly behind 0, stands beside them.
 */
export function viewOfPoints(extent: View, size: Size, fontSize: number, buttons = false): View {
  const view = viewOn(extent, size, roomFor(fontSize, buttons));
  const { width, height } = size;
  const to = transform(view, size);
  const step = stepFor(view.yMin, view.yMax, height, 3.4 * fontSize, null, 0);
  // Half the size of the text is the width of a digit, and a little more than that of a sign.
  const wide = 0.5 * fontSize * Math.max(0, ...gridLines(view.yMin, view.yMax, step).map((v) => label(v, step).length));
  const u = unitOf(fontSize);
  const [beside, above] = [10 * u + wide + 14 * u, 10 * u + 2 * 0.62 * fontSize + 12 * u];
  const [left, below] = [to.x(0), height - to.y(0)];
  const from = (place: number, wanted: number, length: number, low: number, high: number) => (place > 0 && place < wanted && high > 0 && wanted < length / 2 ? (-high * wanted) / (length - wanted) : low);
  return { ...view, xMin: from(left, beside, width, view.xMin, view.xMax), yMin: from(below, above, height, view.yMin, view.yMax) };
}

/** Room for the numbers of the axes, and on phones for the buttons over the picture. */
export const roomFor = (fontSize: number, buttons = false): Room => ({ left: 4.6 * fontSize, right: (buttons ? 4.9 : 2) * fontSize, top: 2.4 * fontSize, bottom: 3 * fontSize });

/** The least of 1, 2 or 5 times a power of ten that is not smaller. */
export function roundUp(value: number): number {
  if (!(value > 0)) return 1;
  const power = 10 ** Math.floor(Math.log10(value));
  return ([1, 2, 5].find((m) => m * power >= value) ?? 10) * power;
}

/** The points in sight with their uncertainties, also for a picture that has axes of its own, such as the plane. */
export function pointsOf({ size, view, columns, fontSize, suspect, picked }: Pick<Chart, "size" | "view" | "columns" | "fontSize" | "suspect" | "picked">): {
  readonly points: readonly { readonly i: number; readonly x: number; readonly y: number }[];
  readonly marks: Mark[];
} {
  const { width, height } = size;
  const u = unitOf(fontSize);
  const to = transform(view, size);
  const marks: Mark[] = [];
  const points: { i: number; x: number; y: number }[] = [];
  const [xs, ys, sigma] = columns;
  xs?.forEach((v, i) => {
    const [x, y] = [to.x(v), to.y(ys[i])];
    const around = sigma && xs.length <= MOST_RINGS ? Math.abs(to.y(ys[i] + sigma[i]) - y) : 0;
    if (x > -8 && y + around > -8 && x < width + 8 && y - around < height + 8) points.push({ i, x, y });
  });
  const rings = points.length <= MOST_RINGS;
  if (sigma && rings) marks.push(...points.map(({ i, x }) => ({ kind: "line" as const, x1: x, y1: to.y(ys[i] + sigma[i]), x2: x, y2: to.y(ys[i] - sigma[i]), colour: "ink2" as const, width: 1.25 * u })));
  for (const { i, x, y } of points) {
    if (rings || i === picked) marks.push({ kind: "ring", x, y, r: (i === picked ? RING + 1 : RING) * u, colour: "ink", width: 1.5 * u, fill: i === picked ? "ink" : "paper" });
    else marks.push({ kind: "ring", x, y, r: 1.25 * u, colour: "ink", width: 0, fill: "ink" });
  }
  // A second ring and not only a colour.
  for (const { i, x, y } of points) if (i === suspect) marks.push({ kind: "ring", x, y, r: 8 * u, colour: "bad", width: 1.75 * u, fill: null });
  return { points, marks };
}

/**
 * The marks of the picture and of the strip, each with its own origin. `points` lie over the curve: otherwise every ring would
 * look struck through. Nothing is claimed about the cells of this curve, as in the plane, where they lie below it. So many
 * that they would hide it are in `picture`. `free` says where no curve lies. Numbers and names
 * keep away from it and from the points, and one that finds no place is left out.
 */
export function marksOf(chart: Chart, measure: Measure, free: Free = () => true, kept: KeptTexts | null = null): { picture: Mark[]; points: Mark[]; strip: Mark[]; kept: KeptTexts | null } {
  const { size, view, columns: [xs], fontSize, residuals } = chart;
  const { width, height } = size;
  const u = unitOf(fontSize);
  const to = transform(view, size);
  const half = 0.62 * fontSize;
  const picture: Mark[] = [];
  const line = (x1: number, y1: number, x2: number, y2: number, colour: ColourName, width = 1): Mark => ({ kind: "line", x1, y1, x2, y2, colour, width: width * u });
  const text = (x: number, y: number, text: string, anchor: "start" | "middle" | "end", colour: ColourName = "ink2", math = false, size = fontSize): Mark => ({ kind: "text", x, y, text, anchor, colour, size, math });

  const number = (t: string) => measure(t, fontSize, false);
  /** Everywhere, for the steps. Which numbers are there is decided below, when it is known where points and names are. */
  const screen = chart.live ? axesOfScales(view, size, fontSize, number, () => true).axes : null;
  const stepX = stepFor(view.xMin, view.xMax, width, 3.4 * fontSize, number, 14 * u);
  const stepY = stepFor(view.yMin, view.yMax, height, 3.4 * fontSize, null, 0);
  const [linesX, linesY] = screen ? [screen.gridX, screen.gridY] : [gridLines(view.xMin, view.xMax, stepX), gridLines(view.yMin, view.yMax, stepY)];
  if (chart.grid) {
    picture.push(...linesX.map((v) => line(to.x(v), 0, to.x(v), height, "grid")), ...linesY.map((v) => line(0, to.y(v), width, to.y(v), "grid")));
  }
  if (view.xMin < 0 && view.xMax > 0) picture.push(line(to.x(0), 0, to.x(0), height, "axis", 1.25));
  if (view.yMin < 0 && view.yMax > 0) picture.push(line(0, to.y(0), width, to.y(0), "axis", 1.25));

  const { points, marks } = pointsOf(chart);
  const over = points.length <= MOST_RINGS ? marks : [];
  if (over !== marks) picture.push(...marks);

  const strip = chart.strip > 0 && residuals ? stripOf(chart, residuals, points, number, measure, text, line) : [];
  if (!chart.numbers) return { picture, points: over, strip, kept: null };
  const taken: Covered[] = points.length <= MOST_KEEPING_AWAY ? points.map(({ x, y }) => ({ left: x - BESIDE * u, top: y - BESIDE * u, width: 2 * BESIDE * u, height: 2 * BESIDE * u })) : [];
  const clear = (c: Covered) => c.left > 2 * u && c.left + c.width < width - 2 * u && without(free, [...taken, ...(chart.covered ?? [])])(c.left, c.top, c.left + c.width, c.top + c.height);
  const put = (c: Covered, ...marks: Mark[]) => {
    taken.push({ ...c, left: c.left - 5 * u, width: c.width + 10 * u });
    picture.push(...marks);
  };

  // The names stand in the two corners in which the axes end. They give way to a curve that leaves the picture there.
  const letters = 1.2 * fontSize;
  const named = (letter: string, name: string, most: number) => {
    const wide = measure(letter, letters, true);
    const short = name && shortened(name, (t) => number(t) <= most * width);
    // "x (t)" and not "x t", which would be a product. A name with a unit has brackets of its own.
    const rest = short === "" || short === letter ? "" : /[([]/.test(short) ? short : `(${short})`;
    const comma = rest !== "" && rest === short ? "," : "";
    const own = { wide: wide + (rest ? 6 * u + number(comma) + number(rest) : 0), marks: (x: number, y: number) => [text(x, y, letter, "start", "ink", true, letters), ...(comma ? [text(x + wide, y, comma, "start")] : []), ...(rest ? [text(x + wide + number(comma) + 6 * u, y, rest, "start")] : [])] };
    return own;
  };
  const row = height - 10 * u - 0.7 * half;
  const places: [number | null, number | null] = [null, null];
  if (xs) {
    const moving = chart.live === "moving" && kept !== null;
    const x = named("x", chart.names[0], 1 / 3);
    for (let left = width - 10 * u - x.wide; left > 0.3 * width; left -= 8 * u) {
      const at = { left: moving ? (kept.names[0] ?? left) : left, top: row - half, width: x.wide, height: 2 * half };
      if (moving ? kept.names[0] === null : !clear(at)) continue;
      put(at, ...x.marks(at.left, row));
      places[0] = at.left;
      break;
    }
    const y = named("y", chart.names[1], 1 / 2);
    for (let left = 10 * u; left + y.wide < 0.7 * width; left += 8 * u) {
      const at = { left: moving ? (kept.names[1] ?? left) : left, top: 8 * u, width: y.wide, height: 2 * half };
      if (moving ? kept.names[1] === null : !clear(at)) continue;
      put(at, ...y.marks(at.left, at.top + half));
      places[1] = at.left;
      break;
    }
  }
  if (chart.live) {
    const still = chart.live === "rest" || kept === null;
    const { axes, kept: scales } = axesOfScales(view, size, fontSize, number, still ? without(free, [...taken, ...(chart.covered ?? [])]) : () => true, still ? null : kept.scales, LEAST_NUMBERS);
    const thick = (inside: boolean) => (inside ? 0.7 : 1.25);
    for (const n of [...axes.bottom, ...axes.without!.bottom]) picture.push(n.far ? line(n.tick, 0, n.tick, n.length, "axis", thick(n.inside)) : line(n.tick, height - n.length, n.tick, height, "axis", thick(n.inside)));
    for (const n of [...axes.left, ...axes.without!.left]) picture.push(n.far ? line(width - n.length, n.tick, width, n.tick, "axis", thick(n.inside)) : line(0, n.tick, n.length, n.tick, "axis", thick(n.inside)));
    for (const n of [...axes.bottom, ...axes.left]) picture.push(text(n.x, n.y, n.text, n.anchor));
    return { picture, points: over, strip, kept: { scales, names: places } };
  }
  const tick = 6 * u;
  /** A curve or a pole along a border takes the place of all its numbers. Then they stand further inside, in line with each other. */
  const along = (most: number, numbers: readonly { text: string; places: (inside: number) => Covered[] }[]) => {
    let best: { at: Covered; text: string }[] = [];
    for (let inside = 0; inside <= most; inside += 6 * u) {
      const all: typeof best = [];
      for (const { text, places } of numbers) {
        const at = places(inside).find((c) => clear(c) && without(() => true, all.map((n) => n.at))(c.left - 5 * u, c.top, c.left + c.width + 5 * u, c.top + c.height));
        if (at) all.push({ at, text });
      }
      if (all.length > best.length) best = all;
      if (best.length >= Math.max(2, LEAST_NUMBERS * numbers.length)) break;
    }
    for (const { at, text: t } of best) put(at, text(at.left, at.top + half, t, "start"));
  };
  const ticksX = linesX.filter((v) => to.x(v) >= 1.2 * fontSize && to.x(v) <= width - fontSize);
  const ticksY = linesY.filter((v) => to.y(v) >= fontSize && to.y(v) <= height - 2 * fontSize);
  picture.push(...ticksX.map((v) => line(to.x(v), height - tick, to.x(v), height, "axis", 1.25)), ...ticksY.map((v) => line(0, to.y(v), tick, to.y(v), "axis", 1.25)));
  const from = (v: number, step: number) => ({ text: label(v, step), wide: number(label(v, step)) });
  along(
    0.3 * height,
    ticksX.map((v) => {
      const [x, { text, wide }] = [to.x(v), from(v, stepX)];
      return { text, places: (inside) => [x - wide / 2, x - 5 * u - wide, x + 5 * u].map((left) => ({ left, top: row - inside - half, width: wide, height: 2 * half })) };
    }),
  );
  along(
    0.3 * width,
    ticksY.map((v) => {
      const [y, { text, wide }] = [to.y(v), from(v, stepY)];
      return { text, places: (inside) => [0, -half - 5 * u, half + 5 * u].map((by) => ({ left: 10 * u + inside, top: y + by - half, width: wide, height: 2 * half })) };
    }),
  );
  return { picture, points: over, strip, kept: null };
}

/** The deviation of every point, below it: what a law leaves over shows a pattern here long before the curve does. */
function stripOf(
  { strip: height, size: { width }, fontSize, picked, suspect, columns }: Chart,
  residuals: readonly number[],
  points: readonly { readonly i: number; readonly x: number }[],
  number: (text: string) => number,
  measure: Measure,
  text: (x: number, y: number, text: string, anchor: "start" | "middle" | "end", colour?: ColourName, math?: boolean, size?: number) => Mark,
  line: (x1: number, y1: number, x2: number, y2: number, colour: ColourName, width?: number) => Mark,
): Mark[] {
  const u = unitOf(fontSize);
  const middle = height / 2;
  const reach = middle - Math.min(0.6 * fontSize, 0.25 * height);
  const most = residuals.reduce((m, r) => Math.max(m, Math.abs(r)), 0);
  const end = roundUp(most);
  const at = (i: number) => middle - (residuals[i] / end) * reach;
  const marks: Mark[] = [line(0, middle, width, middle, "axis", 1)];
  const stems = points.length <= Math.max(60, width / 4);
  if (stems) marks.push(...points.map(({ i, x }) => line(x, middle, x, at(i), "axis", 1)));
  for (const { i, x } of points) {
    marks.push({ kind: "ring", x, y: at(i), r: (i === picked ? 4 : stems ? 2.75 : 1.5) * u, colour: "ink", width: 0, fill: "ink" });
    if (i === suspect) marks.push({ kind: "ring", x, y: at(i), r: 7 * u, colour: "bad", width: 1.5 * u, fill: null });
  }
  const name = columns.length > 2 ? "(y \u2212 f)/\u03c3" : "y \u2212 f";
  // All deviations can be 0, and then a scale would be made up.
  if (most > 0) {
    const t = label(end, end);
    marks.push(line(0, middle - reach, 6 * u, middle - reach, "axis", 1), line(0, middle + reach, 6 * u, middle + reach, "axis", 1));
    marks.push(text(10 * u, middle - reach, t, "start"), text(10 * u, middle + reach, `\u2212${t}`, "start"));
    // Where no point and no stem is: the first deviation is often the largest. Without such a place it is left out, because
    // the tool and the caption of a figure say what the strip is.
    const [wide, high, beside] = [measure(name, 1.1 * fontSize, true), 0.7 * fontSize, 10 * u + number(`\u2212${t}`) + 12 * u];
    const last = width - 10 * u - wide;
    const places = [[10 * u, middle + reach - 1.4 * fontSize], [beside, middle - reach], [beside, middle + reach], [last, middle - reach], [last, middle + reach]] as const;
    const reached = points.map(({ i, x }) => ({ x, top: Math.min(at(i), stems ? middle : at(i)) - 5 * u, bottom: Math.max(at(i), stems ? middle : at(i)) + 5 * u }));
    const place = places.find(([left, y]) => Math.abs(y - middle) > high && !reached.some((p) => p.x > left - 6 * u && p.x < left + wide + 6 * u && p.top < y + high && p.bottom > y - high));
    if (place) marks.push(text(...place, name, "start", "ink2", true, 1.1 * fontSize));
  } else marks.push(text(10 * u, middle - reach, name, "start", "ink2", true, 1.1 * fontSize));
  return marks;
}

/** As much of a name as fits, with an ellipsis for the rest. */
function shortened(name: string, fits: (text: string) => boolean): string {
  if (fits(name)) return name;
  const letters = [...name];
  while (letters.length > 0 && !fits(`${letters.join("").trimEnd()}\u2026`)) letters.pop();
  return letters.length > 0 ? `${letters.join("").trimEnd()}\u2026` : "";
}
