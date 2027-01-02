<script lang="ts" module>
  const ruler = document.createElement("canvas").getContext("2d")!;

  /** As many digits as fit, with dots behind them, never the point as the last one, and with the power of ten. */
  function shortened(number: string, fits: (text: string) => boolean): string {
    const [, digits, power] = /^(.*?)(e.*)?$/.exec(number)!;
    for (let n = digits.length - 1; n > 0; n--) {
      const short = `${digits.slice(0, n).replace(/\.$/, "")}\u2026${power ?? ""}`;
      if (fits(short)) return short;
    }
    return number;
  }
</script>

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
  /** More digits than the field can show. Dots stand behind those that fit, and the tooltip has all of them. */
  let box = $state.raw<DOMRectReadOnly>();
  let focused = $state(false);
  let input = $state<HTMLInputElement>();
  const seen = $derived.by(() => {
    if (focused || text !== null || !input || !box || box.width === 0) return shown;
    const { width } = box;
    const { fontWeight, fontSize, fontFamily } = getComputedStyle(input);
    ruler.font = `${fontWeight} ${fontSize} ${fontFamily}`;
    // The digits of the page have all one width, that of the zero.
    const fits = (t: string) => ruler.measureText(t.replace(/\d/g, "0")).width <= width;
    return fits(shown) ? shown : shortened(shown, fits);
  });
  const long = $derived(seen !== shown);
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
  value={seen}
  bind:this={input}
  bind:contentRect={box}
  onfocus={(e) => {
    focused = true;
    e.currentTarget.value = shown;
    e.currentTarget.select();
  }}
  oninput={(e) => (text = e.currentTarget.value)}
  onblur={() => {
    commit();
    focused = false;
  }}
  onkeydown={key}
/></span>

<style>
  .around {
    position: relative;
    display: block;
    flex: 1;
    min-width: 0;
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
