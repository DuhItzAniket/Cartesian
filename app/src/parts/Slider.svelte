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
  .param {
    display: grid;
    grid-template-columns: minmax(2.25rem, auto) minmax(0, 1fr) 4.75rem;
    gap: 4px 10px;
    align-items: center;
    margin-bottom: 6px;
  }
  .name {
    display: flex;
    align-items: center;
    gap: 3px;
    min-width: 24px;
    min-height: var(--ctl);
    padding: 0;
    border: 0;
    background: none;
    font-size: 1.05em;
    cursor: pointer;
    color: var(--ink3);
  }
  .name > span {
    color: var(--ink);
  }
  .name[aria-expanded="true"] > :global(svg) {
    transform: rotate(180deg);
  }
  /* A finger needs a longer way than a mouse: the slider gets a line of its own. */
  :global(:is([data-layout="tablet"], [data-layout="upright"], [data-layout="phone"], [data-layout="flat"])) .param {
    grid-template-columns: minmax(0, 1fr) 4.75rem;
  }
  :global(:is([data-layout="tablet"], [data-layout="upright"], [data-layout="phone"], [data-layout="flat"])) .param > input[type="range"] {
    grid-column: 1 / -1;
    grid-row: 2;
  }
  .range {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: auto 1fr auto 1fr;
    gap: 8px;
    align-items: center;
    padding: 2px 0 6px;
  }
  input[type="range"] {
    appearance: none;
    width: 100%;
    height: var(--ctl);
    margin: 0;
    background: none;
    cursor: pointer;
  }
  input::-webkit-slider-runnable-track {
    height: 2px;
    background: var(--edge);
  }
  input::-moz-range-track {
    height: 2px;
    background: var(--edge);
  }
  input::-webkit-slider-thumb {
    appearance: none;
    width: 0.875rem;
    height: 0.875rem;
    margin-top: calc(1px - 0.4375rem);
    background: var(--ink);
    border-radius: 2px;
    box-shadow: 0 0 0 2px var(--panel);
  }
  input::-moz-range-thumb {
    width: 0.875rem;
    height: 0.875rem;
    border: 0;
    background: var(--ink);
    border-radius: 2px;
    box-shadow: 0 0 0 2px var(--panel);
  }
  @media (pointer: coarse) {
    input::-webkit-slider-thumb {
      width: 1.25rem;
      height: 1.25rem;
      margin-top: calc(1px - 0.625rem);
    }
  }
  :global([data-layout="phone"]) input::-webkit-slider-thumb {
    width: 1.25rem;
    height: 1.25rem;
    margin-top: calc(1px - 0.625rem);
  }
</style>
