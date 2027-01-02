<script lang="ts">
  import type { Snippet } from "svelte";

  interface Props {
    /** The whole name, for the tooltip and for screen readers. It contains the words beside the box. */
    name: string;
    checked: boolean;
    disabled?: boolean;
    children: Snippet;
  }
  let { name, checked = $bindable(), disabled = false, children }: Props = $props();
</script>

<label class="check" title={name}><input type="checkbox" aria-label={name} bind:checked {disabled} />{@render children()}</label>
