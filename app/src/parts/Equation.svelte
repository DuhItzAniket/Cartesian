<script lang="ts">
  import { tick, untrack } from "svelte";
  import type { Formula as Read } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath } from "../formula/text.ts";
  import { spoken } from "../claims.ts";
  import { claimOf } from "../line.ts";
  import type { Equation } from "../project/project.ts";
  import { shapeOf, shapeTitle } from "../project/space.ts";
  import type { Session } from "../session.svelte.ts";
  import EquationField from "./EquationField.svelte";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Menu from "./Menu.svelte";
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

  /** The word and its limits stand in the line once the row is selected. */
  const claim = $derived(claimOf(session, equation));

  /** What the letters say about the picture to which the equation belongs. */
  const other = $derived.by(() => {
    if (!formula || !quiet) return null;
    const inSpace = equation.place === "space";
    const has = (letter: string) => new RegExp(`(^|[^\\p{L}_])${letter}($|[^\\p{L}\\p{N}_])`, "u").test(formula.text);
    if (inSpace && formula.parameters.includes("w")) {
      const found = shapeOf(formula.text);
      if (found) return { text: `With w this is the ${shapeTitle(found).toLowerCase()}.`, button: "Draw the shape", take: () => session.makeShape(id, found) };
    }
    if (inSpace && !has("z")) return { text: "Without z this is a wall that stands on its curve, the same at every height.", button: "Draw the curve in the plane", take: () => send("plane") };
    // A section that was opened in the plane has its surface in space already.
    const there = session.project.equations.some((e) => e.place === "space" && e.text === equation.text);
    if (!inSpace && !there && formula.parameters.includes("z")) return { text: "In the plane, z is a letter with a slider. In space it is the third coordinate.", button: "Draw the surface in space", take: () => send("space") };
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

  /** A formula wider than its place takes several lines, and on phones the whole width. */
  let long = $state(false);
  /** Not everything is seen: a part is wider than the line, or there are more than three lines. The end fades out. */
  let cut = $state(false);
  /** Size of the letters, so that a part that is a little too wide fits. */
  let shrink = $state(1);
  const LEAST = 0.8;
  /** Width of the row that the number, the sign and the buttons take beside the formula. */
  let taken = 0;
  function measured(node: HTMLElement) {
    const look = () => {
      const parts = [...(node.firstElementChild?.children ?? [])];
      const widths = parts.map((e) => e.getBoundingClientRect().width / shrink);
      const natural = widths.reduce((sum, w) => sum + w, 0);
      // Compared with the place beside the other parts, also while it has the whole width, so that the answer does not alternate.
      const phone = document.documentElement.dataset.layout === "phone";
      if (!long || !phone) taken = row!.clientWidth - node.clientWidth;
      long = natural > row!.clientWidth - taken + 1;
      const fits = node.clientWidth / Math.max(1, ...widths);
      shrink = Math.max(LEAST, Math.min(1, Math.floor(fits * 50) / 50));
      cut = fits < LEAST || node.scrollHeight > node.clientHeight + 4;
    };
    const observer = new ResizeObserver(look);
    observer.observe(node);
    if (node.firstElementChild) observer.observe(node.firstElementChild);
    return () => observer.disconnect();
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
  class={["eq", { sel: selected, bad: problem !== null, open, stretched: long && !open }]}
  aria-current={selected}
  onfocusin={() => !session.inSpace && session.select(id)}
  onpointerdown={() => session.select(id)}
  onfocusout={out}
  onkeydown={key}
>
  <i class={["nb", { off: !equation.shown }]} data-curve={equation.colour}>{number}</i>
  {#if open}
    <div class="entry">
      <EquationField {session} {equation} {number} {problem} {keys} />
    </div>
  {:else if shape}
    <button type="button" class="formula shape" aria-label="Shape {number}: {shapeTitle(shape)}" onclick={() => session.select(id)}>{shapeTitle(shape)}</button>
  {:else}
    <button
      type="button"
      class="formula"
      title="Edit equation {number}"
      aria-label="Edit equation {number}: {session.lineOf(equation)}"
      onclick={() => (session.editing = id)}
    >
      <!-- A line of its own: some web views centre the content of a button that is too wide for it. -->
      <span class={["line", { cut }]} style:--shrink={shrink} {@attach measured}>
        <span>{#if formula && hasMath()}<Formula tree={formula.tree} broken />{:else}{formula?.text ?? equation.text}{/if}</span>
      </span>
    </button>
  {/if}
  {#if !open}
    <div class="acts">
      {@render evidence()}
      <IconButton
        icon={equation.shown ? "show" : "hide"}
        label={`${equation.shown ? "Hide" : "Show"} ${what} ${number}`}
        onclick={() => session.adjust(id, { shown: !equation.shown })}
      />
      <Menu label="More for {shape ? "shape" : "equation"} {number}" items={equationMenu(session, equation, !matchMedia("(pointer: coarse)").matches)} />
    </div>
  {/if}

  {#if problem && problem.kind !== "empty"}
    <div class="msg wrong" id="problem-{id}" role="alert">
      <Icon name="warning" />
      <b>{problem.message}</b>
      <!-- Above the keys there is room for the reason and the proposals. The advice is still read out. -->
      <p class={["s", { "hidden-text": keys }]}>{problem.advice}{#if problem.proposals.length > 1 && problem.opening !== null}{" "}Which equation is meant?{/if}</p>
      {#each problem.proposals as p (p.text)}
        <button type="button" class="btn fix" onclick={() => take(p.text)}>
          <span class="math">{#if hasMath()}<Formula tree={p.tree} />{:else}{p.text}{/if}</span>
          <span class="m s">{p.note}</span>
        </button>
      {/each}
    </div>
  {:else if open && formula}
    <div class="meta">
      <p class="read">
        <span class="s m">Read as</span>
        <span class="math" data-test="read-as" {@attach fade}>
          <span>{#if hasMath()}<Formula tree={formula.tree} dots />{:else}{formula.text}{/if}</span>
        </span>
        <span class="grow"></span>
        {@render evidence()}
      </p>
      {#each warnings as w, i (i)}
        <p class="note s"><Icon name="info" size={18} /><span>{w.message}</span></p>
      {/each}
      {@render elsewhere()}
    </div>
  {:else if !open}
    <div class="meta">
      {#if warnings.length > 0}
        <span class="noted s" title={warnings.map((w) => w.message).join(" ")} data-test="noted"><Icon name="info" size={18} /><span>Note</span></span>
      {/if}
      {#if !shape}<p class="typed s q">Typed: {equation.text}</p>{/if}
    </div>
    {#if other && (selected || equation.place === "plane")}<div class="meta elsewhere">{@render elsewhere()}</div>{/if}
  {/if}
</li>

{#snippet evidence()}
  <span class="evidence" data-test="evidence">
    {#if claim?.sign}<Sign kind={claim.sign} name={claim.word === "" ? (session.inSpace ? "Computing" : "Plotting") : spoken("", claim)} title={claim.sentences[0] ?? claim.rest[0]} />{/if}
  </span>
{/snippet}

{#snippet elsewhere()}
  {#if other}
    <div class="other" data-test="other-picture">
      <p class="note s"><Icon name="info" size={18} /><span>{other.text}</span></p>
      <button type="button" class="btn" onclick={other.take}>{other.button}</button>
    </div>
  {/if}
{/snippet}

<style>
  .eq {
    display: grid;
    grid-template-columns: 1.25rem minmax(0, 1fr) auto;
    align-items: center;
    gap: 0 12px;
    padding: calc(8px * var(--gap)) 8px calc(10px * var(--gap)) 16px;
    border-bottom: 1px solid var(--line);
  }
  .sel {
    background: var(--raised);
    box-shadow: inset 3px 0 var(--ink);
  }
  .bad {
    background: var(--raised);
    box-shadow: inset 3px 0 var(--bad);
  }
  .off {
    opacity: 0.45;
  }
  .open {
    padding: 12px 14px 12px 16px;
  }
  .entry {
    grid-column: 2 / -1;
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
    max-height: 6.2em;
    padding: 3px 0;
    overflow: hidden;
    overflow-wrap: anywhere;
  }
  .line > span,
  .math > span {
    display: inline-block;
  }
  .noted {
    display: flex;
    align-items: center;
    gap: 4px;
    color: var(--ink2);
  }
  .line :global(math) {
    font-size: calc(1.22em * var(--shrink));
  }
  .line.cut {
    mask-image: linear-gradient(to left, transparent, currentColor 1.5rem);
  }
  .acts {
    display: flex;
    align-items: center;
  }
  /* The place stays while nothing is stated. */
  .evidence {
    display: inline-flex;
    justify-content: center;
    flex: none;
    width: 1.75rem;
    align-self: center;
  }
  .meta {
    grid-column: 2 / -1;
    display: grid;
    gap: 2px;
    min-width: 0;
  }
  .open .meta {
    gap: 5px;
    padding-top: 6px;
  }
  .typed {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
    overflow-wrap: anywhere;
  }
  .read {
    display: flex;
    align-items: baseline;
    gap: 10px;
    white-space: nowrap;
    min-width: 0;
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
    color: var(--ink2);
    line-height: 1.35;
  }
  .shape {
    cursor: pointer;
    line-height: 1.3;
  }
  .other {
    display: grid;
    gap: 6px;
    margin-top: 6px;
    justify-items: start;
  }
  .other .btn {
    white-space: normal;
  }
  .meta.elsewhere {
    grid-column: 2 / -1;
    padding-right: 8px;
  }
  .msg {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: 1.25rem minmax(0, 1fr);
    gap: 3px 12px;
    padding-top: 10px;
  }
  .msg b {
    line-height: 1.3;
  }
  .msg p {
    grid-column: 2;
    color: var(--ink2);
    margin-bottom: 7px;
    line-height: 1.35;
  }
  .fix {
    grid-column: 2;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 0 8px;
    min-height: 44px;
    padding: 2px 8px;
  }
  .fix .math {
    max-width: 100%;
  }
  /* Tablet: the formula takes the whole width, the buttons stand below it. */
  :global([data-layout="tablet"]) .eq:not(.open) .formula {
    grid-column: 2 / -1;
  }
  :global([data-layout="tablet"]) .eq:not(.open) .meta:not(.elsewhere) {
    grid-column: 2;
    grid-row: 2;
  }
  :global([data-layout="tablet"]) .eq:not(.open) .acts {
    grid-column: 3;
    grid-row: 2;
  }
  :global([data-layout="tablet"]) .typed {
    display: none;
  }
  .fix :global(math) {
    font-size: 1.1em;
  }
  :global([data-layout="tablet"]) .fix :global(math) {
    font-size: 1em;
  }
  :global([data-layout="tablet"]) .fix .s {
    font-size: 0.8125rem;
  }
  .fix + .fix {
    margin-top: 3px;
  }
  :global([data-layout="phone"]) .eq:not(.open) {
    grid-template-columns: 1.25rem minmax(0, 1fr) auto auto;
    gap: 0 8px;
    padding: 4px 4px 4px 16px;
    min-height: 52px;
  }
  :global([data-layout="phone"]) .eq:not(.open) .meta:not(.elsewhere) {
    grid-column: 3;
    grid-row: 1;
  }
  :global([data-layout="phone"]) .eq:not(.open) .elsewhere {
    margin: 0 8px 8px 0;
  }
  :global([data-layout="phone"]) .eq:not(.open) .acts {
    grid-column: 4;
  }
  :global([data-layout="phone"]) .eq.stretched:not(.open) .formula {
    grid-column: 2 / -1;
  }
  :global([data-layout="phone"]) .eq.stretched:not(.open) .meta:not(.elsewhere) {
    grid-row: 2;
    justify-self: end;
  }
  :global([data-layout="phone"]) .typed {
    display: none;
  }
</style>
