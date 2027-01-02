<script lang="ts">
  // A small picture of an example in space. It is drawn without the graphics card, because eight cards would be too many.
  import { untrack } from "svelte";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { PolytopeResult, SurfaceResult } from "../engine/types.ts";
  import { projectOf, type Example } from "../examples.ts";
  import type { Session } from "../session.svelte.ts";
  import { Lens } from "../space/camera.ts";
  import { paint } from "../space/marks.ts";
  import { paintedSurfaces } from "../space/mesh.ts";
  import { requestOf } from "../space/polytope.ts";
  import { shapePicture } from "../space/scene.ts";

  let { session, example, side }: { session: Session; example: Example; side: number } = $props();
  let canvas = $state<HTMLCanvasElement>();
  let result = $state.raw<SurfaceResult | PolytopeResult | null>(null);
  // Once: the list around it is made anew with every answer, and each time would be a new project.
  const project = untrack(() => projectOf(example));

  $effect(() => {
    const { engine } = session;
    const [entry] = project.equations;
    const height = /^z =/.test(entry.text);
    const box = height ? { ...project.space.box, zMin: 0, zMax: 3 } : project.space.box;
    const answer = entry.shape
      ? engine.polytope(requestOf(entry.shape))
      : engine.surface({ equation: entry.text, box, cells: height ? [36, 36, 2] : [16, 16, 16] });
    answer.then((r) => (result = r), () => {});
  });

  $effect(() => {
    if (!result || !canvas) return;
    const ratio = Math.max(2, devicePixelRatio);
    [canvas.width, canvas.height] = [side * ratio, side * ratio];
    const context = canvas.getContext("2d")!;
    context.scale(ratio, ratio);
    const { colours } = settings;
    const size = { width: side, height: side };
    if ("body" in result) {
      const style = { size, colours, fontSize: 3, measure: () => 0, line: 0.6, showBar: false };
      paint(context, shapePicture("projection", project, 1, result, style).marks);
      return;
    }
    const lens = new Lens(project.space.camera, size, result.settings.box, false, [3, 3, 3, 3]);
    paint(context, paintedSurfaces([{ result, colour: 1, byHeight: result.form === "height" }], lens, colours));
  });
</script>

{#if result}<canvas bind:this={canvas} style:width="{side}px" style:height="{side}px"></canvas>{/if}

<style>
  canvas {
    display: block;
  }
</style>
