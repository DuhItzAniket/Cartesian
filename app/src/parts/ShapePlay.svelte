<script lang="ts">
  import { commands, speedText } from "../commands.ts";
  import type { Session } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Menu from "./Menu.svelte";

  /** The shape turns in its ticked planes. On phones the speed is in the menu More. */
  let { session, small }: { session: Session; small: boolean } = $props();
  const all = $derived(commands(session));
  const play = $derived(all.find((c) => c.id === "play")!);
  const speed = $derived(all.find((c) => c.id === "speed")!);
</script>

<IconButton icon={play.icon!} label={play.name ?? play.label} shortcut={small ? undefined : play.keys} disabled={play.disabled} onclick={play.run} />
{#if !small}
  <Menu label={speed.label} items={speed.items!}><span class="hidden-text">{speed.label}:</span>{speedText(session.speed)}<Icon name="down" size={14} /></Menu>
{/if}
