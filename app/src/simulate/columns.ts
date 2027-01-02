// The columns of a run and which of them the two axes show. A row of a run holds the time, the states and the quantities.
import type { FormulaNode, System } from "../engine/types.ts";

export interface Column {
  /** Place in a row of the run. 0 is the time. */
  readonly index: number;
  readonly name: string;
  readonly tree: FormulaNode;
  readonly kind: "time" | "state" | "quantity";
}

export interface Axes {
  readonly across: Column;
  /** Several only over the time; otherwise one path would need several colours. */
  readonly upwards: readonly Column[];
  /** Both are the place of a moving point, so both axes have the same scale. */
  readonly equal: boolean;
}

export const columnsOf = ({ independent, states, quantities }: System): Column[] => [
  { index: 0, name: independent, tree: ["name", independent, null], kind: "time" },
  ...states.map(({ name, tree }, i) => ({ index: i + 1, name, tree, kind: "state" as const })),
  ...quantities.map(({ name, tree }, i) => ({ index: states.length + i + 1, name, tree, kind: "quantity" as const })),
];

/** Colour of a column over the time, 1 to 6. It stays the same whatever else is shown. */
export const colourOf = ({ index }: Column) => ((index - 1) % 6) + 1;

/** The place of a point, then a phase picture, then a value over the time. Of three coordinates the first and the last. */
function firstAxes(system: System): [across: string, upwards: string] {
  const states = system.states.map((s) => s.name);
  const body = system.bodies.find((b) => b.every((name) => states.includes(name)));
  if (body) return [body[0], body.at(-1)!];
  return states.length > 1 ? [states[0], states[1]] : [system.independent, states[0]];
}

/** What the axes show. Names that the system no longer has count as not chosen. */
export function axesOf(system: System, across: string | null, upwards: readonly string[] | null): Axes {
  const columns = columnsOf(system);
  const named = (name: string) => columns.find((c) => c.name === name);
  const [firstAcross, firstUpwards] = firstAxes(system);
  const x = named(across ?? firstAcross) ?? named(firstAcross)!;
  const free = (c: Column | undefined): c is Column => c !== undefined && c.index !== 0 && c !== x;
  const chosen = (upwards ?? []).map(named).filter(free);
  const ys = chosen.length > 0 ? chosen : [named(firstUpwards), named(firstAcross), ...columns].filter(free).slice(0, 1);
  // With a single column beside the time there is nothing else to show over itself.
  if (ys.length === 0) return { across: columns[0], upwards: [x], equal: false };
  const shown = x.index === 0 ? [...ys].sort((a, b) => a.index - b.index) : ys.slice(0, 1);
  return { across: x, upwards: shown, equal: system.bodies.some((b) => b.includes(x.name) && b.includes(shown[0].name)) };
}

/** Another column for an axis. One that stands on the other axis changes places with it. */
export function choose(axes: Axes, axis: "across" | "upwards", column: Column): { across: string; upwards: string[] } {
  const { across, upwards } = axes;
  const names = upwards.map((c) => c.name);
  if (axis === "across") {
    const swapped = names.includes(column.name) && across.index !== 0 ? [across.name] : names.filter((n) => n !== column.name);
    return { across: column.name, upwards: swapped };
  }
  if (across.index !== 0) return { across: column.name === across.name ? names[0] : across.name, upwards: [column.name] };
  const others = names.filter((n) => n !== column.name);
  if (others.length === names.length) return { across: across.name, upwards: [...names, column.name] };
  return { across: across.name, upwards: others.length > 0 ? others : names };
}

const mentions = (text: string, letter: string) => new RegExp(`(^|[^\\p{L}_])${letter}($|[^\\p{L}\\p{N}_'])`, "u").test(text);

/**
 * What the engine needs for arrows of direction: indices of states, null across for the time. There are some only if every
 * place of the picture has one direction: for two unknowns whose equations are the same at all times, and for a single
 * one over the time.
 */
export function directionsOf(system: System, { across, upwards }: Axes): { readonly across: number | null; readonly upwards: number } | null {
  const { states, statements, independent } = system;
  const [up] = upwards;
  if (upwards.length !== 1 || up.kind !== "state") return null;
  if (across.kind === "time") return states.length === 1 ? { across: null, upwards: 0 } : null;
  if (across.kind !== "state" || states.length !== 2) return null;
  const changing = statements.some((s) => (s.role === "derivative" || s.role === "definition") && mentions(s.text.slice(s.text.indexOf("=") + 1), independent));
  return changing ? null : { across: across.index - 1, upwards: up.index - 1 };
}

/** Columns of the speed that belong to both axes, if the picture shows the place of a point and its speed is unknown as well. */
export function speedsOf(system: System, { across, upwards, equal }: Axes): readonly [number, number] | null {
  if (!equal) return null;
  const at = ({ name }: Column) => system.states.findIndex((s) => s.order === 1 && s.of === name) + 1;
  const [x, y] = [at(across), at(upwards[0])];
  return x > 0 && y > 0 ? [x, y] : null;
}
