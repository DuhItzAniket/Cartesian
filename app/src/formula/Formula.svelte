<svelte:options namespace="mathml" />

<script lang="ts">
  import type { FormulaNode } from "../engine/types.ts";
  import { nameInPicture } from "./letters.ts";
  import { setOf } from "./setting.ts";
  import { isApart, isHigh, partsOf } from "./text.ts";

  interface Props {
    tree: FormulaNode;
    /** Show every multiplication, as in "Read as". */
    dots?: boolean;
    /** Made of parts, so that a long formula can go on in the next line. */
    broken?: boolean;
  }
  let { tree, dots = false, broken = false }: Props = $props();

  /** "Read as" shows the formula as it was understood and not as it is set best. */
  const drawn = $derived(dots ? tree : setOf(tree));
  const indexed = (name: string) => /^(.+?)([\u2032-\u2034\u2057]*)$/u.exec(name)!;
  /** dy of dy/dx: an upright d and the letter as elsewhere. */
  const isDifferential = (node: FormulaNode) => node[0] === "name" && node[2] === null && /^[d\u2202]\p{L}$/u.test(node[1]);

  /** The browser slants a letter alone, but not one with the sign of a derivative. */
  const primed = (name: string) => (/^.[\u2032-\u2034\u2057]/u.test(name) ? nameInPicture(name) : name);
</script>

{#snippet space(row: readonly FormulaNode[], i: number)}{#if !dots && isApart(row, i)}<mspace width="0.1667em" />{/if}{/snippet}
{#snippet row(nodes: readonly FormulaNode[])}{#each nodes as node, i (i)}{@render space(nodes, i)}{@render part(node)}{/each}{/snippet}
{#snippet enclosed(open: string, node: FormulaNode, close: string)}
  <mrow><mo fence="true" form="prefix" stretchy={isHigh(node) ? "true" : "false"}>{open}</mo>{@render part(node)}<mo fence="true" form="postfix" stretchy={isHigh(node) ? "true" : "false"}>{close}</mo></mrow>
{/snippet}

{#snippet differential(node: FormulaNode)}{const [sign, letter] = $derived([...(node[1] as string)])}<mrow><mi mathvariant="normal">{sign}</mi><mi>{letter}</mi></mrow>{/snippet}

{#snippet part(node: FormulaNode)}
  {#if node[0] === "number"}<mn>{node[1]}</mn>
  {:else if node[0] === "scientific"}
    <mrow><mn>{node[1]}</mn><mo>×</mo><msup><mn>10</mn><mn>{node[2].replace("-", "\u2212")}</mn></msup></mrow>
  {:else if node[0] === "name"}
    {#if node[2] === null}<mi>{primed(node[1])}</mi>
    {:else}
      {const [, letter, primes] = $derived(indexed(node[1]))}
      <!-- The index stands below the primes, which are as large as those without an index. -->
      {#if primes}<msubsup><mi>{letter}</mi><mi>{node[2]}</mi><mpadded voffset="-0.48em" height="0.35em"><mi class="primes">{primes}</mi></mpadded></msubsup>{:else}<msub><mi>{letter}</mi><mi>{node[2]}</mi></msub>{/if}
    {/if}
  {:else if node[0] === "sign"}<mo>{node[1]}</mo>
  {:else if node[0] === "times"}<mo>{dots || node[1] ? "\u00b7" : "\u2062"}</mo>
  {:else if node[0] === "row"}<mrow>{@render row(node.slice(1) as FormulaNode[])}</mrow>
  {:else if node[0] === "fraction"}
    {#if isDifferential(node[1]) && isDifferential(node[2])}<mfrac>{@render differential(node[1])}{@render differential(node[2])}</mfrac>
    {:else}<mfrac>{@render part(node[1])}{@render part(node[2])}</mfrac>{/if}
  {:else if node[0] === "power"}<msup>{@render part(node[1])}{@render part(node[2])}</msup>
  {:else if node[0] === "root"}
    {#if node[1]}<mroot>{@render part(node[2])}{@render part(node[1])}</mroot>{:else}<msqrt>{@render part(node[2])}</msqrt>{/if}
  {:else if node[0] === "brackets"}{@render enclosed("(", node[1], ")")}
  {:else if node[0] === "bars"}{@render enclosed("|", node[1], "|")}
  {:else if node[0] === "call"}
    <mrow>
      {#if node[2]}<msup><mi>{node[1]}</mi>{@render part(node[2])}</msup>{:else}<mi>{node[1]}</mi>{/if}
      <mo>&#8289;</mo>{@render enclosed("(", node[3], ")")}
    </mrow>
  {/if}
{/snippet}

{#if broken}
  {#each partsOf(drawn) as nodes, i (i)}
    <math><mrow>{#each nodes as node, k (k)}{@render space(nodes, k)}{#if node[0] === "sign" && (k === 0 ? i > 0 : nodes[k - 1][0] === "sign")}<mo form={k === 0 ? "infix" : "prefix"}>{node[1]}</mo>{:else}{@render part(node)}{/if}{/each}{@render space(nodes, nodes.length)}</mrow></math>
  {/each}
{:else}<math><mrow>{@render part(drawn)}</mrow></math>{/if}

<style>
  .primes {
    font-size: 1.41em;
  }
</style>
