// The picture in space as a whole, for the screen and for figures.
import { curveNames, depthColour, mapColour } from "../appearance/palettes.ts";
import type { PlotResult, PolytopeResult, SectionPlane, SurfaceResult, Triple } from "../engine/types.ts";
import { label, type Size } from "../plot/view.ts";
import { decimalsOf, entriesOf, stepOf, type Equation, type Project } from "../project/project.ts";
import type { Section } from "../project/space.ts";
import { boxMarks, crossLines, crossMarks, ticksOf, type AxisStyle } from "./axes.ts";
import { cornersOf, dot, Lens, roundBelow, stepFor, type Fit, type Room } from "./camera.ts";
import { isFitted } from "./heights.ts";
import type { Mark, Point } from "./marks.ts";
import { paintedSurfaces } from "./mesh.ts";
import { projectionMarks, reachOf, sliceMarks } from "./polytope.ts";
import { axisOf, frameOf, fromShares, joined, offsets } from "./section.ts";
import type { CutLine, Surface, SurfaceScene } from "./surface-gl.ts";
import { number } from "./words.ts";

/** Round distance of contours, so that there are about a dozen. */
export function contourStep(low: number, high: number): number {
  const raw = (high - low) / 12;
  const power = 10 ** Math.floor(Math.log10(raw));
  return Number((([1, 2, 2.5, 5].find((m) => m * power >= raw * 0.999) ?? 10) * power).toPrecision(3));
}

/** What was chosen by the application for a surface, with everything filled in. */
export function lookOfSurface(project: Project, e: Equation, result: Pick<SurfaceResult, "form">): Omit<Surface, "id" | "result" | "stale"> {
  const { box } = project.space;
  const [first] = entriesOf(project, "space").filter((o) => o.shown && !o.shape);
  const byHeight = e.look.colouring ? e.look.colouring === "height" : result.form === "height" && first?.id === e.id;
  return {
    colour: e.colour,
    byHeight,
    opacity: e.look.opacity / 100,
    lines: e.look.lines ?? (byHeight ? "contours" : "grid"),
    step: e.look.contourStep ?? contourStep(box.zMin, box.zMax),
  };
}

export interface PictureStyle extends AxisStyle {
  readonly size: Size;
  /** The colour bar lies below the picture instead of beside it. */
  readonly flatBar?: boolean;
  /** Room for buttons over the picture: top, right, bottom, left. */
  readonly margin?: Room;
  readonly showAxes?: boolean;
  readonly showBar?: boolean;
  readonly showHandle?: boolean;
  /** Width of the cut line. */
  readonly cutWidth?: number;
  readonly fit?: Fit;
  /** A point of the surface in the middle of an enlarged picture. Lengths are given for its distance from the eye. */
  readonly middle?: Triple | null;
}

/** The colour of the section, or a free one if a surface has the same. Only with six surfaces there may be none. */
export function sectionColour(project: Project): number {
  const chosen = project.space.section?.colour ?? 2;
  const used = entriesOf(project, "space").flatMap((e) => (e.shape || !e.shown ? [] : [e.colour]));
  return used.includes(chosen) ? ([2, 3, 4, 5, 6, 1].find((c) => !used.includes(c)) ?? chosen) : chosen;
}

export interface SurfacePicture {
  readonly lens: Lens;
  readonly back: Mark[];
  readonly front: Mark[];
  readonly scene: SurfaceScene;
  /** Where the section can be taken hold of, and the way of one unit of its offset on the screen. */
  readonly handle: { readonly at: Point; readonly way: Point } | null;
}

/** Room around the box for its numbers and the colour bar. */
function roomFor(project: Project, barred: boolean, { size, fontSize, showAxes = true, flatBar = false, margin = [0, 0, 0, 0] }: PictureStyle): Room {
  const boxed = showAxes && project.space.axes === "box";
  // In a small window with large text the picture is more important than the room for every number.
  const [side, foot] = [Math.min((boxed ? 3.6 : 1.8) * fontSize, 0.14 * size.width), Math.min((boxed ? 2.6 : 1.6) * fontSize, 0.12 * size.height)];
  return [
    margin[0] + 1.2 * fontSize,
    Math.max(side, margin[1]) + (barred && !flatBar ? 2.2 * fontSize : 0),
    margin[2] + foot + (barred && flatBar ? 2.8 * fontSize : 0),
    margin[3] + side,
  ];
}

