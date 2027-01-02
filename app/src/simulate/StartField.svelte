<script lang="ts">
  import type { FormulaNode } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import NumberField from "../parts/NumberField.svelte";
  import { decimalsOf, parameterOf, stepOf } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";

  /** The start value of a state that no line gives. `letter` is its parameter, such as x'(0). */
  let { session, letter, tree }: { session: Session; letter: string; tree: FormulaNode } = $props();
  const parameter = $derived(parameterOf(session.project, letter));
  const step = $derived(stepOf(parameter));
  /** More digits than the step has are shown if the value has them, as after moving the start in the picture. */
  const decimals = $derived(decimalsOf(step));
</script>

<span class="start">
  <NumberField label="Start value of {lineOf(tree)}" value={parameter.value} {decimals} {step} onchange={(value) => session.setParameter(letter, { value })} />
  <span class="name" aria-hidden="true">{#if hasMath()}<Formula {tree} />{:else}{lineOf(tree)}{/if}</span>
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
  /* Its name stands inside, at the left. Nobody could know which of two fields is the speed. */
  .name {
    position: absolute;
    left: 9px;
    top: 50%;
    transform: translateY(-50%);
    color: var(--ink2);
    line-height: 1;
    pointer-events: none;
  }
  .start :global(input) {
    padding-left: 2.1rem;
  }
</style>
