// Project files. docs/PROJECT_FORMAT.md is the description; the tests compare its example.
import { polytopeKinds, type PolytopeKind, type View } from "../engine/types.ts";
import { readData, writeData } from "../data/data.ts";
import { FileError, LONGEST, oneLine, readSections, type Section } from "../files/lines.ts";
import { readRun, writeRun } from "../simulate/saved.ts";
import { readSystem, writeSystem } from "../simulate/system.ts";
import {
  changeParameter,
  entriesOf,
  isEmpty,
  LEAST_DEPTH,
  lineWidths,
  LONGEST_FORMULA,
  MOST_DEPTH,
  MOST_EQUATIONS,
  newEquation,
  newProject,
  pictures,
  type Equation,
  type Project,
} from "./project.ts";
import {
  firstLook,
  LEAST_CELLS,
  LEAST_DIMENSION,
  LEAST_ZOOM,
  MOST_CELLS,
  MOST_DIMENSION,
  MOST_ZOOM,
  newShape,
  onlyInFour,
  opacities,
  planesOf,
  turned,
  wrapped,
  type Look,
  type Section as Cut,
  type Shape,
  type Space,
} from "./space.ts";
import { each, either, NUMBER, numbers, oneNumber, oneOf, range, within } from "./values.ts";

/**
 * Version 2 added space. A project without anything in space is still written as version 1, with `tiles = selected` as in
 * version 2; the first applications skip that word and take the first equation. Version 3 added systems, data and their
 * pictures, and is written only for projects that have one of them.
 */
export const PROJECT_VERSION = 3;
const MOST_PARAMETERS = 200;
/** A letter, or the start value of a system that a slider gives, such as `x(0)` and `x'(0)`. */
const parameterHeading = new RegExp(`^parameter (\\p{L}[\\p{L}\\p{N}_]{0,40}(?:'{0,3}\\(${NUMBER}\\))?)$`, "u");

export interface Versions {
  readonly application: string;
  readonly engine: string;
}

/**
 * `view` is what the plot shows; `project.camera` alone does not say how wide the plot is. `run` is the state of a run of
 * the system. It is left out if the file would become too large to be opened; the run can be computed again.
 */
export function writeProject(project: Project, view: View | null, versions: Versions, run: Uint8Array | null = null): string {
  const chosen = project.equations.findIndex((e) => e.id === project.tilesOf);
  const tiles = project.tilesOf === null ? "off" : chosen < 0 ? "selected" : chosen + 1;
  const spatial = project.picture === "space" || entriesOf(project, "space").length > 0;
  const further = project.system !== null || project.data !== null || project.picture === "simulate" || project.picture === "data";
  const lines = [
    `cartesian-project ${further ? 3 : spatial ? 2 : 1}`,
    `title = ${oneLine(project.title)}`,
    `application = ${versions.application}`,
    `engine = ${versions.engine}`,
    "",
    "[view]",
  ];
  if (view) lines.push(`x = ${view.xMin} to ${view.xMax}`, `y = ${view.yMin} to ${view.yMax}`);
  lines.push(`grid = ${project.grid ? "on" : "off"}`, `tiles = ${tiles}`);
  if (spatial || further) lines.push(`picture = ${project.picture}`);
  if (spatial) lines.push(...writeSpace(project.space));
  if (project.system) lines.push("", ...writeSystem(project.system, project.runView));
  if (project.data) lines.push("", ...writeData(project.data, project.dataView));
  project.equations.forEach((e, i) => {
    if (e.shape) {
      lines.push("", `[shape ${i + 1}]`, ...writeShape(e.shape), `colour = ${e.colour}`, `shown = ${e.shown ? "yes" : "no"}`);
      return;
    }
    lines.push(
      "",
      `[equation ${i + 1}]`,
      `formula = ${oneLine(e.text)}`,
      `colour = ${e.colour}`,
      `line = ${e.width ?? "auto"}`,
      `shown = ${e.shown ? "yes" : "no"}`,
      `method = ${e.method}`,
      `depth = ${e.depth ?? "auto"}`,
    );
    if (e.place === "space") lines.push("place = space", ...writeLook(e.look));
  });
  for (const p of project.parameters) {
    lines.push("", `[parameter ${p.name}]`, `value = ${p.value}`, `range = ${p.min} to ${p.max}`);
  }
  const text = `${lines.join("\n")}\n`;
  if (!project.system || !run) return text;
  const whole = `${text}\n${writeRun(run).join("\n")}\n`;
  // The application counts bytes when it opens a file, not characters.
  return new TextEncoder().encode(whole).length <= LONGEST ? whole : text;
}

