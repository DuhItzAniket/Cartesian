<script lang="ts">
  import { onMount, untrack } from "svelte";
  import type { PlotResult, SignTest } from "../engine/types.ts";
  import { examples, projectOf } from "../examples.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import type { Camera } from "../plot/view.ts";
  import { count } from "../plot/words.ts";
  import { newProject } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";
  import { fade } from "./fade.ts";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Picture from "./Picture.svelte";
  import Segments from "./Segments.svelte";
  import SpacePicture from "./SpacePicture.svelte";

  interface Props {
    session: Session;
    layout: string;
    /** The formula keys are open below, so the field does not call the keyboard of the system. */
    keys: boolean;
    onfield: (open: boolean) => void;
  }
  let { session, layout, keys, onfield }: Props = $props();
  const small = $derived(layout === "phone" || layout === "flat");
  const equation = examples[0].equations[0];
  const CELLS = 1024;

  let which = $state<"both" | "enclosed" | "sign">("both");
  let room = $state(0);
  let high = $state(0);
  let enclosed = $state.raw<PlotResult | null>(null);
  let test = $state.raw<SignTest | null>(null);
  let failure = $state("");
  let pictures = $state.raw<ReadonlyMap<number, PlotResult>>(new Map());
  let field: HTMLInputElement;
  /** Until the field has been used, a tap or a click selects its text, so that typing replaces it. */
  let untouched = true;

  const shownPictures = $derived(which === "both" ? 2 : 1);
  /** Side of the squares: as large as the window allows. */
  const side = $derived(Math.floor(Math.max(120, Math.min((room - (shownPictures - 1) * (small ? 12 : 32)) / shownPictures, small ? 320 : high, 560))));
  const size = $derived({ width: side, height: side });
  let reach = $state(4.5);
  const camera = $derived<Camera>({ x: 0, y: 0, unitsPerPixel: (2 * reach) / side });

  $effect(() => {
    const view = { xMin: -reach, xMax: reach, yMin: -reach, yMax: reach };
    const controller = new AbortController();
    const { signal } = controller;
    const fail = (e: unknown) => signal.aborted || (failure = e instanceof Error ? e.message : String(e));
    session.engine.plot({ equation, view, depth: 10, tiles: true }, signal).then((r) => (enclosed = r), fail);
    session.engine.signTest({ equation, view, depth: 10 }, CELLS, signal).then((r) => (test = r), fail);
    return () => controller.abort();
  });

  // Once, although reading a formula looks at the readings that are there.
  onMount(() => {
    examples.forEach((e, i) => {
      if (e.space) return;
      const view = { xMin: -e.reach, xMax: e.reach, yMin: -e.reach, yMax: e.reach };
      const request = { equation: e.equations[0], parameters: e.parameters, view, depth: 8, tiles: true };
      session.engine.plot(request).then((r) => (pictures = new Map([...pictures, [i, r]])), () => {});
      e.equations.forEach((text) => void session.read(text));
    });
  });

  $effect(() => {
    // A keyboard is there: the equation is ready to be replaced. On a phone the keyboard would cover the page.
    if (untrack(() => !small) && !matchMedia("(pointer: coarse)").matches) field.select();
  });

  const formula = $derived.by(() => {
    const reading = session.reading(equation);
    return reading?.ok ? reading : null;
  });
  const read = (text: string) => {
    const reading = session.reading(text);
    return reading?.ok ? reading.tree : null;
  };

  const list = $derived(examples.map((example, i) => ({ example, tree: example.space ? null : read(example.equations[0]), result: pictures.get(i) })));

  /** The first change of the text leads into the graph with the text as it is. */
  function typed(text: string) {
    session.begin(newProject());
    session.openDraft();
    const id = session.draft!.id;
    if (text.trim() !== "") session.type(id, text);
  }
  const zoomBy = (f: number) => (reach = Math.min(100, Math.max(1, reach / f)));
</script>

