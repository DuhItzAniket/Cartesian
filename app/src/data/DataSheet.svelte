<script lang="ts">
  import Dialog from "../parts/Dialog.svelte";
  import { fadeBelow } from "../parts/fade.ts";
  import Icon from "../parts/Icon.svelte";
  import IconButton from "../parts/IconButton.svelte";
  import { count } from "../plot/words.ts";
  import type { SheetProps } from "../views.ts";
  import DataExamples from "./DataExamples.svelte";
  import DataTable from "./DataTable.svelte";
  import LawList from "./LawList.svelte";

  /** The table of `session.project.data` and the laws of `session.laws.shown`. */
  let { session, layout }: SheetProps = $props();
  const { laws } = $derived(session);
  const { table, state: search } = $derived(laws);
  const data = $derived(session.project.data);
  const small = $derived(layout === "phone" || layout === "flat");
  /** In a small window the table needs all of it. Elsewhere it stands beside its points, and at first in place of them. */
  const beside = $derived(!small && (table.open || !data));
</script>

<div class="sheet">
  <div class="first">
    {#if data}
      <button type="button" class="btn points" title={data.name} aria-pressed={table.open} onclick={() => (table.open = !table.open)}><Icon name="table" />{count(data.columns[0].length, "point")}</button>
      <IconButton icon="folder" label="Open data" onclick={() => void table.openFile()} />
      {#if search.kind === "searching"}<button type="button" class="btn last" onclick={() => laws.stop()}><Icon name="stop" />Stop</button>
      {:else if search.kind !== "found"}<button type="button" class="btn primary last" onclick={() => void laws.find()}>Find law</button>{/if}
    {:else}
      <button type="button" class="btn" onclick={() => void table.openFile()}><Icon name="folder" />Open data</button>
      {#if small}<button type="button" class="btn" onclick={() => (table.open = true)}><Icon name="table" />Table</button>{/if}
    {/if}
  </div>
  {#if beside}<div class={["beside", { short: !data }]}><DataTable {session} /></div>{/if}
  {#if !beside && data}<div class="scroll" {@attach fadeBelow}><LawList {session} /></div>{/if}
  {#if session.blank && table.rows.length === 0}<div class="examples"><DataExamples {session} /></div>{/if}
</div>

{#if small && table.open}
  <Dialog title={data ? count(data.columns[0].length, "point") : "Table"} kind="page" onclose={() => (table.open = false)}>
    <DataTable {session} />
    {#snippet footer()}<span class="grow"></span><button type="button" class="btn primary" onclick={() => (table.open = false)}>Done</button>{/snippet}
  </Dialog>
{/if}

<style>
  .sheet {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
  }
  .first {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px;
    flex: none;
    min-height: calc(36px + 1rem * var(--gap));
    padding: 4px 12px 4px 16px;
  }
  .first > .btn + .btn:not(.last) {
    margin-left: 4px;
  }
  /* All of them stand in one row on tablets as well. */
  .points,
  .last {
    padding: 0 0.625rem;
  }
  .last {
    margin-left: auto;
  }
  .beside {
    display: flex;
    flex: 1;
    min-height: 0;
  }
  .short {
    flex: 0 1 auto;
  }
  .examples {
    --across: 2;
    overflow: auto;
    padding: 12px 16px 16px;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"], [data-layout="flat"])) .examples {
    --across: 4;
    padding-top: 4px;
  }
</style>
