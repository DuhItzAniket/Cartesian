<script lang="ts">
  import { tick, untrack } from "svelte";
  import Algebra from "../algebra/Algebra.svelte";
  import type { Formula as Read } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath } from "../formula/text.ts";
  import { spoken } from "../claims.ts";
  import { claimOf } from "../line.ts";
  import type { Equation } from "../project/project.ts";
  import { shapeOf, shapeShort, shapeTitle } from "../project/space.ts";
  import type { Session } from "../session.svelte.ts";
  import EquationField from "./EquationField.svelte";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Menu from "./Menu.svelte";
  import ShapeControls from "./ShapeControls.svelte";
  import Sign from "./Sign.svelte";
  import { equationMenu } from "./equation-menu.ts";
  import { fade } from "./fade.ts";

  interface Props {
    session: Session;
    equation: Equation;
    /** The formula keys are open below, so the field does not call the keyboard of the system. */
    keys: boolean;
  }
  let { session, equation, keys }: Props = $props();
  const id = untrack(() => equation.id);

  let row = $state<HTMLElement>();
  const number = $derived(session.numberOf(id));
  const status = $derived(session.states.get(id) ?? { kind: "empty" as const });
  const selected = $derived(session.selected === id && !session.atSection);
  const quiet = $derived(session.typing !== id);
  const problem = $derived(status.kind === "problem" && quiet ? status.problem : null);
  const shape = $derived(equation.shape);
  const open = $derived(!shape && (session.editing === id || status.kind === "empty" || status.kind === "problem"));
  const what = $derived(equation.place === "space" ? (shape ? "shape" : "surface") : "curve");
  const formula = $derived("formula" in status ? (status.formula as Read) : null);
  const warnings = $derived(formula?.warnings ?? []);
  const noted = $derived(warnings.map((w) => w.message).join(" "));
  const hide = $derived(`${equation.shown ? "Hide" : "Show"} ${what} ${number}`);

  /** The word and its limits stand in the line once the row is selected. */
  const claim = $derived(claimOf(session, equation));

  /** What the letters say about the picture to which the equation belongs. */
  const other = $derived.by(() => {
    if (!formula || !quiet) return null;
    const inSpace = equation.place === "space";
    const has = (letter: string) => new RegExp(`(^|[^\\p{L}_])${letter}($|[^\\p{L}\\p{N}_])`, "u").test(formula.text);
    if (inSpace && formula.parameters.includes("w")) {
      const found = shapeOf(formula.text);
      if (found) return { text: `With w this is the ${shapeTitle(found).toLowerCase()}.`, button: "Draw the shape", icon: "cube" as const, take: () => session.makeShape(id, found) };
    }
    if (inSpace && !has("z")) return { text: "Without z this is a wall that stands on its curve, the same at every height.", button: "Draw the curve in the plane", icon: "graph" as const, take: () => send("plane") };
    // A section that was opened in the plane has its surface in space already.
    const there = session.project.equations.some((e) => e.place === "space" && e.text === equation.text);
    if (!inSpace && !there && formula.parameters.includes("z")) return { text: "In the plane, z is a letter with a slider. In space it is the third coordinate.", button: "Draw the surface in space", icon: "cube" as const, take: () => send("space") };
    return null;
  });

  /** The other picture is what the user asked for, so the keys act on it next. */
  function send(place: "plane" | "space") {
    session.send(id, place);
    void tick().then(() => document.querySelector<HTMLElement>("[role=application]")?.focus());
  }

  /** Leaves the field open while the focus moves to a proposal or a button of the same row. */
  function out() {
    // The button that opened the field disappears and the field gets the focus after that.
    setTimeout(() => {
      // If the window has lost the focus, the field stays open.
      if (session.editing === id && document.hasFocus() && !row?.contains(document.activeElement)) session.leave(id);
    });
  }

  function key(e: KeyboardEvent) {
    // In space the choice decides what is drawn, and the focus alone, on its way to the picture, must not change it.
    if (session.inSpace && e.key !== "Tab" && !e.key.startsWith("Shift")) session.select(id);
    if (!e.altKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault();
    session.move(id, e.key === "ArrowUp" ? -1 : 1);
  }

  /** Not everything is seen: a part is wider than the line, or there are more than three lines. The end fades out. */
  let cut = $state(false);
  const LEAST = 0.8;
  /**
   * Makes the letters a little smaller where a part is too wide, and lets the end fade if that is not enough. The box of a
   * formula ends with the line, whatever is in it, so only the width that could be scrolled says how much is needed.
   */
  function measured(node: HTMLElement) {
    // Neither another formula nor the font of the formulas needs to change the size of the line.
    void formula;
    const look = () => {
      const size = (share: number) => node.style.setProperty("--shrink", share.toFixed(2));
      size(1);
      let share = Math.floor((node.clientWidth / node.scrollWidth) * 50) / 50;
      for (; share < 1 && share >= LEAST; share -= 0.02) {
        size(share);
        if (node.scrollWidth <= node.clientWidth) break;
      }
      if (share < LEAST) size(LEAST);
      cut = node.scrollWidth > node.clientWidth || (node.firstElementChild as HTMLElement).offsetHeight > node.clientHeight;
    };
    const observer = new ResizeObserver(look);
    observer.observe(node);
    if (node.firstElementChild) observer.observe(node.firstElementChild);
    document.fonts.addEventListener("loadingdone", look);
    return () => {
      observer.disconnect();
      document.fonts.removeEventListener("loadingdone", look);
    };
  }

  function take(text: string) {
    session.type(id, text);
    session.endGroup();
    session.typing = null;
    session.editing = id;
    // The button disappears together with the error.
    void tick().then(() => row?.querySelector("input")?.focus());
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions, a11y_click_events_have_key_events -->
<li
  bind:this={row}
  class={["eq", { sel: selected, "on-raised": selected, bad: problem !== null, open }]}
  aria-current={selected}
  onfocusin={() => !session.inSpace && session.select(id)}
  onpointerdown={() => session.select(id)}
  onfocusout={out}
  onkeydown={key}
>
  <button type="button" class="no" aria-label={hide} title={hide} disabled={session.draft?.id === id} onclick={() => session.adjust(id, { shown: !equation.shown })}>
    <i class={["nb", { off: !equation.shown }]} data-curve={equation.colour}>{number}</i>
  </button>
  {#if open}
    <div class="entry">
      <EquationField {session} {equation} {number} {problem} {keys} />
      {#if problem && problem.kind !== "empty"}
        <div class="msg" id="problem-{id}" role="alert">
          <p class="bad">{problem.message}</p>
          <p class="hidden-text">{problem.advice}{#if problem.proposals.length > 1 && problem.opening !== null}{" "}Which equation is meant?{/if}</p>
          {#each problem.proposals as p (p.text)}
            <button type="button" class="btn fix" title={p.note} onclick={() => take(p.text)}>
              <span class="math">{#if hasMath()}<Formula tree={p.tree} />{:else}{p.text}{/if}</span>
              <span class="hidden-text">{p.note}</span>
            </button>
          {/each}
        </div>
      {:else if equation.text.trim() !== ""}
        <!-- Its place stays while the text cannot be read for a moment. -->
        <div class="read">
          {#if formula}
            <span class="hidden-text">Read as</span>
            <span class="math grow" data-test="read-as" {@attach fade}>
              <span>{#if hasMath()}<Formula tree={formula.tree} dots />{:else}{formula.text}{/if}</span>
            </span>
            {@render elsewhere()}
            {@render evidence()}
          {/if}
        </div>
        {#each quiet ? warnings : [] as w, i (i)}
          <p class="note s"><Icon name="info" size={18} /><span>{w.message}</span></p>
        {/each}
      {/if}
    </div>
  {:else}
    {#if shape}
      <button type="button" class="formula shape" aria-label="Shape {number}: {shapeTitle(shape)}, {shapeShort(shape)}" title={shapeTitle(shape)} onclick={() => session.select(id)}>{shapeShort(shape)}</button>
    {:else}
      <button type="button" class="formula" aria-label="Edit equation {number}: {session.lineOf(equation)}" onclick={() => (session.editing = id)}>
        <!-- A line of its own: some web views centre the content of a button that is too wide for it. -->
        <span class={["line", { cut }]} title={equation.text} {@attach measured}>
          <span>{#if formula && hasMath()}<Formula tree={formula.tree} broken />{:else}{formula?.text ?? equation.text}{/if}</span>
        </span>
      </button>
    {/if}
    <div class="acts">
      {#if selected}{@render elsewhere()}{/if}
      {#if warnings.length > 0}
        <span class="noted" role="img" aria-label="Note: {noted}" title={noted} data-test="noted"><Icon name="info" size={18} /></span>
      {/if}
      {@render evidence()}
      <Menu label="More for {shape ? "shape" : "equation"} {number}" items={equationMenu(session, equation, !matchMedia("(pointer: coarse)").matches)} />
    </div>
    {#if shape && session.shapeShown?.id === id}<div class="block"><ShapeControls {session} /></div>{/if}
  {/if}
  {#if session.algebra.shownFor(equation)}<Algebra {session} {equation} {number} />{/if}
</li>

{#snippet evidence()}
  <span class="evidence" data-test="evidence">
    {#if claim?.sign}<Sign kind={claim.sign} name={claim.word === "" ? (session.inSpace ? "Computing" : "Plotting") : spoken("", claim)} title={claim.sentences[0] ?? claim.rest[0]} />{/if}
  </span>
{/snippet}

{#snippet elsewhere()}
  {#if other}<span data-test="other-picture"><IconButton icon={other.icon} label={other.button} hint="{other.button}. {other.text}" onclick={other.take} /></span>{/if}
{/snippet}

<style>
  .eq {
    display: grid;
    grid-template-columns: 1.375rem minmax(0, 1fr) auto;
    align-items: center;
    gap: 0 12px;
    min-height: calc(36px + 1rem * var(--gap));
    padding: calc(8px * var(--gap)) 8px calc(8px * var(--gap)) 16px;
  }
  .sel {
    background: var(--raised);
    box-shadow: inset 3px 0 var(--ink);
  }
  .eq.bad {
    background: var(--raised);
    box-shadow: inset 3px 0 var(--bad);
  }
  /* As large as every other control, and centred on the disc. */
  .no {
    display: grid;
    place-items: center;
    width: var(--ctl);
    height: var(--ctl);
    margin: 0 calc((1.375rem - var(--ctl)) / 2);
    padding: 0;
    border: 0;
    border-radius: var(--r);
    background: none;
    cursor: pointer;
  }
  .no:disabled {
    cursor: default;
  }
  @media (hover: hover) {
    .no:hover:not(:disabled) .nb {
      outline: 2px solid var(--edge);
      outline-offset: 1px;
    }
  }
  .open {
    align-items: start;
    padding: calc(10px * var(--gap)) 16px calc(10px * var(--gap)) 16px;
  }
  /* In the middle of the field, which has a border of 2 px. */
  .open > .no {
    margin-top: calc((max(38px, 2rem, var(--ctl) - 4px) + 4px - var(--ctl)) / 2);
  }
  .entry {
    grid-column: 2 / -1;
    min-width: 0;
  }
  .formula {
    min-width: 0;
    min-height: var(--ctl);
    border: 0;
    padding: 0;
    background: none;
    text-align: left;
    cursor: text;
  }
  .line {
    display: block;
    width: 100%;
    max-height: calc(5.8em + 6px);
    padding: 3px 0;
    line-height: 1.5;
    text-wrap: balance;
    overflow: hidden;
    overflow-wrap: anywhere;
  }
  .line > span,
  .math > span {
    display: inline-block;
  }
  .line :global(math) {
    font-size: calc(1.22em * var(--shrink, 1));
  }
  .line.cut {
    mask-image: linear-gradient(to left, transparent, currentColor 1.5rem);
  }
  .eq:has(> .no .off) .formula {
    color: var(--ink2);
  }
  .shape {
    cursor: pointer;
    font-size: 1.0625rem;
    line-height: 1.3;
  }
  .acts {
    display: flex;
    align-items: center;
    color: var(--ink2);
  }
  .sel .acts :global(.btn) {
    color: var(--ink);
  }
  /* The place stays while nothing is stated. */
  .evidence,
  .noted {
    display: inline-flex;
    justify-content: center;
    align-self: center;
    flex: none;
    width: 1.75rem;
  }
  .block {
    grid-column: 1 / -1;
    margin: calc(6px * var(--gap)) 8px 0 0;
  }
  .read {
    display: flex;
    align-items: center;
    min-height: 2.25rem;
    margin-top: 4px;
    white-space: nowrap;
  }
  .math {
    min-width: 0;
    overflow: auto hidden;
    scrollbar-width: thin;
    padding: 1px 0;
  }
  .note {
    display: grid;
    grid-template-columns: 18px minmax(0, 1fr);
    gap: 6px;
    margin-top: 4px;
    color: var(--ink2);
    line-height: 1.35;
  }
  .msg {
    display: grid;
    gap: 8px;
    padding-top: 8px;
  }
  p.bad {
    color: var(--bad);
    line-height: 1.3;
  }
  .fix {
    justify-content: flex-start;
    width: 100%;
    min-height: max(44px, 2.5rem);
    padding: 2px 10px;
  }
  .fix .math {
    max-width: 100%;
  }
  /* The controls of a shape are all in sight on a phone of the usual height. */
  :global([data-layout="phone"]) .eq:has(> .block) {
    padding-block: 2px 6px;
  }
  :global([data-layout="phone"]) .block {
    margin-top: 0;
  }
  @media (max-height: 699px) {
    :global([data-layout="phone"]) .eq:not(.open) {
      min-height: 44px;
      padding-block: 0;
    }
  }
</style>
