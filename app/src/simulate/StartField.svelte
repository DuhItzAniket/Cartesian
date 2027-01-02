<script lang="ts">
  import type { FormulaNode } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import NumberField from "../parts/NumberField.svelte";
  import { decimalsOf, parameterOf, stepOf } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";

  /** The start value of a state that no line gives. `letter` is its parameter, such as x'(0). */
  let { session, letter, tree, from }: { session: Session; letter: string; tree: FormulaNode; from: number } = $props();
  const parameter = $derived(parameterOf(session.project, letter));
  const step = $derived(stepOf(parameter));
  /** More digits than the step has are shown if the value has them, as after moving the start in the picture. */
  const decimals = $derived(decimalsOf(step));
  const at = $derived(String(from).replace("-", "\u2212"));
  let wide = $state(0);
</script>

<span class="start" style:--name="{wide}px">
  <NumberField label="Start value of {lineOf(tree)}" value={parameter.value} {decimals} {step} onchange={(value) => session.setParameter(letter, { value })} />
  <span class="name" aria-hidden="true" bind:clientWidth={wide}>{#if hasMath()}<Formula {tree} />{:else}{lineOf(tree)}{/if}<span class="at">({at})</span></span>
</span>

<style>
  .start {
    position: relative;
    flex: 1 1 5.75rem;
    min-width: 5.5rem;
    max-width: 8.5rem;
  }
  :global([data-layout="phone"]) .start {
    flex: 0 1 5.75rem;
    width: 5.75rem;
  }
  /* Its name stands inside, at the left: x(0) and not x, which has another value as soon as the run plays. */
  .name {
    position: absolute;
    left: 9px;
    top: 50%;
    transform: translateY(-50%);
    line-height: 1;
    white-space: nowrap;
    pointer-events: none;
  }
  .at {
    color: var(--ink2);
  }
  .start :global(input) {
    padding-left: calc(9px + var(--name) + 4px);
  }
</style>
