<svelte:options namespace="mathml" />

<script lang="ts">
  import type { FormulaNode } from "../engine/types.ts";
  import { partsOf } from "./text.ts";

  interface Props {
    tree: FormulaNode;
    /** Show every multiplication, as in "Read as". */
    dots?: boolean;
    /** Made of parts, so that a long formula can go on in the next line. */
    broken?: boolean;
  }
  let { tree, dots = false, broken = false }: Props = $props();

  /** A thin space around functions in a product without a sign, as in books: 2x sin(3x). */
  function thin(row: FormulaNode, i: number): boolean {
    const [before, sign] = [row[i - 2] as FormulaNode | undefined, row[i - 1]];
    if (dots || !Array.isArray(sign) || sign[0] !== "times" || sign[1]) return false;
    return (row[i] as FormulaNode)[0] === "call" || before?.[0] === "call";
  }
</script>

{#snippet part(node: FormulaNode)}
  {#if node[0] === "number"}<mn>{node[1]}</mn>
  {:else if node[0] === "scientific"}
    <mrow><mn>{node[1]}</mn><mo>×</mo><msup><mn>10</mn><mn>{node[2].replace("-", "\u2212")}</mn></msup></mrow>
  {:else if node[0] === "name"}
    {#if node[2] === null}<mi>{node[1]}</mi>{:else}<msub><mi>{node[1]}</mi><mi>{node[2]}</mi></msub>{/if}
  {:else if node[0] === "sign"}<mo>{node[1]}</mo>
  {:else if node[0] === "times"}<mo>{dots || node[1] ? "\u00b7" : "\u2062"}</mo>
  {:else if node[0] === "row"}<mrow>{#each node.slice(1) as child, i (i)}{#if thin(node, i + 1)}<mspace width="0.1667em" />{/if}{@render part(child as FormulaNode)}{/each}</mrow>
  {:else if node[0] === "fraction"}<mfrac>{@render part(node[1])}{@render part(node[2])}</mfrac>
  {:else if node[0] === "power"}<msup>{@render part(node[1])}{@render part(node[2])}</msup>
  {:else if node[0] === "root"}
    {#if node[1]}<mroot>{@render part(node[2])}{@render part(node[1])}</mroot>{:else}<msqrt>{@render part(node[2])}</msqrt>{/if}
  {:else if node[0] === "brackets"}<mrow><mo>(</mo>{@render part(node[1])}<mo>)</mo></mrow>
  {:else if node[0] === "bars"}<mrow><mo fence="true" form="prefix" stretchy="true">|</mo>{@render part(node[1])}<mo fence="true" form="postfix" stretchy="true">|</mo></mrow>
  {:else if node[0] === "call"}
    <mrow>
      {#if node[2]}<msup><mi>{node[1]}</mi>{@render part(node[2])}</msup>{:else}<mi>{node[1]}</mi>{/if}
      <mo>&#8289;</mo><mrow><mo>(</mo>{@render part(node[3])}<mo>)</mo></mrow>
    </mrow>
  {/if}
{/snippet}

{#if broken}
  {#each partsOf(tree) as nodes, i (i)}
    <math><mrow>{#each nodes as node, k (k)}{#if i > 0 && k === 0 && node[0] === "sign"}<mo form="infix">{node[1]}</mo>{:else}{@render part(node)}{/if}{/each}</mrow></math>
  {/each}
{:else}<math><mrow>{@render part(tree)}</mrow></math>{/if}
