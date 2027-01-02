import type { Method, View } from "../engine/types.ts";
import type { Data } from "../data/data.ts";
import type { Camera } from "../plot/view.ts";
import { firstRunView, type RunView, type SystemEntry } from "../simulate/system.ts";
import { firstLook, firstSpace, type Look, type Place, type Shape, type Space } from "./space.ts";

/** In the plane, and again in space. */
export const MOST_EQUATIONS = 6;
export const LEAST_DEPTH = 4;
export const MOST_DEPTH = 12;
export const lineWidths = [1, 2, 3, 4, 6] as const;
export const LONGEST_FORMULA = 1000;

/** What a project shows. `Place` says something else: where an entry of the list belongs. */
export const pictures = ["plane", "space", "simulate", "data"] as const;
export type Picture = (typeof pictures)[number];
/** Where new entries belong while a picture is open. */
export const placeOf = (picture: Picture): Place => (picture === "space" ? "space" : "plane");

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
  /** Whose empty tiles are shown: those of an equation that the user has chosen, of the selected one, or none. Surfaces have no tiles. */
  readonly tilesOf: number | "selected" | null;
  /** The picture that is open. */
  readonly picture: Picture;
  /** The picture in which this state was made, as long as another one is looked at. Redo leads back there. */
  readonly began?: Picture;
  readonly space: Space;
  readonly system: SystemEntry | null;
  readonly runView: RunView;
  readonly data: Data | null;
  /** What the picture of the data shows, each axis with a scale of its own. Null: all points. */
  readonly dataView: View | null;
}

/** Nothing in it is worth keeping. Whoever asks for the equations alone forgets a system and data. */
export const isEmpty = ({ equations, system, data }: Pick<Project, "equations" | "system" | "data">): boolean =>
  equations.length === 0 && system === null && data === null;

let nextId = 1;
export const newId = () => nextId++;
/** Numbers up to this one are in use, by a project that was kept from the last start. */
export const reserveIds = (last: number) => void (nextId = Math.max(nextId, last + 1));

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
    tilesOf: "selected",
    picture: "plane",
    space: firstSpace,
    system: null,
    runView: firstRunView,
    data: null,
    dataView: null,
  };
}

export function changeEquation(project: Project, id: number, change: Partial<Omit<Equation, "id">>): Project {
  return { ...project, equations: project.equations.map((e) => (e.id === id ? { ...e, ...change } : e)) };
}

export function changeSpace(project: Project, change: Partial<Space>): Project {
  return { ...project, space: { ...project.space, ...change } };
}

/** Adds an equation or a shape to the picture that is open. Beside a system or data it belongs to the plane. */
export function addEquation(project: Project, text: string, shape: Shape | null = null): { project: Project; id: number | null } {
  const place = placeOf(project.picture);
  if (entriesOf(project, place).length >= MOST_EQUATIONS) return { project, id: null };
  const equation = { ...newEquation(text, project.equations, place), shape };
  return { project: { ...project, equations: [...project.equations, equation] }, id: equation.id };
}

export function removeEquation(project: Project, id: number): Project {
  const equations = project.equations.filter((e) => e.id !== id);
  const tilesOf = project.tilesOf === id ? "selected" : project.tilesOf;
  return { ...project, equations, tilesOf };
}

/**
 * The equation of the plane to which the tiles belong while they are switched on: the one that the user has chosen, else
 * the selected one, else the one that had them last, else the first. Only one that `can` have tiles counts, so
 * that they never belong to a hidden curve while another one is shown.
 */
export function tilesFor(project: Project, selected: number | null, last: number | null, can: (e: Equation) => boolean): number | null {
  const plane = entriesOf(project, "plane");
  const chosen = typeof project.tilesOf === "number" ? project.tilesOf : null;
  const wanted = [chosen, selected, last, ...plane.map((e) => e.id)];
  return wanted.find((id) => plane.some((e) => e.id === id && e.shown && can(e))) ?? null;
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
  return { ...rest, equations: [...rest.equations, { ...from, place, colour }], picture: place };
}

/** 1, and 0 for the start value of a derivative, such as `x'(0)`: what is not pushed is at rest. */
export const defaultParameter = (name: string): Parameter => ({ name, value: name.includes("'") ? 0 : 1, min: -10, max: 10 });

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
