<script lang="ts">
  import ClaimText from "../parts/ClaimText.svelte";
  import type { Session } from "../session.svelte.ts";

  let { session }: { session: Session } = $props();
</script>

<div class="scroll">
  <section class="sec"><ClaimText claim={session.simulation.line.claim} /></section>
</div>
