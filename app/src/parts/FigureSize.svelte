<script lang="ts">
  import { columns, type Column } from "../plot/figure.ts";
  import NumberField from "./NumberField.svelte";
  import Segments from "./Segments.svelte";

  /** The width of a figure: that of one or two columns of a journal, or a number. */
  let { column = $bindable(), other = $bindable() }: { column: Column; other: number } = $props();
</script>

<span class="name top">Width</span>
<div class="size">
  <Segments
    label="Width"
    options={[["one", `${columns.one} mm`, `One column, ${columns.one} mm`], ["two", `${columns.two} mm`, `Two columns, ${columns.two} mm`], ["other", "Other"]]}
    value={column}
    onchange={(v) => (column = v)}
  />
  {#if column === "other"}<NumberField label="Width in millimetres" unit="mm" value={other} onchange={(v) => (other = Math.min(1000, Math.max(20, v)))} />{/if}
</div>

<style>
  .size {
    display: grid;
    gap: 6px;
  }
</style>
