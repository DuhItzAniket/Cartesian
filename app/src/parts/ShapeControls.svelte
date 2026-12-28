<script lang="ts">
  import { decimalsOf, onStep, stepOf } from "../project/project.ts";
  import { angleOf, axisName, cubePositionOf, cubePositions, inPosition, planeName, planesOf, turned, type CubePosition, type Shape } from "../project/space.ts";
  import type { Session } from "../session.svelte.ts";
  import { cornerPlaces } from "../space/polytope.ts";
  import { number } from "../space/words.ts";
  import Icon from "./Icon.svelte";
  import NumberField from "./NumberField.svelte";
  import Segments from "./Segments.svelte";

  /** Slices and turns of the shape that the picture shows. */
  let { session }: { session: Session } = $props();
  const entry = $derived(session.shapeShown!);
  const shape = $derived(entry.shape!);
  const id = $derived(entry.id);
  const result = $derived(session.space.shapeOf(id));
  const four = $derived(shape.dimension === 4);
  const marks = $derived(result && four ? cornerPlaces(result) : []);
  const step = $derived(stepOf({ name: "", value: 0, min: -shape.size, max: shape.size }));
  const change = (next: (s: Shape) => Shape, group: string) => session.adjustShape(id, next, group);

  /** With more than four dimensions, the planes of one hidden axis at a time. */
  let hidden = $state(3);
  const axis = $derived(Math.min(hidden, shape.dimension - 1));
  const planes = $derived(planesOf(shape.dimension).filter(([, to]) => to === axis));
  const turns = $derived(planes.map((plane) => ({ plane, angle: angleOf(shape, plane) })));
  const position = $derived(shape.kind === "cube" && four ? cubePositionOf(shape) : null);
  const chosen = (plane: readonly [number, number]) => shape.chosen.some((p) => p[0] === plane[0] && p[1] === plane[1]);

  function choose(plane: [number, number], on: boolean) {
    change((s) => ({ ...s, chosen: on ? [...s.chosen, plane] : s.chosen.filter((p) => p[0] !== plane[0] || p[1] !== plane[1]) }), "chosen");
    session.endGroup();
  }
  /** The slice nearest to the fourth axis is the last one of the list. */
  const slice = (i: number, value: number) =>
    change((s) => ({ ...s, slices: s.slices.map((v, k) => (k === i ? Math.min(s.size, Math.max(-s.size, value)) : v)) }), `slice ${i}`);
  const letterOf = (i: number) => (four ? "s" : axisName(shape.dimension - 1 - i));
  const keyed = (e: KeyboardEvent, by: number, take: (steps: number) => void) => {
    const steps = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 10, PageDown: -10 }[e.key];
    if (!steps) return;
    e.preventDefault();
    take(steps * by);
  };
</script>

