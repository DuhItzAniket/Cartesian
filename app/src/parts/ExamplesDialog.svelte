<script lang="ts">
  import { dataView } from "../data/view.ts";
  import { examples } from "../examples.ts";
  import { openPictures, pictureNames } from "../pictures.ts";
  import { simulateView } from "../simulate/view.ts";
  import type { Session } from "../session.svelte.ts";
  import Dialog from "./Dialog.svelte";
  import ExampleGrid from "./ExampleGrid.svelte";

  let { session }: { session: Session } = $props();
  const close = () => (session.dialog = null);
  /** The examples of the plane and of space; the other pictures draw their own. */
  const groups = openPictures.flatMap((picture) => {
    const Own = picture === "simulate" ? simulateView.Examples : picture === "data" ? dataView.Examples : null;
    const list = examples.filter((e) => picture === (e.space ? "space" : "plane"));
    return Own || list.length > 0 ? [{ picture, Own, list }] : [];
  });
</script>

<Dialog title="Examples" kind="medium" onclose={close}>
  <div class="all">
    {#each groups as { picture, Own, list } (picture)}
      <section>
        <h2 id="examples-{picture}">{pictureNames[picture]}</h2>
        {#if Own}<Own {session} heading="examples-{picture}" onopen={close} />{:else}<ExampleGrid {session} examples={list} heading="examples-{picture}" onopen={close} />{/if}
      </section>
    {/each}
  </div>
</Dialog>

<style>
  .all {
    --across: 5;
    flex: 1;
    display: grid;
    align-content: start;
    gap: 20px;
    padding: 16px 24px 24px;
    overflow: auto;
    background: var(--paper);
  }
  h2 {
    margin-bottom: 8px;
  }
  :global([data-layout="phone"]) .all {
    --across: 3;
    padding: 14px 16px;
  }
</style>
