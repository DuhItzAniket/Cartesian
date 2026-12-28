<script lang="ts">
  interface Props {
    label: string;
    value: number;
    /** Digits after the point that are shown. The field always holds the exact value while it is edited. */
    decimals?: number;
    step?: number;
    onchange: (value: number) => void;
  }
  let { label, value, decimals, step = 1, onchange }: Props = $props();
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

<input
  class="field number"
  type="text"
  inputmode="text"
  autocomplete="off"
  aria-label={label}
  aria-invalid={wrong}
  value={shown}
  onfocus={(e) => e.currentTarget.select()}
  oninput={(e) => (text = e.currentTarget.value)}
  onblur={commit}
  onkeydown={key}
/>

<style>
  input[aria-invalid="true"] {
    border-color: var(--bad);
  }
</style>