function writeSpace({ box, autoZ, camera, axes, scale, section }: Space): string[] {
  const lines = [
    "",
    "[space]",
    `x = ${box.xMin} to ${box.xMax}`,
    `y = ${box.yMin} to ${box.yMax}`,
    `z = ${box.zMin} to ${box.zMax}`,
    `z-range = ${autoZ ? "auto" : "fixed"}`,
    `direction = ${camera.direction}`,
    `elevation = ${camera.elevation}`,
    `zoom = ${camera.zoom}`,
    `shift = ${camera.right} ${camera.down}`,
    `projection = ${camera.perspective ? "perspective" : "parallel"}`,
    `axes = ${axes}`,
    `scale = ${scale ?? "auto"}`,
  ];
  if (section) {
    lines.push(
      "",
      "[section]",
      `normal = ${section.normal.join(" ")}`,
      `offset = ${section.offset}`,
      `hide = ${section.hide}`,
      `hatch = ${section.hatch ? "yes" : "no"}`,
      `colour = ${section.colour}`,
    );
  }
  return lines;
}

const writeLook = (look: Look) => [
  `colouring = ${look.colouring ?? "auto"}`,
  `opacity = ${look.opacity}`,
  `lines = ${look.lines ?? "auto"}`,
  `contour-step = ${look.contourStep ?? "auto"}`,
  `cells = ${look.cells ?? "auto"}`,
];

/** Axes are numbered from 1 in the file. */
const writeShape = (s: Shape) => [
  `kind = ${s.kind}`,
  `dimension = ${s.dimension}`,
  `size = ${s.size}`,
  `turns = ${s.turns.map((t) => `${t.from + 1}-${t.to + 1} ${t.angle}`).join(", ") || "none"}`,
  `planes = ${s.chosen.map(([a, b]) => `${a + 1}-${b + 1}`).join(", ") || "none"}`,
  `slices = ${s.slices.join(" ")}`,
  `eye = ${s.eye}`,
];

/**
 * Reads a project file that may be foreign or damaged. Whatever makes no sense is left out and named in
 * `notes` with its line; the file never changes what is not described. Throws a `FileError` if
 * nothing can be used. `run` is the state of a run that was saved with the system.
 */