const barOf = (surfaces: readonly Surface[]) => surfaces.find((s) => s.byHeight && !s.stale) ?? null;

/** Height that a figure of this width needs for the whole box as it is seen, with its numbers and no empty ground. */
export function heightFor(project: Project, surfaces: readonly Surface[], style: PictureStyle): number {
  const { box, camera, scale } = project.space;
  const { width } = style.size;
  const size = { width, height: 100 * width };
  const room = roomFor(project, (style.showBar ?? true) && barOf(surfaces) !== null, { ...style, size });
  const lens = new Lens({ ...camera, zoom: 1, right: 0, down: 0 }, size, box, isFitted(scale, box), room, "this view");
  const rows = cornersOf(box).map((p) => lens.see(p)[1]);
  const height = Math.max(...rows) - Math.min(...rows) + room[0] + room[2];
  return Math.min(1.4 * width, Math.max(0.4 * width, height));
}

export function surfacePicture(project: Project, surfaces: readonly Surface[], cuts: readonly CutLine[], style: PictureStyle): SurfacePicture {
  const { size, colours, showAxes = true, showBar = true, showHandle = true, flatBar = false, margin = [0, 0, 0, 0], line = 1 } = style;
  const { box, camera, axes, scale } = project.space;
  const section = project.space.section && { ...project.space.section, colour: sectionColour(project) };
  const barred = showBar ? barOf(surfaces) : null;
  const boxed = showAxes && axes === "box";
  const room = roomFor(project, barred !== null, style);
  const lens = new Lens(camera, size, box, isFitted(scale, box), room, style.fit);
  const back: Mark[] = [];
  const front: Mark[] = [];
  if (boxed) {
    const marks = boxMarks(lens, style);
    back.push(...marks.back);
    front.push(...marks.front);
  } else if (showAxes && axes === "cross") front.push(...crossMarks(lens, style));

  const frame = section ? frameOf(section, box) : null;
  let handle: SurfacePicture["handle"] = null;
  if (section && frame && frame.outline.length > 2) {
    handle = handleOf(section, frame.outline, lens);
    if (showHandle && handle) front.push(...handleMarks(section, handle, lens, style, margin[1]));
  }
  if (showAxes && axes !== "none" && camera.zoom > 1.2 && fewNumbers(front, size)) front.push(...lengthMarks(lens, style, margin, barred !== null && flatBar, style.middle ?? null));
  if (barred) front.push(...barMarks(barred, [box.zMin, box.zMax], style, margin));
  const steps = ticksOf(box).map((t) => t.step) as unknown as Triple;
  return {
    lens,
    back,
    front,
    handle,
    scene: {
      lens,
      surfaces,
      section,
      outline: frame?.outline ?? [],
      plane: frame?.plane ?? null,
      cuts,
      colours,
      axes: showAxes && axes === "cross" ? crossLines(box) : [],
      line: style.cutWidth ?? 3.2 * line,
      thin: line,
      heights: [box.zMin, box.zMax],
      grid: steps,
      hatch: Math.round(Math.min(40, Math.max(10, lens.scale / camera.zoom / 8))),
    },
  };
}

/** The corner of the frame that is nearest to the eye, and the way on the screen when the plane moves by 1. */
function handleOf(section: Section, outline: readonly Triple[], lens: Lens): { at: Point; way: Point } {
  const corner = outline.reduce((a, b) => (lens.see(b)[2] < lens.see(a)[2] ? b : a));
  const { normal } = section;
  const [low, high] = offsets(normal, lens.box);
  const by = (high - low) / 1000 / dot(normal, normal);
  const [from, to] = [lens.see(corner), lens.see([corner[0] + normal[0] * by, corner[1] + normal[1] * by, corner[2] + normal[2] * by])];
  const unit = 1000 / (high - low);
  return { at: [from[0], from[1]], way: [(to[0] - from[0]) * unit, (to[1] - from[1]) * unit] };
}

