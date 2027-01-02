<script lang="ts">
  import type { FormulaNode } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";

  interface Props {
    label: string;
    /** The end of the label, which is a formula. */
    tree?: FormulaNode;
  }
  /** The name of an entry. A letter in it looks as it does everywhere. */
  let { label, tree }: Props = $props();
  const words = $derived(tree && hasMath() ? label.slice(0, label.length - lineOf(tree).length) : label);
</script>

{words}{#if tree && hasMath()}<Formula {tree} />{/if}
