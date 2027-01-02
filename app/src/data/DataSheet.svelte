<script lang="ts">
  import Dialog from "../parts/Dialog.svelte";
  import Icon from "../parts/Icon.svelte";
  import IconButton from "../parts/IconButton.svelte";
  import { count } from "../plot/words.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { SheetProps } from "../views.ts";
  import { extentOf } from "./data.ts";
  import DataTable from "./DataTable.svelte";
  import { boyle } from "./examples.ts";
  import { viewOn } from "./frame.ts";
  import LawList from "./LawList.svelte";
  import { DataPainter } from "./paint.ts";

  /** The table of `session.project.data` and the laws of `session.laws.shown`. */
  let { session, layout }: SheetProps = $props();
  const { laws } = $derived(session);
  const { table, state: search } = $derived(laws);
  const data = $derived(session.project.data);
  const small = $derived(layout === "phone" || layout === "flat");
  /** In a small window the table needs all of it. Elsewhere it stands beside its points, and at first in place of them. */
  const beside = $derived(!small && (table.open || !data));

  const tiny = { width: 104, height: 72 };
  function picture(canvas: HTMLCanvasElement) {
    $effect(() => {
      const view = viewOn(extentOf(boyle), tiny, { left: 8, right: 8, top: 8, bottom: 8 });
      const chart = { size: tiny, view, strip: 0, columns: boyle.columns, names: ["", ""] as const, residuals: null, suspect: null, picked: null, grid: false, numbers: false, fontSize: 7, curve: null };
      new DataPainter(canvas).draw(chart, settings.colours, Math.min(devicePixelRatio, 2));
    });
  }
</script>

<div class="sheet">
  <div class="first">
    {#if data}
      <button type="button" class="btn points" title={data.name} aria-pressed={table.open} onclick={() => (table.open = !table.open)}><Icon name="table" />{count(data.columns[0].length, "point")}</button>
      <IconButton icon="folder" label="Open data" onclick={() => void table.openFile()} />
      <span class="grow"></span>
      {#if search.kind === "searching"}<button type="button" class="btn" onclick={() => laws.stop()}><Icon name="stop" />Stop</button>
      {:else if search.kind !== "found"}<button type="button" class="btn primary" onclick={() => void laws.find()}>Find law</button>{/if}
    {:else}
      <button type="button" class="btn" onclick={() => void table.openFile()}><Icon name="folder" />Open data</button>
      {#if small}<button type="button" class="btn" onclick={() => (table.open = true)}><Icon name="table" />Table</button>{/if}
    {/if}
  </div>
  {#if beside}<div class={["beside", { short: !data }]}><DataTable {session} /></div>{/if}
  {#if !beside && data}<div class="scroll"><LawList {session} /></div>{/if}
  {#if !data && table.rows.length === 0}
    <button type="button" class="example" onclick={() => table.use({ data: boyle, leftOut: [] })}>
      <canvas class="small" {@attach picture} aria-hidden="true"></canvas>
      <span class="s">Boyle 1662</span>
    </button>
  {/if}
</div>

{#if small && table.open}
  <Dialog title={data ? count(data.columns[0].length, "point") : "Table"} kind="page" onclose={() => (table.open = false)}>
    <DataTable {session} />
    {#snippet footer()}<button type="button" class="btn primary" onclick={() => (table.open = false)}>Done</button>{/snippet}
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
    align-items: center;
    gap: 8px;
    flex: none;
    padding: 8px 16px;
  }
  .points {
    padding: 0 0.625rem;
  }
  .points[aria-pressed="true"] {
    background: var(--mark);
    color: var(--ink);
    border-color: var(--edge);
    box-shadow: inset 0 -2px var(--ink);
  }
  @media (hover: hover) {
    .points[aria-pressed="true"]:hover {
      background: var(--mark);
      color: var(--ink);
    }
  }
  .beside {
    display: flex;
    flex: 1;
    min-height: 0;
  }
  .short {
    flex: 0 1 auto;
  }
  .example {
    display: grid;
    gap: 6px;
    justify-items: start;
    align-self: start;
    margin: 12px 16px;
    padding: 0;
    border: 0;
    background: none;
    color: var(--ink2);
    cursor: pointer;
  }
  .small {
    display: block;
    width: 104px;
    height: 72px;
    border: 1px solid var(--line);
    border-radius: var(--r);
  }
  @media (hover: hover) {
    .example:hover .small {
      border-color: var(--ink);
    }
  }
</style>
