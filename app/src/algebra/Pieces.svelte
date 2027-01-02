<script lang="ts">
  import type { FormulaNode } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import { piecesOf } from "./forms.ts";

  /** A formula that goes on in the next line where it is too wide. */
  let { tree }: { tree: FormulaNode } = $props();
</script>

{#if hasMath()}
  {#each piecesOf(tree) as piece, i (i)}<span>{#each piece as part, k (k)}{#if typeof part === "string"}<math><mo form={part === "(" ? "prefix" : "postfix"} stretchy="false">{part}</mo></math>{:else}<Formula tree={part} />{/if}{/each}</span><wbr />{/each}
{:else}{lineOf(tree)}{/if}

<style>
  /* Fractions in two lines keep apart. */
  span {
    display: inline-block;
    padding-block: 2px;
    white-space: nowrap;
  }
</style>
