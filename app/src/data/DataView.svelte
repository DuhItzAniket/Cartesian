<script lang="ts">
  import type { ViewProps } from "../views.ts";

  /** The points of `session.project.data` and the curve of the chosen law. */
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
