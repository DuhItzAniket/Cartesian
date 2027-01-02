<script lang="ts">
  import { commands, keyText, type Command } from "../commands.ts";
  import type { Session } from "../session.svelte.ts";
  import Dialog from "./Dialog.svelte";
  import Icon from "./Icon.svelte";
  import Label from "./Label.svelte";

  let { session }: { session: Session } = $props();
  /** Keys are named where there is a keyboard, as in the help. */
  const keyboard = $derived(session.keyboard || matchMedia("(pointer: fine)").matches);
  let wanted = $state("");
  let at = $state(0);
  let list: HTMLUListElement;
  const found = $derived.by(() => {
    const words = wanted.toLowerCase().split(/\s+/).filter(Boolean);
    return commands(session).filter((c) => !c.disabled && !c.items && c.id !== "commands" && words.every((w) => c.label.toLowerCase().includes(w)));
  });
  const chosen = $derived(Math.min(at, found.length - 1));

  function run(command: Command | undefined) {
    if (!command) return;
    session.dialog = null;
    command.run();
  }

  function key(e: KeyboardEvent) {
    if (e.key === "Enter") run(found[chosen]);
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      at = (chosen + (e.key === "ArrowDown" ? 1 : -1) + found.length) % Math.max(1, found.length);
      list.children[at]?.scrollIntoView({ block: "nearest" });
    } else return;
    e.preventDefault();
  }
</script>

<Dialog title="Commands" onclose={() => (session.dialog = null)}>
  <div class="find">
    <!-- svelte-ignore a11y_autofocus -->
    <input
      class="field"
      type="text"
      role="combobox"
      aria-label="Find a command"
      aria-expanded="true"
      aria-controls="commands"
      aria-activedescendant={found.length > 0 ? `command-${chosen}` : undefined}
      placeholder="Find a command"
      autofocus
      bind:value={wanted}
      oninput={() => (at = 0)}
      onkeydown={key}
    />
  </div>
  <ul id="commands" role="listbox" aria-label="Commands" bind:this={list}>
    {#each found as command, i (command.id)}
      <!-- svelte-ignore a11y_click_events_have_key_events -->
      <li id="command-{i}" role="option" aria-selected={i === chosen} aria-label={command.tree && command.label} onclick={() => run(command)}>
        <span class="sign">{#if command.checked}<Icon name="check" />{:else if command.icon}<Icon name={command.icon} />{/if}</span>
        <span class="grow"><Label label={command.label} tree={command.tree} /></span>
        {#if command.keys && keyboard}<span class="s q">{keyText(command.keys)}</span>{/if}
      </li>
    {/each}
  </ul>
  {#if found.length === 0}<p class="m nothing">No command contains these words.</p>{/if}
</Dialog>

<style>
  .find {
    padding: 12px 20px;
    border-bottom: 1px solid var(--line);
  }
  /* One border, as at the field of a formula. */
  .field:focus-visible {
    border: 2px solid var(--ink);
    padding: 0 calc(0.625rem - 1px);
    outline: none;
  }
  ul {
    overflow: auto;
    max-height: 26rem;
    padding: 4px 0;
  }
  /* The dialog fills the window there. */
  :global([data-layout="phone"]) ul {
    flex: 1;
    min-height: 0;
    max-height: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: 10px;
    min-height: max(2.125rem, var(--ctl));
    padding: 0 20px;
    cursor: pointer;
  }
  @media (hover: hover) {
    li:hover {
      background: var(--sunk);
    }
  }
  li[aria-selected="true"] {
    background: var(--mark);
    box-shadow: inset 3px 0 var(--ink);
  }
  li[aria-selected="true"] .q {
    color: var(--ink2);
  }
  .sign {
    width: 20px;
  }
  .nothing {
    padding: 12px 20px 16px;
  }
</style>