export function readProject(text: string): { project: Project; notes: string[]; versions: Partial<Versions>; run: Uint8Array<ArrayBuffer> | null } {
  const notes: string[] = [];
  const sections = readSections(text, "cartesian-project", PROJECT_VERSION, notes);
  let project = newProject();
  const versions: { application?: string; engine?: string } = {};
  let tiles = "selected";
  let pictured = false;
  const equations: Equation[] = [];
  /** The same with a gap for every one that was skipped, because `tiles` counts all of the file. */
  const numbered: (Equation | null)[] = [];
  let parameters = 0;
  let run: Uint8Array<ArrayBuffer> | null = null;
  /** A system, its run and a table of data can be in a file once. */
  const taken = new Set<string>();

  for (const section of sections) {
    const { heading, line } = section;
    const equation = /^(equation|shape) \d{1,3}$/.exec(heading);
    const parameter = parameterHeading.exec(heading);
    if (heading === "") {
      each(section, notes, {
        title: (v) => ((project = { ...project, title: v.slice(0, 120) || "Untitled" }), true),
        application: (v) => ((versions.application = v.slice(0, 40)), true),
        engine: (v) => ((versions.engine = v.slice(0, 40)), true),
      });
    } else if (heading === "view") {
      let [x, y]: (([number, number] | null) | undefined)[] = [];
      each(section, notes, {
        x: (v) => (x = range(v)) !== null,
        y: (v) => (y = range(v)) !== null,
        grid: (v) => {
          const grid = either(v, "on", "off");
          if (grid !== null) project = { ...project, grid };
          return grid !== null;
        },
        tiles: (v) => {
          if (!/^(?:off|selected|[1-9]|1[0-2])$/.test(v)) return false;
          tiles = v;
          return true;
        },
        picture: (v) => {
          const picture = oneOf(v, pictures);
          if (picture) project = { ...project, picture };
          pictured ||= picture !== null;
          return picture !== null;
        },
      });
      if (x && y) project = { ...project, range: { xMin: x[0], xMax: x[1], yMin: y[0], yMax: y[1] } };
    } else if (heading === "space") {
      project = { ...project, space: readSpace(section, notes, project.space) };
    } else if (heading === "section") {
      project = { ...project, space: { ...project.space, section: readSection(section, notes) } };
    } else if ((heading === "system" || heading === "data" || heading === "run") && !taken.has(heading)) {
      taken.add(heading);
      if (heading === "run") run = readRun(section, notes);
      else if (heading === "system") project = { ...project, ...readSystem(section, notes) };
      else project = { ...project, ...readData(section, notes) };
    } else if (equation) {
      const place = equation[1] === "shape" || section.entries.some((x) => x.key === "place" && x.value === "space") ? "space" : "plane";
      if (equations.filter((e) => e.place === place).length === MOST_EQUATIONS) {
        notes.push(`Line ${line}: only ${MOST_EQUATIONS} equations fit into ${place === "plane" ? "the plane" : "space"}. This one was skipped.`);
        numbered.push(null);
        continue;
      }
      let e = newEquation("", equations, place);
      if (equation[1] === "shape") {
        const { shape, colour, shown } = readShape(section, notes);
        e = { ...e, shape, colour: colour ?? e.colour, shown };
        equations.push(e);
        numbered.push(e);
        continue;
      }
      let look = firstLook;
      const auto = <K extends keyof Look>(key: K, read: (v: string) => Look[K]) => (v: string) => {
        const value = v === "auto" ? firstLook[key] : read(v);
        if (value !== null) look = { ...look, [key]: value };
        return v === "auto" || value !== null;
      };
      each(section, notes, {
        formula: (v) => {
          if ([...v].length > LONGEST_FORMULA) return false;
          e = { ...e, text: v };
          return true;
        },
        colour: (v) => {
          if (/^[1-6]$/.test(v)) e = { ...e, colour: Number(v) };
          return /^[1-6]$/.test(v);
        },
        line: (v) => {
          const width = lineWidths.find((w) => String(w) === v) ?? null;
          e = { ...e, width };
          return width !== null || v === "auto";
        },
        shown: (v) => {
          const shown = either(v, "yes", "no");
          if (shown !== null) e = { ...e, shown };
          return shown !== null;
        },
        method: (v) => {
          if (v !== "interval" && v !== "affine") return false;
          e = { ...e, method: v };
          return true;
        },
        depth: (v) => {
          if (v === "auto") return true;
          const depth = /^\d{1,2}$/.test(v) ? Number(v) : 0;
          if (depth < LEAST_DEPTH || depth > MOST_DEPTH) return false;
          e = { ...e, depth };
          return true;
        },
        place: (v) => v === "plane" || v === "space",
        ...(place === "space" && {
          colouring: auto("colouring", (v) => oneOf(v, ["height", "plain"])),
          opacity: (v) => {
            const opacity = opacities.find((o) => String(o) === v);
            if (opacity) look = { ...look, opacity };
            return opacity !== undefined;
          },
          lines: auto("lines", (v) => oneOf(v, ["contours", "grid", "triangles", "none"])),
          "contour-step": auto("contourStep", (v) => within(v, Number.MIN_VALUE, Number.MAX_VALUE)),
          cells: auto("cells", (v) => (/^\d+$/.test(v) ? within(v, LEAST_CELLS, MOST_CELLS) : null)),
        }),
      });
      e = { ...e, look };
      numbered.push(e.text === "" ? null : e);
      if (e.text === "") notes.push(`Line ${line}: the equation has no formula and was skipped.`);
      else equations.push(e);
    } else if (parameter && ++parameters <= MOST_PARAMETERS) {
      const name = parameter[1];
      let bounds: [number, number] | null = null;
      let value: number | null = null;
      each(section, notes, {
        value: (v) => {
          const number = oneNumber.test(v) ? Number(v) : Number.NaN;
          if (Number.isFinite(number)) value = number;
          return Number.isFinite(number);
        },
        range: (v) => (bounds = range(v)) !== null,
      });
      if (bounds) project = changeParameter(project, name, { min: bounds[0], max: bounds[1] });
      if (value !== null) project = changeParameter(project, name, { value });
    } else {
      notes.push(`Line ${line}: the part "${heading.slice(0, 40)}" is not known and was skipped.`);
    }
  }
  project = { ...project, equations };
  if (isEmpty(project)) throw new FileError("The file contains no equation.");
  const flat = equations.filter((e) => e.place === "plane");
  // Versions before `selected` wrote a number also if nobody had chosen one. With one equation in the plane both say the
  // same, and the tiles shall go on to the next one that is added. Without any, those versions wrote `off`.
  const chosen = flat.length > 1 ? flat.find((e) => e === numbered[Number(tiles) - 1]) : undefined;
  const tilesOf = tiles === "off" && flat.length > 0 ? null : (chosen?.id ?? "selected");
  // A file that does not say what is open.
  if (flat.length === 0 && !pictured) project = { ...project, picture: equations.length > 0 ? "space" : project.system ? "simulate" : "data" };
  return { project: { ...project, tilesOf }, notes: shorten(notes), versions, run: project.system && run };
}

