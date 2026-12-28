import type { Method, View } from "../engine/types.ts";
import type { Camera } from "../plot/view.ts";
import { firstLook, firstSpace, type Look, type Place, type Shape, type Space } from "./space.ts";

/** In the plane, and again in space. */
export const MOST_EQUATIONS = 6;
export const LEAST_DEPTH = 4;
export const MOST_DEPTH = 12;
export const lineWidths = [1, 2, 3, 4, 6] as const;
export const LONGEST_FORMULA = 1000;

export interface Equation {
  /** Stays the same while the equation is moved in the list. Not saved. */
  readonly id: number;
  readonly text: string;
  /** 1 to 6, the colour with this number of the palette. */
  readonly colour: number;
  readonly shown: boolean;
  /** Width of the line in pixels, or null for the one of the settings. */
  readonly width: number | null;
  readonly method: Method;
  /** Null: as fine as the pixels of the screen. */
  readonly depth: number | null;
  /** The picture in which it is drawn. `width`, `method` and `depth` belong to the plane, `look` to space. */
  readonly place: Place;
  readonly look: Look;
  /** An entry in space can be a shape instead of an equation. Its text is empty then. */
  readonly shape: Shape | null;
}

export interface Parameter {
  readonly name: string;
  readonly value: number;
  readonly min: number;
  readonly max: number;
}

/** Everything that a project file holds and that can be undone. */
export interface Project {
  /** Tells projects apart while undo leads from one to another. Not saved. */
  readonly document: number;
  readonly title: string;
  readonly equations: readonly Equation[];
  /** Values stay when a letter disappears from the equations, so that it comes back as it was. */
  readonly parameters: readonly Parameter[];
  /** Null until the size of the plot is known. */
  readonly camera: Camera | null;
  /** View of an opened file. It is fitted into the plot once and then becomes `camera`. */
  readonly range: View | null;
  readonly grid: boolean;
  /** The equation whose empty tiles are shown, or null. */
  readonly tilesOf: number | null;
  /** The picture that is open. */
  readonly place: Place;
  readonly space: Space;
}

let nextId = 1;
export const newId = () => nextId++;

export function newEquation(text: string, others: readonly Equation[] = [], place: Place = "plane"): Equation {
  const colour = [1, 2, 3, 4, 5, 6].find((c) => !others.some((e) => e.place === place && e.colour === c)) ?? 1;
  return { id: newId(), text, colour, shown: true, width: null, method: "interval", depth: null, place, look: firstLook, shape: null };
}

/** The entries of one picture, in their order. */
export const entriesOf = (project: Project, place: Place) => project.equations.filter((e) => e.place === place);

export function newProject(texts: readonly string[] = [], title = "Untitled"): Project {
  const equations: Equation[] = [];
  for (const text of texts) equations.push(newEquation(text, equations));
  return {
    document: newId(),
    title,
    equations,
    parameters: [],
    camera: null,
    range: null,
    grid: false,
    tilesOf: equations[0]?.id ?? null,
    place: "plane",
    space: firstSpace,
  };
}

export function changeEquation(project: Project, id: number, change: Partial<Omit<Equation, "id">>): Project {
  return { ...project, equations: project.equations.map((e) => (e.id === id ? { ...e, ...change } : e)) };
}

export function changeSpace(project: Project, change: Partial<Space>): Project {
  return { ...project, space: { ...project.space, ...change } };
}

/** The first equation of the plane gets the tiles. */
function withEquation(project: Project, equation: Equation): Project {
  const first = equation.place === "plane" && entriesOf(project, "plane").length === 0;
  return { ...project, equations: [...project.equations, equation], tilesOf: first ? equation.id : project.tilesOf };
}

/** Adds an equation or a shape to the picture that is open. */
export function addEquation(project: Project, text: string, shape: Shape | null = null): { project: Project; id: number | null } {
  if (entriesOf(project, project.place).length >= MOST_EQUATIONS) return { project, id: null };
  const equation = { ...newEquation(text, project.equations, project.place), shape };
  return { project: withEquation(project, equation), id: equation.id };
}

export function removeEquation(project: Project, id: number): Project {
  const equations = project.equations.filter((e) => e.id !== id);
  const next = equations.find((e) => e.place === "plane");
  return { ...project, equations, tilesOf: project.tilesOf === id ? (next?.id ?? null) : project.tilesOf };
}

/** Moves an equation up (-1) or down (1) in the list of its picture. Its number changes, its colour does not. */
export function moveEquation(project: Project, id: number, by: number): Project {
  const moved = project.equations.find((e) => e.id === id);
  if (!moved) return project;
  const list = entriesOf(project, moved.place);
  const other = list[list.indexOf(moved) + by];
  if (!other) return project;
  const rest = project.equations.filter((e) => e !== moved);
  rest.splice(rest.indexOf(other) + (by > 0 ? 1 : 0), 0, moved);
  return { ...project, equations: rest };
}

/** Takes an equation to the end of the list of the other picture and opens that one. Null if it is full. */
export function sendEquation(project: Project, id: number, place: Place): Project | null {
  const from = project.equations.find((e) => e.id === id);
  if (!from || from.place === place || entriesOf(project, place).length >= MOST_EQUATIONS) return null;
  const rest = removeEquation(project, id);
  const { colour } = newEquation("", rest.equations, place);
  return { ...withEquation(rest, { ...from, place, colour }), place };
}

export const defaultParameter = (name: string): Parameter => ({ name, value: 1, min: -10, max: 10 });

export function parameterOf(project: Project, name: string): Parameter {
  return project.parameters.find((p) => p.name === name) ?? defaultParameter(name);
}

/** Sets value or range of a letter. A value outside the range widens the range. */
export function changeParameter(project: Project, name: string, change: Partial<Omit<Parameter, "name">>): Project {
  const next = { ...parameterOf(project, name), ...change };
  if (![next.value, next.min, next.max, next.max - next.min].every(Number.isFinite) || next.min >= next.max) return project;
  if (change.value === undefined) next.value = Math.min(next.max, Math.max(next.min, next.value));
  const parameter = { ...next, min: Math.min(next.min, next.value), max: Math.max(next.max, next.value) };
  const others = project.parameters.filter((p) => p.name !== name);
  return { ...project, parameters: [...others, parameter].sort((a, b) => (a.name < b.name ? -1 : 1)) };
}

/** Step of a slider: 1, 2 or 5 times a power of ten, about 200 to 500 steps over the range. */
export function stepOf({ min, max }: Parameter): number {
  const raw = (max - min) / 500;
  const power = 10 ** Math.floor(Math.log10(raw));
  return ([1, 2, 5].find((m) => m * power >= raw * 0.999) ?? 10) * power;
}

/** The nearest value on the steps, without the digits that binary numbers add. */
export function onStep(value: number, step: number): number {
  const decimals = Math.max(0, Math.min(20, Math.ceil(-Math.log10(step) - 1e-9)));
  return Number((Math.round(value / step) * step).toFixed(decimals));
}

/** Digits after the point with which values on these steps are shown. */
export const decimalsOf = (step: number) => Math.max(0, Math.min(12, Math.ceil(-Math.log10(step) - 1e-9)));
