<script lang="ts">
  import { tick } from "svelte";
  import { lawsClaim, lawSign, shareOf, spoken } from "../claims.ts";
  import type { Law } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import FormulaLine from "../parts/FormulaLine.svelte";
  import Icon from "../parts/Icon.svelte";
  import IconButton from "../parts/IconButton.svelte";
  import Sign from "../parts/Sign.svelte";
  import type { Session } from "../session.svelte.ts";
  import { drawLaw } from "./commands.ts";

  /** First the laws that the data do not separate, in the order of the engine, and the others behind one line. */
  let { session }: { session: Session } = $props();
  const { laws } = $derived(session);
  const all = $derived(laws.shown.map((law, i) => ({ law, i })));
  const first = $derived(all.filter(({ law, i }) => law.close || i === 0));
  const others = $derived(all.filter(({ law, i }) => !law.close && i > 0));
  let more = $state(false);
  let list = $state<HTMLUListElement>();
  /** The button goes, and the keyboard goes on with the first law that it has shown. */
  async function showMore() {
    more = true;
    await tick();
    list?.children[first.length]?.querySelector<HTMLElement>(".formula")?.focus();
  }
  const open = $derived(more || others.some(({ i }) => i === laws.chosen));
  const result = $derived(laws.state.kind === "found" ? laws.state.result : null);

  /** The word and its limits stand in the line once the law is chosen; here they are the name of its sign. */
  function about(law: Law, i: number) {
    if (!result) return null;
    const { word, rest } = lawsClaim(result, i, laws.closest);
    return { kind: result.outcome === "law" || result.outcome === "constant" ? lawSign(law, result) : ("warning" as const), name: spoken("", { ...lawsClaim(result, i, laws.closest), word, rest }) };
  }
</script>

{#snippet row(law: Law, i: number)}
  {const sign = $derived(about(law, i))}
  {const chosen = $derived(laws.chosen === i)}
  <li class={["law eq", { sel: chosen, "on-raised": chosen, weak: laws.closest }]} aria-current={chosen}>
    <span class="n" aria-hidden="true">{i + 1}</span>
    <button type="button" class="formula" aria-pressed={chosen} aria-label="Law {i + 1}, formula: {lineOf(law.tree)}, {shareOf(law)}" onclick={() => (laws.chosen = i)}>
      <FormulaLine of={law} title={law.text}>{#if hasMath()}<Formula tree={law.tree} broken />{:else}{law.text}{/if}</FormulaLine>
    </button>
    <span class="limits s"><span class="share" aria-hidden="true">{shareOf(law)}</span>{#if sign}<Sign kind={sign.kind} name={sign.name} title={sign.name} />{/if}</span>
    <span class="add">{#if chosen}<IconButton icon="add" label="Draw the law in the plane" disabled={session.full} onclick={() => drawLaw(session, i)} />{/if}</span>
  </li>
{/snippet}

{#if all.length > 0}
  <ul aria-label="Laws" bind:this={list}>
    {#each first as { law, i } (i)}{@render row(law, i)}{/each}
    {#if open}{#each others as { law, i } (i)}{@render row(law, i)}{/each}{/if}
  </ul>
  {#if others.length > 0 && !open}
    <button type="button" class="more" onclick={showMore}><Icon name="down" />{others.length} more</button>
  {/if}
{/if}

<style>
  ul {
    /* Height of what stands below a formula. */
    --foot: 2.125rem;
  }
  /* The formula has the whole width. Below it stand its share with the sign of its limits and, at the right, the plus. */
  .law {
    display: grid;
    grid-template-columns: 1.375rem minmax(0, 1fr) var(--ctl);
    align-items: end;
    gap: 0 12px;
    padding: 0 8px 0 16px;
  }
  .sel {
    background: var(--raised);
    box-shadow: inset 3px 0 var(--ink);
  }
  /* In line with the formula, or with the first of its lines. */
  .n {
    grid-row: 1;
    align-self: first baseline;
    justify-self: center;
    color: var(--ink3);
    font-size: 0.8125rem;
  }
  .formula {
    grid-area: 1 / 2 / 2 / -1;
    display: grid;
    align-self: first baseline;
    min-width: 0;
    min-height: var(--ctl);
    padding: calc(7px * var(--gap)) 0 var(--foot);
    border: 0;
    background: none;
    text-align: left;
    cursor: pointer;
  }
  /* A fraction does not touch the next row of a long formula. */
  .formula :global(math) {
    padding-block: 0.1em;
  }
  .weak .formula {
    color: var(--ink2);
  }
  .limits {
    grid-area: 1 / 2;
    display: flex;
    align-items: center;
    gap: 8px;
    height: var(--foot);
    color: var(--ink2);
    /* A press chooses the law, and only the sign has words of its own. */
    pointer-events: none;
  }
  .limits > :global(.sign) {
    pointer-events: auto;
  }
  .add {
    grid-area: 1 / 3;
    margin: 0 0 calc((var(--foot) - var(--ctl)) / 2) -8px;
    height: var(--ctl);
  }
  .more {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
    min-height: max(2.75rem, var(--ctl));
    padding: 0 16px;
    border: 0;
    background: none;
    color: var(--ink2);
    text-align: left;
    cursor: pointer;
  }
  .more :global(svg) {
    width: 1.375rem;
  }
  .formula:focus-visible,
  .more:focus-visible {
    outline-offset: -2px;
  }
  @media (hover: hover) {
    .more:hover {
      background: var(--sunk);
    }
  }
</style>