<main class="start">
  <aside class="side" aria-label="Start">
    <div class="head"><h2>Equations</h2></div>
    <div class="input">
      <input
        bind:this={field}
        type="text"
        aria-label="Equation"
        value={equation}
        autocapitalize="off"
        autocomplete="off"
        autocorrect="off"
        spellcheck="false"
        enterkeyhint="done"
        inputmode={keys ? "none" : "text"}
        aria-describedby="replace"
        onfocus={(e) => {
          onfield(true);
          if (untouched) e.currentTarget.select();
        }}
        onblur={() => onfield(false)}
        onmousedown={(e) => {
          // A click into a selected text would put the caret into it.
          if (untouched && document.activeElement === e.currentTarget) e.preventDefault();
        }}
        onclick={(e) => {
          if (untouched) e.currentTarget.select();
          untouched = false;
        }}
        oninput={(e) => typed(e.currentTarget.value)}
        onkeydown={(e) => e.key === "Enter" && session.begin(projectOf(examples[0]))}
      />
      <p class="read"><span class="s m">Read as</span>{#if formula}{#if hasMath()}<Formula tree={formula.tree} />{:else}{formula.text}{/if}{/if}</p>
      <p class="hint s m" id="replace">Type to replace it, for example y = sin(x) or z = x*y</p>
    </div>
    <div class="scroll examples">
      <h2 id="examples">Examples</h2>
      <ul aria-labelledby="examples">
        {#each list as { example, tree, result }, i (example.title)}
          <li>
            <button type="button" class={{ on: i === 0 }} onclick={() => session.begin(projectOf(example))}>
              <span class="small">
                {#if example.space}<SpacePicture {session} {example} side={56} />
                {:else if result}
                  <Picture
                    label=""
                    size={{ width: 56, height: 56 }}
                    camera={{ x: 0, y: 0, unitsPerPixel: (2 * example.reach) / 56 }}
                    curves={[{ number: 1, colour: 1, width: 1.2, result, stale: false }]}
                    tiles={result}
                  />
                {/if}
              </span>
              <span class="words">
                <span class="formula" {@attach fade}>{#if tree && hasMath()}<Formula {tree} />{:else}{example.space ? example.title : tree ? lineOf(tree) : example.equations[0]}{/if}</span>
                <span class="s m">{example.note}</span>
              </span>
            </button>
          </li>
        {/each}
      </ul>
    </div>
    <div class="foot">
      <button type="button" class="btn" onclick={() => void session.open()}><Icon name="folder" />Open file</button>
      <p class="s m">Everything is computed on this device. No account, no network.</p>
    </div>
  </aside>
  <section class="compare" aria-label="Comparison">
    {#if !small}
      <div class="tools">
        <Segments label="Pictures" options={[["both", "Both"], ["enclosed", "Enclosed"], ["sign", "Sign test"]]} value={which} onchange={(v) => (which = v)} />
        <span class="grow"></span>
        <IconButton icon="zoomin" label="Zoom in" onclick={() => zoomBy(1.5)} />
        <IconButton icon="zoomout" label="Zoom out" onclick={() => zoomBy(1 / 1.5)} />
        <IconButton icon="fit" label="Whole curve" onclick={() => (reach = 4.5)} />
      </div>
    {/if}
    <div class="space">
      <div class="inner" bind:clientWidth={room}>
        <h1>One equation, two ways to draw it</h1>
        <div class="pair">
          {#if which !== "sign"}
            <figure style:width="{side}px">
              <figcaption class="enclosed"><Icon name="enclosed" size={24} /><b>Enclosed</b></figcaption>
              <div class="picture">
                <Picture
                  label="Circle of radius 3, enclosed by tiles without a point of the curve"
                  {size}
                  {camera}
                  curves={enclosed ? [{ number: 1, colour: 1, width: small ? 2 : 2.5, result: enclosed, stale: false }] : []}
                  tiles={enclosed}
                />
              </div>
              <p class="m">The tinted tiles contain no point of the curve. The curve is what is left.</p>
            </figure>
          {/if}
          {#if which !== "enclosed"}
            <figure style:width="{side}px">
              <figcaption><Icon name="preview" size={24} /><b>Sign test only</b></figcaption>
              <div class="picture">
                <Picture label="The same view, {test?.changes.length ? 'with the cells in which the sign changes' : 'empty: the sign test finds nothing'}" {size} {camera} curves={[]} />
              </div>
              <p class="m" data-test="sign-test">
                {#if !test}Testing{:else if test.changes.length === 0}{count(test.points)} points tested: the sign never changes, so nothing is drawn.{:else}{count(test.points)} points tested: the sign changes in {count(test.changes.length / 2)} cells.{/if}
              </p>
            </figure>
          {/if}
        </div>
        {#if failure}<p class="wrong"><b>{failure}</b></p>{/if}
        <p class="why">
          The left side is a square: zero on the circle, positive everywhere else. A plotter that looks for a change of sign cannot find this curve.
        </p>
      </div>
      <div class="ruler" bind:clientHeight={high}></div>
    </div>
  </section>
</main>

<style>
  .start {
    display: grid;
    grid-template-columns: 20rem minmax(0, 1fr);
    min-height: 0;
  }
  .side {
    border-right: 1px solid var(--line);
  }
  .input input {
    display: block;
    width: calc(100% - 28px);
    height: 3rem;
    margin: 12px 14px 0;
    padding: 0 10px;
    border: 2px solid var(--ink);
    border-radius: var(--r);
    background: var(--paper);
    font-size: 1.0625rem;
    outline: none;
  }
  .read {
    display: flex;
    align-items: baseline;
    gap: 10px;
    min-height: 2.6rem;
    padding: 6px 16px 0;
    white-space: nowrap;
    overflow: auto hidden;
  }
  .hint {
    padding: 4px 16px 12px;
    border-bottom: 1px solid var(--line);
  }
  .examples h2 {
    padding: 12px 16px 6px;
  }
  .examples button {
    display: grid;
    grid-template-columns: 56px minmax(0, 1fr);
    gap: 14px;
    align-items: center;
    width: 100%;
    min-height: 4.375rem;
    padding: 7px 14px;
    border: 0;
    background: none;
    text-align: left;
    cursor: pointer;
  }
  @media (hover: hover) {
    .examples button:hover {
      background: var(--sunk);
    }
  }
  .examples .on {
    background: var(--raised);
    box-shadow: inset 3px 0 var(--ink);
  }
  .examples button:focus-visible {
    outline-offset: -2px;
  }
  .small {
    width: 56px;
    height: 56px;
    outline: 1px solid var(--line);
    background: var(--paper);
  }
  .words {
    display: grid;
    gap: 1px;
    min-width: 0;
  }
  .formula {
    overflow: hidden;
    white-space: nowrap;
  }
  .formula :global(math) {
    font-size: 1.06em;
  }
  .compare {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    background: var(--paper);
  }
  .tools {
    display: flex;
    align-items: center;
    flex: none;
    gap: 2px;
    min-height: 2.75rem;
    padding: 0 8px;
    background: var(--panel);
    border-bottom: 1px solid var(--line);
  }
  .space {
    position: relative;
    flex: 1;
    min-height: 0;
    display: grid;
    align-content: safe center;
    overflow: auto;
    padding: 16px 32px;
  }
  /* Height that is left for the squares after the words around them. */
  .ruler {
    position: absolute;
    inset: 0 auto 13.5rem 0;
    width: 0;
    visibility: hidden;
  }
  .inner {
    max-width: 72rem;
    width: 100%;
    margin: 0 auto;
  }
  h1 {
    font-size: 1.375rem;
    line-height: 1.75rem;
    margin-bottom: 1.1rem;
  }
  .pair {
    display: flex;
    gap: 32px;
  }
  figure {
    min-width: 0;
  }
  figcaption {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 10px;
    font-size: 1.0625rem;
  }
  .picture {
    outline: 1px solid var(--line);
  }
  figure p {
    margin-top: 10px;
    min-height: 2.8em;
  }
  .enclosed {
    color: var(--enclosed);
  }
  .why {
    margin-top: 14px;
    padding-top: 14px;
    border-top: 1px solid var(--line);
  }
  :global([data-layout="tablet"]) .start {
    grid-template-columns: 18rem minmax(0, 1fr);
  }
  /* A low window has no room for examples between the field and the foot: all of it scrolls. */
  :global([data-layout="flat"]) .side {
    overflow: auto;
  }
  :global([data-layout="flat"]) .examples {
    flex: none;
    overflow: visible;
  }
  :global([data-layout="flat"]) .start {
    grid-template-columns: minmax(16rem, 40%) minmax(0, 1fr);
  }
  :global([data-layout="tablet"]) .tools,
  :global([data-layout="upright"]) .tools {
    min-height: 3.25rem;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .start {
    display: block;
    overflow: auto;
    background: var(--panel);
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .side {
    display: contents;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .head {
    display: none;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .start {
    display: flex;
    flex-direction: column;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .start > .side > * {
    order: 3;
    flex: none;
    background: var(--panel);
    overflow: visible;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .start > .side > .input {
    order: 1;
    border-bottom: 1px solid var(--line);
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .compare {
    order: 2;
    flex: none;
    border-bottom: 1px solid var(--line);
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .hint {
    border: 0;
    padding-bottom: 8px;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .space {
    overflow: visible;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .ruler {
    height: 22rem;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) .space {
    padding: 10px 16px;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) h1 {
    display: none;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) .pair {
    gap: 12px;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) figcaption {
    font-size: 0.9375rem;
    gap: 6px;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) figure p,
  :global(:is([data-layout="phone"], [data-layout="flat"])) .why {
    font-size: 0.875rem;
    line-height: 1.32;
    min-height: 0;
    margin-top: 8px;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) .why {
    padding-top: 8px;
  }
</style>