<section class="sec" aria-labelledby="slice-title">
  <h2 id="slice-title">Slice</h2>
  {#each shape.slices as value, i (i)}
    <div class="line">
      <span class="math">{letterOf(i)}</span>
      <div class="scale">
        <input
          type="range"
          class="slider"
          min={-shape.size}
          max={shape.size}
          step="any"
          {value}
          aria-label="Position of the slice along {four ? "the fourth direction" : `axis ${shape.dimension - i}`}"
          aria-valuetext={number(value)}
          oninput={(e) => slice(i, onStep(e.currentTarget.valueAsNumber, step))}
          onchange={() => session.endGroup()}
          onkeydown={(e) => keyed(e, step, (by) => slice(i, onStep(value + by, step)))}
        />
        {#if marks.length > 0}
          <div class="marks" aria-hidden="true">
            {#each marks as m (m)}<span style:left="{((m / shape.size + 1) / 2) * 100}%">{#if marks.length <= 5}{number(m, 3)}{/if}</span>{/each}
          </div>
        {/if}
      </div>
      <NumberField label="Position {letterOf(i)} of the slice" {value} decimals={decimalsOf(step)} {step} onchange={(v) => slice(i, v)} />
    </div>
  {/each}
  <p class="m s">
    {#if four}<i class="math">s</i> is the position along the fourth direction; 0 is the centre.{#if marks.length > 0}{" "}At each mark the slice passes corners.{/if}
    {:else}One position for every direction after the third; 0 is the centre.{/if}
  </p>
</section>

<section class="sec" aria-labelledby="turn-title">
  <h2 id="turn-title">Turn the shape</h2>
  {#if shape.kind === "cube" && four}
    <Segments
      label="What points along the fourth direction"
      options={Object.entries(cubePositions).map(([k, [name]]) => [k as CubePosition, name] as const)}
      value={position ?? ("none" as CubePosition)}
      onchange={(p) => session.adjustShape(id, (s) => inPosition(s, p))}
    />
    <p class="m s">{position ? `${position === "edge" ? "An" : "A"} ${cubePositions[position][0].toLowerCase()} of the cube points along the fourth direction.` : "No part of the cube points exactly along the fourth direction."}</p>
  {/if}
  {#if !four}
    <div class="set">
      <label class="name" for="hidden-axis">Into</label>
      <select id="hidden-axis" class="field" value={axis} onchange={(e) => (hidden = Number(e.currentTarget.value))}>
        {#each Array.from({ length: shape.dimension - 3 }, (_, i) => i + 3) as a (a)}<option value={a}>direction {axisName(a)}</option>{/each}
      </select>
    </div>
  {/if}
  {#each turns as { plane, angle } (plane.join())}
    <div class="line">
      <label class="check plane" title="Turn in this plane by dragging and playing">
        <input type="checkbox" checked={chosen(plane)} aria-label="Turn in the plane {planeName(plane)} by dragging and playing" onchange={(e) => choose(plane, e.currentTarget.checked)} />
        <span class="math">{planeName(plane)}</span>
      </label>
      <input
        type="range"
        class="slider"
        min="-180"
        max="180"
        step="any"
        value={angle}
        aria-label="Angle in the plane {planeName(plane)}"
        aria-valuetext="{number(angle, 4)} degrees"
        oninput={(e) => change((s) => turned(s, plane, Math.round(e.currentTarget.valueAsNumber)), `angle ${plane}`)}
        onchange={() => session.endGroup()}
        onkeydown={(e) => keyed(e, 1, (by) => change((s) => turned(s, plane, angle + by), `angle ${plane}`))}
      />
      <NumberField label="Angle {planeName(plane)} in degrees" value={angle} decimals={1} onchange={(v) => change((s) => turned(s, plane, v), `angle ${plane}`)} />
    </div>
  {/each}
  <div class="play">
    <button type="button" class="btn" disabled={shape.chosen.length === 0} onclick={() => (session.playing = !session.playing)}>
      <Icon name={session.playing ? "pause" : "play"} />{session.playing ? "Pause" : "Play"}
    </button>
    <select class="field" aria-label="Speed of playing" bind:value={session.speed}>
      {#each [5, 15, 30, 60, 90] as v (v)}<option value={v}>{v}° per second</option>{/each}
    </select>
  </div>
  <div class="set">
    <span class="name">Dragging</span>
    <Segments label="What dragging turns" options={[["view", "View"], ["shape", "Shape"]]} value={session.dragsShape ? "shape" : "view"} onchange={(v) => (session.dragsShape = v === "shape")} />
  </div>
  <p class="m s">{shape.chosen.length === 0 ? "Tick a plane to turn the shape in it." : `Sideways turns in ${planeName(shape.chosen[0])}${shape.chosen[1] ? `, up and down in ${planeName(shape.chosen[1])}` : ""}. Playing turns in all ticked planes.`}</p>
</section>

<style>
  .sec {
    display: grid;
    gap: 8px;
  }
  .sec > h2 {
    margin-bottom: 0;
  }
  .math {
    font: italic 400 1.15em var(--math);
    white-space: nowrap;
  }
  .line {
    display: grid;
    grid-template-columns: 1.5rem minmax(0, 1fr) 4.75rem;
    gap: 10px;
    align-items: center;
  }
  .line:has(.plane) {
    grid-template-columns: 4rem minmax(0, 1fr) 5.75rem;
  }
  .plane {
    gap: 8px;
  }
  .scale {
    position: relative;
  }
  .marks {
    position: relative;
    height: 1.35rem;
    /* From the middle of the thumb at one end to its middle at the other. */
    margin: -6px 0.4375rem 0;
    font-size: 0.8125rem;
    color: var(--ink2);
  }
  .marks span {
    position: absolute;
    transform: translateX(-50%);
  }
  .marks span::before {
    content: "";
    display: block;
    height: 6px;
    width: 0;
    margin: 0 auto;
    border-left: 1px solid var(--edge);
  }
  .play {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    gap: 10px;
  }
</style>
