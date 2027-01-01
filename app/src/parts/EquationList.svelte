<script lang="ts">
  import type { Session } from "../session.svelte.ts";
  import Equation from "./Equation.svelte";
  import { newShape, onlyInFour, shapeNames } from "../project/space.ts";
  import Icon from "./Icon.svelte";
  import Menu, { type MenuItem } from "./Menu.svelte";
  import Section from "./Section.svelte";
  import Slider from "./Slider.svelte";

  /** The sheet of the plane and of space: entries, the section, a new line, and the values of the letters. */
  let { session, keys = false }: { session: Session; keys?: boolean } = $props();
  const shapes = $derived<MenuItem[]>(
    (Object.keys(shapeNames) as (keyof typeof shapeNames)[]).map((kind) => ({
      label: shapeNames[kind],
      note: onlyInFour(kind) ? "4 dimensions" : "4 to 10 dimensions",
      action: () => session.addShape(newShape(kind)),
    })),
  );
</script>

<div class={["scroll sheet", { both: session.parameters.length > 0 }]}>
  <div class="entries">
    <h2 class="hidden-text">Equations</h2>
    <ul aria-label="Equations">
      {#each session.lines as equation (equation.id)}
        <Equation {session} {equation} {keys} />
      {/each}
      {#if session.inSpace && session.project.space.section}<Section {session} />{/if}
    </ul>
    {#each session.drawable.slice(0, 3) as e (e.id)}
      <button type="button" class="draw" aria-label="Draw {session.lineOf(e)} here" title="Draw {session.lineOf(e)} here" onclick={() => session.send(e.id, "space")}><Icon name="cube" /><span>{session.lineOf(e)}</span></button>
    {/each}
    {#if !session.full}
      <div class="new">
        {#if !session.draft}
          <button type="button" class="add" aria-label="Type an equation" title="Type an equation" onclick={() => session.openDraft()}><span><Icon name="add" /></span></button>
        {/if}
        {#if session.inSpace}
          <div class="shapes"><Menu label="Add a shape" items={shapes} icon="addshape" /></div>
        {/if}
      </div>
    {/if}
  </div>
  {#if session.parameters.length > 0}
    <section class="params" aria-labelledby="parameters">
      <h2 id="parameters" class="hidden-text">Parameters</h2>
      <ul>
        {#each session.parameters as { parameter, letter } (parameter.name)}
          <Slider {session} {parameter} tree={letter} />
        {/each}
      </ul>
    </section>
  {/if}
</div>

<style>
  .new {
    display: flex;
    align-items: center;
    min-height: calc(36px + 1rem * var(--gap));
    padding-right: 8px;
  }
  /* The whole row opens a new line. The sign stands where the numbers stand. */
  .add {
    flex: 1;
    align-self: stretch;
    display: flex;
    align-items: center;
    min-width: 0;
    padding: 0 0 0 16px;
    border: 0;
    background: none;
    color: var(--ink2);
    cursor: text;
  }
  .add span {
    display: grid;
    place-items: center;
    width: 1.375rem;
  }
  .shapes {
    margin-left: auto;
    color: var(--ink2);
  }
  .draw {
    display: grid;
    grid-template-columns: 1.375rem minmax(0, 1fr);
    justify-items: center;
    align-items: center;
    gap: 12px;
    width: 100%;
    min-height: calc(36px + 1rem * var(--gap));
    padding: 4px 16px;
    border: 0;
    background: none;
    color: var(--ink2);
    text-align: left;
    cursor: pointer;
  }
  .draw span {
    justify-self: start;
    font-size: 1.0625rem;
    color: var(--ink);
    overflow-wrap: anywhere;
  }
  @media (hover: hover) {
    .add:hover,
    .draw:hover {
      background: var(--sunk);
      color: var(--ink);
    }
  }
  .add:focus-visible,
  .draw:focus-visible {
    outline-offset: -2px;
  }
  .params {
    padding: 8px 0;
  }
  .params::before {
    content: "";
    display: block;
    height: 1px;
    margin: 0 16px 8px;
    background: var(--line);
  }
  :global([data-layout="phone"]) .params {
    padding: 0 0 4px;
  }
  :global([data-layout="phone"]) .params::before {
    display: none;
  }
  /* Below the picture across the whole width: formulas at the left, numbers at the right. */
  :global([data-layout="upright"]) .both {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
  :global([data-layout="upright"]) .both > .params {
    border-left: 1px solid var(--line);
  }
  :global([data-layout="upright"]) .params::before {
    display: none;
  }
  :global([data-layout="phone"]) .new {
    min-height: 44px;
  }
</style>
