import { algebraItems } from "../algebra/commands.ts";
import type { Equation } from "../project/project.ts";
import type { Session } from "../session.svelte.ts";
import { keepFocus } from "./focus.ts";
import type { MenuItem } from "./Menu.svelte";

/** `keyboard` adds the keys that do the same. `deleted` is called when the entry is gone. */
export function equationMenu(session: Session, equation: Equation, keyboard = true, deleted = () => {}): MenuItem[] {
  const { id } = equation;
  const at = session.entries.findIndex((e) => e.id === id);
  const readable = session.reading(equation.text, equation.place)?.ok === true;
  const what = equation.shape ? "shape" : equation.place === "space" ? "surface" : "curve";
  const other = equation.place === "space" ? "plane" : "space";
  const fixed = session.project.tilesOf === id;
  return [
    { label: `${equation.shown ? "Hide" : "Show"} ${what}`, icon: equation.shown ? "hide" : "show", action: () => session.adjust(id, { shown: !equation.shown }) },
    { label: "Details", icon: "details", action: () => (session.select(id), session.toggleDetails(true)) },
    // Otherwise the tiles belong to the row that is selected. With one row there is no choice.
    ...(equation.place === "plane" && (fixed || session.entries.length > 1)
      ? [{ label: "Always show its tiles", icon: "tiles", checked: fixed, disabled: !fixed && (!readable || !equation.shown), action: () => session.showTilesOf(fixed ? "selected" : id) } as const]
      : []),
    { label: "Duplicate", icon: "copy", apart: true, disabled: session.full, action: () => session.duplicate(id) },
    ...(equation.shape ? [] : [{ label: "Copy as LaTeX", disabled: !readable, action: () => void session.copyLatex(id) } as const]),
    ...(equation.shape ? [] : [{ label: other === "space" ? "Draw in space" : "Draw in the plane", icon: other === "space" ? "cube" : "graph", disabled: !readable, action: () => session.send(id, other) } as const]),
    ...algebraItems(session, equation),
    { label: "Move up", note: keyboard ? "Alt \u2191" : undefined, apart: true, disabled: at <= 0, action: () => void keepFocus(() => session.move(id, -1)) },
    { label: "Move down", note: keyboard ? "Alt \u2193" : undefined, disabled: at < 0 || at === session.entries.length - 1, action: () => void keepFocus(() => session.move(id, 1)) },
    { label: "Delete", icon: "close", apart: true, action: () => (session.remove(id), deleted()) },
  ];
}
