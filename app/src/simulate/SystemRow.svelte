<script lang="ts">
  import type { SystemProblem } from "../engine/types.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import Icon from "../parts/Icon.svelte";
  import Menu, { type MenuItem } from "../parts/Menu.svelte";
  import type { Session } from "../session.svelte.ts";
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
    /** Of the first line of an empty system: what Enter takes while nothing is typed. */
    example: string;
  }
  let { session, line, row, problem, keys, example }: Props = $props();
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

  async function copyLatex(): Promise<void> {
    const text = (row.statements ?? []).map((s) => s.latex).join(", \\quad ");
    try {
      await navigator.clipboard.writeText(text);
      session.say({ text: `Copied: ${text}` });
    } catch {
      session.say({ text: "The system refused access to the clipboard.", wrong: true });
    }
  }
  const touch = matchMedia("(pointer: coarse)").matches;
  const items = $derived<MenuItem[]>([
    { label: "Copy as LaTeX", icon: "copy", disabled: !row.statements, action: () => void copyLatex() },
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
<li class={["eq", { open, first: example !== "" }]} bind:this={element} onfocusout={out} onkeydown={key}>
  {#if row.number !== null}<i class={["nb", { ring: colour === null }]} data-curve={colour}>{row.number}</i>{/if}
  {#if open}
    <div class="entry"><SystemField {session} {line} text={row.text} {problem} offset={row.offset} {keys} {example} /></div>
  {:else}
    <button type="button" class="formula" title="Edit" aria-label="Edit formula {line + 1}: {spoken}" onclick={() => (sim.editing = line)}>
      {#if row.statements && hasMath()}{#each row.statements as s (s.position)}<span class="statement"><Formula tree={s.tree} broken /></span>{/each}{:else}{spoken}{/if}
    </button>
    <div class="end">
      {#if starts.length > 0}<span class="starts">{#each starts as s (s.name)}<StartField {session} letter={s.letter!} tree={s.tree} />{/each}</span>{/if}
      <div class="acts">
        {#if notes.length > 0}<span class="note" title={notes.join(" ")} role="img" aria-label={notes.join(" ")}><Icon name="info" size={18} /></span>{/if}
        <Menu label="More for formula {line + 1}" {items} />
      </div>
    </div>
  {/if}
  {#if problem}
    <div class="msg" id="system-problem-{line}" role="alert">{problem.message}<span class="hidden-text">{" "}{problem.advice}</span></div>
  {/if}
</li>

<style>
  .eq {
    display: grid;
    grid-template-columns: 22px minmax(0, 1fr) auto;
    align-items: center;
    gap: 0 12px;
    padding: calc(6px * var(--gap)) 8px calc(6px * var(--gap)) 16px;
  }
  .open {
    background: var(--raised);
    box-shadow: inset 3px 0 var(--ink);
  }
  .open:has(.msg) {
    box-shadow: inset 3px 0 var(--bad);
  }
  .nb {
    grid-column: 1;
    grid-row: 1;
    width: 22px;
    height: 22px;
  }
  /* No curve has its colour, so it has none. */
  .ring {
    border: 1.5px solid var(--ink3);
    color: var(--ink2);
  }
  .entry,
  .msg,
  .starts {
    grid-column: 2 / -1;
    margin-right: 8px;
  }
  .entry {
    grid-row: 1;
  }
  .formula {
    grid-column: 2;
    grid-row: 1;
    min-width: 0;
    min-height: max(40px, var(--ctl));
    padding: 2px 0;
    border: 0;
    background: none;
    text-align: left;
    text-wrap: balance;
    overflow-wrap: anywhere;
    cursor: text;
  }
  .statement + .statement {
    margin-left: 1.25em;
  }
  .starts {
    display: flex;
    gap: 8px;
    padding: 2px 0 6px;
  }
  .end {
    display: contents;
  }
  .acts {
    grid-column: 3;
    grid-row: 1;
    display: flex;
    align-items: center;
  }
  .note {
    color: var(--ink2);
  }
  .msg {
    padding: 8px 0 4px;
    color: var(--bad);
  }
  /* Beside the formula if there is room, else below it. */
  :global([data-layout="phone"]) .eq:not(.open) {
    display: flex;
    flex-wrap: wrap;
  }
  :global([data-layout="phone"]) .eq:not(.open):not(:has(.nb)) {
    padding-left: 50px;
  }
  :global([data-layout="phone"]) .formula {
    flex: 1 1 auto;
    max-width: calc(100% - 34px);
  }
  :global([data-layout="phone"]) .end {
    flex: 1 0 auto;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 4px;
    max-width: 100%;
  }
  :global([data-layout="phone"]) .starts {
    margin: 0;
    padding: 2px 0;
  }
  .eq.first {
    display: block;
    padding: 12px 16px;
    background: none;
    box-shadow: none;
  }
  .first > .entry {
    margin: 0;
  }
</style>
