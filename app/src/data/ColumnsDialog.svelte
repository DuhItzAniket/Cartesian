<script lang="ts">
  import { untrack } from "svelte";
  import { hasMath } from "../formula/text.ts";
  import Dialog from "../parts/Dialog.svelte";
  import Icon from "../parts/Icon.svelte";
  import Segments from "../parts/Segments.svelte";
  import { count } from "../plot/words.ts";
  import type { Session } from "../session.svelte.ts";
  import { cellText, type Asked } from "./rows.svelte.ts";
  import { proposeColumns, readTable, takeColumns, type Decimal, type Table } from "./table.ts";

  /** Asks which columns of a table are meant, and what its commas mean. Nothing is taken from it without being seen. */
  let { session, asked }: { session: Session; asked: Asked } = $props();
  const { table: rows } = $derived(session.laws);

  let decimal = $state<Decimal>("comma");
  const reading = $derived.by<{ table: Table; wrong: string }>(() => {
    if (!asked.sample || decimal === asked.table.decimal) return { table: asked.table, wrong: "" };
    try {
      return { table: readTable(asked.text, decimal), wrong: "" };
    } catch (error) {
      return { table: asked.table, wrong: error instanceof Error ? error.message : String(error) };
    }
  });
  const table = $derived(reading.table);

  /** Column of x, of y and of the uncertainties. */
  let chosen = $state.raw<readonly [number, number, number | null]>(untrack(() => {
    const { x, y, sigma } = proposeColumns(asked.table);
    return [x, y, sigma] as const;
  }));
  const letters = ["x", "y", "\u03c3"] as const;
  const roleOf = (column: number) => chosen.indexOf(column);

  /** The column that had the role before gets the former one of this column, so that x and y are always there. */
  function give(column: number, role: number) {
    const next: (number | null)[] = [...chosen];
    const [before, former] = [roleOf(column), role < 0 ? null : chosen[role]];
    if (role < 0 && before !== 2) return;
    if (before >= 0) next[before] = former;
    if (role >= 0) next[role] = column;
    if (next[0] === null || next[1] === null) return;
    chosen = next as [number, number, number | null];
  }

  const taken = $derived.by(() => {
    if (reading.wrong) return { wrong: reading.wrong, data: null, leftOut: [] };
    try {
      return { ...takeColumns(table, chosen.filter((c) => c !== null), asked.name), wrong: "" };
    } catch (error) {
      return { wrong: error instanceof Error ? error.message : String(error), data: null, leftOut: [] };
    }
  });
  const leftOut = $derived(new Set(taken.leftOut));

  /** A longer table is not shown whole. The rows that are left out are seen in any case. */
  const MOST = 200;
  const seen = $derived(table.lines.map((line, i) => ({ line, i })).filter(({ line, i }) => i < MOST || (leftOut.has(line) && leftOut.size <= MOST)));
  const close = () => (rows.asked = null);
</script>

