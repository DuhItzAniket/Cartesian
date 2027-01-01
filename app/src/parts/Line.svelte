<script lang="ts">
  import { tick, type Snippet } from "svelte";
  import { closedByBack } from "../back.svelte.ts";
  import { NO_VALUE, spoken } from "../claims.ts";
  import { claimOf, nameOf, type LineContent } from "../line.ts";
  import type { Session } from "../session.svelte.ts";
  import ClaimText from "./ClaimText.svelte";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Notice from "./Notice.svelte";
  import Sign from "./Sign.svelte";

  interface Props {
    session: Session;
    layout: string;
    content: LineContent;
    /** At the top of the box, such as the meaning of the tints. */
    legend?: Snippet;
    /** To the right of the claim, such as the time of a run. */
    controls?: Snippet;
  }
  /**
   * The line below the picture: what may be said about it, what is being computed, and messages for their time. Its height is
   * fixed, so that no words change the size of the picture.
   */
  let { session, layout, content, legend, controls }: Props = $props();
  const small = $derived(layout === "phone" || layout === "flat");
  const { claim, work, about } = $derived(content);
  const key = $derived(claim && JSON.stringify([claim.word, claim.rest, claim.sentences, about]));
  /** While something is computed and nothing is there, its sign at the right is enough. */
  const shown = $derived(claim !== null && claim.word !== "");

  /**
   * On phones the controls need the width: the limits of a run without a fault are in the box, and a fault has a row of its
   * own. So has a question beside the limits of what is shown.
   */
  const brief = $derived(small && controls !== undefined && claim?.sign !== "warning");
  let faulty = $state(false);
  $effect(() => {
    if (claim && !content.passing) faulty = claim.sign === "warning";
  });
  const two = $derived(small && ((claim?.question !== undefined && claim.rest.length > 0) || (controls !== undefined && faulty)));

  const act = () => claim?.action && content.act?.(claim.action.kind);

  let line: HTMLElement;
  let button = $state<HTMLButtonElement>();
  let open = $state(false);
  closedByBack(() => open, () => close());
  // A box belongs to its words. Others have their own.
  $effect(() => {
    void key;
    return () => (open = false);
  });

  async function press(): Promise<void> {
    if (session.detailsInSight) return document.querySelector<HTMLElement>('.inspector [data-test="statement"]')?.focus();
    open = !open;
    await tick();
    line.querySelector<HTMLElement>("[role=dialog]")?.focus();
  }
  function close(): void {
    open = false;
    button?.focus();
  }

  /** What is read out once: the answer to a finished entry, the end of a run or a search, and a tile or cell that was chosen. */
  let said = $state("");
  // Other words, or none, while something changes: what was read out does not stay behind as if it still held.
  $effect(() => {
    void key;
    return () => (said = "");
  });
  const chosen = $derived(claim?.action?.kind === "end" && claim.sentences.length > 0 ? spoken(about, claim) : "");
  $effect(() => {
    if (chosen) said = chosen;
  });
  $effect(() => {
    const { awaited } = session;
    if (awaited === null) return;
    const e = typeof awaited === "number" ? session.equation(awaited) : null;
    const [what, answer] = typeof awaited === "number" ? [e ? nameOf(session, e) : "", e && session.settled && !session.busy ? claimOf(session, e) : null] : [about, work ? null : claim];
    if (!answer || answer.word === "") return;
    said = spoken(what, answer);
    session.awaited = null;
  });
</script>

<svelte:window onpointerdown={(e) => open && !line.contains(e.target as Node) && (open = false)} />

