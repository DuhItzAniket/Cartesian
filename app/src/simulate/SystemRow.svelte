<script lang="ts">
  import type { SystemProblem } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import FormulaLine from "../parts/FormulaLine.svelte";
  import Icon from "../parts/Icon.svelte";
  import Menu, { type MenuItem } from "../parts/Menu.svelte";
  import { copied, type Session } from "../session.svelte.ts";
  import { colourOf } from "./columns.ts";
  import type { Row } from "./lines.ts";
  import StartField from "./StartField.svelte";
  import SystemField from "./SystemField.svelte";

  interface Props {
    session: Session;
    line: number;
    row: Row;
    problem: SystemProblem | null;
    keys: boolean;
    /** Nothing is in the system: this line proposes one. */
    empty: boolean;
  }
  let { session, line, row, problem, keys, empty }: Props = $props();
  const sim = $derived(session.simulation);
  const open = $derived(sim.editing === line || problem !== null || row.text.trim() === "");
  const spoken = $derived(row.statements?.map((s) => lineOf(s.tree)).join("; ") ?? row.text);
  const notes = $derived((row.statements ?? []).flatMap((s) => s.warnings.map((w) => w.message)));

  /** Start values that no line gives belong to the equation of their unknown. */
  const starts = $derived.by(() => {
    const own = new Set((row.statements ?? []).filter((s) => s.role === "derivative").map((s) => s.name));
    return (sim.known?.states ?? []).filter((s) => own.has(s.of) && s.letter !== null);
  });
  /** A colour means a curve: over the time every value has its own. */
  const colour = $derived.by(() => {
    const { axes, known } = sim;
    if (!axes || axes.across.kind !== "time") return null;
    const names = new Set(row.statements?.flatMap((s) => (s.role === "derivative" ? (known?.states ?? []).filter((v) => v.of === s.name).map((v) => v.name) : [])));
    const shown = axes.upwards.find((c) => names.has(c.name));
    return shown ? colourOf(shown) : null;
  });

  const touch = matchMedia("(pointer: coarse)").matches;
  const items = $derived<MenuItem[]>([
    { label: "Copy as LaTeX", disabled: !row.statements, action: async () => session.say(await copied((row.statements ?? []).map((s) => s.latex).join(", \\quad "))) },
    { label: "Move up", note: touch ? undefined : "Alt \u2191", apart: true, disabled: line === 0, action: () => sim.move(line, -1) },
    { label: "Move down", note: touch ? undefined : "Alt \u2193", disabled: line >= sim.lines.length - 1, action: () => sim.move(line, 1) },
    { label: "Delete", icon: "close", apart: true, action: () => remove() },
  ]);
  function remove(): void {
    const before = session.project;
    sim.setLines(sim.lines.filter((_, i) => i !== line));
    session.say({ text: `Deleted: ${spoken}`, undoTo: before });
  }

  let element: HTMLElement;
  function out(): void {
    // If the window has lost the focus, the field stays open.
    setTimeout(() => {
      if (sim.editing === line && document.hasFocus() && !element?.contains(document.activeElement)) sim.leave(line);
    });
  }
  function key(e: KeyboardEvent): void {
    if (!e.altKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault();
    sim.move(line, e.key === "ArrowUp" ? -1 : 1);
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<li class={["eq", { open, sel: open && !empty, bad: problem !== null, empty }]} bind:this={element} onfocusout={out} onkeydown={key}>
  {#if !empty}<span class="no">{#if row.number !== null}<i class={["nb", { ring: colour === null }]} data-curve={colour}>{row.number}</i>{/if}</span>{/if}
  {#if open}
    <div class="entry">
      <SystemField {session} {line} text={row.text} {problem} offset={row.offset} {keys} proposes={empty} />
      {#if problem}
        <p class="msg" id="system-problem-{line}" role="alert">{problem.message}<span class="hidden-text">{" "}{problem.advice}</span></p>
      {/if}
    </div>
  {:else}
    <button type="button" class="formula" aria-label="Edit formula {line + 1}: {spoken}" onclick={() => (sim.editing = line)}>
      <FormulaLine of={row} title={row.text}>{#if row.statements && hasMath()}{#each row.statements as s (s.position)}<span class="statement"><Formula tree={s.tree} broken /></span>{/each}{:else}{spoken}{/if}</FormulaLine>
    </button>
    <div class="end">
      {#if starts.length > 0}<span class="starts">{#each starts as s (s.name)}<StartField {session} letter={s.letter!} tree={s.tree} />{/each}</span>{/if}
      <div class="acts">
        {#if notes.length > 0}<span class="noted" title={notes.join(" ")} role="img" aria-label="Note: {notes.join(" ")}"><Icon name="info" size={18} /></span>{/if}
        <Menu label="More for formula {line + 1}" {items} />
      </div>
    </div>
  {/if}
</li>

<style>
  /* The rhythm of the equations of the plane: number, formula, signs. */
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
  .bad {
    box-shadow: inset 3px 0 var(--bad);
  }
  .open {
    align-items: start;
    padding: calc(10px * var(--gap)) 16px;
  }
  .no {
    display: grid;
    place-items: center;
    width: 1.375rem;
    height: var(--ctl);
  }
  /* In the middle of the field, which has a border of 2 px. */
  .open > .no {
    margin-top: calc((max(38px, 2rem, var(--ctl) - 4px) + 4px - var(--ctl)) / 2);
  }
  /* No curve has its colour, so it has none. */
  .ring {
    box-shadow: inset 0 0 0 1.5px var(--ink3);
    color: var(--ink2);
  }
  .entry {
    grid-column: 2 / -1;
    min-width: 0;
  }
  .empty > .entry {
    grid-column: 1 / -1;
  }
  .formula {
    grid-column: 2;
    grid-row: 1;
    min-width: 0;
    min-height: var(--ctl);
    padding: 0;
    border: 0;
    background: none;
    text-align: left;
    cursor: text;
  }
  .statement + .statement {
    margin-left: 1.25em;
  }
  .starts {
    grid-column: 2 / -1;
    display: flex;
    gap: 8px;
    margin: 4px 8px 2px 0;
  }
  .end {
    display: contents;
  }
  .acts {
    grid-column: 3;
    grid-row: 1;
    display: flex;
    align-items: center;
    color: var(--ink2);
  }
  .noted {
    display: inline-flex;
    justify-content: center;
    width: 1.75rem;
  }
  .msg {
    padding-top: 8px;
    color: var(--bad);
    line-height: 1.3;
  }
  /* On phones the start values stand beside the formula if there is room, and else below it. */
  :global([data-layout="phone"]) .eq:not(.open) {
    display: flex;
    flex-wrap: wrap;
  }
  :global([data-layout="phone"]) .formula {
    flex: 1000 1 auto;
    max-width: calc(100% - 1.375rem - 12px);
  }
  :global([data-layout="phone"]) .end {
    flex: 1 0 auto;
    display: flex;
    align-items: center;
    gap: 4px;
    max-width: 100%;
  }
  /* Only in a line of its own is there room that this takes, and then the fields begin where the formula begins. */
  :global([data-layout="phone"]) .end::before {
    content: "";
    flex: 1 1 0;
    max-width: calc(1.375rem + 8px);
  }
  :global([data-layout="phone"]) .starts {
    margin: 0;
  }
  :global([data-layout="phone"]) .acts {
    margin-left: auto;
  }
  @media (max-height: 699px) {
    :global([data-layout="phone"]) .eq:not(.open) {
      min-height: 44px;
      padding-block: 0;
    }
  }
  @media (forced-colors: active) {
    .ring {
      border: 1.5px solid;
    }
  }
</style>
