<script lang="ts">
  import type { Session } from "../session.svelte.ts";
  import IconButton from "./IconButton.svelte";
  import Sign from "./Sign.svelte";

  /** A message with its way back. It stands in the line, or over a page without one. */
  let { session, floating = false }: { session: Session; floating?: boolean } = $props();
  const notice = $derived(session.notice!);
</script>

<div class={["notice", { floating, wrong: notice.wrong }]} role="status" data-test="notice">
  {#if notice.wrong}<Sign kind="error" size={20} />{/if}
  <div class="grow">
    <p>{notice.text}</p>
    {#each notice.lines ?? [] as line, i (i)}<p class="s m">{line}</p>{/each}
  </div>
  {#if notice.undoTo}<button type="button" class="btn" onclick={() => session.undoTo(notice.undoTo!)}>Undo</button>{/if}
  <IconButton icon="close" label="Close the message" onclick={() => (session.notice = null)} />
</div>

<style>
  .notice {
    display: flex;
    align-items: center;
    gap: 8px;
    flex: 1;
    min-width: 0;
  }
  .grow {
    max-height: 42vh;
    overflow: auto;
  }
  p {
    line-height: 1.25;
    overflow-wrap: break-word;
  }
  .m {
    margin-top: 3px;
  }
  .floating {
    position: absolute;
    z-index: 10;
    left: 50%;
    bottom: calc(2.5rem + env(safe-area-inset-bottom));
    transform: translateX(-50%);
    width: max-content;
    max-width: min(36rem, calc(100% - 24px));
    padding: 6px 6px 6px 14px;
    background: var(--raised);
    border: 1px solid var(--ink);
    border-radius: var(--r);
  }
  .floating.wrong {
    border-color: var(--bad);
  }
  :global([data-layout="flat"]) .floating {
    left: auto;
    right: calc(12px + env(safe-area-inset-right));
    transform: none;
    max-width: calc(min(60%, 100% - 16rem) - 24px);
  }
</style>
