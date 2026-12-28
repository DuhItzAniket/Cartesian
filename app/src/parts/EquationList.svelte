<script lang="ts">
  import type { Session } from "../session.svelte.ts";
  import Equation from "./Equation.svelte";
  import { newShape, onlyInFour, shapeNames } from "../project/space.ts";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Menu, { type MenuItem } from "./Menu.svelte";
  import Section from "./Section.svelte";
  import ShapeControls from "./ShapeControls.svelte";
  import Slider from "./Slider.svelte";

  let { session, keys = false }: { session: Session; keys?: boolean } = $props();
  const editing = $derived(session.editing !== null && session.states.get(session.editing)?.kind !== "problem");
  const elsewhere = $derived(session.project.equations.length - session.entries.length);
  const shapes = $derived<MenuItem[]>(
    (Object.keys(shapeNames) as (keyof typeof shapeNames)[]).map((kind) => ({
      label: shapeNames[kind],
      note: onlyInFour(kind) ? "4 dimensions" : "4 to 10 dimensions",
      action: () => session.addShape(newShape(kind)),
    })),
  );
</script>

<div class="head">
  <h2 class="grow">Equations</h2>
  <IconButton icon="add" label="Add an equation" disabled={session.full} onclick={() => session.openDraft()} />
</div>
<div class="scroll">
  <ul aria-label="Equations">
    {#each session.lines as equation (equation.id)}
      <Equation {session} {equation} {keys} />
    {/each}
    {#if session.inSpace && session.project.space.section}<Section {session} />{/if}
  </ul>
  {#if !session.draft && !session.full}
    <button type="button" class="add" onclick={() => session.openDraft()}><Icon name="add" />Type an equation</button>
  {/if}
  {#if session.inSpace && !session.full}
    <div class="shapes"><Menu label="Add a shape in four or more dimensions" items={shapes} align="left"><Icon name="add" />Add a shape<Icon name="down" /></Menu></div>
  {/if}
  {#if editing}
    <p class="hint s m">Enter keeps the equation and opens a new line. Letters other than {session.inSpace ? "x, y and z" : "x and y"} become sliders.</p>
  {/if}
  {#each session.drawable.slice(0, 3) as e (e.id)}
    <div class="shapes"><button type="button" class="btn" onclick={() => session.send(e.id, "space")}>Draw {session.lineOf(e)} here</button></div>
  {/each}
  {#if elsewhere > 0}
    <button type="button" class="away s" onclick={() => session.goTo(session.inSpace ? "plane" : "space")}>
      <Icon name={session.inSpace ? "graph" : "cube"} />Go to {session.inSpace ? "the plane" : "space"}, {elsewhere === 1 ? "one entry" : `${elsewhere} entries`}
    </button>
  {/if}
  {#if session.shapeShown}<ShapeControls {session} />{/if}
  {#if session.parameters.length > 0}
    <section class="sec params" aria-labelledby="parameters">
      <h2 id="parameters">Parameters</h2>
      <ul>
        {#each session.parameters as { parameter, letter } (parameter.name)}
          <Slider {session} {parameter} tree={letter} />
        {/each}
      </ul>
    </section>
  {/if}
</div>

<style>
  .add {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
    min-height: 3.25rem;
    padding: 0 16px;
    border: 0;
    border-bottom: 1px solid var(--line);
    background: none;
    color: var(--ink3);
    text-align: left;
    cursor: text;
  }
  .shapes {
    display: flex;
    align-items: center;
    min-height: 3.25rem;
    padding: 0 10px;
    border-bottom: 1px solid var(--line);
  }
  .shapes > :global(.btn.quiet) {
    gap: 12px;
    color: var(--ink3);
  }
  .shapes > .btn {
    margin: 6px;
    white-space: normal;
  }
  .away {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
    min-height: 2.75rem;
    padding: 0 16px;
    border: 0;
    border-bottom: 1px solid var(--line);
    background: none;
    color: var(--ink2);
    text-align: left;
    cursor: pointer;
  }
  @media (hover: hover) {
    .away:hover {
      background: var(--sunk);
    }
  }
  .away:focus-visible {
    outline-offset: -2px;
  }
  @media (hover: hover) {
    .add:hover {
      background: var(--sunk);
      color: var(--ink2);
    }
  }
  .add:focus-visible {
    outline-offset: -2px;
  }
  .hint {
    padding: 12px 16px;
    border-bottom: 1px solid var(--line);
  }
  .params {
    border-bottom: 0;
  }
</style>
