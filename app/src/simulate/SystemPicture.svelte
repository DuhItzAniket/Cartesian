<script lang="ts">
  // A small picture of an example: the path that the engine computes when the picture is seen, and nothing that explains it.
  import { onMount } from "svelte";
  import { curveNames } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import type { SystemExample } from "./examples.ts";
  import { drawSketch, sketch, type Sketch } from "./sketch.ts";

  let { session, example, side }: { session: Session; example: SystemExample; side: number } = $props();
  let path = $state.raw<Sketch | null>(null);
  let canvas = $state<HTMLCanvasElement>();

  // Without a path the square stays empty, and the line says why.
  onMount(() => {
    let gone = false;
    sketch(session.engine, example).then(
      (made) => gone || (path = made),
      (error: unknown) => gone || session.say({ text: messageOf(error), wrong: true }),
    );
    return () => (gone = true);
  });
  $effect(() => {
    const { colours } = settings;
    if (path && canvas) drawSketch(canvas, path, side, colours.axis, colours[curveNames[0]], colours.paper);
  });
</script>

{#if path}<canvas bind:this={canvas} style:width="{side}px" style:height="{side}px" aria-hidden="true"></canvas>{/if}

<style>
  canvas {
    display: block;
  }
</style>
