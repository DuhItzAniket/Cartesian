<script lang="ts">
  // One equation drawn by the plotter and by a test of the sign, computed on this device when somebody asks.
  import type { PlotResult, SignTest } from "../engine/types.ts";
  import { examples } from "../examples.ts";
  import { count } from "../plot/words.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import Picture from "./Picture.svelte";
  import Sign from "./Sign.svelte";

  let { session }: { session: Session } = $props();
  const { equations: [equation], reach } = examples[0];
  const view = { xMin: -reach, xMax: reach, yMin: -reach, yMax: reach };
  const CELLS = 1024;

  let side = $state(0);
  let enclosed = $state.raw<PlotResult | null>(null);
  let test = $state.raw<SignTest | null>(null);
  let failure = $state("");
  const size = $derived({ width: side, height: side });
  const camera = $derived({ x: 0, y: 0, unitsPerPixel: (2 * reach) / side });

  $effect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const fail = (e: unknown) => signal.aborted || (failure = messageOf(e));
    session.engine.plot({ equation, view, depth: 10, tiles: true }, signal).then((r) => (enclosed = r), fail);
    session.engine.signTest({ equation, view, depth: 10 }, CELLS, signal).then((r) => (test = r), fail);
    return () => controller.abort();
  });
</script>

<div class="pair">
  <figure>
    <figcaption class="green"><Sign kind="enclosed" /><b>Enclosed</b></figcaption>
    <div class="square" bind:clientWidth={side}>
      {#if side > 0}
        <Picture
          smooth
          label="Circle of radius 3, enclosed by tiles without a point of the curve"
          {size}
          {camera}
          curves={enclosed ? [{ number: 1, colour: 1, width: 2, result: enclosed, stale: false }] : []}
          tiles={enclosed}
        />
      {/if}
    </div>
  </figure>
  <figure>
    <figcaption><Sign kind="preview" /><b>Sampled</b></figcaption>
    <div class="square">
      {#if side > 0}<Picture label="The same view, {test?.changes.length ? 'with the cells in which the sign changes' : 'empty: the test of the sign finds nothing'}" {size} {camera} curves={[]} />{/if}
    </div>
    <p class="m" data-test="sign-test">
      {#if failure}<b class="bad">{failure}</b>{:else if !test}Testing{:else if test.changes.length === 0}{count(test.points)} points tested: the sign never changes, so nothing is drawn.{:else}{count(test.points)} points tested: the sign changes in {count(test.changes.length / 2)} cells.{/if}
    </p>
  </figure>
</div>

<style>
  .pair {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px;
    padding: 4px 0 10px;
  }
  :global([data-layout="phone"]) .pair {
    grid-template-columns: minmax(0, 1fr);
  }
  figcaption {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-bottom: 6px;
  }
  .green {
    color: var(--enclosed);
  }
  .square {
    aspect-ratio: 1;
    overflow: hidden;
    outline: 1px solid var(--line);
    background: var(--paper);
  }
  p {
    margin-top: 6px;
    line-height: 1.35;
  }
  .bad {
    color: var(--bad);
  }
</style>
