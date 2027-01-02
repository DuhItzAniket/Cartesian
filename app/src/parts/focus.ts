// Where the keyboard goes when the button that was pressed is gone.
import { tick } from "svelte";

/**
 * Does something that can move, disable or remove the button that has the keyboard, and gives it back, or to what `instead`
 * finds. What has taken it on purpose keeps it.
 */
export async function keepFocus(action: () => void, instead: () => HTMLElement | null | undefined = () => null): Promise<void> {
  const before = document.activeElement as HTMLElement | null;
  action();
  await tick();
  const usable = before?.isConnected === true && !before.matches(":disabled");
  if (before && before !== document.body && (document.activeElement === document.body || !usable)) (usable ? before : instead())?.focus();
}

/** The entry that took the place of a deleted one in a list of the sheet, or the one before it, or the line for a new one. */
export async function focusEntry(list: Element | null | undefined, index: number): Promise<void> {
  await tick();
  const rows = [...(list?.querySelectorAll<HTMLElement>(":scope > .eq") ?? [])];
  const row = rows[Math.min(index, rows.length - 1)];
  (row?.querySelector<HTMLElement>(".formula, input") ?? list?.parentElement?.querySelector<HTMLElement>(".add"))?.focus();
}
