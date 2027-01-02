<script lang="ts">
  import Icon from "../parts/Icon.svelte";
  import IconButton from "../parts/IconButton.svelte";
  import Menu from "../parts/Menu.svelte";
  import NumberField from "../parts/NumberField.svelte";
  import type { ViewProps } from "../views.ts";
  import { rowAt, speedsFor, speedText, timeDecimals, timeText } from "./time.ts";

  /** The time of a run in the line: play, the track, the moment that is shown, and how fast it goes. */
  let { session, layout }: ViewProps = $props();
  const sim = $derived(session.simulation);
  const small = $derived(layout === "phone" || layout === "flat");
  const span = $derived(sim.span);
  const from = $derived(span?.from ?? 0);
  const to = $derived(span?.to ?? sim.entry?.end ?? 1);
  /** The time of a row, and not a moment between two. */
  const now = $derived.by(() => {
    const { path, time } = sim;
    return span && path && path.count > 0 ? path.rows[rowAt(path, time) * path.width] : from;
  });
  const decimals = $derived(timeDecimals(to - from));
  const shown = $derived(timeText(now, decimals));
  const last = $derived(Number.isInteger(to) ? timeText(to, 0) : timeText(to, decimals));
  const share = (t: number) => `${100 * Math.min(1, Math.max(0, (t - from) / (to - from || 1)))}%`;
  const letter = $derived(sim.known?.independent ?? "t");
  /** So that the track keeps its length while the time goes. */
  const width = $derived(Math.max(timeText(from, decimals).length, timeText(to, decimals).length));
  let ending = $state(false);

  function key(e: KeyboardEvent): void {
    const by = { ArrowRight: 1 / 200, ArrowUp: 1 / 200, ArrowLeft: -1 / 200, ArrowDown: -1 / 200, PageUp: 1 / 20, PageDown: -1 / 20 }[e.key];
    if (by) sim.step(by);
    else if (e.key === "Home") sim.seek(from);
    else if (e.key === "End") sim.seek(to);
    else if (e.key === " ") sim.play();
    else return;
    e.preventDefault();
  }
  function focused(node: HTMLElement): void {
    node.querySelector("input")?.focus();
  }
</script>

