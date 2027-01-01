import type { Command } from "../commands.ts";
import type { Session } from "../session.svelte.ts";

/** True from the commit in which the view works. Then the page has its tab. */
export const ready: boolean = false;

/** Everything that can be done in the picture of the data, in the order of the list of commands. */
export const commands = (_: Session): Command[] => [];
/** The tools beside the picture by the `id` of their command; null is a gap. `few` are the two that lie over it on phones. */
export const tools: readonly (string | null)[] = [];
export const few: readonly string[] = [];
/** There is something to export. */
export const canExport = (_: Session): boolean => false;
