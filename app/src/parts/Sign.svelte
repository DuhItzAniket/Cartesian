<script lang="ts">
  import type { SignKind } from "../claims.ts";
  import Icon from "./Icon.svelte";

  interface Props {
    kind: SignKind;
    /** In pixels. */
    size?: number;
    /** For screen readers, if the sign stands alone. Beside its word it has none. */
    name?: string;
    title?: string;
  }
  let { kind, size = 18, name, title }: Props = $props();
  const icon = $derived(
    kind === "error" ? "warning" : kind === "hidden" ? "hide" : kind === "stopped" ? "stop" : kind === "positive" || kind === "negative" || kind === "undefined" ? null : kind,
  );
</script>

<span class={["sign", kind]} role={name ? "img" : undefined} aria-label={name} aria-hidden={name ? undefined : true} {title}>
  {#if icon}<Icon name={icon} {size} />{:else}<i style:width="{size / 16}rem" style:height="{size / 16}rem">{kind === "positive" ? "+" : kind === "negative" ? "\u2212" : ""}</i>{/if}
</span>

<style>
  .sign {
    display: inline-flex;
    flex: none;
  }
  .enclosed {
    color: var(--enclosed);
  }
  .error {
    color: var(--bad);
  }
  /* The tints of the tiles in the plot. */
  i {
    display: grid;
    place-items: center;
    border: 1px solid var(--tile);
    font-style: normal;
    line-height: 1;
    color: var(--enclosed);
  }
  .positive i {
    background: var(--pos);
  }
  .negative i {
    background: var(--neg);
  }
  .undefined i {
    background: repeating-linear-gradient(135deg, var(--tile) 0 1px, var(--paper) 1px 4px);
  }
  @media (prefers-reduced-motion: no-preference) {
    .working > :global(svg) {
      animation: round 1.2s linear infinite;
    }
  }
  @keyframes round {
    to {
      transform: rotate(1turn);
    }
  }
</style>
