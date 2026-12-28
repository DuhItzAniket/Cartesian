<script lang="ts">
  import type { Session } from "../session.svelte.ts";
  import { lookAlong, lookOf, type Look } from "../space/camera.ts";
  import Menu, { type MenuItem } from "./Menu.svelte";

  /** Standard views and the kind of projection. */
  let { session, align = "right" }: { session: Session; align?: "left" | "right" } = $props();
  const camera = $derived(session.project.space.camera);
  const look = $derived(lookOf(camera));
  const keyed = $derived(!matchMedia("(pointer: coarse)").matches);
  const items = $derived<MenuItem[]>([
    ...([["standard", "Standard view", "0"], ["x", "Along x", "X"], ["y", "Along y", "Y"], ["z", "Along z", "Z"]] as const).map(([to, label, note]) => ({
      label,
      note: keyed ? note : undefined,
      checked: look === to,
      action: () => (to === "standard" ? session.resetSpace() : session.gaze(lookAlong(camera, to as Look), null)),
    })),
    { label: "Perspective", note: keyed ? "P" : undefined, apart: true, checked: camera.perspective, action: () => session.gaze({ ...camera, perspective: !camera.perspective }, null) },
  ]);
</script>

<Menu label="Standard views" {items} {align} icon="cube" />
