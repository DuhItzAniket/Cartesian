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
    onclick: (e: MouseEvent) => void;
  }
  let { icon, label, shortcut, pressed, disabled = false, onclick }: Props = $props();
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
</button>
