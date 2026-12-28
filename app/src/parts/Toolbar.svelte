<script lang="ts">
  import type { Session, Tool } from "../session.svelte.ts";
  import { zoom } from "../plot/view.ts";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import type { IconName } from "./icons.ts";
  import Menu, { type MenuItem } from "./Menu.svelte";

  let { session, layout }: { session: Session; layout: string } = $props();
  const tools: readonly [Tool, IconName, string, string][] = [
    ["select", "select", "Select: click a tile or a curve, drag the view", "V"],
    ["pan", "pan", "Move the view", "H"],
    ["zoom", "zoomwindow", "Zoom to a rectangle", "Z"],
    ["trace", "trace", "Trace the selected curve", "T"],
  ];
  const target = $derived(session.equation(session.tilesTarget));
  const choices = $derived<MenuItem[]>([
    { label: "The selected equation", checked: session.project.tilesOf === "selected", action: () => session.showTilesOf("selected") },
    ...session.project.equations.map((e, i) => ({
      label: `Equation ${i + 1}`,
      note: e.shown ? undefined : "hidden",
      disabled: !e.shown,
      checked: e.id === session.project.tilesOf,
      apart: i === 0,
      action: () => session.showTilesOf(e.id),
    })),
  ]);
  const step = (factor: number) => session.camera && session.size && session.look(zoom(session.camera, session.size, factor), null);
  let bar: HTMLDivElement;

  /** Arrow keys walk through the tools, as in a list of choices. */
  function key(e: KeyboardEvent) {
    const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!by) return;
    e.preventDefault();
    const at = tools.findIndex(([t]) => t === session.tool);
    const next = (at + by + tools.length) % tools.length;
    session.useTool(tools[next][0]);
    bar.querySelectorAll<HTMLElement>('[role="radio"]')[next].focus();
  }
</script>

<div class="tools" bind:this={bar}>
  <div class="group" role="radiogroup" aria-label="Tools" tabindex="-1" onkeydown={key}>
    {#each tools as [tool, icon, label, keys], i (tool)}
      {#if i === 3}<span class="line"></span>{/if}
      <button
        type="button"
        class="btn quiet icon"
        role="radio"
        aria-checked={session.tool === tool}
        aria-label={label.split(":")[0]}
        title="{label} ({keys})"
        tabindex={session.tool === tool ? 0 : -1}
        onclick={() => session.useTool(tool)}
      >
        <Icon name={icon} />
      </button>
    {/each}
  </div>
  <span class="grow"></span>
  <label class="check">
    <input
      type="checkbox"
      checked={session.tilesId !== null}
      disabled={!target}
      onchange={() => session.toggleTiles()}
    />Empty tiles of
  </label>
  {#if target}
    <Menu label="Equation whose empty tiles are shown: {session.numberOf(target.id)}" items={choices}>
      <span class="hidden-text">Equation whose empty tiles are shown:</span>
      <i class="nb" data-curve={target.colour}>{session.numberOf(target.id)}</i>
      {#if layout === "wide"}<span class="long" aria-hidden="true">equation {session.numberOf(target.id)}</span>{/if}
      <Icon name="down" />
    </Menu>
  {:else}<span class="m none">no equation</span>{/if}
  <label class="check grid">
    <input type="checkbox" checked={session.project.grid} onchange={(e) => session.change({ ...session.project, grid: e.currentTarget.checked })} />Grid
  </label>
  <span class="line"></span>
  <IconButton icon="zoomin" label="Zoom in" shortcut="+" onclick={() => step(1.5)} />
  <IconButton icon="zoomout" label="Zoom out" shortcut="&minus;" onclick={() => step(1 / 1.5)} />
  <IconButton icon="fit" label="Whole curve" shortcut="F" onclick={() => void session.fit()} />
</div>

<style>
  .tools {
    container-type: inline-size;
    display: flex;
    align-items: center;
    gap: 2px;
    min-height: max(44px, 2rem);
    padding: 0 8px;
    background: var(--panel);
    border-bottom: 1px solid var(--line);
    white-space: nowrap;
  }
  .group {
    display: flex;
    align-items: center;
    gap: 2px;
  }
  .line {
    width: 1px;
    height: 1.25rem;
    margin: 0 6px;
    background: var(--line);
  }
  .check {
    gap: 8px;
  }
  .grid {
    margin: 0 6px 0 10px;
  }
  .none {
    padding: 0 6px;
  }
  :global([data-layout="tablet"]) .tools,
  :global([data-layout="upright"]) .tools {
    min-height: max(52px, 2rem);
    padding: 0 4px;
    gap: 0;
  }
  /* In a window of 1280 with text of the usual size, and later with larger text. */
  @container (max-width: 39rem) {
    .long {
      display: none;
    }
  }
</style>
