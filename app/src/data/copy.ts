import { copied, type Session } from "../session.svelte.ts";

/** Copies an equation that is not in the list. The reader makes the LaTeX, as for every other formula. */
export async function copyLatexOf(session: Session, text: string): Promise<void> {
  await session.read(text);
  const reading = session.reading(text);
  if (reading?.ok) session.say(await copied(reading.latex));
}