/** Least distance of a text from the border of the picture. */
const EDGE = 6;

function handleMarks(section: Section, { at: [x, y], way }: { at: Point; way: Point }, lens: Lens, { size, colours, fontSize, measure, line = 1 }: PictureStyle, right: number): Mark[] {
  const [low, high] = offsets(section.normal, lens.box);
  const length = Math.hypot(...way) * (high - low);
  // Seen from straight above there is no way in which it could be drawn.
  const marks: Mark[] = [];
  if (length > 20) {
    const u: Point = [(way[0] * (high - low)) / length, (way[1] * (high - low)) / length];
    const tip = (s: number) => {
      const [tx, ty] = [x + 34 * s * u[0], y + 34 * s * u[1]];
      const wing = (k: number) => [tx - s * 7 * u[0] + k * 5 * u[1], ty - s * 7 * u[1] - k * 5 * u[0]];
      return [...wing(1), tx, ty, ...wing(-1)];
    };
    marks.push({ kind: "path", lines: [[x - 34 * u[0], y - 34 * u[1], x + 34 * u[0], y + 34 * u[1]], tip(1), tip(-1)], stroke: colours.ink, width: 1.75 * line });
  }
  const r = 6.5;
  marks.push({ kind: "path", lines: [[x - r, y - r, x + r, y - r, x + r, y + r, x - r, y + r]], closed: true, fill: colours.ink, stroke: colours.paper, width: 2 });
  // Letters as in formulas, and the digits of the field in the list.
  const decimals = decimalsOf(stepOf({ name: "", value: 0, min: low, max: high }));
  const pieces = sectionName(section, decimals).split(/([xyz])/).filter((t) => t !== "");
  const isName = (t: string) => /^[xyz]$/.test(t);
  const widths = pieces.map((t) => (isName(t) ? 1.2 * measure(t, "name") + 0.1 * fontSize : measure(t)));
  const whole = widths.reduce((a, b) => a + b, 0);
  // On the other side where buttons or the edge of the window would cover it.
  const sides = [x + 16, x - 16 - whole].filter((left) => left >= EDGE && left + whole <= size.width - right);
  // With room at neither side it stands below the arrows or above them. One that is wider than the window would lose its end
  // or its sign and say something else; the list has it as a whole.
  const inside = x >= 0 && x <= size.width && y >= 0 && y <= size.height;
  if (!inside || (sides.length === 0 && whole > size.width - 2 * EDGE)) return marks;
  const beside = sides.length > 0;
  const under = y + 34 + 1.6 * fontSize;
  const level = beside ? y + 1.6 * fontSize : under < size.height - EDGE ? under : y - 34 - 0.8 * fontSize;
  let at = beside ? sides[0] : Math.min(Math.max(EDGE, x - whole / 2), size.width - EDGE - whole);
  pieces.forEach((text, i) => {
    marks.push({ kind: "text", at: [at, level], text, size: isName(text) ? 1.2 * fontSize : fontSize, fill: colours.ink, halo: colours.paper, ...(isName(text) && { font: "name" as const }) });
    at += widths[i];
  });
  return marks;
}

/** Fewer than two numbers of the axes are left in the window, as in an enlarged picture. */
function fewNumbers(marks: readonly Mark[], { width, height }: Size): boolean {
  const seen = marks.filter((m) => m.kind === "text" && m.font !== "name" && m.at[0] > 0 && m.at[0] < width && m.at[1] > 0 && m.at[1] < height);
  return seen.length < 2;
}

