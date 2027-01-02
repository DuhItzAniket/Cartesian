<script lang="ts">
  import { tick } from "svelte";
  import { hasMath } from "../formula/text.ts";
  import Icon from "../parts/Icon.svelte";
  import IconButton from "../parts/IconButton.svelte";
  import type { Session } from "../session.svelte.ts";
  import { readNumber } from "./table.ts";

  /** The numbers as fields. Only the rows in sight are in the page, because there can be 10,000. */
  let { session }: { session: Session } = $props();
  const { table, state: laws } = $derived(session.laws);
  const data = $derived(session.project.data);
  const columns = $derived(table.weighted ? [0, 1, 2] : [0, 1]);
  const letters = ["x", "y", "\u03c3"];
  const counts = $derived(table.counts);
  /** One more than there are, for the next one; at first as many as a search needs. */
  const length = $derived(Math.max(5, table.rows.length + 1));
  const refused = $derived(laws.kind === "refused" && laws.row !== null ? table.rowOf(laws.row) : -1);
  const suspect = $derived(laws.kind === "found" && laws.result.suspect ? table.rowOf(laws.result.suspect.index) : -1);

  let around = $state<HTMLDivElement>();
  let top = $state(0);
  let high = $state(400);
  let rowHeight = $state(32);
  const first = $derived(Math.max(0, Math.floor(top / rowHeight) - 4));
  const last = $derived(Math.min(length, Math.ceil((top + high) / rowHeight) + 4));
  const rows = $derived(Array.from({ length: Math.max(0, last - first) }, (_, i) => first + i));
  /** The row that is being used has its button. */
  let active = $state<number | null>(null);

  const cell = (row: number, column: number) => around?.querySelector<HTMLInputElement>(`[data-cell="${row} ${column}"]`);
  async function go(row: number, column: number) {
    const to = Math.min(length - 1, Math.max(0, row));
    if (!around) return;
    if (!cell(to, column)) {
      // The observers of the two heights come later, and in a dialog that has just opened both are still unknown.
      high = around.clientHeight;
      rowHeight = around.querySelector<HTMLElement>(".row")?.offsetHeight || rowHeight;
      await tick();
      around.scrollTop = Math.max(0, (to - 2) * rowHeight);
      top = around.scrollTop;
      await tick();
    }
    cell(to, column)?.focus();
    cell(to, column)?.select();
  }
  $effect(() => {
    const { wanted } = table;
    if (!wanted) return;
    table.wanted = null;
    // The dialog around the table opens after the table is made, and a field cannot get the focus before that.
    requestAnimationFrame(() => void go(wanted.row, wanted.column));
  });

  function remove(row: number) {
    table.removeRow(row);
    void tick().then(() => go(row, 0));
  }
  function type(field: HTMLInputElement, row: number, column: number) {
    // The field shows what was read, also if the table had that already.
    field.value = table.type(row, column, field.value);
  }
  function key(e: KeyboardEvent, row: number, column: number) {
    if (e.altKey && e.key === "Delete" && row < table.rows.length) {
      e.preventDefault();
      return remove(row);
    }
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    const by = e.key === "Enter" ? (e.shiftKey ? -1 : 1) : { ArrowDown: 1, ArrowUp: -1, PageDown: 10, PageUp: -10 }[e.key];
    if (!by) return;
    e.preventDefault();
    const field = e.currentTarget as HTMLInputElement;
    type(field, row, column);
    // The next row may be new.
    void tick().then(() => go(row + by, column));
  }
  function paste(e: ClipboardEvent, row: number, column: number) {
    const text = e.clipboardData?.getData("text/plain") ?? "";
    if (!table.paste(row, column, text)) return;
    e.preventDefault();
    // The field shows what the table has now and not what stood in it before.
    void tick().then(() => {
      const field = cell(row, column);
      if (field) field.value = table.rows[row]?.[column] ?? "";
      // The table has closed, because the data are there.
      else if (document.activeElement === document.body) document.querySelector<HTMLElement>(".sheet > .first > .last")?.focus();
    });
  }
  // The page goes away while a cell is open.
  $effect(() => {
    table.settle = () => {
      const field = document.activeElement as HTMLInputElement | null;
      const [row, column] = (around?.contains(field) && field!.dataset.cell?.split(" ").map(Number)) || [];
      if (row !== undefined) type(field!, row, column!);
    };
    return () => (table.settle = null);
  });
  const isWrong = (text: string) => text.trim() !== "" && readNumber(text) === null;
</script>

