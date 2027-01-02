<script lang="ts">
  import type { Snippet } from "svelte";

  interface Props {
    /** `id` of the heading, if there is one. */
    heading?: string;
    children: Snippet;
  }
  /** Small pictures side by side. The place decides with `--across` how many there are at most; with large text there are fewer. */
  let { heading, children }: Props = $props();
</script>

<ul aria-label={heading ? undefined : "Examples"} aria-labelledby={heading}>{@render children()}</ul>

<style>
  ul {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(max(3.75rem, (100% - (var(--across) - 1) * 12px) / var(--across) - 0.1px), 1fr));
    gap: 10px 12px;
  }
  ul > :global(li) {
    display: grid;
  }
</style>