{#if sim.lines.length > 0}
<div class={["transport", { small }]} role="group" aria-label="Time">
<div class="parts">
  <button type="button" class="play" aria-label={sim.playing ? "Pause" : "Play"} title="{sim.playing ? 'Pause' : 'Play'} (Space)" disabled={!span} onclick={() => sim.play()}>
    <span><Icon name={sim.playing ? "pause" : "play"} size={18} /></span>
  </button>
  {#if !small}<span class="back"><IconButton icon="restart" label="Back to the start" shortcut="Home" disabled={!span} onclick={() => sim.seek(from)} /></span>{/if}
  <div class="track" style:--played={share(now)} style:--computed={share(span?.reached ?? from)}>
    <i></i>
    <input type="range" min="0" max="1" step="any" value={(now - from) / (to - from || 1)} disabled={!span} aria-label="Time" aria-valuetext="{letter} = {shown}" oninput={(e) => sim.seek(from + e.currentTarget.valueAsNumber * (to - from))} onkeydown={key} />
  </div>
  <span class={["time", { nothing: !span }]}>
    <span class="now" style:min-width="calc({width}ch + 0.9em)"><math><mi>{letter}</mi></math> <span data-test="time">{shown}</span></span>
    {#if ending && sim.entry}
      <span class="end" {@attach focused} onfocusout={() => (ending = false)} role="presentation"><NumberField label="End of the run" value={sim.entry.end} onchange={(end) => sim.adjust({ end }, "end")} /></span>
    {:else}<button type="button" class="of" aria-label="End of the run: {last}" title="End of the run" onclick={() => (ending = true)}>/ {last}</button>{/if}
  </span>
  {#if !small}
    <span class="speed"><Menu label="Speed" items={speedsFor(to - from).map((speed) => ({ label: speedText(speed), checked: speed === sim.pace, action: () => (sim.speed = speed) }))}>
      <span class="hidden-text">Speed: </span>{speedText(sim.pace)}<Icon name="down" size={16} />
    </Menu></span>
  {/if}
</div>
</div>
{/if}

<style>
  /* The words beside it come and go, and a run can end early. Play keeps its place all the same: what the words get follows
     from the width of the line (100cqi) alone, and where they need more they take several rows. */
  .transport {
    container-type: inline-size;
    flex: none;
    width: max(100cqi - 20rem, 50cqi);
    margin-left: auto;
  }
  .small {
    width: max(100cqi - 16rem, 8rem);
  }
  .parts {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .small > .parts {
    gap: 4px;
  }
  /* In a row of its own below the words. */
  :global(.apart) .transport {
    width: 100%;
  }
  .play {
    flex: none;
    display: grid;
    place-items: center;
    width: var(--ctl);
    height: var(--ctl);
    padding: 0;
    border: 0;
    background: none;
    cursor: pointer;
    -webkit-tap-highlight-color: transparent;
  }
  .play > span {
    display: grid;
    place-items: center;
    width: min(100%, 2.25rem);
    aspect-ratio: 1;
    border-radius: 50%;
    background: var(--ink);
    color: var(--paper);
  }
  .play:disabled {
    cursor: default;
  }
  .play:disabled > span {
    background: none;
    color: var(--ink3);
    border: 1px dashed var(--edge);
  }
  @media (hover: hover) {
    .play:enabled:hover > span {
      background: var(--ink2);
    }
  }
  .track {
    position: relative;
    flex: 1;
    min-width: 2.5rem;
  }
  .track > i {
    position: absolute;
    inset: calc(50% - 1px) 0 auto;
    height: 2px;
    background: linear-gradient(var(--edge), var(--edge)) 0 / var(--computed) 100% no-repeat var(--line);
  }
  .track > i::after {
    content: "";
    position: absolute;
    inset: 0 auto 0 0;
    width: var(--played);
    background: var(--ink);
  }
  input {
    display: block;
    position: relative;
  }
  input::-webkit-slider-runnable-track {
    background: none;
  }
  input::-moz-range-track {
    background: none;
  }
  input:disabled {
    visibility: hidden;
  }
  .time {
    flex: none;
    display: flex;
    align-items: center;
    white-space: nowrap;
  }
  .nothing {
    visibility: hidden;
  }
  .now {
    text-align: right;
  }
  .now :global(math) {
    margin-right: 0.15em;
    font-size: 1.15em;
  }
  .of {
    min-height: var(--ctl);
    padding: 0 4px;
    border: 0;
    border-radius: var(--r);
    background: none;
    color: var(--ink2);
    cursor: pointer;
  }
  @media (hover: hover) {
    .of:hover {
      background: var(--sunk);
      color: var(--ink);
    }
  }
  .end {
    width: 4.5rem;
    margin-left: 6px;
  }
  @media (forced-colors: active) {
    .track > i {
      background: linear-gradient(CanvasText, CanvasText) 0 / var(--computed) 100% no-repeat GrayText;
      forced-color-adjust: none;
    }
    .track > i::after {
      background: Highlight;
    }
    .play:enabled > span {
      border: 2px solid;
    }
  }
  /* Beside open details on a tablet. The speed is in them as well, and the start at the left end of the track. */
  @container (max-width: 22rem) {
    .speed {
      display: none;
    }
  }
  @container (max-width: 19rem) {
    .back {
      display: none;
    }
  }
  /* The time of the end goes before the track gets too short for a finger. */
  @container (max-width: 15rem) {
    .of {
      display: none;
    }
  }
  /* Very large text on a small phone: the time stands below the track. */
  @container (max-width: 9rem) {
    .parts {
      flex-wrap: wrap;
    }
    .time {
      margin-left: auto;
    }
  }
  /* Not even there: it is in the details, and in the value of the track. */
  @container (max-width: 5rem) {
    .time {
      display: none;
    }
  }
</style>
