<script lang="ts">
  import type { SheetProps } from "../views.ts";

  /** The system: a row per line of `session.simulation.lines`, then the sliders of `session.simulation.letters`. */
  let { session: _session, layout: _layout, keys: _keys }: SheetProps = $props();
</script>

<div class="scroll"></div>
