<script lang="ts">
  import { shareOf } from "../claims.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import ClaimText from "../parts/ClaimText.svelte";
  import { fade } from "../parts/fade.ts";
  import FormulaLine from "../parts/FormulaLine.svelte";
  import Icon from "../parts/Icon.svelte";
  import IconButton from "../parts/IconButton.svelte";
  import { count, milliseconds } from "../plot/words.ts";
  import type { Session } from "../session.svelte.ts";
  import { number } from "../space/words.ts";
  import { copyLatexOf } from "./copy.ts";
  import { extentOf } from "./data.ts";
  import { MOST_RINGS } from "./marks.ts";

  let { session }: { session: Session } = $props();
  const { laws } = $derived(session);
  const data = $derived(session.project.data);
  const law = $derived(laws.law);
  const result = $derived(laws.state.kind === "found" ? laws.state.result : null);
  const suspect = $derived(result?.suspect ?? null);
  const around = $derived.by(() => {
    if (!data) return null;
    const { xMin, xMax } = extentOf(data);
    const y = extentOf({ ...data, columns: data.columns.slice(0, 2) });
    return { x: [xMin, xMax], y: [y.yMin, y.yMax] };
  });
  const from = (ends: number[]) => ends.map((v) => number(v)).join(" to ");
  const exact = (v: number) => String(v).replaceAll("-", "\u2212");
  const leftOut = $derived(laws.table.leftOut);

  /** The point far from the laws, in the table, where it can be corrected or deleted. Nothing takes it out by itself. */
  function goTo(point: number) {
    session.dialog = null;
    laws.table.open = true;
    laws.table.wanted = { row: laws.table.rowOf(point), column: 1 };
  }
</script>

{#snippet letter(name: string)}{#if hasMath()}<math><mi>{name}</mi></math>{:else}{name}{/if}{/snippet}

<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
<div class="scroll" tabindex="0" role="group" aria-label="Details of the law">
  {#if !session.detailsInSight}<h2 class="hidden-text">Result</h2>{/if}
  {#if laws.line.claim}<section class="sec"><ClaimText claim={laws.line.claim} /></section>{/if}
  {#if suspect}
    <section class="sec">
      <h3>Without point {suspect.index + 1}</h3>
      <p class="formula" {@attach fade}><span>{#if hasMath()}<Formula tree={suspect.tree} />{:else}{lineOf(suspect.tree)}{/if}</span></p>
      <button type="button" class="btn" onclick={() => goTo(suspect.index)}><Icon name="table" />Point {suspect.index + 1}</button>
    </section>
  {/if}
  {#if law && result}
    <section class="sec">
      <div class="named">
        <p class="grow"><FormulaLine of={law} title={law.text}>{#if hasMath()}<Formula tree={law.tree} broken />{:else}{law.text}{/if}</FormulaLine></p>
        <IconButton icon="copy" label="Copy the law as LaTeX" onclick={() => void copyLatexOf(session, law.text)} />
      </div>
      <dl class="kv" data-test="law">
        <dt>{@render letter("R")}²</dt><dd>{shareOf(law).slice(3)}</dd>
        <dt>rms</dt><dd>{number(law.deviation)}</dd>
        {#if law.chiSquared !== null}<dt>{@render letter("\u03c7")}²/{@render letter("\u03bd")}</dt><dd>{number(law.chiSquared)}</dd>{/if}
        {#each law.constants as c, i (i)}<dt>{law.constants.length > 1 ? `Constant ${i + 1}` : "Constant"}</dt><dd>{exact(c)}</dd>{/each}
        {#if result.offset !== 0}<dt>{@render letter("x")} is counted from</dt><dd>{exact(result.offset)}</dd>{/if}
      </dl>
    </section>
  {/if}
  {#if data && around}
    <section class="sec">
      <h3 class="name">{data.name}</h3>
      <dl class="kv" data-test="data">
        <dt>Points</dt><dd>{count(data.columns[0].length)}</dd>
        <dt>{@render letter("x")}</dt><dd>{from(around.x)}</dd>
        <dt>{@render letter("y")}</dt><dd>{from(around.y)}</dd>
        <dt>{@render letter("\u03c3")}</dt><dd>{data.columns.length < 3 ? "unknown" : data.columns[0].length > MOST_RINGS ? "known, not drawn" : "known"}</dd>
        {#if leftOut.length > 0}<dt>Lines left out</dt><dd>{leftOut.slice(0, 12).join(", ")}{leftOut.length > 12 ? ` and ${leftOut.length - 12} more` : ""}</dd>{/if}
      </dl>
    </section>
  {/if}
  {#if result}
    <section class="sec">
      <details>
        <summary><Icon name="right" />How it was computed</summary>
        {#if law}<dl class="kv"><dt title="Smaller is better. Only differences have a meaning.">{@render letter("J")}</dt><dd>{number(law.score)}</dd></dl>{/if}
        <p class="origin s m" data-test="provenance">{result.method}, statistics {result.state}, engine {result.engineVersion}. {result.place}. {milliseconds(result.engineMilliseconds)}.</p>
      </details>
    </section>
  {/if}
</div>

<style>
  h3 {
    margin-bottom: 8px;
  }
  /* Letters in the rows of numbers have the size of the words beside them. */
  dt :global(math) {
    font-size: 1.1em;
  }
  .name {
    overflow-wrap: anywhere;
  }
  .named {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 8px;
  }
  .named > p {
    min-width: 0;
  }
  .formula {
    overflow: auto hidden;
    scrollbar-width: thin;
    padding: 2px 0;
  }
  .formula > span {
    display: inline-block;
    white-space: nowrap;
  }
  .sec > .btn {
    margin-top: 8px;
  }
  .kv dd {
    overflow-wrap: anywhere;
  }
  .origin {
    padding-left: 1.5rem;
    overflow-wrap: anywhere;
  }
</style>