/** Bars of a round length for the axes, parallel to the picture. Axes with the same scale have one together. */
function lengthMarks(lens: Lens, { size, colours, fontSize, line = 1 }: PictureStyle, margin: Room, overBar: boolean, middle: Triple | null): Mark[] {
  const { stretch } = lens;
  const pixels = middle ? lens.scaleAt(middle) : lens.scale;
  const groups: { names: string[]; stretch: number }[] = [];
  stretch.forEach((s, d) => {
    const same = groups.find((g) => Math.abs(g.stretch / s - 1) < 1e-9);
    if (same) same.names.push("xyz"[d]);
    else groups.push({ names: ["xyz"[d]], stretch: s });
  });
  const left = 1.2 * fontSize + margin[3];
  const bottom = size.height - margin[2] - (overBar ? 4.4 : 1.2) * fontSize;
  return groups.reverse().flatMap(({ names, stretch: s }, i): Mark[] => {
    const [unit, y] = [roundBelow(Math.min(12 * fontSize, 0.4 * size.width) / (pixels * s)), bottom - 1.9 * i * fontSize];
    const wide = unit * pixels * s;
    const which = groups.length === 1 ? "" : `along ${names.join(" and ")}: `;
    return [
      { kind: "path", lines: [[left, y - 6, left, y, left + wide, y, left + wide, y - 6]], stroke: colours.ink, width: 1.5 * line },
      { kind: "text", at: [left, y - 0.6 * fontSize], text: `${which}${number(unit)}`, size: fontSize, fill: colours.ink, halo: colours.paper },
    ];
  });
}

/** "z = 1.5", or "x + 2y = 1" for a slanted plane. With `decimals`, so many digits as long as they give the exact value. */
export function sectionName(section: Pick<Section, "normal" | "offset">, decimals?: number): string {
  const axis = axisOf(section);
  const fixed = decimals === undefined ? "" : section.offset.toFixed(decimals);
  const offset = fixed !== "" && Number(fixed) === section.offset ? fixed.replace("-", "\u2212") : number(section.offset, 5);
  if (axis !== null) return `${"xyz"[axis]} = ${offset}`;
  const terms = section.normal.flatMap((n, d) => (n === 0 ? [] : [[n, "xyz"[d]] as const]));
  const text = terms.map(([n, letter], i) => {
    const factor = Math.abs(n) === 1 ? "" : number(Math.abs(n), 4);
    const sign = i === 0 ? (n < 0 ? "\u2212" : "") : n < 0 ? " \u2212 " : " + ";
    return `${sign}${factor}${factor.includes("\u00d7") ? " " : ""}${letter}`;
  });
  return `${text.join("")} = ${offset}`;
}

/** The colours of the heights, with a line for every contour. */
function barMarks(surface: Surface, [low, high]: readonly [number, number], { size, colours, fontSize, flatBar, measure, line = 1 }: PictureStyle, margin: Room): Mark[] {
  const marks: Mark[] = [];
  const parts = 64;
  const step = stepFor(high - low, 4);
  const values = Array.from({ length: Math.floor(high / step + 1e-9) - Math.ceil(low / step - 1e-9) + 1 }, (_, i) => (Math.ceil(low / step - 1e-9) + i) * step);
  const contours: number[] = [];
  if (surface.lines === "contours" && (high - low) / surface.step < 60) {
    for (let k = Math.ceil(low / surface.step + 1e-9); k * surface.step < high - 1e-9 * surface.step; k++) contours.push((k * surface.step - low) / (high - low));
  }
  const share = (v: number) => (v - low) / (high - low);
  const thick = 1.1 * fontSize;
  let rectangle: (from: number, to: number) => number[];
  let at: (s: number) => { line: number[]; text: Point; anchor: "middle" | "start" };
  if (flatBar) {
    const [left, width, top] = [1.6 * fontSize, size.width - 3.2 * fontSize, size.height - 2.4 * fontSize - margin[2]];
    rectangle = (a, b) => [left + a * width, top, left + b * width, top, left + b * width, top + thick, left + a * width, top + thick];
    at = (s) => ({ line: [left + s * width, top, left + s * width, top + thick], text: [left + s * width, top + thick + fontSize], anchor: "middle" });
  } else {
    const height = Math.min(15 * fontSize, 0.4 * size.height);
    const widest = Math.max(...values.map((v) => measure(label(v, step))));
    const [left, bottom] = [size.width - widest - thick - 1.4 * fontSize, size.height - 2.5 * fontSize];
    rectangle = (a, b) => [left, bottom - a * height, left + thick, bottom - a * height, left + thick, bottom - b * height, left, bottom - b * height];
    at = (s) => ({ line: [left, bottom - s * height, left + thick, bottom - s * height], text: [left + thick + 0.5 * fontSize, bottom - s * height + 0.35 * fontSize], anchor: "start" });
  }
  for (let i = 0; i < parts; i++) marks.push({ kind: "path", lines: [rectangle(i / parts, (i + 1) / parts)], closed: true, fill: mapColour((i + 0.5) / parts, colours), joined: true });
  marks.push({ kind: "path", lines: contours.map((s) => at(s).line), stroke: colours.ink, width: 0.75 * line, opacity: 0.6 });
  marks.push({ kind: "path", lines: [rectangle(0, 1)], closed: true, stroke: colours.edge, width: line });
  for (const v of values) {
    const { text, anchor } = at(share(v));
    marks.push({ kind: "text", at: text, text: label(v, step), size: fontSize, fill: colours.ink2, anchor, halo: colours.paper });
  }
  return marks;
}

