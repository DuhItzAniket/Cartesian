<script lang="ts">
  import { curveNames } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { Session } from "../session.svelte.ts";
  import { projectOfSystem, systemExamples } from "./examples.ts";
  import { drawSketch, sketch } from "./sketch.ts";

  /** Four systems as pictures. The engine computes them when they are seen. */
  let { session, layout }: { session: Session; layout: string } = $props();
  const shown = ["Pendulum", "Orbit", "Lorenz", "Prey"].map((title) => systemExamples.find((e) => e.title === title)!);
  const canvases: HTMLCanvasElement[] = $state([]);

  $effect(() => {
    const { colours } = settings;
    let gone = false;
    void (async () => {
      for (const [i, example] of shown.entries()) {
        const made = await sketch(session.engine, example).catch(() => null);
        if (gone) return;
        if (made && canvases[i]) drawSketch(canvases[i], made, colours.axis, colours[curveNames[0]], colours.paper);
      }
    })();
    return () => (gone = true);
  });
</script>

<ul class={["examples", { narrow: layout === "phone" }]} aria-label="Examples">
  {#each shown as example, i (example.title)}
    <li>
      <button type="button" onclick={() => session.begin(projectOfSystem(example))}>
        <canvas bind:this={canvases[i]} aria-hidden="true"></canvas>
        <span>{example.title}</span>
      </button>
    </li>
  {/each}
</ul>

<style>
  .examples {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
    padding: 4px 16px 16px;
  }
  .narrow {
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
  }
  button {
    display: grid;
    gap: 4px;
    width: 100%;
    padding: 0;
    border: 0;
    background: none;
    color: var(--ink2);
    font-size: var(--fs-s);
    text-align: left;
    cursor: pointer;
  }
  canvas {
    display: block;
    width: 100%;
    aspect-ratio: 1;
    border: 1px solid var(--line);
    border-radius: var(--r);
    background: var(--paper);
  }
  @media (hover: hover) {
    button:hover canvas {
      border-color: var(--ink);
    }
    button:hover {
      color: var(--ink);
    }
  }
</style>