function readSpace(section: Section, notes: string[], start: Space): Space {
  let { box, camera } = start;
  let { autoZ, axes, scale } = start;
  let zGiven = false;
  const side = (low: "xMin" | "yMin" | "zMin", high: "xMax" | "yMax" | "zMax") => (v: string) => {
    const ends = range(v);
    if (ends) box = { ...box, [low]: ends[0], [high]: ends[1] };
    if (ends && low === "zMin") zGiven = true;
    return ends !== null;
  };
  each(section, notes, {
    x: side("xMin", "xMax"),
    y: side("yMin", "yMax"),
    z: side("zMin", "zMax"),
    "z-range": (v) => {
      const auto = either(v, "auto", "fixed");
      if (auto !== null) autoZ = auto;
      return auto !== null;
    },
    direction: (v) => {
      const direction = numbers(v, 1)?.[0];
      if (direction !== undefined) camera = { ...camera, direction: wrapped(direction) };
      return direction !== undefined;
    },
    elevation: (v) => {
      const elevation = within(v, -90, 90);
      if (elevation !== null) camera = { ...camera, elevation };
      return elevation !== null;
    },
    zoom: (v) => {
      const zoom = within(v, LEAST_ZOOM, MOST_ZOOM);
      if (zoom !== null) camera = { ...camera, zoom };
      return zoom !== null;
    },
    shift: (v) => {
      const shift = numbers(v, 2);
      if (!shift?.every((s) => Math.abs(s) < 1000)) return false;
      camera = { ...camera, right: shift[0], down: shift[1] };
      return true;
    },
    projection: (v) => {
      const perspective = either(v, "perspective", "parallel");
      if (perspective !== null) camera = { ...camera, perspective };
      return perspective !== null;
    },
    axes: (v) => {
      const chosen = oneOf(v, ["box", "cross", "none"]);
      if (chosen) axes = chosen;
      return chosen !== null;
    },
    scale: (v) => {
      scale = oneOf(v, ["true", "fit"]);
      return scale !== null || v === "auto";
    },
  });
  // Fixed without a range means nothing.
  return { ...start, box, camera, autoZ: autoZ || !zGiven, axes, scale };
}

