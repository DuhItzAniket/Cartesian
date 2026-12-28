<script lang="ts">
  import Icon from "./Icon.svelte";
  import type { IconName } from "./icons.ts";

  interface Props {
    icon: IconName;
    label: string;
    /** Shown behind the label in the tooltip. */
    shortcut?: string;
    pressed?: boolean;
    disabled?: boolean;
    /** Number and colour of the equation that the button is about, in its corner. */
    equation?: { readonly number: number; readonly colour: number } | null;
    onclick: (e: MouseEvent) => void;
  }
  let { icon, label, shortcut, pressed, disabled = false, equation = null, onclick }: Props = $props();
</script>

<button
  type="button"
  class="btn quiet icon"
  aria-label={label}
  title={shortcut ? `${label} (${shortcut})` : label}
  aria-pressed={pressed}
  {disabled}
  {onclick}
>
  <Icon name={icon} />
  {#if equation}<i class="nb" data-curve={equation.colour} aria-hidden="true">{equation.number}</i>{/if}
</button>

<style>
  .btn {
    position: relative;
  }
  .nb {
    position: absolute;
    right: 3px;
    bottom: 3px;
    width: 1.0625rem;
    height: 1.0625rem;
    font-size: 0.75rem;
    box-shadow: 0 0 0 1.5px var(--raised);
  }
</style>
