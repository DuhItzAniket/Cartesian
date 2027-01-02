// Where the keyboard goes when the button that was pressed is gone.
import { tick } from "svelte";

/** The entry that took the place of a deleted one in a list of the sheet, or the one before it, or the line for a new one. */
export async function focusEntry(list: Element | null | undefined, index: number): Promise<void> {
  await tick();
  const rows = [...(list?.querySelectorAll<HTMLElement>(":scope > .eq") ?? [])];
  const row = rows[Math.min(index, rows.length - 1)];
  (row?.querySelector<HTMLElement>(".formula, input") ?? list?.parentElement?.querySelector<HTMLElement>(".add"))?.focus();
}
