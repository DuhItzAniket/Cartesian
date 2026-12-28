<script lang="ts">
  // The drawing of the logo for small sizes; scripts/logo.mjs makes it.
  import { logo } from "./logo.ts";

  let { choice, size = 26 }: { choice: "ink" | "light"; size?: number } = $props();
  const { n, corner, letter, lines, halo, opacity } = logo;
</script>

<svg viewBox="0 0 {n} {n}" width={size} height={size} role="img" aria-label="Cartesian" class={choice} data-logo={choice}>
  <rect class="ground" width={n} height={n} rx={corner} />
  <path class="sign" d={lines} opacity={choice === "ink" ? opacity : 0.7 * opacity} shape-rendering="crispEdges" />
  <path class="ground halo" d={letter} stroke-width={halo} stroke-linejoin="round" />
  <path class="sign" d={letter} />
</svg>

<style>
  svg {
    flex: none;
    border-radius: 19.5%;
    outline: 1px solid var(--line);
    outline-offset: -1px;
  }
  .ink {
    --ground: var(--logo-ink);
    --sign: var(--logo-light);
  }
  .light {
    --ground: var(--logo-light);
    --sign: var(--logo-ink);
  }
  .ground {
    fill: var(--ground);
  }
  .halo {
    stroke: var(--ground);
  }
  .sign {
    fill: var(--sign);
  }
</style>
