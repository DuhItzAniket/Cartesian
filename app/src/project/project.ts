import type { Method, View } from "../engine/types.ts";
import type { Camera } from "../plot/view.ts";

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
  /** Whose empty tiles are shown: those of an equation that the user has chosen, of the selected one, or none. */
  readonly tilesOf: number | "selected" | null;
}

let nextId = 1;
export const newId = () => nextId++;
/** Numbers up to this one are in use, by a project that was kept from the last start. */
export const reserveIds = (last: number) => void (nextId = Math.max(nextId, last + 1));

export function newEquation(text: string, others: readonly Equation[] = []): Equation {
  const colour = [1, 2, 3, 4, 5, 6].find((c) => !others.some((e) => e.colour === c)) ?? 1;
  return { id: newId(), text, colour, shown: true, width: null, method: "interval", depth: null };
}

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
  };
}

export function changeEquation(project: Project, id: number, change: Partial<Omit<Equation, "id">>): Project {
  return { ...project, equations: project.equations.map((e) => (e.id === id ? { ...e, ...change } : e)) };
}

export function addEquation(project: Project, text: string): { project: Project; id: number | null } {
  if (project.equations.length >= MOST_EQUATIONS) return { project, id: null };
  const equation = newEquation(text, project.equations);
  return { project: { ...project, equations: [...project.equations, equation] }, id: equation.id };
}

export function removeEquation(project: Project, id: number): Project {
  const equations = project.equations.filter((e) => e.id !== id);
  const tilesOf = project.tilesOf === id ? "selected" : project.tilesOf;
  return { ...project, equations, tilesOf };
}

/**
 * The equation to which the tiles belong while they are switched on: the one that the user has chosen, else the
 * selected one, else the one that had them last, else the first. Only one that `can` have tiles counts, so
 * that they never belong to a hidden curve while another one is shown.
 */
export function tilesFor(project: Project, selected: number | null, last: number | null, can: (e: Equation) => boolean): number | null {
  const chosen = typeof project.tilesOf === "number" ? project.tilesOf : null;
  const wanted = [chosen, selected, last, ...project.equations.map((e) => e.id)];
  return wanted.find((id) => project.equations.some((e) => e.id === id && e.shown && can(e))) ?? null;
}

/** Moves an equation up (-1) or down (1) in the list. Its number changes, its colour does not. */
export function moveEquation(project: Project, id: number, by: number): Project {
  const from = project.equations.findIndex((e) => e.id === id);
  const to = from + by;
  if (from < 0 || to < 0 || to >= project.equations.length) return project;
  const equations = [...project.equations];
  equations.splice(to, 0, ...equations.splice(from, 1));
  return { ...project, equations };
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
