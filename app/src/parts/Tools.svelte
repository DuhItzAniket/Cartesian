<script lang="ts">
  import { keyText, type Command } from "../commands.ts";
  import IconButton from "./IconButton.svelte";

  interface Props {
    commands: readonly Command[];
    /** `id` of the commands from above; null is a gap. */
    tools: readonly (string | null)[];
    /** On phones only these, over the corner of the picture. */
    few: readonly string[];
    small: boolean;
  }
  /** The tools beside the picture, so that none of them covers it. Each is a command, which has its key and its state. */
  let { commands, tools, few, small }: Props = $props();
  const shown = $derived((small ? few : tools).map((id) => commands.find((c) => c.id === id) ?? null));
</script>

{#if shown.length > 0}
  <div class={["column", { over: small }]} role="group" aria-label="Tools">
    {#each shown as command, i (i)}
      {#if command?.icon}
        <IconButton icon={command.icon} label={command.label} shortcut={command.keys && !small ? keyText(command.keys) : undefined} pressed={command.checked} disabled={command.disabled} onclick={command.run} />
      {:else}<span class="gap"></span>{/if}
    {/each}
  </div>
{/if}

<style>
  .column {
    flex: none;
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 6px;
    overflow: hidden auto;
    scrollbar-width: none;
    background: var(--panel);
    border-left: 1px solid var(--line);
  }
  .gap {
    flex: none;
    height: 12px;
  }
  .over {
    position: absolute;
    right: 8px;
    top: 8px;
    padding: 0;
    gap: 0;
    background: var(--raised);
    border: 1px solid var(--line);
    border-radius: var(--r);
  }
  @media (max-height: 40rem) {
    .over {
      flex-direction: row;
    }
  }
</style>
