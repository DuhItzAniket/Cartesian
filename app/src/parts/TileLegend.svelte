<script lang="ts">
  import type { Session } from "../session.svelte.ts";
  import Sign from "./Sign.svelte";

  /** What the tints of the tiles mean, with the tints themselves. Nothing while the picture changes. */
  let { session }: { session: Session } = $props();
  const tiles = $derived(session.inSpace || session.changing ? null : session.tiles);
  const colour = $derived(session.equation(tiles?.id ?? null)?.colour);
</script>

{#if tiles}
  <p class="legend" data-test="legend">
    {#if session.entries.length > 1}<i class="nb" data-curve={colour}>{tiles.number}</i>{/if}
    <span><Sign kind="positive" /> F &gt; 0</span>
    <span><Sign kind="negative" /> F &lt; 0</span>
    {#if tiles.result.undefinedTiles > 0}<span><Sign kind="undefined" /> no value</span>{/if}
    <span class="m">F = left &minus; right</span>
  </p>
{/if}

<style>
  .legend {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 14px;
  }
  span {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    white-space: nowrap;
  }
</style>
