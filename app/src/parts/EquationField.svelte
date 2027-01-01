<script lang="ts">
  import { untrack } from "svelte";
  import type { Problem } from "../engine/types.ts";
  import { hasMath } from "../formula/text.ts";
  import { LONGEST_FORMULA, type Equation } from "../project/project.ts";
  import type { Session } from "../session.svelte.ts";

  interface Props {
    session: Session;
    equation: Equation;
    number: number;
    problem: Problem | null;
    keys: boolean;
  }
  let { session, equation, number, problem, keys }: Props = $props();
  const id = untrack(() => equation.id);
  let input: HTMLInputElement;
  let scrolled = $state(0);

  // Opened by a click on the formula or as a new line.
  $effect(() => {
    if (session.editing === id && document.activeElement !== input) {
      input.focus();
      const end = input.value.length;
      input.setSelectionRange(end, end);
    }
  });

  /** What Enter puts into the empty line, seen as a formula until something is typed. */
  const proposal = $derived(equation.text === "" ? session.proposal : null);
  const tokens = $derived(proposal?.split(" ") ?? []);

  /** The text in pieces, with the places of the error. */
  const pieces = $derived.by(() => {
    const { text } = equation;
    if (!problem) return [];
    const places = [problem.opening, problem.position].filter((p): p is number => p !== null && p <= text.length);
    // An error at the end of the text has no character. The place after it is marked.
    const marks = [...new Set(places)].sort((a, b) => a - b);
    const out: { text: string; marked: boolean }[] = [];
    let from = 0;
    for (const at of marks) {
      out.push({ text: text.slice(from, at), marked: false });
      const length = text.codePointAt(at)! > 0xffff ? 2 : 1;
      out.push({ text: text.slice(at, at + length) || "\u2002", marked: true });
      from = at + length;
    }
    out.push({ text: text.slice(from), marked: false });
    return out;
  });

  function key(e: KeyboardEvent) {
    if (e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      if (equation.text.trim() !== "" || proposal) session.finish(id);
    } else if (e.key === "Escape") {
      e.stopPropagation();
      input.blur();
      if (session.editing === id) session.leave(id);
    }
  }
</script>

<div class={["typed", { wrong: problem !== null }]}>
  {#if problem}
    <div class="marks" aria-hidden="true">
      <span style:transform="translateX({-scrolled}px)"
        >{#each pieces as p, i (i)}{#if p.marked}<mark>{p.text}</mark>{:else}{p.text}{/if}{/each}</span
      >
    </div>
  {/if}
  {#if proposal}
    <span class="hidden-text" id="proposal-{id}">For example {proposal}</span>
    {#if hasMath()}
      <span class="proposal" aria-hidden="true"
        ><math><mrow>{#each tokens as t, i (i)}{#if t === "="}<mo>=</mo>{:else}{#if i > 0 && tokens[i - 1] !== "="}<mspace width="0.17em" />{/if}<mi>{t}</mi>{/if}{/each}</mrow></math></span
      >
    {/if}
  {/if}
  <input
    bind:this={input}
    type="text"
    value={equation.text}
    maxlength={LONGEST_FORMULA}
    aria-label="Equation {number}"
    aria-invalid={problem !== null && problem.kind !== "empty"}
    aria-describedby={problem ? `problem-${id}` : proposal ? `proposal-${id}` : undefined}
    placeholder={proposal && !hasMath() ? proposal : undefined}
    autocapitalize="off"
    autocomplete="off"
    autocorrect="off"
    spellcheck="false"
    enterkeyhint="done"
    inputmode={keys ? "none" : "text"}
    onfocus={() => {
      session.select(id);
      session.editing = id;
    }}
    oninput={(e) => session.type(id, e.currentTarget.value)}
    onscroll={(e) => (scrolled = e.currentTarget.scrollLeft)}
    onkeydown={key}
  />
</div>

<style>
  .typed {
    position: relative;
    padding: 1px;
    border: 1px solid var(--edge);
    border-radius: var(--r);
    background: var(--paper);
  }
  .typed:focus-within,
  .typed.wrong {
    padding: 0;
    border: 2px solid var(--ink);
  }
  .typed.wrong {
    border-color: var(--bad);
  }
  input,
  .marks {
    width: 100%;
    height: max(38px, 2rem, calc(var(--ctl) - 4px));
    padding: 0 10px;
    border: 0;
    font: 400 1.0625rem/1.4 var(--text);
    font-variant-numeric: tabular-nums;
    letter-spacing: normal;
    background: none;
  }
  input {
    position: relative;
    display: block;
    outline: none;
    /* Its border is seen as well where the browser scrolls to it. */
    scroll-margin-block: 12px;
  }
  input::placeholder {
    color: var(--ink3);
  }
  .proposal {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    padding: 0 11px;
    color: var(--ink3);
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
