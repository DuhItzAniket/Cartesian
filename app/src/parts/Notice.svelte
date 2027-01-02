<script lang="ts">
  import type { Session } from "../session.svelte.ts";
  import IconButton from "./IconButton.svelte";
  import Sign from "./Sign.svelte";

  /** A message with its way back, in the line. */
  let { session }: { session: Session } = $props();
  const notice = $derived(session.notice!);
</script>

<div class={["notice", { wrong: notice.wrong }]} role="status" data-test="notice">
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
</style>
