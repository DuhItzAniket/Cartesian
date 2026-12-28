<script lang="ts">
  import { count, milliseconds } from "../plot/words.ts";
  import type { Session } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";

  let { session }: { session: Session } = $props();
  const equation = $derived(session.entries.find((e) => e.id === session.selected) ?? null);
  const state = $derived(equation && session.states.get(equation.id));
  const hint = $derived(
    session.shapeShown
      ? session.dragsShape ? "Drag: turn the shape. Shift and drag: move." : "Drag: turn the view. Ctrl and drag: turn the shape."
      : session.project.space.section ? "Drag the handle: move the section. Drag elsewhere: turn." : "Drag: turn. Shift and drag: move. Wheel: zoom.",
  );
</script>

<div class="status">
  {#if session.inSpace}
    <span class="hint" data-test="view">{hint}</span>
  {:else if session.ends}
    <span data-test="view">View {session.ends.x.join(" to ")}, {session.ends.y.join(" to ")}</span>
  {/if}
  <span class="grow"></span>
  {#if session.tiles && !session.legendInPlot}
    <span class="key">Tiles of equation {session.tiles.number}: <i class="pos">+</i> F &gt; 0, <i class="neg">&minus;</i> F &lt; 0</span>
  {/if}
  {#if session.busy}
    <span class="row">{session.inSpace ? `Computing, ${Math.round(100 * session.space.progress)} %` : session.searching ? "Searching for the whole curve" : "Plotting"} <button type="button" class="stop" onclick={() => session.stop()}><Icon name="stop" size={16} />Stop</button></span>
  {:else if equation && state?.kind === "enclosed" && !session.restless}
    <span>Equation {session.numberOf(equation.id)}: depth {state.result.settings.depth}, {count(state.result.excludedTiles, "tile")}, {milliseconds(state.result.engineMilliseconds)}</span>
  {/if}
  {#if session.inSpace && !session.busy}
    {#if state?.kind === "surface"}<span data-test="size">{count(state.result.triangles.length / 3, "triangle")}, {milliseconds(state.result.engineMilliseconds)}</span>
    {:else if state?.kind === "shape"}<span>Both pictures turn together</span>{/if}
  {/if}
  <span class="row" title={session.engine.place}><Icon name="device" size={18} />This device</span>
</div>

<style>
  .status {
    display: flex;
    align-items: center;
    gap: 20px;
    min-height: 1.75rem;
    padding: 0 12px;
    background: var(--panel);
    border-top: 1px solid var(--line);
    font-size: var(--fs-s);
    color: var(--ink2);
    white-space: nowrap;
    overflow: hidden;
  }
  .hint {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .key i {
    display: inline-block;
    width: 1.1em;
    text-align: center;
    font-style: normal;
    color: var(--enclosed);
    border: 1px solid var(--tile);
    line-height: 1.1;
  }
  .pos {
    background: var(--pos);
  }
  .neg {
    background: var(--neg);
  }
  .stop {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    border: 1px solid var(--edge);
    border-radius: var(--r);
    background: var(--raised);
    padding: 0 6px;
    cursor: pointer;
  }
</style>
