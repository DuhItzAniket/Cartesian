<script lang="ts">
  import { settings } from "../appearance/settings.svelte.ts";
  import { decimalsOf, onStep, stepOf } from "../project/project.ts";
  import { angleOf, axisName, cubePositionOf, cubePositions, inPosition, planeName, planesOf, turned, type CubePosition, type Shape } from "../project/space.ts";
  import type { Session } from "../session.svelte.ts";
  import { cornerPlaces } from "../space/polytope.ts";
  import { number } from "../space/words.ts";
  import Icon from "./Icon.svelte";
  import NumberField from "./NumberField.svelte";
  import Segments from "./Segments.svelte";

  /** Slices and turns of the shape that the picture shows, below its row. */
  let { session }: { session: Session } = $props();
  const entry = $derived(session.shapeShown!);
  const shape = $derived(entry.shape!);
  const id = $derived(entry.id);
  const result = $derived(session.space.shapeOf(id));
  const four = $derived(shape.dimension === 4);
  const marks = $derived(result && four ? cornerPlaces(result) : []);
  /** Numbers stand at all marks or at none: two that touch cannot be read, and one alone would hide that there are more. */
  let across = $state(0);
  const figure = $derived(6.5 * settings.textScale);
  const numbered = $derived(
    marks.length <= 5 &&
      marks.every((m, i) => i === 0 || ((m - marks[i - 1]) / (2 * shape.size)) * across > (figure * (number(m, 3).length + number(marks[i - 1], 3).length)) / 2),
  );
  const step = $derived(stepOf({ name: "", value: 0, min: -shape.size, max: shape.size }));
  const change = (next: (s: Shape) => Shape, group: string) => session.adjustShape(id, next, group);

  /** Ctrl or Cmd turns the shape as the pressed tool does, so the arrows say which way turns in which plane. */
  let held = $state(false);
  const same = (a: readonly [number, number], b: readonly [number, number] | undefined) => b !== undefined && a[0] === b[0] && a[1] === b[1];

  /** With more than four dimensions, the planes of one hidden axis at a time. */
  let hidden = $state(3);
  const axis = $derived(Math.min(hidden, shape.dimension - 1));
  const planes = $derived(planesOf(shape.dimension).filter(([, to]) => to === axis));
  const turns = $derived(planes.map((plane) => ({ plane, angle: angleOf(shape, plane) })));
  const position = $derived(shape.kind === "cube" && four ? cubePositionOf(shape) : null);
  const chosen = (plane: readonly [number, number]) => shape.chosen.some((p) => same(plane, p));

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

<svelte:window
  onkeydown={(e) => (held = e.ctrlKey || e.metaKey)}
  onkeyup={(e) => (held = e.ctrlKey || e.metaKey)}
  onblur={() => (held = false)}
/>

