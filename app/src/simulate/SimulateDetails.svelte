<script lang="ts">
  import { lineOf, hasMath } from "../formula/text.ts";
  import Formula from "../formula/Formula.svelte";
  import ClaimText from "../parts/ClaimText.svelte";
  import Icon from "../parts/Icon.svelte";
  import NumberField from "../parts/NumberField.svelte";
  import Segments from "../parts/Segments.svelte";
  import { count, milliseconds } from "../plot/words.ts";
  import type { Session } from "../session.svelte.ts";
  import { atMost, number } from "../space/words.ts";
  import { columnsOf, type Column } from "./columns.ts";
  import { LEAST_ROWS, LEAST_TOLERANCE, MOST_ROWS, MOST_TOLERANCE } from "./system.ts";
  import { rowAt, speedsFor, speedText, timeDecimals, timeText } from "./time.ts";

  let { session }: { session: Session } = $props();
  const sim = $derived(session.simulation);
  const { entry, shown: run, system, path } = $derived(sim);
  const line = $derived(sim.calmLine);
  /** Of the run whose values are shown, which may for a moment be the one before the last change. */
  const columns = $derived(run && sim.drawn ? columnsOf(sim.drawn).slice(1) : []);
  const row = $derived(path ? rowAt(path, sim.time) : 0);
  const value = (column: number) => (run && path && path.count > 0 ? path.rows[row * path.width + column] : Number.NaN);
  const factOf = (c: Column) => run?.part.facts[c.index - 1];
  const part = $derived(run?.part);
  const text = (v: number | undefined, digits = 4) => (v === undefined || !Number.isFinite(v) ? "\u2013" : number(v, digits));
  const span = $derived(run ? Math.abs(run.opened.end - run.opened.from) : 1);
  const quantities = $derived(columns.filter((c) => c.kind === "quantity"));
  const notes = $derived(system?.statements.flatMap((s) => s.warnings.map((w) => w.message)) ?? []);
  const stiff = $derived(entry?.method === "explicit" && run !== null && [...run.part.warnings, ...run.part.finerWarnings].includes("stiff"));
  /** The sentences come back when a value rests. Until then what stands below them keeps its place. */
  let height = $state(0);
  function measured(node: HTMLElement) {
    const observer = new ResizeObserver(() => {
      if (!sim.calmLine.passing) height = node.offsetHeight;
    });
    observer.observe(node);
    return () => observer.disconnect();
  }

  const between = (v: number, low: number, high: number) => Math.min(high, Math.max(low, v));
</script>

