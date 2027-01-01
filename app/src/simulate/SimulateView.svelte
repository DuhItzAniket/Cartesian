<script lang="ts">
  import type { ViewProps } from "../views.ts";

  /** The run: `session.simulation.run`, and `former` dotted. */
  let { session: _session, layout: _layout }: ViewProps = $props();
</script>

<div class="plot"></div>

<style>
  .plot {
    position: absolute;
    inset: 0;
    overflow: hidden;
    background: var(--paper);
  }
</style>
