<script lang="ts">
  import type { Session } from "../session.svelte.ts";
  import Equation from "./Equation.svelte";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Slider from "./Slider.svelte";

  let { session, keys = false }: { session: Session; keys?: boolean } = $props();
  const editing = $derived(session.editing !== null && session.states.get(session.editing)?.kind !== "problem");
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
  </ul>
  {#if !session.draft && !session.full}
    <button type="button" class="add" onclick={() => session.openDraft()}><Icon name="add" />Type an equation</button>
  {/if}
  {#if editing}
    <p class="hint s m">Enter keeps the equation and opens a new line. Letters other than x and y become sliders.</p>
  {/if}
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