{#snippet letter(name: string)}{#if hasMath()}<math><mi>{name}</mi></math>{:else}{name}{/if}{/snippet}

<div class="table" role="group" aria-label="Table" style:--columns={columns.length}>
  <div class="row heads">
    <span></span>
    {#each columns as c (c)}
      <span class="title">
        <span class="letter" aria-hidden="true">{@render letter(letters[c])}</span>
        {#if c < 2}
          <input type="text" aria-label="Name of {letters[c]}" disabled={!data} maxlength="60" value={data?.labels[c] ?? ""} onchange={(e) => table.name(c, e.currentTarget.value.trim())} onkeydown={(e) => e.key === "Enter" && e.currentTarget.blur()} />
        {:else if counts.weighted < counts.whole && counts.weighted > 0}
          <IconButton icon="down" label="Give every empty row the uncertainty above it" onclick={() => table.fillDown()} />
        {/if}
      </span>
    {/each}
    {#if table.weighted}<IconButton icon="remove" label="Remove the uncertainties" onclick={() => table.weigh(false)} />
    {:else}<button type="button" class="btn quiet sigma" aria-label="Add uncertainties {letters[2]}" title="Add uncertainties of y" onclick={() => table.weigh(true)}><Icon name="add" size={14} />{@render letter(letters[2])}</button>{/if}
  </div>
  <div class="around" bind:this={around} bind:clientHeight={high} onscroll={(e) => (top = e.currentTarget.scrollTop)}>
    <div class={["all", { three: table.weighted }]} style:height="{length * rowHeight}px">
      {#each rows as r (r)}
        {const row = $derived(table.rows[r])}
        {const short = $derived(table.stateOf(row) === "short")}
        <div class={["row", { marked: r === refused || r === suspect }]} style:top="{r * rowHeight}px" bind:offsetHeight={null, (h) => h && h !== rowHeight && (rowHeight = h)} onfocusin={() => (active = r)}>
          <span class="n" title={short ? "Left out: a number is missing" : undefined}>{#if short}<Icon name="warning" size={14} /><span class="hidden-text">Left out</span>{:else if r < table.rows.length}{r + 1}{/if}</span>
          {#each columns as c (c)}
            <input
              type="text"
              inputmode="decimal"
              autocomplete="off"
              data-cell="{r} {c}"
              aria-label="{letters[c]}, row {r + 1}"
              aria-invalid={isWrong(row?.[c] ?? "") || (r === refused && c === 2)}
              value={row?.[c] ?? ""}
              onchange={(e) => type(e.currentTarget, r, c)}
              onkeydown={(e) => key(e, r, c)}
              onpaste={(e) => paste(e, r, c)}
            />
          {/each}
          {#if active === r && row && r < table.rows.length}
            <!-- Tab goes from one number to the next, and the keyboard has Alt and Delete. -->
            <IconButton icon="close" label="Delete row {r + 1}" shortcut="Alt Delete" tabbed={false} onclick={() => remove(r)} />
          {/if}
        </div>
      {/each}
    </div>
  </div>
</div>

<style>
  .table {
    container-type: inline-size;
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
  }
  .row {
    display: grid;
    grid-template-columns: 2.25rem repeat(var(--columns), minmax(0, 1fr)) max(var(--ctl), 2.5rem);
    gap: 0;
    align-items: center;
    height: var(--ctl);
  }
  .sigma {
    gap: 1px;
    width: 100%;
    padding: 0;
  }
  .heads {
    flex: none;
    height: auto;
    min-height: var(--ctl);
    border-block: 1px solid var(--line);
  }
  .title {
    display: flex;
    align-items: center;
    min-width: 0;
    padding-left: 10px;
  }
  .letter {
    color: var(--ink);
  }
  .title input {
    flex: 1;
    min-width: 0;
    height: var(--ctl);
    padding: 0 6px;
    border: 0;
    background: none;
    color: var(--ink2);
    font-size: var(--fs-s);
    text-overflow: ellipsis;
  }
  .around {
    flex: 1;
    min-height: calc(5 * var(--ctl));
    overflow: hidden auto;
    scrollbar-width: thin;
    scrollbar-color: var(--edge) transparent;
  }
  .all {
    position: relative;
  }
  .row > :global(.btn.icon) {
    justify-self: center;
  }
  .all .row {
    position: absolute;
    left: 0;
    right: 0;
  }
  .n {
    justify-self: end;
    padding-right: 8px;
    color: var(--ink3);
    font-size: 0.8125rem;
  }
  .n :global(svg) {
    color: var(--ink);
  }
  .all input {
    width: 100%;
    height: 100%;
    padding: 0 10px;
    border: 1px solid var(--line);
    border-width: 0 0 1px 1px;
    border-radius: 0;
    background: var(--raised);
    text-align: right;
    text-overflow: ellipsis;
  }
  .all .row > input:last-of-type {
    border-right-width: 1px;
  }
  .table input:focus-visible {
    position: relative;
    z-index: 1;
    outline-offset: -2px;
  }
  .all input[aria-invalid="true"] {
    color: var(--bad);
    box-shadow: inset 0 0 0 1px var(--bad);
  }
  .marked .n {
    color: var(--bad);
    font-weight: 600;
  }
  /* In a narrow sheet three columns have room for eight digits that way; a longer number ends in dots. */
  @container (max-width: 19rem) {
    .three input {
      padding: 0 6px;
      font-size: var(--fs-s);
    }
  }
</style>
