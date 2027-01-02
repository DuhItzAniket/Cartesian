<script lang="ts">
  // A plot without tools: the comparison in the help, small pictures of the examples, the preview of a figure.
  import type { Colours } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { PlotResult } from "../engine/types.ts";
  import { Painter, type Curve, type Underlay } from "../plot/draw.ts";
  import type { Camera, Size } from "../plot/view.ts";

  interface Props {
    label: string;
    size: Size;
    camera: Camera;
    curves: readonly Curve[];
    tiles?: PlotResult | null;
    grid?: boolean;
    numbers?: boolean;
    tagged?: boolean;
    colours?: Colours;
    fontSize?: number;
    /** Drawn finer than the screen, which smooths the lines of a small picture. */
    smooth?: boolean;
    /** What lies beyond the results is not a part of the question. */
    bounded?: boolean;
    below?: Underlay | null;
  }
  let { label, size, camera, curves, tiles = null, grid = false, numbers = false, tagged = false, colours = settings.colours, fontSize = 13, smooth = false, bounded = false, below = null }: Props = $props();
  let canvas: HTMLCanvasElement;
  let painter: Painter | undefined;

  $effect(() => {
    painter ??= new Painter(canvas);
    painter.draw({ camera, size, ratio: smooth ? 2 * Math.ceil(Math.max(devicePixelRatio, 1)) : Math.min(Math.max(devicePixelRatio, 1), 3), curves, front: null, tiles, grid, numbers, tagged, colours, fontSize, bounded, below });
  });
</script>

<div role={label ? "img" : undefined} aria-label={label || undefined} aria-hidden={!label} style:width="{size.width}px" style:height="{size.height}px">
  <canvas bind:this={canvas}></canvas>
</div>

<style>
  canvas {
    display: block;
    width: 100%;
    height: 100%;
  }
</style>
