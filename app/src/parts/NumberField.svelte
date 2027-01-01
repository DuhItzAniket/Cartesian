<script lang="ts">
  import { italics } from "../formula/letters.ts";

  interface Props {
    label: string;
    value: number;
    /** Digits after the point that are shown. The field always holds the exact value while it is edited. */
    decimals?: number;
    step?: number;
    /** Stands behind the number, inside the field. The name of the field says it in words. */
    unit?: string;
    /** In place of a unit: the value is a factor of this letter. */
    letter?: string;
    onchange: (value: number) => void;
  }
  let { label, value, decimals, step = 1, unit = "", letter, onchange }: Props = $props();
  let text = $state<string | null>(null);

  const shown = $derived.by(() => {
    if (text !== null) return text;
    const exact = String(value);
    const rounded = decimals === undefined ? exact : value.toFixed(decimals);
    // Never show a rounded number as if it were the value.
    return (Number(rounded) === value ? rounded : exact).replaceAll("-", "\u2212");
  });
  const parse = (t: string) => {
    const plain = t.trim().replace(/[\u2212\u2013]/g, "-").replace(",", ".");
    return /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i.test(plain) ? Number(plain) : Number.NaN;
  };
  /** More digits than the field can show. Dots stand at its end then, and the tooltip has all of them. */
  let long = $state(false);
  let room = $state(0);
  let input = $state<HTMLInputElement>();
  $effect(() => {
    void [shown, room];
    long = input !== undefined && input.scrollWidth > input.clientWidth;
  });
  const wrong = $derived(text !== null && !Number.isFinite(parse(text)));

  function commit() {
    if (text === null) return;
    const number = parse(text);
    text = null;
    if (Number.isFinite(number) && number !== value) onchange(number);
  }

  function key(e: KeyboardEvent) {
    if (e.key === "Enter") commit();
    else if (e.key === "Escape") text = null;
    else if (e.key === "ArrowUp" || e.key === "ArrowDown") {
      commit();
      const next = value + (e.key === "ArrowUp" ? step : -step) * (e.shiftKey ? 10 : 1);
      onchange(Number(next.toPrecision(12)));
    } else return;
    if (e.key !== "Escape") e.preventDefault();
  }
</script>

<span class={["around", { unit: unit !== "", word: unit.length > 1, letter }]} data-unit={letter ? italics(letter) : unit}><input
  class="field number"
  type="text"
  inputmode="text"
  autocomplete="off"
  aria-label={label}
  aria-invalid={wrong}
  title={long ? shown : undefined}
  value={shown}
  bind:this={input}
  bind:clientWidth={room}
  onfocus={(e) => e.currentTarget.select()}
  oninput={(e) => (text = e.currentTarget.value)}
  onblur={commit}
  onkeydown={key}
/></span>

<style>
  .around {
    position: relative;
    display: block;
    flex: 1;
    min-width: 0;
  }
  /* Without it the digits that are seen would look like the whole number. */
  input:not(:focus) {
    text-overflow: ellipsis;
  }
  .unit::after,
  .letter::after {
    content: attr(data-unit);
    position: absolute;
    right: 8px;
    top: 50%;
    transform: translateY(-50%);
    line-height: 1;
    pointer-events: none;
  }
  .unit input {
    padding-right: calc(8px + 0.37em);
  }
  .letter::after {
    font: 400 1.15em/1 var(--math);
  }
  .letter input {
    padding-right: calc(8px + 0.9em);
  }
  .word input {
    padding-right: calc(8px + 2em);
  }
  input[aria-invalid="true"] {
    box-shadow: inset 0 0 0 1px var(--bad);
  }
</style>
