<script lang="ts">
  // Keys for formulas on phones. They act on the focused text field, which keeps the focus.
  import Icon from "./Icon.svelte";

  interface Props {
    /** The letters of a system, with the time and the sign of a derivative, in place of those of an equation. */
    system?: boolean;
    onletters: () => void;
    ondone?: () => void;
  }
  let { system = false, onletters, ondone = () => {} }: Props = $props();

  interface Key {
    readonly face: string;
    readonly name: string;
    /** Text that is put in, and how far the caret then moves back. */
    readonly text?: string;
    readonly back?: number;
    readonly kind?: "digit" | "name";
  }
  const digit = (d: string): Key => ({ face: d, name: d, text: d, kind: "digit" });
  const letter = (l: string): Key => ({ face: l, name: l, text: l, kind: "name" });
  const rows = $derived<readonly (readonly Key[])[]>([
    [
      letter("x"),
      letter("y"),
      ...(system ? [letter("t"), { face: "\u2032", name: "derivative", text: "'" }] : [letter("z")]),
      { face: "(", name: "opening bracket", text: "(" },
      { face: ")", name: "closing bracket", text: ")" },
      { face: "power", name: "to the power of", text: "^" },
      { face: "erase", name: "delete" },
    ],
    [digit("7"), digit("8"), digit("9"), { face: "\u00f7", name: "divided by", text: "/" }, { face: "\u221a", name: "square root", text: "sqrt()", back: 1 }, { face: "sin", name: "sin", text: "sin()", back: 1 }],
    [digit("4"), digit("5"), digit("6"), { face: "\u00d7", name: "times", text: "*" }, { face: "\u03c0", name: "pi", text: "pi" }, { face: "cos", name: "cos", text: "cos()", back: 1 }],
    [digit("1"), digit("2"), digit("3"), { face: "\u2212", name: "minus", text: "-" }, { face: "e", name: "e", text: "e", kind: "name" }, { face: "ln", name: "ln", text: "ln()", back: 1 }],
    [{ face: "abc", name: "abc, letters" }, digit("0"), { face: ".", name: "decimal point", text: ".", kind: "digit" }, { face: "+", name: "plus", text: "+" }, { face: "=", name: "equals", text: "=" }, { face: "Done", name: "Done" }],
  ]);

  /** Without a further bracket, all brackets of the text have their partner; one more would have none. */
  function stepsOver(text: string, at: number): boolean {
    let open = 0;
    for (const c of text) open += c === "(" ? 1 : c === ")" ? -1 : 0;
    return open <= 0 && text.slice(0, at).includes("(");
  }

  function press(key: Key) {
    const input = document.activeElement;
    if (!(input instanceof HTMLInputElement)) return;
    if (key.face === "Done") {
      ondone();
      return input.blur();
    }
    if (key.face === "abc") return onletters();
    let from = input.selectionStart ?? input.value.length;
    const to = input.selectionEnd ?? from;
    if (key.face === "erase") {
      if (from === to) {
        // `sin()` goes as a whole, like it came.
        const word = /(sqrt|sin|cos|ln)\($/.exec(input.value.slice(0, from));
        if (word && input.value[to] === ")") {
          input.setRangeText("", from - word[0].length, to + 1, "end");
          from = -1;
        } else from = Math.max(0, from - (input.value.codePointAt(from - 2)! > 0xffff ? 2 : 1));
      }
      if (from >= 0) input.setRangeText("", from, to, "end");
    } else if (key.text === ")" && from === to && input.value[to] === ")" && stepsOver(input.value, to)) {
      // The bracket that came with sin( is there already.
      input.setSelectionRange(to + 1, to + 1);
    } else {
      input.setRangeText(key.text!, from, to, "end");
      const caret = input.selectionStart! - (key.back ?? 0);
      input.setSelectionRange(caret, caret);
    }
    input.dispatchEvent(new InputEvent("input", { bubbles: true }));
    // The caret can have left the visible part of a long formula.
    if (input.selectionEnd === input.value.length) input.scrollLeft = input.scrollWidth;
  }
</script>

<div class="keys" role="group" aria-label="Formula keys" data-keys>
  {#each rows as row, i (i)}
    <div class="row">
    {#each row as key (key.face)}
      <button
        type="button"
        class={[key.kind ?? "sign", { done: key.face === "Done" }]}
        aria-label={key.name}
        tabindex="-1"
        onpointerdown={(e) => e.preventDefault()}
        onclick={() => press(key)}
      >
        {#if key.face === "erase"}<Icon name="erase" size={24} />{:else if key.face === "power"}<i class="power" aria-hidden="true"></i>{:else if key.kind === "name"}<math><mi>{key.face}</mi></math>{:else}{key.face}{/if}
      </button>
    {/each}
    </div>
  {/each}
</div>

<style>
  .keys {
    display: grid;
    /* With large text they leave room for the picture, the line and the open field. */
    grid-auto-rows: min(3.1875rem, max(44px, 8.5vh));
    gap: 1px;
    flex: none;
    background: var(--line);
    border-top: 1px solid var(--line);
    padding-bottom: env(safe-area-inset-bottom);
    user-select: none;
    -webkit-user-select: none;
    touch-action: manipulation;
  }
  /* Six keys, and seven or eight in the first row. */
  .row {
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: minmax(0, 1fr);
    gap: 1px;
    align-items: stretch;
  }
  button {
    display: grid;
    place-items: center;
    border: 0;
    border-radius: 0;
    background: var(--panel);
    /* Large text grows as far as a key is wide. */
    font-size: min(1.1875rem, 7.5vw);
    cursor: pointer;
  }
  button > :global(svg) {
    max-width: 75%;
  }
  button:active {
    background: var(--mark);
  }
  .digit {
    background: var(--raised);
  }
  i {
    font: 400 1.2em/1 var(--math);
  }
  /* Drawn by the style sheet, because the name of the key is not x followed by n. */
  .power::before {
    content: "\01d465";
  }
  .power::after {
    content: "\01d45b";
    font-size: 0.6em;
    vertical-align: super;
  }
  .done {
    background: var(--ink);
    color: var(--paper);
    font-weight: 600;
    font-size: min(1rem, 6vw);
  }
  @media (max-height: 44rem) {
    .keys {
      grid-auto-rows: min(2.75rem, max(44px, 8.5vh));
    }
  }
</style>
