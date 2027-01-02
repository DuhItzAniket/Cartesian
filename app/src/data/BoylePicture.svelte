<script lang="ts">
  // The small picture of the one example: its points, without axes and numbers.
  import { settings } from "../appearance/settings.svelte.ts";
  import { extentOf } from "./data.ts";
  import { boyle } from "./examples.ts";
  import { viewOn } from "./frame.ts";
  import { DataPainter } from "./paint.ts";

  let { side }: { side: number } = $props();
  let canvas: HTMLCanvasElement;
  $effect(() => {
    const size = { width: side, height: side };
    const room = { left: 12, right: 12, top: 12, bottom: 12 };
    const chart = { size, view: viewOn(extentOf(boyle), size, room), strip: 0, columns: boyle.columns, names: ["", ""] as const, residuals: null, suspect: null, picked: null, grid: false, numbers: false, fontSize: 7, curve: null };
    new DataPainter(canvas).draw(chart, settings.colours, Math.min(devicePixelRatio, 2));
  });
</script>

<canvas bind:this={canvas} style:width="{side}px" style:height="{side}px" aria-hidden="true"></canvas>

<style>
  canvas {
    display: block;
  }
</style>