/**
 * The same picture without a graphics card: triangles far to near, and the lines of the section over them. The meshes
 * must be coarse.
 */
export function simplePicture({ lens, scene }: SurfacePicture, coarse: ReadonlyMap<number, SurfaceResult>): Mark[] {
  const { section, colours, surfaces, cuts, outline, line, thin } = scene;
  const side = section?.hide === "below" ? -1 : 1;
  const hidden = section && section.hide !== "nothing" ? (p: Triple) => side * (dot(p, section.normal) - section.offset) > 0 : undefined;
  const painted = surfaces.flatMap((s) => {
    const result = coarse.get(s.id);
    return result ? [{ result, colour: s.colour, byHeight: s.byHeight, hidden }] : [];
  });
  const marks = paintedSurfaces(painted, lens, colours);
  const way = (points: readonly Triple[]) => points.flatMap((p) => lens.see(p).slice(0, 2));
  marks.push({ kind: "path", lines: scene.axes.map(way), stroke: colours.axis, width: 1.5 * thin });
  if (section) {
    marks.push({ kind: "path", lines: [way(outline)], closed: true, stroke: colours.ink, width: 1.5 * thin });
    const colour = colours[curveNames[section.colour - 1]];
    for (const { enclosed } of cuts) if (enclosed && scene.plane) marks.push(...cellMarks(enclosed, scene.plane, lens, colour, line));
    const lines = cuts.flatMap(({ cut, enclosed }) => (cut && !enclosed ? joined(cut).map((l) => way(l.map((p) => fromShares(cut.settings.box, p)))) : []));
    marks.push({ kind: "path", lines, stroke: colour, width: line, dotted: true });
  }
  return marks;
}

/** The undecided cells of the plotter in the plane of the section, widened to the width of the line. */
function cellMarks({ cells, settings: { view, depth } }: PlotResult, { origin, u, v }: SectionPlane, lens: Lens, colour: string, line: number): Mark[] {
  const n = 2 ** depth;
  const at = (c: number, r: number): Triple => {
    const [s, t] = [view.xMin + (c / n) * (view.xMax - view.xMin), view.yMin + (r / n) * (view.yMax - view.yMin)];
    return [origin[0] + s * u[0] + t * v[0], origin[1] + s * u[1] + t * v[1], origin[2] + s * u[2] + t * v[2]];
  };
  const { box } = lens;
  const marks: Mark[] = [];
  for (let i = 0; i < cells.length; i += 2) {
    const [c, r] = [cells[i], cells[i + 1]];
    const [x, y, z] = at(c + 0.5, r + 0.5);
    if (x < box.xMin || x > box.xMax || y < box.yMin || y > box.yMax || z < box.zMin || z > box.zMax) continue;
    const corners = [[c, r], [c + 1, r], [c + 1, r + 1], [c, r + 1]].map(([a, b]) => lens.see(at(a, b)));
    const [xs, ys] = [corners.map((p) => p[0]), corners.map((p) => p[1])];
    const [left, right, top, bottom] = [Math.min(...xs) - line / 2, Math.max(...xs) + line / 2, Math.min(...ys) - line / 2, Math.max(...ys) + line / 2];
    // One area each: thousands of overlapping borders in one path take seconds.
    marks.push({ kind: "path", lines: [[left, top, right, top, right, bottom, left, bottom]], closed: true, fill: colour });
  }
  return marks;
}

