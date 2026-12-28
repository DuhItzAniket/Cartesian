<script lang="ts">
  import type { Session, SpaceTool, Tool } from "../session.svelte.ts";
  import { zoom } from "../plot/view.ts";
  import { closer } from "../space/camera.ts";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import type { IconName } from "./icons.ts";
  import LookMenu from "./LookMenu.svelte";
  import Menu, { type MenuItem } from "./Menu.svelte";
  import PlaceSwitch from "./PlaceSwitch.svelte";

  let { session, layout }: { session: Session; layout: string } = $props();
  const planeTools: readonly [Tool, IconName, string, string][] = [
    ["select", "select", "Select: click a tile or a curve, drag the view", "V"],
    ["pan", "pan", "Move the view", "H"],
    ["zoom", "zoomwindow", "Zoom to a rectangle", "Z"],
    ["trace", "trace", "Trace the selected curve", "T"],
  ];
  const spaceTools: readonly [SpaceTool, IconName, string, string][] = [
    ["turn", "turn", "Turn: drag the picture", "Esc"],
    ["pan", "pan", "Move the picture", "Shift and drag"],
    ["zoom", "zoomwindow", "Zoom to a rectangle", ""],
  ];
  const tools = $derived<readonly (readonly [string, IconName, string, string])[]>(session.inSpace ? spaceTools : planeTools);
  const tool = $derived<string>(session.inSpace ? session.spaceTool : session.tool);
  function use(next: string) {
    if (session.inSpace) session.spaceTool = next as SpaceTool;
    else session.useTool(next as Tool);
  }
  const camera = $derived(session.project.space.camera);
  const closerBy = (factor: number) => session.spaceSize && session.gaze(closer(camera, session.spaceSize, factor));
  const target = $derived(session.equation(session.tilesTarget));
  const choices = $derived<MenuItem[]>([
    { label: "The selected equation", checked: session.project.tilesOf === "selected", action: () => session.showTilesOf("selected") },
    ...session.entries.map((e, i) => ({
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
    const at = tools.findIndex(([t]) => t === tool);
    const next = (at + by + tools.length) % tools.length;
    use(tools[next][0]);
    bar.querySelectorAll<HTMLElement>('[role="radio"]')[next].focus();
  }
</script>

<div class="room">
<div class="tools" bind:this={bar}>
  <PlaceSwitch {session} />
  <span class="line"></span>
  <div class="group" role="radiogroup" aria-label="Tools" tabindex="-1" onkeydown={key}>
    {#each tools as [name, icon, label, keys], i (name)}
      {#if i === 3}<span class="line"></span>{/if}
      <button
        type="button"
        class="btn quiet icon"
        role="radio"
        aria-checked={tool === name}
        aria-label={label.split(":")[0]}
        title={keys ? `${label} (${keys})` : label}
        tabindex={tool === name ? 0 : -1}
        onclick={() => use(name)}
      >
        <Icon name={icon} />
      </button>
    {/each}
  </div>
  {#if session.inSpace}
  {#if !session.shapeShown}
    <span class="line"></span>
    <IconButton icon="section" label="Section plane" shortcut="S" pressed={session.project.space.section !== null} onclick={() => session.toggleSection()} />
  {/if}
  <span class="grow"></span>
  <LookMenu {session} />
  <span class="line"></span>
  <IconButton icon="zoomin" label="Zoom in" shortcut="+" onclick={() => closerBy(1.5)} />
  <IconButton icon="zoomout" label="Zoom out" shortcut="&minus;" onclick={() => closerBy(1 / 1.5)} />
  <IconButton icon="fit" label="Show everything" shortcut="F" onclick={() => session.gaze({ ...camera, zoom: 1, right: 0, down: 0 })} />
  {:else}
  <span class="grow"></span>
  <label class="check">
    <input
      type="checkbox"
      checked={session.tilesId !== null}
      disabled={!target}
      aria-label="Empty tiles of"
      onchange={() => session.toggleTiles()}
    /><span aria-hidden="true"><span class="long-word">Empty tiles of</span><span class="short-word">Tiles</span></span>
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
  <div class="group steps">
    <IconButton icon="zoomin" label="Zoom in" shortcut="+" onclick={() => step(1.5)} />
    <IconButton icon="zoomout" label="Zoom out" shortcut="&minus;" onclick={() => step(1 / 1.5)} />
  </div>
  <IconButton icon="fit" label="Whole curve" shortcut="F" onclick={() => void session.fit()} />
  {/if}
</div>
</div>

<style>
  /* The width of the bar itself decides about its words; the list beside it changes with the window. */
  .room {
    container-type: inline-size;
    flex: none;
  }
  .short-word {
    display: none;
  }
  @container (max-width: 46rem) {
    .long-word {
      display: none;
    }
    .short-word {
      display: inline;
    }
  }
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
  .tools > :global(.seg) {
    flex: none;
    flex-wrap: nowrap;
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
  /* In a window of 1300 with text of the usual size, and later with larger text. */
  @container (max-width: 43rem) {
    .long {
      display: none;
    }
  }
  /* The narrowest windows of an arrangement: wheel, fingers, keys and the list of commands enlarge as well. */
  @container (max-width: 37.5rem) {
    .steps {
      display: none;
    }
  }
  @container (max-width: 42rem) {
    :global(:is([data-layout="tablet"], [data-layout="upright"])) .steps {
      display: none;
    }
  }
</style>
