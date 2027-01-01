import type { Session } from "../session.svelte.ts";

/** Copies an equation that is not in the list. The reader makes the LaTeX, as for every other formula. */
export async function copyLatexOf(session: Session, text: string): Promise<void> {
  await session.read(text);
  const reading = session.reading(text);
  if (!reading?.ok) return;
  try {
    await navigator.clipboard.writeText(reading.latex);
    session.say({ text: `Copied: ${reading.latex}` });
  } catch {
    session.say({ text: "The system refused access to the clipboard.", wrong: true });
  }
}
