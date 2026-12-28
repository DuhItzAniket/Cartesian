<script lang="ts">
  // The small version of app/icon/icon-small.svg, and the mark alone from app/icon/mark-black.svg.
  import type { Mode } from "../appearance/palettes.ts";

  let { choice, mode, size = 26 }: { choice: "green" | "ink" | "system"; mode: Mode; size?: number } = $props();
</script>

<svg viewBox="0 0 512 512" width={size} height={size} role="img" aria-label="Cartesian" data-logo={choice} data-mode={mode}>
  {#if choice === "system"}
    <g fill="currentColor" transform="translate(-88.9 -88.9) scale(1.347)">
      <path d="M367.247 183.119A158.000 158.000 0 1 0 367.247 364.881A15.942 15.942 0 0 0 343.132 344.243A97.649 97.649 0 1 1 343.132 203.757A15.942 15.942 0 0 0 367.247 183.119Z" />
      <circle cx="392.397" cy="119.603" r="37.299" />
    </g>
  {:else}
    <rect width="512" height="512" rx="80" class={choice} />
    <path class="mark" d="M354.502 187.353A162.000 162.000 0 1 0 354.502 384.647A22.214 22.214 0 0 0 321.450 355.141A96.117 96.117 0 1 1 321.450 216.859A22.214 22.214 0 0 0 354.502 187.353Z" />
    <circle class="mark" cx="388.63" cy="123.37" r="46.00" />
  {/if}
</svg>

<style>
  svg {
    flex: none;
  }
  .green {
    fill: var(--logo-green);
  }
  .ink {
    fill: var(--logo-ink);
  }
  .mark {
    fill: var(--logo-mark);
  }
</style>