{#snippet words()}
  {#if about}<span class="hidden-text">{about}: </span>{/if}
  {#if claim?.subject}<i class="nb" data-curve={claim.subject.colour} aria-hidden="true">{claim.subject.number}</i>{/if}
  {#if claim?.sign}<Sign kind={claim.sign} size={20} />{/if}
  <b class="word">{claim?.word}</b>
  {#if claim && claim.rest.length > 0}
    <span class={brief ? "hidden-text" : "rest"} data-test={claim.sign === "enclosed" && claim.rest.some((part) => part.startsWith("x ")) ? "view" : undefined}>
      {#each claim.rest as part, i (i)}<span>{#if part === NO_VALUE}<Sign kind="undefined" size={14} />{" "}{/if}{part}{i < claim.rest.length - 1 && !part.endsWith(";") ? "," : ""}</span>{" "}{/each}
    </span>
  {/if}
{/snippet}

<div class={["below", { two }]} data-test="line" bind:this={line}>
  {#if session.notice}
    <Notice {session} />
  {:else}
    {#if claim && shown && claim.sentences.length > 0}
      <button type="button" class={["claim", claim.sign]} bind:this={button} title={open ? undefined : claim.sentences[0]} aria-expanded={session.detailsInSight ? undefined : open} onclick={press}>{@render words()}</button>
    {:else if claim && shown}
      <p class={["claim", claim.sign]}>{@render words()}</p>
    {/if}
    {#if !controls}<span class="grow"></span>{/if}
    {#if claim?.question || claim?.action}
      <span class="ask" data-test={claim.question ? "memory" : undefined}>
        {#if claim.question}<b>{claim.question}</b>{/if}
        {#if claim.action}
          {#if claim.action.kind === "end"}<IconButton icon="close" label={claim.action.label} onclick={act} />
          {:else if claim.action.kind === "resume"}<IconButton icon="play" label={claim.action.label} onclick={act} />
          {:else}<button type="button" class="btn" onclick={act}>{claim.action.label}</button>{/if}
        {/if}
      </span>
    {/if}
    {#if work}
      <span class="work">
        <Sign kind="working" size={20} name={work.name} title={work.name} />
        {#if work.share !== null}<span class="s">{Math.round(100 * work.share)} %</span>{/if}
        {#if work.stop}<IconButton icon="stop" label="Stop" onclick={() => work.stop?.()} />{/if}
      </span>
    {/if}
    {#if controls}<div class="controls">{@render controls()}</div>{/if}
    {#if !session.detailsInSight && !(small && controls) && claim?.action?.kind !== "end"}
      <!-- On the smallest screens the words need its place; their box leads to the details as well. -->
      <span class={{ gives: claim && claim.sentences.length > 0 }}><IconButton icon="details" label="Details" onclick={() => (session.dialog = "details")} /></span>
    {/if}
    {#if open && claim}
      <!-- svelte-ignore a11y_interactive_supports_focus -->
      <div class="box" role="dialog" aria-label={about || claim.word} tabindex="-1" onkeydown={(e) => e.key === "Escape" && (e.preventDefault(), e.stopPropagation(), close())}>
        <ClaimText {claim} headed={false} test="claim">{@render legend?.()}</ClaimText>
        <button type="button" class="btn" onclick={() => ((open = false), (session.dialog = "details"))}><Icon name="details" />Details</button>
      </div>
    {/if}
  {/if}
  <span class="hidden-text" role="status" data-test="said">{said}</span>
</div>

<style>
  .below {
    position: relative;
    flex: none;
    display: flex;
    align-items: center;
    gap: 4px 8px;
    min-height: var(--line-h);
    max-height: 42vh;
    padding: 0 8px 0 16px;
    background: var(--panel);
    /* No border, which would add to the height of its buttons. */
    box-shadow: inset 0 1px var(--line);
  }
  .two {
    flex-wrap: wrap;
  }
  .controls {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }
  .two > .controls {
    flex-basis: 100%;
  }
  .claim {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
    min-height: var(--line-h);
    padding: 0;
    border: 0;
    background: none;
    text-align: left;
  }
  button.claim {
    cursor: pointer;
  }
  .claim:focus-visible {
    outline-offset: -3px;
  }
  .word {
    white-space: nowrap;
  }
  .enclosed .word {
    color: var(--enclosed);
  }
  .error .word {
    color: var(--bad);
  }
  /* A part goes into the next line as a whole. Only one that is wider than the line by itself is broken, in very large text. */
  .rest {
    display: flex;
    flex-wrap: wrap;
    column-gap: 0.25em;
    color: var(--ink2);
    /* The sign of membership is in the font for formulas only. */
    font-family: "Source Sans 3", "STIX Two Math", sans-serif;
    font-size: var(--fs-s);
    line-height: 1.25;
  }
  .rest :global(.sign) {
    vertical-align: -2px;
  }
  .ask,
  .work {
    display: flex;
    align-items: center;
    gap: 8px;
    flex: none;
  }
  @media (max-width: 339px) {
    .gives {
      display: none;
    }
  }
  .box {
    position: absolute;
    z-index: 15;
    left: 8px;
    bottom: calc(100% + 4px);
    display: grid;
    gap: 10px;
    justify-items: start;
    width: min(24rem, calc(100% - 16px));
    max-height: min(60vh, 26rem);
    overflow: auto;
    padding: 12px 14px;
    background: var(--raised);
    border: 1px solid var(--edge);
    border-radius: var(--r);
    outline: none;
  }
  :global(:is([data-layout="phone"], [data-layout="flat"])) .below {
    padding: 0 4px 0 16px;
    gap: 4px;
  }
</style>
