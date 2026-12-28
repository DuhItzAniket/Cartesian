import type { Equation } from "../project/project.ts";
import type { Session } from "../session.svelte.ts";
import type { MenuItem } from "./Menu.svelte";

/** `keyboard` adds the keys that do the same. */
export function equationMenu(session: Session, equation: Equation, keyboard = true): MenuItem[] {
  const { id } = equation;
  const at = session.project.equations.findIndex((e) => e.id === id);
  const readable = session.reading(equation.text)?.ok === true;
  return [
    { label: equation.shown ? "Hide curve" : "Show curve", icon: equation.shown ? "hide" : "show", action: () => session.adjust(id, { shown: !equation.shown }) },
    { label: "Duplicate", icon: "copy", disabled: session.full, action: () => session.duplicate(id) },
    { label: "Copy as LaTeX", icon: "copy", disabled: !readable, action: () => void session.copyLatex(id) },
    { label: "Move up", note: keyboard ? "Alt \u2191" : undefined, apart: true, disabled: at <= 0, action: () => session.move(id, -1) },
    { label: "Move down", note: keyboard ? "Alt \u2193" : undefined, disabled: at < 0 || at === session.project.equations.length - 1, action: () => session.move(id, 1) },
    { label: "Delete", icon: "close", apart: true, action: () => session.remove(id) },
  ];
}
