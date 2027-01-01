<script lang="ts">
  import { colourName } from "../appearance/colour.ts";
  import { curveNames } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath } from "../formula/text.ts";
  import { basis, cellSize, count, emptyShare, milliseconds } from "../plot/words.ts";
  import { LEAST_DEPTH, lineWidths, MOST_DEPTH } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";
  import { claimOf } from "../line.ts";
  import ClaimText from "./ClaimText.svelte";
  import Icon from "./Icon.svelte";
  import NumberField from "./NumberField.svelte";
  import Segments from "./Segments.svelte";
  import TileLegend from "./TileLegend.svelte";
  import { fade } from "./fade.ts";

  /** What is known about the equation that is selected, and how it is computed and drawn. */
  let { session }: { session: Session } = $props();
  const equation = $derived(session.subject);
  const n = $derived(equation ? session.numberOf(equation.id) : 0);
  const state = $derived(equation && session.states.get(equation.id));
  const formula = $derived(state && "formula" in state ? state.formula : null);
  const result = $derived(state?.kind === "enclosed" && !session.changing ? state.result : null);
  /** While the view or a value changes, the numbers would belong to a former picture. */
  const typed = $derived(equation !== null && session.typing === equation.id);
  const none = $derived(session.changing || (typed && state?.kind === "problem") ? "\u2026" : "none");
  /** While the field is open, the notes stand below it. */
  const notes = $derived(session.editing === equation?.id ? [] : (formula?.warnings ?? []));
  /** What is said about a text that cannot be read waits for a pause, as in the row. */
  const unread = $derived(state?.kind === "problem" && !typed);
  const old = $derived(unread && equation ? session.lastReadable(equation.id) : null);
  const oldFormula = $derived.by(() => {
    const reading = old === null ? null : session.reading(old);
    return reading?.ok ? reading : null;
  });
  const depthNow = $derived(equation ? session.depthOf(equation) : LEAST_DEPTH);
  const depth = (value: number) => equation && session.adjust(equation.id, { depth: Math.min(MOST_DEPTH, Math.max(LEAST_DEPTH, Math.round(value))) }, `depth ${equation.id}`);
</script>

{#if equation}
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div class="scroll" tabindex="0" role="group" aria-label="Properties of equation {n}">
    <h2 class="hidden-text">Result</h2>
    <section class="sec">
      <ClaimText claim={claimOf(session, equation)}><TileLegend {session} /></ClaimText>
      {#each notes as note, i (i)}
        <p class="note s"><Icon name="info" size={18} /><span>{note.message}</span></p>
      {/each}
      {#if formula && state?.kind !== "hidden"}
        <details>
          <summary><Icon name="right" />What does this rest on?</summary>
          <ul class="basis">
            {#each basis(formula, equation.method) as line (line)}<li>{line}</li>{/each}
          </ul>
        </details>
      {/if}
    </section>
    {#if unread}
      {#if oldFormula && old !== null}
        <section class="sec">
          <h2>Last readable version</h2>
          <p class="old" {@attach fade}><span>{#if hasMath()}<Formula tree={oldFormula.tree} />{:else}{oldFormula.text}{/if}</span></p>
          <p class="m s">{session.hasOldCurve(equation.id) ? "Shown dotted. Nothing is stated about it." : "Not shown."}</p>
          <button type="button" class="btn back" onclick={() => { session.type(equation.id, old); session.endGroup(); session.typing = null; session.editing = null; }}>
            <Icon name="undo" />Go back to it
          </button>
        </section>
      {/if}
    {:else}
      <section class="sec">
        <h2 class="hidden-text">Result in this view</h2>
        <dl class="kv" data-test="result">
          {#if session.ends}
            <dt>x</dt>
            <dd>{session.ends.x.join(" to ")}</dd>
            <dt>y</dt>
            <dd>{session.ends.y.join(" to ")}</dd>
          {/if}
          <dt>Empty</dt>
          <dd>{result ? `${emptyShare(result)} of the area` : none}</dd>
          <dt>Empty tiles</dt>
          <dd>{result ? count(result.excludedTiles) : none}</dd>
          {#if result && result.undefinedTiles > 0}
            <dt>Of these without a value</dt>
            <dd>{count(result.undefinedTiles)}</dd>
          {/if}
          <dt>Undecided cells</dt>
          <dd data-test="cells">{result ? count(result.markedCells) : none}</dd>
          <dt>Cell size</dt>
          <dd>{result ? cellSize(result) : none}</dd>
        </dl>
      </section>
      <section class="sec">
        <h2 class="hidden-text">Computation</h2>
        <div class="set">
          <span class="name">Method</span>
          <Segments
            label="Method"
            options={[["interval", "Interval"], ["affine", "Affine"]]}
            value={equation.method}
            onchange={(method) => session.adjust(equation.id, { method })}
          />
          <span class="name">Depth</span>
          <div class="row">
            <NumberField label="Depth, {LEAST_DEPTH} to {MOST_DEPTH}" value={depthNow} onchange={depth} />
            <label class="check">
              <input type="checkbox" title="As fine as the screen" checked={equation.depth === null} onchange={(e) => session.adjust(equation.id, { depth: e.currentTarget.checked ? null : depthNow })} />Auto
            </label>
          </div>
          <span class="name">Colour</span>
          <div class="swatches" role="group" aria-label="Colour">
            {#each [1, 2, 3, 4, 5, 6] as c (c)}
              <button
                type="button"
                aria-label="Colour {c}, {colourName(settings.colours[curveNames[c - 1]])}"
                title={colourName(settings.colours[curveNames[c - 1]])}
                aria-pressed={equation.colour === c}
                onclick={() => session.adjust(equation.id, { colour: c })}
              >
                <i data-curve={c}></i>
              </button>
            {/each}
          </div>
          <span class="name">Line</span>
          <Segments
            label="Width of the line in pixels"
            options={[["null", "Auto"], ...lineWidths.map((w) => [String(w), String(w)] as const)]}
            value={String(equation.width)}
            onchange={(w) => session.adjust(equation.id, { width: w === "null" ? null : Number(w) })}
          />
        </div>
      </section>
      {#if result}
        <section class="sec">
          <details>
            <summary><Icon name="right" />How it was computed</summary>
            <p class="origin s m" data-test="provenance">
              {result.method}, engine {result.engineVersion}. {result.place}. {count(result.evaluations)} evaluations{#if result.affineEvaluations}{" "}and {count(result.affineEvaluations)} affine ones{/if},
              {milliseconds(result.engineMilliseconds)}.
            </p>
          </details>
        </section>
      {/if}
    {/if}
  </div>
{/if}

<style>
  .sec > details:not(:first-child) {
    margin-top: 6px;
  }
  .basis {
    padding: 2px 0 0 1.5rem;
    color: var(--ink2);
    font-size: var(--fs-s);
  }
  .basis li + li {
    margin-top: 4px;
  }
  .note {
    display: grid;
    grid-template-columns: 1.5rem minmax(0, 1fr);
    gap: 10px;
    margin-top: 8px;
    color: var(--ink2);
    line-height: 1.35;
  }
  .note > :global(svg) {
    justify-self: center;
  }
  .origin {
    padding-left: 1.5rem;
    overflow-wrap: anywhere;
  }
  .row {
    gap: 12px;
  }
  .old {
    margin: 2px 0 6px;
    overflow: auto hidden;
  }
  .old > span {
    display: inline-block;
    white-space: nowrap;
  }
  .back {
    margin-top: 12px;
  }
</style>
