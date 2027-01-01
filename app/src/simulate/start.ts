// Moving the start of a run. Its values are letters, or numbers in lines of the system, which are then written anew.
import type { System } from "../engine/types.ts";
import { changeParameter, parameterOf, type Project } from "../project/project.ts";

const NUMBER = /^\s*([-+\u2212]?(?:\d+\.?\d*|\.\d+))\s*$/;

export interface StartValue {
  /** Index of the state. */
  readonly state: number;
  readonly value: number;
  put(project: Project, value: number): Project;
}

/** Where the start value of a state stands, if it can be moved. A line such as x(0) = 2a follows from its letters and stays. */
export function startOf(system: System, project: Project, state: number): StartValue | null {
  const { letter, of, order } = system.states[state];
  if (letter !== null) return { state, value: parameterOf(project, letter).value, put: (p, value) => changeParameter(p, letter, { value }) };
  const given = system.statements.find((s) => s.role === "start" && s.name === of && s.order === order);
  if (!given || system.statements.filter((s) => s.line === given.line).length !== 1) return null;
  const text = project.system?.lines[given.line] ?? "";
  const split = text.indexOf("=") + 1;
  const number = NUMBER.exec(text.slice(split));
  if (split === 0 || !number) return null;
  return {
    state,
    value: Number(number[1].replace("\u2212", "-")),
    put: (p, value) => (p.system ? { ...p, system: { ...p.system, lines: p.system.lines.map((l, i) => (i === given.line ? `${text.slice(0, split)} ${plain(value)}` : l)) } } : p),
  };
}

/** Without a power of ten, whose e would be read as the number e. */
function plain(value: number): string {
  const short = String(value);
  return short.includes("e") ? value.toFixed(Math.abs(value) < 1 ? 20 : 0).replace(/\.?0+$/, "") : short;
}
