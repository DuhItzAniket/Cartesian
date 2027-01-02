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

<Dialog title="Examples" kind="tall" onclose={close}>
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
    --across: 6;
    flex: 1;
    display: grid;
    align-content: start;
    gap: 16px;
    padding: 20px 24px 24px;
    overflow: auto;
    background: var(--paper);
  }
  /* The names of the pictures in a column, so that all of them are in sight. */
  section {
    display: grid;
    grid-template-columns: 5.5rem minmax(0, 1fr);
    gap: 8px;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) section {
    grid-template-columns: minmax(0, 1fr);
  }
  :global([data-layout="phone"]) .all {
    --across: 3;
    padding: 14px 16px;
  }
</style>
