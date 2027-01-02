<script lang="ts">
  import { untrack } from "svelte";
  import Icon from "../parts/Icon.svelte";
  import Slider from "../parts/Slider.svelte";
  import type { SheetProps } from "../views.ts";
  import { rowsOf } from "./lines.ts";
  import SystemExamples from "./SystemExamples.svelte";
  import SystemRow from "./SystemRow.svelte";

  let { session, layout, keys }: SheetProps = $props();
  const sim = $derived(session.simulation);
  const empty = $derived(sim.lines.length === 0);
  /** With the one that is being added. It stays the same field when its first letter makes it a line of the system. */
  const rows = $derived(rowsOf(empty || sim.editing === sim.lines.length ? [...sim.lines, ""] : sim.lines, sim.known, sim.knownLines));
  const problem = $derived(sim.reading && !sim.reading.ok && sim.reading.kind !== "empty" && !sim.typing ? sim.reading : null);
  const letters = $derived(sim.letters.filter((l) => !sim.starts.has(l.parameter.name)));

  $effect(() => {
    session.fieldOpen = sim.editing !== null;
    return () => (session.fieldOpen = false);
  });
  // With a mouse one can type at once. On a touch screen the keys would cover the picture.
  $effect(() => {
    if (empty && !matchMedia("(pointer: coarse)").matches) untrack(() => (sim.editing ??= 0));
  });
</script>

<div class="scroll">
  <h2 class="hidden-text">System</h2>
  <ul aria-label="System">
    {#each rows as row, line (line)}
      <SystemRow {session} {line} {row} {keys} problem={problem?.line === line ? problem : null} example={empty ? "x'' = -x" : ""} />
    {/each}
  </ul>
  {#if problem && problem.line === null}<p class="msg" role="alert">{problem.message}<span class="hidden-text">{" "}{problem.advice}</span></p>{/if}
  {#if empty}
    <SystemExamples {session} {layout} />
  {:else if sim.editing !== sim.lines.length}
    <button type="button" class="add" aria-label="Add a formula" title="Add a formula" onclick={() => (sim.editing = sim.lines.length)}><Icon name="add" /></button>
  {/if}
  {#if letters.length > 0}
    <section class="params">
      <h2 class="hidden-text">Parameters</h2>
      <ul>
        {#each letters as { parameter, letter } (parameter.name)}<Slider {session} {parameter} tree={letter} />{/each}
      </ul>
    </section>
  {/if}
</div>

<style>
  .scroll {
    position: relative;
  }
  .msg {
    padding: 4px 16px 10px 50px;
    color: var(--bad);
  }
  .add {
    display: flex;
    align-items: center;
    width: 100%;
    min-height: max(44px, var(--ctl));
    padding: 0 17px;
    border: 0;
    background: none;
    color: var(--ink2);
    cursor: text;
  }
  @media (hover: hover) {
    .add:hover {
      background: var(--sunk);
      color: var(--ink);
    }
  }
  .add:focus-visible {
    outline-offset: -2px;
  }
  .params {
    margin: 4px 16px 0;
    padding: 10px 0 8px;
    border-top: 1px solid var(--line);
  }
</style>
