<script lang="ts">
  import Icon from "./Icon.svelte";
  import type { IconName } from "./icons.ts";

  interface Props {
    icon: IconName;
    label: string;
    /** Shown behind the label in the tooltip. */
    shortcut?: string;
    /** In place of the label in the tooltip, for more than the name says. Screen readers get it as the description. */
    hint?: string;
    pressed?: boolean;
    disabled?: boolean;
    /** Number and colour of the equation that the button is about, in its corner. */
    equation?: { readonly number: number; readonly colour: number } | null;
    /** Reached with Tab. Without it the keyboard needs another way. */
    tabbed?: boolean;
    onclick: (e: MouseEvent) => void;
  }
  let { icon, label, shortcut, hint, pressed, disabled = false, equation = null, tabbed = true, onclick }: Props = $props();
</script>

<button
  type="button"
  class="btn quiet icon"
  aria-label={label}
  title={`${hint ?? label}${shortcut ? ` (${shortcut})` : ""}`}
  aria-pressed={pressed}
  tabindex={tabbed ? undefined : -1}
  {disabled}
  {onclick}
>
  <Icon name={icon} />
  {#if equation}<i class="nb" data-curve={equation.colour} aria-hidden="true">{equation.number}</i>{/if}
</button>

<style>
  .nb {
    position: absolute;
    right: -1px;
    bottom: -1px;
    width: 1rem;
    height: 1rem;
    box-shadow: 0 0 0 1.5px var(--panel);
  }
  .btn[aria-pressed="true"] .nb {
    box-shadow: 0 0 0 1.5px var(--mark);
  }
  :global(:root:not([data-layout="wide"])) .nb {
    right: 3px;
    bottom: 3px;
  }
</style>
