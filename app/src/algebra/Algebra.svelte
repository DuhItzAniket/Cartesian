<script lang="ts">
  import { onDestroy, tick, untrack } from "svelte";
  import { files } from "#files";
  import { closedByBack } from "../back.svelte.ts";
  import { derivativeClaim, spoken, stepsSentence, unchangedText } from "../claims.ts";
  import { savedFiles } from "../files/words.ts";
  import { lineOf } from "../formula/text.ts";
  import { fade } from "../parts/fade.ts";
  import Icon from "../parts/Icon.svelte";
  import IconButton from "../parts/IconButton.svelte";
  import Sign from "../parts/Sign.svelte";
  import { count, unbroken } from "../plot/words.ts";
  import type { Equation } from "../project/project.ts";
  import { copied, messageOf, type Session } from "../session.svelte.ts";
  import { differenceOf, isShorter } from "./forms.ts";
  import Pieces from "./Pieces.svelte";
  import Steps from "./Steps.svelte";

  /** The shorter form or the derivative of an equation, below its row: the result with its conditions, and what it rests on. */
  let { session, equation, number }: { session: Session; equation: Equation; number: number } = $props();
  const work = untrack(() => session.algebra);
  const id = untrack(() => equation.id);

  // The place goes together with the text to which the answer belongs. For this moment its last answer stays.
  let last = untrack(() => work.shownFor(equation)!);
  const shown = $derived((last = work.shownFor(equation) ?? last));
  const answer = $derived(shown.answer);
  const reading = $derived(session.reading(equation.text, equation.place));
  /** A form that is no shorter on paper is no answer to what was asked. */
  const shorter = $derived(answer.kind === "simplified" && answer.result.changed && (!reading?.ok || isShorter(answer.result.tree, reading.tree)));
  const result = $derived(answer.kind === "simplified" ? (shorter ? answer.result : null) : answer.kind === "derivative" ? answer.result : null);
  const claim = $derived(answer.kind === "derivative" ? derivativeClaim(answer.result) : null);
  const name = $derived(shown.action === "simplify" ? `Equation ${number} simplified` : `Derivative of equation ${number}`);

  /** The steps of a simplification, or the sentences about a derivative. */
  let open = $state(false);
  let region: HTMLElement;
  const from = $derived(answer.kind === "simplified" && answer.result.difference && reading?.ok ? differenceOf(reading.tree) : null);

  // The answer is what somebody waits for, so it comes into sight and is read out. Who types meanwhile is left alone.
  $effect(() => {
    if (answer.kind === "working") return;
    open = false;
    void tick().then(() => {
      if (!region?.isConnected) return;
      if (!document.activeElement?.matches("input, textarea, [contenteditable]")) region.focus({ preventScroll: true });
      region.scrollIntoView({ block: "nearest" });
    });
  });
  // What was opened comes into sight as far as there is room. The result stays.
  $effect(() => {
    if (open) for (const part of [".more", ".line"]) region.querySelector(part)?.scrollIntoView({ block: "nearest" });
  });
  closedByBack(() => true, () => close());
  onDestroy(() => work.leave(id));

  /** The focus goes to the menu from which all of this began, or to that of the new equation. */
  function leaving(action: () => void): void {
    const list = region.closest("ul");
    action();
    void tick().then(() => list?.querySelector<HTMLElement>('[aria-current="true"] .acts [aria-haspopup="menu"]')?.focus());
  }
  function close(): void {
    session.select(id);
    leaving(() => work.close());
  }

  async function save(): Promise<void> {
    if (answer.kind !== "simplified") return;
    try {
      const saved = await files.save(`certificate equation ${number}`, [{ ending: "txt", content: answer.result.certificate }]);
      if (saved) session.say(savedFiles(files, saved));
    } catch (error) {
      session.say({ text: messageOf(error), wrong: true });
    }
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions, a11y_no_noninteractive_tabindex -->
<section
  class="algebra"
  aria-label={name}
  aria-describedby="algebra-{id}"
  tabindex="-1"
  bind:this={region}
  data-test="algebra"
  onkeydown={(e) => e.key === "Escape" && (e.preventDefault(), e.stopPropagation(), close())}
>
  {#if answer.kind === "working"}
    <div class="line">
      <span class="sign"><Sign kind="working" size={20} name={shown.action === "simplify" ? "Simplifying" : "Deriving"} /></span>
      <span class="grow"></span>
      <IconButton icon="stop" label="Stop" onclick={close} />
    </div>
  {:else if answer.kind === "refused" || answer.kind === "stopped"}
    <div class="line">
      <span class="sign"><Sign kind={answer.kind === "refused" ? "error" : "stopped"} size={20} /></span>
      <p class="grow" id="algebra-{id}">{answer.message}</p>
      <IconButton icon="close" label="Close" onclick={close} />
    </div>
  {:else if !result}
    <div class="line">
      <span class="sign"></span>
      <p class="grow" id="algebra-{id}">{answer.kind === "simplified" ? unchangedText(answer.result) : ""}</p>
      <IconButton icon="close" label="Close" onclick={close} />
    </div>
  {:else}
    <p class="hidden-text" id="algebra-{id}">
      {lineOf(result.tree)}{result.conditions.length > 0 ? ` where ${result.conditions.map(lineOf).join(", ")}` : ""}. {claim ? spoken("", claim) : answer.kind === "simplified" ? count(answer.result.steps.length, "step") : ""}
    </p>
    <div class="line">
      <span class="sign"></span>
      <div class="grow result">
        <span class="form" data-test="result" {@attach fade}><span><Pieces tree={result.tree} /></span></span>
        {#if result.conditions.length > 0}
          <span class="where" data-test="conditions">{#each result.conditions as condition, i (i)}<span><Pieces tree={condition} />{i < result.conditions.length - 1 ? "," : ""}</span>{" "}{/each}</span>
        {/if}
      </div>
    </div>
    <div class="line under">
      <button type="button" class="basis" aria-expanded={open} title={claim?.sentences[0]} onclick={() => (open = !open)}>
        {#if claim}
          <span class="sign"><Sign kind={claim.sign!} size={20} /></span>
          <span class="words"><b>{claim.word}</b>{" "}<span class="rest s">{#each claim.rest as part, i (i)}<span>{part}{i < claim.rest.length - 1 ? "," : ""}</span>{" "}{/each}</span></span>
        {:else if answer.kind === "simplified"}
          <span class="sign"><Icon name="check" /></span>
          <span class="words">{count(answer.result.steps.length, "step")}</span>
        {/if}
        <span class={["fold", { open }]}><Icon name="down" size={18} /></span>
      </button>
      <!-- Beside the words or below them, and above what the fold opens, so that it moves nothing out of reach. -->
      <span class="take">
        {#if result.text !== null}
          <button type="button" class="btn" title="Replace equation {number}" onclick={() => leaving(() => work.replace())}>Replace</button>
          <button type="button" class="btn" title="Add as an equation" onclick={() => leaving(() => work.add())}>Add</button>
        {/if}
        <IconButton icon="close" label="Close" onclick={close} />
      </span>
    </div>
    {#if open}
      <div class="more">
        {#if answer.kind === "simplified"}
          <Steps steps={answer.result.steps} {from} />
          <p class="s m">{stepsSentence(answer.result)}</p>
          <button type="button" class="btn" title="{count(answer.result.certificateSteps, "step")} for axioma-check, the Lean program" onclick={() => void save()}><Icon name="file" />Certificate</button>
        {:else if claim}
          {#each claim.sentences as sentence, i (i)}<p class="s m">{unbroken(sentence)}</p>{/each}
          <button type="button" class="btn" onclick={async () => session.say(await copied(result.latex))}>Copy as LaTeX</button>
        {/if}
      </div>
    {/if}
  {/if}
</section>

<style>
  .algebra {
    grid-column: 1 / -1;
    min-width: 0;
    margin: calc(4px * var(--gap)) 0 0;
    /* Below it the sheet fades where it goes on. */
    scroll-margin-bottom: 18px;
    outline: none;
  }
  .algebra:focus-visible {
    outline: 2px solid var(--ink);
    outline-offset: 2px;
  }
  /* Signs stand below the number of the equation, and formulas below its formula. */
  .line {
    display: flex;
    align-items: center;
    gap: 0 12px;
    min-height: var(--ctl);
  }
  .sign {
    display: grid;
    place-items: center;
    flex: none;
    width: 1.375rem;
  }
  .result {
    padding-right: 8px;
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 20px;
    padding: 2px 0;
  }
  .form {
    min-width: 0;
    max-width: 100%;
    overflow: auto hidden;
    scrollbar-width: none;
    padding: 3px 0;
    line-height: 1.5;
  }
  .form > span {
    display: inline-block;
  }
  .where {
    display: flex;
    flex-wrap: wrap;
    gap: 0 8px;
    color: var(--ink2);
    line-height: 1.5;
  }
  .under {
    flex-wrap: wrap;
    margin-top: 2px;
    gap: 0 4px;
  }
  .basis {
    flex: 1 1 auto;
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
    min-height: var(--ctl);
    padding: 0;
    border: 0;
    border-radius: var(--r);
    background: none;
    text-align: left;
    cursor: pointer;
  }
  .words {
    line-height: 1.25;
  }
  .rest {
    color: var(--ink2);
  }
  .rest > span {
    white-space: nowrap;
  }
  .fold {
    margin-left: -8px;
    color: var(--ink2);
  }
  .fold.open {
    transform: rotate(180deg);
  }
  .take {
    display: flex;
    gap: 8px;
    margin-left: auto;
  }
  .take .btn:not(:last-child) {
    padding: 0 0.625rem;
  }
  .more {
    display: grid;
    gap: 8px;
    justify-items: start;
    padding: 4px 8px 4px calc(1.375rem + 12px);
  }
  .more > :global(ol) {
    width: 100%;
  }
  /* There a row has no space of its own above and below. */
  @media (max-height: 699px) {
    :global([data-layout="phone"]) .algebra {
      margin-bottom: 6px;
    }
  }
  /* The open line and the keys need the room. */
  :global(.keyed) .algebra {
    display: none;
  }
</style>
