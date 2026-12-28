<script lang="ts">
  import { settings } from "../appearance/settings.svelte.ts";
  import { count, milliseconds } from "../plot/words.ts";
  import type { Session } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";

  let { session }: { session: Session } = $props();
  const equation = $derived(session.entries.find((e) => e.id === session.selected) ?? null);
  const known = $derived(equation && session.told.get(equation.id));
  const view = $derived(session.inSpace || !session.ends ? null : `View ${session.ends.x.join(" to ")}, ${session.ends.y.join(" to ")}`);
  const result = $derived(equation && known?.kind === "enclosed" && !session.changing ? known.result : null);
  const mesh = $derived(known?.kind === "surface" && !session.busy ? known.result : null);
  /** What dragging does in space: the nearest use, and the others. */
  const hint = $derived.by(() => {
    if (!session.inSpace) return null;
    if (session.shapeShown) return session.dragsShape ? ["Drag: turn the shape.", "Shift and drag: move."] : ["Drag: turn the view.", "Ctrl and drag: turn the shape."];
    return session.project.space.section ? ["Drag the handle: move the section.", "Drag elsewhere: turn."] : ["Drag: turn.", "Shift and drag: move. Wheel: zoom."];
  });

  /** What gives way if the line is too short, the least important part first. The rest always has room. */
  const giving = ["more", "numbers", "hint", "equation", "words", "key", "view"] as const;
  let gone = $state(0);
  const shown = (part: (typeof giving)[number]) => gone <= giving.indexOf(part);

  /** Takes parts away until the line fits. It is measured again when a part comes, goes or gets longer. */
  function fit(line: HTMLElement) {
    const parts = giving.map((part) => line.querySelectorAll<HTMLElement>(`[data-part="${part}"]`));
    const show = (part: number, yes: boolean) => parts[part].forEach((e) => (e.hidden = !yes));
    giving.forEach((_, i) => show(i, true));
    let count = 0;
    while (line.scrollWidth > line.clientWidth && count < giving.length) show(count++, false);
    gone = count;
  }
  let line: HTMLElement;
  // All digits have the same width, so that a moving view does not lead to a new measurement with every picture.
  const shape = $derived(
    [view, hint, mesh && count(mesh.triangles.length / 3), mesh && milliseconds(mesh.engineMilliseconds), known?.kind, session.busy && session.space.progress.toFixed(2), session.searching, session.legendInPlot, session.tiles?.number, result?.settings.depth, result && count(result.excludedTiles), result && milliseconds(result.engineMilliseconds)]
      .join()
      .replace(/\d/g, "0"),
  );
  $effect(() => {
    void [shape, settings.textScale];
    fit(line);
  });
  $effect(() => {
    const observer = new ResizeObserver(() => fit(line));
    observer.observe(line);
    void document.fonts.ready.then(() => fit(line));
    return () => observer.disconnect();
  });
</script>

<div class="status" bind:this={line}>
  {#if view}<span data-part="view" data-test="view">{view}</span>
  {:else if hint}<span data-part="hint" data-test="view">{hint[0]}<span data-part="more">{" "}{hint[1]}</span></span>{/if}
  <span class="grow"></span>
  {#if session.tiles && !session.legendInPlot}
    <span class="key" data-part="key">Tiles of equation {session.tiles.number}: <i class="pos">+</i> F &gt; 0, <i class="neg">&minus;</i> F &lt; 0</span>
  {/if}
  {#if session.busy}
    <span class="row">{session.inSpace ? `Computing, ${Math.round(100 * session.space.progress)} %` : session.searching ? "Searching for the whole curve" : "Plotting"} <button type="button" class="stop" onclick={() => session.stop()}><Icon name="stop" size={16} />Stop</button></span>
  {:else if equation && result}
    <span data-part="equation">Equation {session.numberOf(equation.id)}: depth {result.settings.depth}<span data-part="numbers">, {count(result.excludedTiles, "tile")}, {milliseconds(result.engineMilliseconds)}</span></span>
  {:else if mesh}
    <span data-part="equation" data-test="size">{count(mesh.triangles.length / 3, "triangle")}<span data-part="numbers">, {milliseconds(mesh.engineMilliseconds)}</span></span>
  {:else if known?.kind === "shape"}<span data-part="numbers">Both pictures turn together</span>{/if}
  <span class="row" title={session.engine.place} role={shown("words") ? undefined : "img"} aria-label={shown("words") ? undefined : "This device"}><Icon name="device" size={18} /><span data-part="words">This device</span></span>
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
  .status > :not(.grow) {
    flex: none;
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
