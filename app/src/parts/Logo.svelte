<script lang="ts">
  // The drawing of the logo for small sizes; scripts/logo.mjs makes it.
  import { logo } from "./logo.ts";

  let { size = 26 }: { size?: number } = $props();
  const { n, corner, letter, lines, halo, opacity } = logo;
</script>

<svg viewBox="0 0 {n} {n}" width={size} height={size} role="img" aria-label="Cartesian">
  <rect class="ground" width={n} height={n} rx={corner} />
  <path class="sign" d={lines} {opacity} shape-rendering="crispEdges" />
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
  .ground {
    fill: var(--logo-ink);
  }
  .halo {
    stroke: var(--logo-ink);
  }
  .sign {
    fill: var(--logo-light);
  }
</style>