// Shapes -------------------------------------------------------------------------------------------

export interface ShapePicture {
  readonly lens: Lens;
  readonly marks: Mark[];
}

/** One of the two pictures of a shape. Both have the same scale, so that they can be compared. */
export function shapePicture(which: "projection" | "slice", project: Project, colour: number, result: PolytopeResult, style: PictureStyle): ShapePicture {
  const { size, colours, fontSize, margin = [0, 0, 0, 0], line = 1, showBar = true } = style;
  const { circumradius: r, eye = 0 } = result.settings;
  const reach = reachOf(r, eye, result.settings.dimension);
  const half = 0.7 * reach;
  const box = { xMin: -half, xMax: half, yMin: -half, yMax: half, zMin: -half, zMax: half };
  const foot = showBar ? 3 * fontSize : fontSize;
  const lens = new Lens(project.space.camera, size, box, false, [margin[0] + fontSize, margin[1] + fontSize, margin[2] + foot, margin[3] + fontSize]);
  const look = { colours, colour, line };
  const marks = which === "projection" ? projectionMarks(result, lens, look) : result.slice ? sliceMarks(result.slice, lens, look) : [];
  if (!showBar) return { lens, marks };
  // A length in the plane through the centre, parallel to the picture.
  const unit = roundBelow(size.width / 4 / (lens.scale * lens.stretch[0]));
  const pixels = unit * lens.scale * lens.stretch[0];
  const [right, bottom] = [size.width - 1.4 * fontSize - margin[1], size.height - 1.2 * fontSize - margin[2]];
  if (pixels > 8 && pixels < size.width) {
    marks.push({ kind: "path", lines: [[right - pixels, bottom - 6, right - pixels, bottom, right, bottom, right, bottom - 6]], stroke: colours.ink, width: 1.5 * line });
    marks.push({ kind: "text", at: [right - pixels / 2, bottom - 0.6 * fontSize], text: number(unit), size: fontSize, fill: colours.ink, anchor: "middle", halo: colours.paper });
  }
  if (which === "projection") {
    const name = result.settings.dimension === 4 ? "s" : `x${result.settings.dimension}`;
    const [low, high] = [number(-r, 3), number(r, 3)];
    const left = 1.4 * fontSize + style.measure(low) + 0.6 * fontSize;
    const width = Math.min(9.5 * fontSize, size.width - left - pixels - 7 * fontSize);
    if (width > 3 * fontSize) {
      for (let i = 0; i < 32; i++) {
        const [a, b] = [left + (i / 32) * width, left + ((i + 1) / 32) * width];
        marks.push({ kind: "path", lines: [[a, bottom - fontSize, b, bottom - fontSize, b, bottom, a, bottom]], closed: true, fill: depthColour((i + 0.5) / 32, colours), joined: true });
      }
      marks.push({ kind: "text", at: [left - 0.6 * fontSize, bottom - 0.1 * fontSize], text: low, size: fontSize, fill: colours.ink2, anchor: "end" });
      marks.push({ kind: "text", at: [left + width + 0.6 * fontSize, bottom - 0.1 * fontSize], text: high, size: fontSize, fill: colours.ink2 });
      marks.push({ kind: "text", at: [left + width + 1.4 * fontSize + style.measure(high), bottom - 0.1 * fontSize], text: name, size: 1.3 * fontSize, fill: colours.ink, font: "name" });
    }
  }
  return { lens, marks };
}
