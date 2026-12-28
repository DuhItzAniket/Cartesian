import { untrack } from "svelte";

type Close = () => void;

/** Everything that is open and that the Back button of Android closes, in the order in which it was opened. */
class Layers {
  #open = $state.raw<readonly Close[]>([]);
  readonly any = $derived(this.#open.length > 0);

  /** Returns the function that takes the entry out again. */
  add(close: Close): () => void {
    const entry = () => close();
    this.#open = [...this.#open, entry];
    return () => (this.#open = this.#open.filter((c) => c !== entry));
  }

  /** Closes what was opened last. */
  readonly back = () => this.#open.at(-1)?.();
}

export const layers = new Layers();

/** To be called while a part of the page is made: Back closes it as long as `open` holds. */
export function closedByBack(open: () => boolean, close: Close): void {
  const is = $derived(open());
  $effect(() => (is ? untrack(() => layers.add(close)) : undefined));
}
