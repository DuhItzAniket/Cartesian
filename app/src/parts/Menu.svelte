<script module lang="ts">
  import type { IconName } from "./icons.ts";
  export interface MenuItem {
    readonly label: string;
    readonly icon?: IconName;
    readonly note?: string;
    readonly disabled?: boolean;
    /** Draws a line above the item. */
    readonly apart?: boolean;
    readonly checked?: boolean;
    readonly action: () => void;
  }
</script>

<script lang="ts">
  import type { Snippet } from "svelte";
  import { closedByBack } from "../back.svelte.ts";
  import Icon from "./Icon.svelte";

  interface Props {
    label: string;
    items: readonly MenuItem[];
    /** Content of the button, which is also its name; without it the button shows three dots. */
    children?: Snippet;
    align?: "left" | "right";
    icon?: IconName;
    disabled?: boolean;
  }
  let { label, items, children, align = "right", icon = "more", disabled = false }: Props = $props();
  let open = $state(false);
  let button: HTMLButtonElement;
  let list = $state<HTMLUListElement>();
  closedByBack(() => open, () => close());

  function place(node: HTMLUListElement) {
    const at = button.getBoundingClientRect();
    const { offsetWidth: w, offsetHeight: h } = node;
    const left = align === "right" ? at.right - w : at.left;
    node.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, left))}px`;
    const below = at.bottom + 4;
    node.style.top = `${below + h <= innerHeight - 8 ? below : Math.max(8, at.top - h - 4)}px`;
    entries()[0]?.focus();
  }
  const entries = () => [...(list?.querySelectorAll<HTMLElement>("button:not(:disabled)") ?? [])];

  function close(focus = true) {
    open = false;
    if (focus) button.focus();
  }

  function key(e: KeyboardEvent) {
    const all = entries();
    const at = all.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[e.key];
    if (to !== undefined) all[(to + all.length) % all.length]?.focus();
    else if (e.key === "Escape") close();
    else if (e.key === "Tab") {
      close(false);
      return;
    } else return;
    e.preventDefault();
    e.stopPropagation();
  }
</script>

<svelte:window
  onpointerdown={(e) => open && !list?.contains(e.target as Node) && !button.contains(e.target as Node) && close(false)}
  onresize={() => (open = false)}
/>

<button
  type="button"
  bind:this={button}
  class={["btn quiet", { icon: !children }]}
  aria-label={children ? undefined : label}
  title={open ? undefined : label}
  aria-haspopup="menu"
  aria-expanded={open}
  {disabled}
  onclick={() => (open = !open)}
>
  {#if children}{@render children()}{:else}<Icon name={icon} />{/if}
</button>
{#if open}
  <ul class="menu" role="menu" aria-label={label} tabindex="-1" bind:this={list} {@attach place} onkeydown={key}>
    <!-- Not by the label: a project may have the name of a command, and two files the same name without the ending. -->
    {#each items as item, i (i)}
      <li role="none" class={{ apart: item.apart }}>
        <button
          type="button"
          role={item.checked === undefined ? "menuitem" : "menuitemcheckbox"}
          aria-checked={item.checked}
          tabindex="-1"
          disabled={item.disabled}
          onclick={() => {
            close();
            item.action();
          }}
        >
          <span class="sign">
            {#if item.checked}<Icon name="check" />{:else if item.icon}<Icon name={item.icon} />{/if}
          </span>
          <span class="grow">{item.label}</span>
          {#if item.note}<span class="q s">{item.note}</span>{/if}
        </button>
      </li>
    {/each}
  </ul>
{/if}

<style>
  .btn:not(.icon) {
    padding: 0 6px;
    gap: 6px;
  }
  .menu {
    position: fixed;
    z-index: 20;
    min-width: 13rem;
    max-width: calc(100vw - 16px);
    max-height: calc(100vh - 16px);
    overflow: auto;
    padding: 4px 0;
    background: var(--raised);
    color: var(--ink);
    border: 1px solid var(--edge);
    border-radius: var(--r);
    outline: none;
  }
  .apart {
    border-top: 1px solid var(--line);
    margin-top: 4px;
    padding-top: 4px;
  }
  .menu button {
    display: flex;
    align-items: center;
    gap: 10px;
    width: 100%;
    min-height: max(var(--ctl), 2.125rem);
    padding: 0 12px;
    border: 0;
    background: none;
    text-align: left;
    cursor: pointer;
  }
  .menu button:focus-visible {
    background: var(--sunk);
    outline-offset: -2px;
  }
  @media (hover: hover) {
    .menu button:hover {
      background: var(--sunk);
      outline-offset: -2px;
    }
  }
  .menu button:disabled {
    color: var(--ink3);
    cursor: default;
  }
  .sign {
    width: 20px;
  }
</style>
