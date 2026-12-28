<script lang="ts">
  import { colourName } from "../appearance/colour.ts";
  import { curveNames } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath } from "../formula/text.ts";
  import { basis, cellSize, count, emptyShare, milliseconds } from "../plot/words.ts";
  import { LEAST_DEPTH, lineWidths, MOST_DEPTH } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Menu from "./Menu.svelte";
  import NumberField from "./NumberField.svelte";
  import Segments from "./Segments.svelte";
  import Statement from "./Statement.svelte";
  import Typing from "./Typing.svelte";
  import { equationMenu } from "./equation-menu.ts";
  import { fade } from "./fade.ts";

  let { session, headed = true }: { session: Session; headed?: boolean } = $props();
  const equation = $derived(session.project.equations.find((e) => e.id === session.selected) ?? session.project.equations[0] ?? null);
  const n = $derived(equation ? session.numberOf(equation.id) : 0);
  const state = $derived(equation && session.states.get(equation.id));
  const formula = $derived(state && "formula" in state ? state.formula : null);
  const result = $derived(state?.kind === "enclosed" && !session.changing ? state.result : null);
  /** While the view or a value changes, the numbers would belong to a former picture. */
  const none = $derived(session.changing ? "\u2026" : "none");
  /** While the field is open, the notes stand below it. */
  const notes = $derived(session.editing === equation?.id ? [] : (formula?.warnings ?? []));
  const old = $derived(state?.kind === "problem" && equation ? session.lastReadable(equation.id) : null);
  const oldFormula = $derived.by(() => {
    const reading = old === null ? null : session.reading(old);
    return reading?.ok ? reading : null;
  });
  const depthNow = $derived(equation ? session.depthOf(equation) : LEAST_DEPTH);
  const depth = (value: number) => equation && session.adjust(equation.id, { depth: Math.min(MOST_DEPTH, Math.max(LEAST_DEPTH, Math.round(value))) }, `depth ${equation.id}`);
</script>

{#if equation}
  {#if headed}
    <div class="head">
      <i class="nb" data-curve={equation.colour}>{n}</i>
      <h2 class="grow">Equation {n}</h2>
      <Menu label="More for equation {n}" items={equationMenu(session, equation, !matchMedia("(pointer: coarse)").matches)} />
    </div>
  {/if}
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div class="scroll" tabindex="0" role="group" aria-label="Properties of equation {n}">
    <section class="sec">
      <Statement {session} />
      {#each notes as note, i (i)}
        <p class="note s"><Icon name="info" size={18} /><span>{note.message}</span></p>
      {/each}
      {#if formula && state?.kind !== "hidden"}
        <details open>
          <summary><Icon name="right" />What does this rest on?</summary>
          <ul class="basis">
            {#each basis(formula, equation.method) as line (line)}<li>{line}</li>{/each}
          </ul>
        </details>
      {/if}
    </section>
    {#if state?.kind === "problem"}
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
      <Typing />
    {:else}
      <section class="sec">
        <h2>Result in this view</h2>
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
        <h2>Computation</h2>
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
            <span class="step"><IconButton icon="remove" label="Less depth" disabled={depthNow <= LEAST_DEPTH} onclick={() => depth(depthNow - 1)} /></span>
            <span class="grow centre"><NumberField label="Depth, {LEAST_DEPTH} to {MOST_DEPTH}" value={depthNow} onchange={depth} /></span>
            <span class="step"><IconButton icon="add" label="More depth" disabled={depthNow >= MOST_DEPTH} onclick={() => depth(depthNow + 1)} /></span>
          </div>
          <span></span>
          <label class="check">
            <input type="checkbox" checked={equation.depth === null} onchange={(e) => session.adjust(equation.id, { depth: e.currentTarget.checked ? null : depthNow })} />As fine as the screen
          </label>
        </div>
      </section>
      <section class="sec">
        <h2>Appearance</h2>
        <div class="set">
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
          <label class="name" for="line">Line</label>
          <select
            id="line"
            class="field"
            value={String(equation.width)}
            onchange={(e) => session.adjust(equation.id, { width: e.currentTarget.value === "null" ? null : Number(e.currentTarget.value) })}
          >
            <option value="null">As in the settings, {settings.choices.curveWidth} px</option>
            {#each lineWidths as w (w)}<option value={String(w)}>{w} px</option>{/each}
          </select>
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
  <div class="foot">
    <button type="button" class="btn" onclick={() => (session.dialog = "export")}><Icon name="export" />Export figure</button>
    <button type="button" class="btn" disabled={!formula} onclick={() => session.copyLatex(equation.id)}><Icon name="copy" />Copy as LaTeX</button>
  </div>
{:else}
  <div class="head"><h2>No equation</h2></div>
  <div class="scroll"><Typing /></div>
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
  .step :global(.btn) {
    border-color: var(--edge);
    background: var(--raised);
  }
  .step :global(.btn:disabled) {
    border: 1px dashed var(--edge);
    background: none;
    opacity: 1;
  }
  .centre :global(input) {
    text-align: center;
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
  .swatches {
    display: flex;
    flex-wrap: wrap;
    gap: 2px;
  }
  .swatches button {
    display: grid;
    place-items: center;
    width: max(1.75rem, calc(var(--ctl) - 0.25rem));
    height: max(1.75rem, calc(var(--ctl) - 0.25rem));
    border: 2px solid transparent;
    border-radius: var(--r);
    background: none;
    padding: 0;
    cursor: pointer;
  }
  @media (hover: hover) {
    .swatches button:hover {
      border-color: var(--edge);
    }
  }
  .swatches button[aria-pressed="true"] {
    border-color: var(--ink);
  }
  .swatches i {
    width: 1.125rem;
    height: 1.125rem;
    border-radius: 2px;
  }
</style>
