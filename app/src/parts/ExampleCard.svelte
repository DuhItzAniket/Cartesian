<script lang="ts">
  import type { Snippet } from "svelte";

  interface Props {
    /** One word below the picture. */
    caption: string;
    /** The whole name, for the tooltip and for screen readers. */
    name: string;
    onclick: () => void;
    /** The picture, which gets the length of its side. */
    picture: Snippet<[side: number]>;
  }
  let { caption, name, onclick, picture }: Props = $props();
  let side = $state(0);
</script>

<button type="button" aria-label={name} title={name} {onclick}>
  <span class="square" bind:clientWidth={side}>{#if side > 0}{@render picture(side)}{/if}</span>
  <span class="caption">{caption}</span>
</button>

<style>
  button {
    display: grid;
    gap: 4px;
    min-width: 0;
    padding: 0;
    border: 0;
    border-radius: var(--r);
    background: none;
    color: var(--ink2);
    cursor: pointer;
  }
  .square {
    display: block;
    width: 100%;
    aspect-ratio: 1;
    overflow: hidden;
    border: 1px solid var(--line);
    border-radius: var(--r);
    background: var(--paper);
  }
  .caption {
    overflow: hidden;
    font-size: 0.8125rem;
    line-height: 1.25rem;
    text-align: center;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  @media (hover: hover) {
    button:hover {
      color: var(--ink);
    }
    button:hover .square {
      border-color: var(--ink);
    }
  }
</style>
