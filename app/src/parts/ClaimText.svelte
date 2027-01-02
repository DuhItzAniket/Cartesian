<script lang="ts">
  import type { Snippet } from "svelte";
  import type { Claim } from "../claims.ts";
  import { unbroken } from "../plot/words.ts";
  import Sign from "./Sign.svelte";

  interface Props {
    /** Null while nothing may be stated. The place stays as high as it was. */
    claim: Claim | null;
    /** Stands before the sentences, such as the meaning of the tints. */
    children?: Snippet;
    /** In the box of the line the word stands right below, so it is not repeated. */
    headed?: boolean;
    test?: string;
  }
  let { claim, children, headed = true, test = "statement" }: Props = $props();
  const sentences = $derived(claim && (claim.sentences.length > 0 ? claim.sentences : claim.rest));
  let height = $state(0);
  const kept = $derived(claim ? 0 : height);
  function measured(node: HTMLElement) {
    const observer = new ResizeObserver(() => {
      if (claim) height = node.offsetHeight;
    });
    observer.observe(node);
    return () => observer.disconnect();
  }
</script>

<div class="text" data-test={test} tabindex="-1" style:min-height={kept > 0 ? `${kept}px` : undefined} {@attach measured}>
  {#if claim}
    {#if headed && claim.word}<h3 class={claim.sign}>{#if claim.sign}<Sign kind={claim.sign} size={22} />{/if}{claim.word}</h3>{/if}
    {@render children?.()}
    {#each sentences as sentence, i (i)}<p>{unbroken(sentence)}</p>{/each}
  {/if}
</div>

<style>
  .text {
    display: grid;
    gap: 6px;
    align-content: start;
    outline-offset: 6px;
  }
  h3 {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 1.0625rem;
  }
  .enclosed {
    color: var(--enclosed);
  }
  .error {
    color: var(--bad);
  }
  p {
    color: var(--ink2);
    line-height: 1.38;
  }
</style>
