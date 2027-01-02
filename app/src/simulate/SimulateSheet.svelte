<script lang="ts">
  import { untrack } from "svelte";
  import { fadeBelow } from "../parts/fade.ts";
  import Icon from "../parts/Icon.svelte";
  import Parameters from "../parts/Parameters.svelte";
  import type { SheetProps } from "../views.ts";
  import { rowsOf } from "./lines.ts";
  import SystemExamples from "./SystemExamples.svelte";
  import SystemRow from "./SystemRow.svelte";

  let { session, keys }: SheetProps = $props();
  const sim = $derived(session.simulation);
  const empty = $derived(sim.lines.length === 0);
  /** With the one that is being added. It stays the same field when its first letter makes it a line of the system. */
  const rows = $derived(rowsOf(empty || sim.editing === sim.lines.length ? [...sim.lines, ""] : sim.lines, sim.known, sim.knownLines));
  const problem = $derived(sim.reading && !sim.reading.ok && !["empty", "internal"].includes(sim.reading.kind) && !sim.typing ? sim.reading : null);
  const letters = $derived(sim.letters.filter((l) => !sim.starts.has(l.parameter.name)));
  /** In the order of the sheet, as the first four of the other pictures. */
  const first = ["Pendulum", "Orbit", "Lorenz", "Prey"];

  $effect(() => {
    session.fieldOpen = sim.editing !== null;
    return () => (session.fieldOpen = false);
  });
  // With a mouse one can type at once. On a touch screen the keys would cover the picture.
  $effect(() => {
    if (empty && !matchMedia("(pointer: coarse)").matches) untrack(() => (sim.editing ??= 0));
  });

  let scroll: HTMLElement;
  // Another project begins at its first line, wherever this one was scrolled to.
  $effect(() => {
    void session.project.document;
    scroll.scrollTop = 0;
  });
  $effect(() => {
    void (letters.length > 0);
    return fadeBelow(scroll);
  });
</script>

<div class={["scroll sheet", { both: letters.length > 0 }]} bind:this={scroll}>
  <div class="entries">
    <h2 class="hidden-text">System</h2>
    <ul aria-label="System">
      {#each rows as row, line (line)}
        <SystemRow {session} {line} {row} {keys} problem={problem?.line === line ? problem : null} {empty} />
      {/each}
    </ul>
    {#if problem && problem.line === null}<p class="msg" role="alert">{problem.message}<span class="hidden-text">{" "}{problem.advice}</span></p>{/if}
    {#if empty}
      {#if session.blank}<div class="examples"><SystemExamples {session} titles={first} /></div>{/if}
    {:else if sim.editing !== sim.lines.length}
      <div class="new">
        <button type="button" class="add" aria-label="Add a formula" title="Add a formula" onclick={() => (sim.editing = sim.lines.length)}><span><Icon name="add" /></span></button>
      </div>
    {/if}
  </div>
  <Parameters {session} {letters} />
</div>

<style>
  .msg {
    padding: 4px 16px 10px 50px;
    color: var(--bad);
    line-height: 1.3;
  }
  .new {
    display: flex;
    min-height: calc(36px + 1rem * var(--gap));
  }
  /* The whole row opens a new line. The sign stands where the numbers stand. */
  .add {
    flex: 1;
    display: flex;
    align-items: center;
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
  @media (hover: hover) {
    .add:hover {
      background: var(--sunk);
      color: var(--ink);
    }
  }
  .add:focus-visible {
    outline-offset: -2px;
  }
  .examples {
    --across: 2;
    padding: 10px 16px 16px;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"], [data-layout="flat"])) .examples {
    --across: 4;
  }
  :global([data-layout="upright"]) .both {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
  :global([data-layout="phone"]) .new {
    min-height: 44px;
  }
</style>