<!-- x, w, or x with a number below the line. -->
{#snippet axisLetters(names: readonly string[])}<math><mrow>{#each names as name, i (i)}{#if name.length > 1}<msub><mi>{name.charAt(0)}</mi><mn>{name.slice(1)}</mn></msub>{:else}<mi>{name}</mi>{/if}{/each}</mrow></math>{/snippet}

<div class="controls">
  <h3 class="hidden-text">Slice</h3>
  {#each shape.slices as value, i (i)}
    <div class="ln valued">
      <span class="math" title={four ? "Position along the fourth direction; 0 is the centre. At each mark the slice passes corners." : `Position along direction ${axisName(shape.dimension - 1 - i)}; 0 is the centre`}>{@render axisLetters([letterOf(i)])}</span>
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
        <!-- Their place stays when a turned shape has too many, so that the picture keeps its size. -->
        {#if four}
          <div class="marks" aria-hidden="true" bind:clientWidth={across}>
            {#each marks as m (m)}<span style:left="{((m / shape.size + 1) / 2) * 100}%">{#if numbered}{number(m, 3)}{/if}</span>{/each}
          </div>
        {/if}
      </div>
      <NumberField label="Position {letterOf(i)} of the slice" {value} decimals={decimalsOf(step)} {step} onchange={(v) => slice(i, v)} />
    </div>
  {/each}

  <h3 class="hidden-text">Turn the shape</h3>
  {#if shape.kind === "cube" && four}
    <div class="ln">
      <span class="math" aria-hidden="true" title="What points along the fourth direction">{@render axisLetters(["w"])}</span>
      <Segments
        label="What points along the fourth direction"
        options={Object.entries(cubePositions).map(([k, [name]]) => [k as CubePosition, name] as const)}
        value={position ?? ("none" as CubePosition)}
        onchange={(p) => session.adjustShape(id, (s) => inPosition(s, p))}
      />
    </div>
  {/if}
  {#if !four}
    <div class="ln">
      <span></span>
      <select class="field" aria-label="Direction into which the planes turn" title="Direction into which the planes turn" value={axis} onchange={(e) => (hidden = Number(e.currentTarget.value))}>
        {#each Array.from({ length: shape.dimension - 3 }, (_, i) => i + 3) as a (a)}<option value={a}>{axisName(a).replace(/\d/g, (d) => String.fromCharCode(0x2080 + Number(d)))}</option>{/each}
      </select>
    </div>
  {/if}
  {#each turns as { plane, angle } (plane.join())}
    <div class="ln angle">
      <label class="check" title="Turn in the plane {planeName(plane)} by dragging and playing">
        <input type="checkbox" checked={chosen(plane)} aria-label="Turn in the plane {planeName(plane)} by dragging and playing" onchange={(e) => choose(plane, e.currentTarget.checked)} />
      </label>
      <span class="plane">
        <span class="math">{@render axisLetters([axisName(plane[0]), axisName(plane[1])])}</span>
        <span class={["way", { seen: session.dragsShape || held }]} data-test="way">{#if same(plane, shape.chosen[0])}<Icon name="across" size={16} />{:else if same(plane, shape.chosen[1])}<Icon name="upright" size={16} />{/if}</span>
      </span>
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
      <NumberField label="Angle {planeName(plane)} in degrees" value={angle} decimals={1} unit="°" onchange={(v) => change((s) => turned(s, plane, v), `angle ${plane}`)} />
    </div>
  {/each}
</div>

<style>
  .controls {
    display: grid;
    gap: calc(6px * var(--gap));
    padding-bottom: 2px;
  }
  .math {
    white-space: nowrap;
  }
  /* The columns are those of the rows above. */
  .ln {
    display: grid;
    grid-template-columns: 1.375rem minmax(0, 1fr);
    gap: 0 12px;
    align-items: center;
  }
  .ln > .math {
    justify-self: center;
  }
  .valued {
    grid-template-columns: 1.375rem minmax(0, 1fr) 4.5rem;
    align-items: start;
  }
  .valued > .math {
    line-height: var(--ctl);
  }
  .angle {
    grid-template-columns: 1.375rem 2.75rem minmax(0, 1fr) 5.25rem;
  }
  .check {
    justify-content: center;
    width: max(44px, var(--ctl));
    margin: 0 calc((1.375rem - max(44px, var(--ctl))) / 2);
  }
  .plane {
    display: flex;
    align-items: center;
    gap: 5px;
  }
  /* Their place stays, so that nothing moves when the tool is pressed. */
  .way {
    visibility: hidden;
    color: var(--ink2);
  }
  .seen {
    visibility: visible;
  }
  .scale {
    position: relative;
  }
  .marks {
    position: relative;
    height: 1.05rem;
    /* From the middle of the thumb at one end to its middle at the other. */
    margin: -9px 0.4375rem 2px;
    font-size: 0.8125rem;
    line-height: 1.1;
    color: var(--ink2);
  }
  .marks span {
    position: absolute;
    transform: translateX(-50%);
  }
  .marks span::before {
    content: "";
    display: block;
    height: 5px;
    width: 0;
    margin: 0 auto;
    border-left: 1px solid var(--edge);
  }
  :global(:root:not([data-layout="wide"])) .marks {
    margin-top: -13px;
  }
  :global([data-layout="phone"]) .controls {
    gap: 4px;
    padding: 0;
  }
  :global([data-layout="phone"]) .marks {
    margin-inline: 0.625rem;
  }
  @media (pointer: coarse) {
    .marks {
      margin: -13px 0.625rem 2px;
    }
  }
  :global([data-layout="upright"]) .controls {
    max-width: 32rem;
  }
</style>
