<script lang="ts">
  import { untrack } from "svelte";
  import type { SystemProblem } from "../engine/types.ts";
  import { LONGEST_FORMULA } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";
  import { piecesOf } from "./lines.ts";

  interface Props {
    session: Session;
    /** Line of the system; the number of lines stands for a new one at the end. */
    line: number;
    text: string;
    problem: SystemProblem | null;
    /** Place of the line in the whole text, to which the places of the error refer. */
    offset: number;
    keys: boolean;
    /** What Enter takes while nothing is typed. */
    example?: string;
  }
  let { session, line, text, problem, offset, keys, example = "" }: Props = $props();
  const sim = $derived(session.simulation);
  let input: HTMLInputElement;
  let scrolled = $state(0);

  // Opened by a press on the formula or as a new line.
  $effect(() => {
    if (sim.editing !== line || document.activeElement === input) return;
    input.focus();
    const end = untrack(() => input.value.length);
    input.setSelectionRange(end, end);
  });

  function key(e: KeyboardEvent): void {
    if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      if (text.trim() === "" && example) sim.type(line, example);
      else if (text.trim() === "") return;
      session.announce();
      sim.leave(line, line >= sim.lines.length - 1);
    } else if (e.key === "Escape") {
      e.stopPropagation();
      input.blur();
    }
  }
  /** Several lines at once, as from a paper or another program. */
  function paste(e: ClipboardEvent): void {
    const lines = (e.clipboardData?.getData("text") ?? "").split(/\r?\n/).map((l) => l.trim()).filter((l) => l !== "");
    if (lines.length < 2) return;
    e.preventDefault();
    const [from, to] = [input.selectionStart ?? text.length, input.selectionEnd ?? text.length];
    const first = text.slice(0, from) + lines[0];
    const last = lines.at(-1)! + text.slice(to);
    sim.setLines([...sim.lines.slice(0, line), first, ...lines.slice(1, -1), last, ...sim.lines.slice(line + 1)]);
    sim.editing = line + lines.length - 1;
  }
</script>

<div class={["typed", { wrong: problem !== null }]}>
  {#if problem}
    <div class="marks" aria-hidden="true">
      <span style:transform="translateX({-scrolled}px)">{#each piecesOf(text, problem, offset) as p, i (i)}{#if p.marked}<mark>{p.text}</mark>{:else}{p.text}{/if}{/each}</span>
    </div>
  {/if}
  <input
    bind:this={input}
    type="text"
    value={text}
    maxlength={LONGEST_FORMULA}
    aria-label="Formula {line + 1}"
    aria-invalid={problem !== null}
    aria-describedby={problem ? `system-problem-${line}` : undefined}
    placeholder={example.replace("''", "\u2033").replace("-", "\u2212")}
    autocapitalize="off"
    autocomplete="off"
    autocorrect="off"
    spellcheck="false"
    enterkeyhint="done"
    inputmode={keys ? "none" : "text"}
    onfocus={() => (sim.editing = line)}
    oninput={(e) => sim.type(line, e.currentTarget.value)}
    onpaste={paste}
    onscroll={(e) => (scrolled = e.currentTarget.scrollLeft)}
    onkeydown={key}
  />
</div>

<style>
  .typed {
    position: relative;
    border: 2px solid var(--ink);
    border-radius: var(--r);
    background: var(--paper);
  }
  .typed.wrong {
    border-color: var(--bad);
  }
  input,
  .marks {
    width: 100%;
    height: max(36px, calc(var(--ctl) - 4px));
    padding: 0 10px;
    border: 0;
    font: 400 1.0625rem/1.4 var(--text);
    font-variant-numeric: tabular-nums;
    background: none;
  }
  input {
    position: relative;
    display: block;
    outline: none;
  }
  input::placeholder {
    color: var(--ink3);
    font-family: var(--math);
    font-style: italic;
    opacity: 1;
  }
  .marks {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    overflow: hidden;
    white-space: pre;
    color: transparent;
    padding: 0;
    margin: 0 10px;
    width: auto;
  }
  mark {
    background: var(--bad-ground);
    color: transparent;
    box-shadow: 0 2px var(--bad);
  }
</style>
