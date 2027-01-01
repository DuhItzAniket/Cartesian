<script lang="ts">
  import type { Session } from "../session.svelte.ts";
  import { openPictures, pictureNames } from "../pictures.ts";
  import Segments from "./Segments.svelte";

  let { session }: { session: Session } = $props();
</script>

<Segments label="Picture" options={openPictures.map((p) => [p, pictureNames[p]] as const)} value={session.picture} onchange={(picture) => session.goTo(picture)} />
