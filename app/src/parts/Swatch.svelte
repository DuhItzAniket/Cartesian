<script module lang="ts">
  export type SwatchKind = "tiles" | "no value" | "undecided" | "thin" | "both" | "pending" | "former" | "disagree";
</script>

<script lang="ts">
  // What is seen in the picture, small and in the colours of the palette in use. The words beside it are its name.
  import { surfaceColour } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";

  let { kind }: { kind: SwatchKind } = $props();
  const line = "M0 14C12 14 20 6 36 6";
  const squares = Array.from({ length: 24 }, (_, i) => [i % 6, Math.floor(i / 6)] as const);
  const grey = $derived(surfaceColour(1, { ...settings.colours, curve1: settings.colours.edge }));
</script>

<svg viewBox="0 0 36 20" aria-hidden="true">
  <rect width="36" height="20" fill="var(--paper)" />
  {#if kind === "tiles"}
    <rect width="18" height="20" fill="var(--pos)" />
    <rect x="18" width="18" height="20" fill="var(--neg)" />
    <path d="M5.5 10h7M9 6.5v7M23.5 10h7" stroke="var(--enclosed)" stroke-width="1.3" />
  {:else if kind === "no value"}
    <path d="M-4 8L8-4M-4 17L17-4M0 22L26-4M9 22L35-4M18 22L40 0M27 22L40 9" stroke="var(--tile)" />
  {:else if kind === "undecided"}
    <rect width="36" height="20" fill="var(--curve1)" />
  {:else if kind === "thin"}
    <path d={line} fill="none" stroke="var(--curve1)" />
  {:else if kind === "both"}
    {#each [0, 1, 2, 3, 4, 5] as i (i)}<rect x={i * 6} y="7" width="6" height="6" fill={i % 2 ? "var(--curve2)" : "var(--curve1)"} />{/each}
  {:else if kind === "pending"}
    {#each squares as [x, y] (x + 6 * y)}{#if (x + y) % 2}<rect x={x * 6} y={y * 6 - 2} width="6" height="6" fill="var(--mark)" />{/if}{/each}
  {:else if kind === "former"}
    <path d="M2 15C5 9 11 5 17 5" fill="none" stroke="var(--ink3)" stroke-width="2.3" stroke-dasharray=".1 4.9" stroke-linecap="round" />
    <path d="M19 15C21 4 32 4 34 15z" fill={grey} />
  {:else}
    <path d={line} fill="none" stroke="var(--curve1)" stroke-width="2.5" stroke-dasharray="6 4" />
  {/if}
  <rect x=".5" y=".5" width="35" height="19" rx="2" fill="none" stroke="var(--line)" />
</svg>

<style>
  svg {
    flex: none;
    width: 2.25rem;
    height: 1.25rem;
    clip-path: inset(0 round 2px);
  }
</style>
