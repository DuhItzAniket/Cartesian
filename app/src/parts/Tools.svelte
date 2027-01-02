<script lang="ts">
  import { keyText, type Command } from "../commands.ts";
  import IconButton from "./IconButton.svelte";
  import Menu from "./Menu.svelte";

  interface Props {
    commands: readonly Command[];
    /** `id` of the commands from above; null is a gap. */
    tools: readonly (string | null)[];
    /** On phones only these, over the corner of the picture. */
    few: readonly string[];
    small: boolean;
    /** The element, for a picture that keeps its numbers away from what lies over it. */
    node?: HTMLElement;
  }
  /** The tools beside the picture, so that none of them covers it. Each is a command, which has its key and its state. */
  let { commands, tools, few, small, node = $bindable() }: Props = $props();
  const shown = $derived((small ? few : tools).map((id) => commands.find((c) => c.id === id) ?? null));
</script>

{#if shown.length > 0}
  <div class={["tools", { floating: small }]} role="group" aria-label="Tools" bind:this={node}>
    {#each shown as command, i (i)}
      {#if command?.icon && command.items}<Menu label={command.label} items={command.items} icon={command.icon} disabled={command.disabled} />
      {:else if command?.icon}
        <IconButton
          icon={command.icon}
          label={command.name ?? command.label}
          hint={command.hint}
          shortcut={command.keys && !small ? keyText(command.keys) : undefined}
          pressed={command.checked}
          disabled={command.disabled}
          equation={command.equation}
          onclick={command.run}
        />
      {:else}<span class="gap"></span>{/if}
    {/each}
  </div>
{/if}

<style>
  .tools {
    flex: none;
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 6px 5px;
    overflow: hidden auto;
    scrollbar-width: none;
    background: var(--paper);
    border-left: 1px solid var(--line);
  }
  :global(:root:not([data-layout="wide"])) .tools:not(.floating) {
    padding: 6px 2px;
  }
  /* In low windows they scroll and keep their size. */
  .tools > :global(*) {
    flex: none;
  }
  .gap {
    height: 12px;
  }
  .floating {
    position: absolute;
    /* Over the picture also while that has the focus. */
    z-index: 2;
    right: 8px;
    top: 8px;
    padding: 0;
    gap: 0;
    overflow: hidden;
    background: var(--raised);
    border: 1px solid var(--line);
    border-radius: var(--r);
  }
  .floating :global(.btn) {
    border-radius: 0;
  }
  .floating :global(.btn[aria-pressed="true"]::before) {
    left: -1px;
    top: -1px;
    bottom: -1px;
  }
  .floating :global(.btn:focus-visible) {
    outline-offset: -3px;
  }
  /* In a low window one below the other they would take half of its height. */
  :global([data-layout="flat"]) .floating {
    flex-direction: row;
  }
  @media (max-height: 30rem) {
    .floating {
      flex-direction: row;
    }
  }
  /* Beside the choice between projection and slice there is no room for both. */
  @container (max-width: 16rem) {
    :global([data-layout]) .floating {
      flex-direction: column;
    }
  }
</style>
