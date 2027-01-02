import type { Command } from "../commands.ts";
import type { FormulaNode } from "../engine/types.ts";
import type { MenuItem } from "../parts/Menu.svelte";
import type { Equation } from "../project/project.ts";
import type { Session } from "../session.svelte.ts";

interface Entry {
  readonly id: string;
  readonly label: string;
  readonly tree?: FormulaNode;
  readonly disabled?: boolean;
  readonly run: () => void;
}

/** What can be done with a formula: a shorter form, and its derivative by every letter for which there is one. */
function entries(session: Session, e: Equation): Entry[] {
  if (e.shape) return [];
  const reading = session.reading(e.text, e.place);
  const slopes = reading?.ok ? reading.slopes : [];
  return [
    { id: "simplify", label: "Simplify", disabled: !reading?.ok, run: () => void session.algebra.simplify(e) },
    ...slopes.map((letter, i) => ({ id: `derivative-${letter}`, ...(slopes.length > 1 ? { label: `Derivative in ${letter}`, tree: ["name", letter, null] as const } : { label: "Derivative" }), run: () => void session.algebra.derivative(e, i) })),
  ];
}

/** In the menu of an equation. */
export const algebraItems = (session: Session, e: Equation): MenuItem[] =>
  entries(session, e).map(({ label, tree, disabled, run }, i) => ({ label, tree, disabled, apart: i === 0, action: run }));

/** In the list of commands, for the selected equation. */
export const algebraCommands = (session: Session, e: Equation | undefined): Command[] => (e ? entries(session, e).map((entry) => ({ ...entry, minor: true })) : []);
