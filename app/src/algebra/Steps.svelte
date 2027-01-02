<script lang="ts">
  import type { FormulaNode, Step } from "../engine/types.ts";
  import { fade } from "../parts/fade.ts";
  import { hiddenSteps } from "./forms.ts";
  import Pieces from "./Pieces.svelte";

  interface Props {
    steps: readonly Step[];
    /** What is simplified, if it is not the side of the equation: F = left − right. */
    from: FormulaNode | null;
  }
  let { steps, from }: Props = $props();
  let all = $state(false);
  const hidden = $derived(all ? 0 : hiddenSteps(steps.length));
  const shown = $derived(hidden > 0 ? [...steps.slice(0, 2), null, ...steps.slice(-2)] : steps);
</script>

<ol>
  {#if from}<li data-test="from">{@render form(from)}</li>{/if}
  {#each shown as step, i (i)}
    <li>
      {#if step}
        {@render form(step.tree)}
        <span class="why s" title={step.rule.replaceAll("_", " ")}>{#if step.identity}<Pieces tree={step.identity} />{:else}arithmetic{/if}</span>
      {:else}
        <button type="button" class="btn quiet others" aria-label="Show {hidden} more steps" title="Show {hidden} more steps" onclick={() => (all = true)}>{hidden} more</button>
      {/if}
    </li>
  {/each}
</ol>

{#snippet form(tree: FormulaNode)}<span class="form" {@attach fade}><span><Pieces {tree} /></span></span>{/snippet}

<style>
  ol {
    padding: 0;
    list-style: none;
  }
  /* The rule stands at the right, and below a form that needs the whole line. */
  li {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 0 12px;
    padding: calc(5px * var(--gap)) 0;
    border-top: 1px solid var(--line);
  }
  .form {
    min-width: 0;
    max-width: 100%;
    overflow: auto hidden;
    scrollbar-width: none;
    padding: 1px 0;
    line-height: 1.5;
  }
  .form > span {
    display: inline-block;
  }
  .form :global(math) {
    font-size: 1.1em;
  }
  .why :global(math) {
    font-size: 1.08em;
  }
  .why {
    margin-left: auto;
    color: var(--ink2);
  }
  .others {
    min-height: max(1.75rem, var(--ctl) - 8px);
    /* The word stands below the formulas. */
    margin: 0 calc(-0.75rem - 1px);
  }
</style>