<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
<div class="scroll" tabindex="0" role="group" aria-label="Properties of the run">
  <h2 class="hidden-text">Result</h2>
  <section class="sec">
    <div style:min-height={line.passing && height > 0 ? `${height}px` : undefined} {@attach measured}><ClaimText claim={line.claim} /></div>
    {#if stiff}<button type="button" class="btn after" onclick={() => sim.adjust({ method: "implicit" })}>Implicit method</button>{/if}
    {#each notes as note, i (i)}<p class="note s"><Icon name="info" size={18} /><span>{note}</span></p>{/each}
  </section>
  {#if columns.length > 0}
    <section class="sec">
      <h2 class="hidden-text">Values</h2>
      <table data-test="values">
        <thead>
          <tr>
            <th scope="col"><span class="hidden-text">Name</span></th>
            <th scope="col">{sim.drawn!.independent} = {run && path && path.count > 0 ? timeText(path.rows[row * path.width], timeDecimals(span)) : "\u2026"}</th>
            <th scope="col">min</th>
            <th scope="col">max</th>
          </tr>
        </thead>
        <tbody>
          {#each columns as c (c.name)}
            <tr>
              <th scope="row"><span class="hidden-text">{lineOf(c.tree)}</span><span aria-hidden="true">{#if hasMath()}<Formula tree={c.tree} />{:else}{lineOf(c.tree)}{/if}</span></th>
              <td>{text(value(c.index))}</td>
              <td>{text(factOf(c)?.low)}</td>
              <td>{text(factOf(c)?.high)}</td>
            </tr>
          {/each}
        </tbody>
      </table>
      {#if quantities.length > 0 && run}
        <dl class="kv drift">
          <dt class="what">Largest change from the start</dt><dd></dd>
          {#each quantities as c (c.name)}
            <dt>{#if hasMath()}<Formula tree={c.tree} />{:else}{lineOf(c.tree)}{/if}</dt>
            <dd>{#if factOf(c)!.change >= 0}{atMost(factOf(c)!.change)}{:else}{"\u2013"}{/if}</dd>
          {/each}
        </dl>
      {/if}
    </section>
  {/if}
  {#if entry}
    <section class="sec">
      <h2 class="hidden-text">Computation</h2>
      <div class="set">
        <span class="name">End</span>
        <NumberField label="End of the run" value={entry.end} onchange={(end) => sim.adjust({ end }, "end")} />
        <span class="name">Speed</span>
        <select class="field" aria-label="Speed" value={String(sim.pace)} onchange={(e) => (sim.speed = Number(e.currentTarget.value))}>
          {#each speedsFor(span) as s (s)}<option value={String(s)}>{speedText(s)}</option>{/each}
        </select>
        <span class="name">Rows</span>
        <NumberField label="Rows, {LEAST_ROWS} to {MOST_ROWS}" value={entry.rows} onchange={(rows) => sim.adjust({ rows: between(Math.round(rows), LEAST_ROWS, MOST_ROWS) }, "rows")} />
        <span class="name">Method</span>
        <Segments label="Method" options={[["explicit", "Explicit"], ["implicit", "Implicit"]]} value={entry.method} onchange={(method) => sim.adjust({ method })} />
        <span class="name">Tolerance</span>
        <NumberField label="Relative tolerance" value={entry.tolerance} onchange={(v) => sim.adjust({ tolerance: between(v, LEAST_TOLERANCE, MOST_TOLERANCE) }, "tolerance")} />
        {#each [["absolute", "Absolute", "Absolute tolerance", entry.tolerance], ["longest", "Longest step", "Longest step", span / 100]] as const as [key, short, name, first] (key)}
          <span class="name">{short}</span>
          <div class="auto">
            <label class="check"><input type="checkbox" checked={entry[key] === null} aria-label="{name}: automatic" onchange={(e) => sim.adjust({ [key]: e.currentTarget.checked ? null : first })} />Auto</label>
            {#if entry[key] !== null}<NumberField label={name} value={entry[key]} onchange={(v) => v > 0 && sim.adjust({ [key]: v }, key)} />{/if}
          </div>
        {/each}
      </div>
    </section>
  {/if}
  {#if part && system}
    <section class="sec">
      <details>
        <summary><Icon name="right" />How it was computed</summary>
        <dl class="kv" data-test="counts">
          <dt>Steps</dt><dd>{count(part.counts.steps)}</dd>
          <dt>Rejected</dt><dd>{count(part.counts.rejected)}</dd>
          <dt>Evaluations</dt><dd>{count(part.counts.evaluations)}</dd>
          {#if part.finerCounts.steps > 0}<dt>Steps of the finer run</dt><dd>{count(part.finerCounts.steps)}</dd>{/if}
          <dt>Rows</dt><dd>{count(part.rowsComputed)}</dd>
        </dl>
        {#each system.rewrites as r, i (i)}<p class="s m">{r.function} is computed as {r.formula}, defined for {r.domain}.</p>{/each}
        <p class="origin s m" data-test="provenance">{part.method}, engine {part.engineVersion}. {part.place}. {milliseconds(part.engineMilliseconds)}.</p>
      </details>
    </section>
  {/if}
</div>

<style>
  .after {
    margin-top: 10px;
  }
  .note {
    display: grid;
    grid-template-columns: 1.5rem minmax(0, 1fr);
    gap: 10px;
    margin-top: 8px;
    color: var(--ink2);
    line-height: 1.35;
  }
  table {
    width: 100%;
    border-collapse: collapse;
  }
  th {
    position: relative;
  }
  th,
  td {
    padding: 3px 0 3px 8px;
    text-align: right;
    font-weight: 400;
  }
  th:first-child {
    padding-left: 0;
    text-align: left;
  }
  thead th {
    color: var(--ink2);
    font-size: var(--fs-s);
  }
  .drift {
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px solid var(--line);
  }
  .what {
    font-size: var(--fs-s);
  }
  .auto {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .auto > .check {
    flex: none;
  }
  details > p {
    margin-top: 6px;
    overflow-wrap: anywhere;
  }
</style>
