<script lang="ts">
  import type { Session } from "../session.svelte.ts";
  import Segments from "./Segments.svelte";

  let { session }: { session: Session } = $props();
</script>

<Segments label="Picture" options={[["plane", "Plane"], ["space", "Space"]]} value={session.project.place} onchange={(place) => session.goTo(place)} />
