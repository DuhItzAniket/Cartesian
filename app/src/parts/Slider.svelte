<script lang="ts">
  import { untrack } from "svelte";
  import { decimalsOf, onStep, stepOf, type Parameter } from "../project/project.ts";
  import { closedByBack } from "../back.svelte.ts";
  import type { Session } from "../session.svelte.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath } from "../formula/text.ts";
  import type { FormulaNode } from "../engine/types.ts";
  import Icon from "./Icon.svelte";
  import NumberField from "./NumberField.svelte";

  let { session, parameter, tree }: { session: Session; parameter: Parameter; tree: FormulaNode } = $props();
  const name = untrack(() => parameter.name);
  let ranged = $state(false);
  closedByBack(() => ranged, () => (ranged = false));
  const step = $derived(stepOf(parameter));
</script>

<li class="param">
  <button type="button" class="name" aria-label="Range of {name}" title={ranged ? undefined : `Range of ${name}`} aria-expanded={ranged} onclick={() => (ranged = !ranged)}>
    <span>{#if hasMath()}<Formula {tree} />{:else}{name}{/if}</span><Icon name="down" size={14} />
  </button>
  <input
    id="slider-{name}"
    type="range"
    min={parameter.min}
    max={parameter.max}
    step="any"
    value={parameter.value}
    aria-label="Parameter {name}"
    aria-valuetext={String(parameter.value)}
    oninput={(e) => {
      const value = onStep(e.currentTarget.valueAsNumber, step);
      session.setParameter(name, { value: Math.min(parameter.max, Math.max(parameter.min, value)) });
    }}
    onchange={() => session.endGroup()}
    onkeydown={(e) => {
      const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 10, PageDown: -10 }[e.key];
      if (!by) return;
      e.preventDefault();
      const value = onStep(parameter.value + by * step, step);
      session.setParameter(name, { value: Math.min(parameter.max, Math.max(parameter.min, value)) });
    }}
  />
  <NumberField label="Value of {name}" value={parameter.value} decimals={decimalsOf(step)} {step} onchange={(value) => session.setParameter(name, { value })} />
  {#if ranged}
    <div class="range">
      <span class="m s">from</span>
      <NumberField label="Least value of {name}" value={parameter.min} onchange={(min) => session.setParameter(name, { min })} />
      <span class="m s">to</span>
      <NumberField label="Greatest value of {name}" value={parameter.max} onchange={(max) => session.setParameter(name, { max })} />
    </div>
  {/if}
</li>

<style>
  /* A slider begins where the formulas begin. Long names push it to the right. The field has room for the six digits of a
     constant that was found, and the same whatever is in it, so that no slider changes its length while it moves. */
  .param {
    display: grid;
    grid-template-columns: minmax(2.125rem, auto) minmax(0, 1fr) 7rem;
    align-items: center;
    min-height: max(var(--ctl), calc(40px * var(--gap)));
    padding: 0 16px;
  }
  .param > :global(.around) {
    margin-left: 12px;
  }
  .name {
    display: flex;
    align-items: center;
    gap: 1px;
    /* A finger needs more than the letter: the border at the left belongs to the button. */
    min-width: 44px;
    height: var(--ctl);
    margin-left: -10px;
    padding: 0 0 0 10px;
    border: 0;
    background: none;
    cursor: pointer;
    color: var(--ink3);
  }
  .name > span {
    color: var(--ink);
  }
  .name[aria-expanded="true"] > :global(svg) {
    transform: rotate(180deg);
  }
  .range {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: auto 1fr auto 1fr;
    gap: 8px;
    align-items: center;
    padding: 2px 0 6px 2.125rem;
  }
  @media (max-height: 699px) {
    :global([data-layout="phone"]) .param {
      min-height: 44px;
    }
  }
</style>