function readSection(section: Section, notes: string[]): Cut {
  let cut: Cut = { normal: [0, 0, 1], offset: 0, hide: "above", hatch: true, colour: 2 };
  each(section, notes, {
    normal: (v) => {
      const list = numbers(v, 3);
      if (!list || !(Math.hypot(...list) > 1e-9) || !(Math.hypot(...list) < 1e9)) return false;
      cut = { ...cut, normal: [list[0], list[1], list[2]] };
      return true;
    },
    offset: (v) => {
      const offset = numbers(v, 1)?.[0];
      if (offset !== undefined) cut = { ...cut, offset };
      return offset !== undefined;
    },
    hide: (v) => {
      const hide = oneOf(v, ["above", "below", "nothing"]);
      if (hide) cut = { ...cut, hide };
      return hide !== null;
    },
    hatch: (v) => {
      const hatch = either(v, "yes", "no");
      if (hatch !== null) cut = { ...cut, hatch };
      return hatch !== null;
    },
    colour: (v) => {
      if (/^[1-6]$/.test(v)) cut = { ...cut, colour: Number(v) };
      return /^[1-6]$/.test(v);
    },
  });
  return cut;
}

function readShape(section: Section, notes: string[]): { shape: Shape; colour: number | null; shown: boolean } {
  let colour: number | null = null;
  let shown = true;
  // Kind and dimension decide what the other lines may say, wherever they stand.
  const value = (key: string) => section.entries.find((x) => x.key === key)?.value ?? "";
  const kindOf = (v: string) => oneOf(v, Object.keys(polytopeKinds) as PolytopeKind[]);
  const kind = kindOf(value("kind")) ?? "cube";
  const dimensionOf = (v: string) => {
    const n = /^\d+$/.test(v) ? within(v, LEAST_DIMENSION, MOST_DIMENSION) : null;
    return n !== null && onlyInFour(kind) && n !== 4 ? null : n;
  };
  let shape = newShape(kind, dimensionOf(value("dimension")) ?? 4);
  const planes = planesOf(shape.dimension);
  const planeOf = (text: string) => planes.find(([a, b]) => `${a + 1}-${b + 1}` === text) ?? null;
  each(section, notes, {
    kind: (v) => kindOf(v) !== null,
    dimension: (v) => dimensionOf(v) !== null,
    size: (v) => {
      const size = within(v, 1e-6, 1e6);
      if (size !== null) shape = { ...shape, size };
      return size !== null;
    },
    turns: (v) => {
      if (v === "none") return true;
      let next = shape;
      for (const part of v.split(",")) {
        const [name, angle, ...more] = part.trim().split(/\s+/);
        const [plane, number] = [planeOf(name), numbers(angle ?? "", 1)?.[0]];
        if (!plane || number === undefined || more.length > 0) return false;
        next = turned(next, plane, number);
      }
      shape = next;
      return true;
    },
    planes: (v) => {
      const list = v === "none" ? [] : v.split(",").map((p) => planeOf(p.trim()));
      if (!list.every((p) => p !== null)) return false;
      shape = { ...shape, chosen: list };
      return true;
    },
    slices: (v) => {
      const slices = numbers(v, shape.dimension - 3);
      if (slices) shape = { ...shape, slices };
      return slices !== null;
    },
    eye: (v) => {
      const eye = within(v, 0, 1e9);
      if (eye !== null) shape = { ...shape, eye };
      return eye !== null;
    },
    colour: (v) => {
      if (/^[1-6]$/.test(v)) colour = Number(v);
      return /^[1-6]$/.test(v);
    },
    shown: (v) => {
      const answer = either(v, "yes", "no");
      if (answer !== null) shown = answer;
      return answer !== null;
    },
  });
  // An eye inside the shape sees nothing.
  if (shape.eye !== 0 && shape.eye <= shape.size) shape = { ...shape, eye: newShape(shape.kind, shape.dimension, shape.size).eye };
  return { shape, colour, shown };
}

/** In the order of the lines. A file full of errors must not fill the window. */
function shorten(notes: string[]): string[] {
  const most = 8;
  const line = (note: string) => Number(/\d+/.exec(note)?.[0]);
  notes.sort((a, b) => line(a) - line(b));
  return notes.length <= most ? notes : [...notes.slice(0, most), `${notes.length - most} more lines were skipped.`];
}