<Dialog title={asked.name} kind="page" onclose={close}>
  {#if asked.sample}
    <div class="comma">
      <span class="m">{asked.sample} =</span>
      <Segments label="Meaning of the comma in {asked.sample}" options={[["comma", asked.sample.replace(/,/, ".")], ["point", asked.sample.replaceAll(",", "")]]} value={decimal} onchange={(d) => (decimal = d)} />
    </div>
  {/if}
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div class="around" tabindex="0" role="region" aria-label="Columns of {asked.name}">
    <table>
      <thead>
        <tr>
          <th class="line"><span class="hidden-text">Line</span></th>
          {#each table.columns as _, c (c)}
            <th class={{ off: roleOf(c) < 0 }}>
              <div class="roles" role="radiogroup" aria-label="Use of column {c + 1}{table.labels[c] ? `, ${table.labels[c]}` : ""}">
                {#each letters as letter, role (letter)}
                  <button type="button" role="radio" aria-checked={roleOf(c) === role} aria-label={letter} onclick={() => give(c, roleOf(c) === role ? -1 : role)}>{#if hasMath()}<math><mi>{letter}</mi></math>{:else}{letter}{/if}</button>
                {/each}
              </div>
              {#if table.labels.some((l) => l !== "")}<span class="label">{table.labels[c]}</span>{/if}
            </th>
          {/each}
        </tr>
      </thead>
      <tbody>
        {#each seen as { line, i } (line)}
          <tr class={{ out: leftOut.has(line) }}>
            <th class="line" title={leftOut.has(line) ? "Left out: a number is missing" : undefined}>
              {#if leftOut.has(line)}<Icon name="warning" size={14} /><span class="hidden-text">Left out, line </span>{/if}{line}
            </th>
            {#each table.columns as column, c (c)}<td class={{ off: roleOf(c) < 0 }}>{column[i] === null ? "\u2013" : cellText(column[i])}</td>{/each}
          </tr>
        {/each}
      </tbody>
    </table>
    {#if seen.length < table.lines.length}<p class="m s more">{count(table.lines.length - seen.length, "more row")}</p>{/if}
  </div>
  {#snippet footer()}
    <span class="grow" role="status" data-test="taken">
      {#if taken.wrong}<b class="bad">{taken.wrong}</b>
      {:else if taken.data}{count(taken.data.columns[0].length, "point")}{#if leftOut.size > 0}<span class="m">, {count(leftOut.size, "row")} left out</span>{/if}{/if}
    </span>
    <button type="button" class="btn" onclick={close}>Cancel</button>
    <button type="button" class="btn primary" disabled={taken.data === null} onclick={() => taken.data && rows.use({ data: taken.data, leftOut: taken.leftOut })}>Use</button>
  {/snippet}
</Dialog>

<style>
  .comma {
    display: flex;
    align-items: center;
    gap: 12px;
    flex: none;
    padding: 12px 20px;
    border-bottom: 1px solid var(--line);
  }
  .around {
    flex: 1;
    overflow: auto;
    min-height: 0;
  }
  .around:focus-visible {
    outline-offset: -2px;
  }
  table {
    border-collapse: separate;
    border-spacing: 0;
    white-space: nowrap;
  }
  thead th {
    position: sticky;
    top: 0;
    z-index: 1;
    padding: 10px 16px 8px;
    background: var(--panel);
    border-bottom: 1px solid var(--line);
    font-weight: 600;
    text-align: right;
    vertical-align: top;
  }
  td {
    padding: 3px 16px;
    text-align: right;
  }
  .line {
    min-width: 4.5rem;
    padding: 3px 12px 3px 20px;
    color: var(--ink3);
    font-size: var(--fs-s);
    font-weight: 400;
    text-align: right;
  }
  .line {
    position: sticky;
    left: 0;
    background: var(--panel);
  }
  thead .line {
    z-index: 2;
  }
  .line :global(svg) {
    display: inline-block;
    margin-right: 6px;
    vertical-align: -2px;
    color: var(--ink);
  }
  .off {
    color: var(--ink3);
    font-weight: 400;
  }
  .out td {
    color: var(--ink3);
  }
  .label {
    display: block;
    margin-top: 6px;
    max-width: 16rem;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .roles {
    display: inline-flex;
    border: 1px solid var(--edge);
    border-radius: var(--r);
    background: var(--raised);
  }
  .roles button {
    width: var(--ctl);
    height: var(--ctl);
    border: 0;
    background: none;
    color: var(--ink2);
    cursor: pointer;
  }
  .roles button + button {
    border-left: 1px solid var(--line);
  }
  .roles [aria-checked="true"] {
    background: var(--mark);
    color: var(--ink);
    box-shadow: inset 0 -2px var(--ink);
  }
  .more {
    padding: 8px 20px 16px;
  }
  .bad {
    color: var(--bad);
  }
</style>
