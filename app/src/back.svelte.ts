type Close = () => void;

/** Everything that is open and that the Back button of Android closes, in the order in which it was opened. */
class Layers {
  #open: readonly Close[] = [];
  /** Returns the function that takes the entry out again. */
  add(close: Close): () => void {
    const entry = () => close();
    this.#open = [...this.#open, entry];
    return () => (this.#open = this.#open.filter((c) => c !== entry));
  }

  /** Closes what was opened last. Returns whether there was anything. */
  readonly back = (): boolean => {
    const last = this.#open.at(-1);
    last?.();
    return last !== undefined;
  };
}

export const layers = new Layers();

/** To be called while a part of the page is made: Back closes it as long as `open` holds. */
export function closedByBack(open: () => boolean, close: Close): void {
  const is = $derived(open());
  $effect(() => (is ? layers.add(close) : undefined));
}
