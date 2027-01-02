<script lang="ts">
  import { tick, untrack, type Snippet } from "svelte";
  import { settings } from "../appearance/settings.svelte.ts";
  import { closedByBack } from "../back.svelte.ts";
  import { NO_VALUE, spoken } from "../claims.ts";
  import { claimOf, nameOf, type LineContent } from "../line.ts";
import { keepFocus } from "./focus.ts";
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
    /** A button that needs no more than its own place, such as Play for a shape. */
    aside?: Snippet;
  }
  /**
   * The line below the picture: what may be said about it, what is being computed, and messages for their time. Its height
   * does not follow the words, so that they do not change the size of the picture.
   */
  let { session, layout, content, legend, controls, aside }: Props = $props();
  const small = $derived(layout === "phone" || layout === "flat");
  const { claim, work, about } = $derived(content);
  const key = $derived(claim && JSON.stringify([claim.word, claim.rest, claim.sentences, about]));
  /** While something is computed and nothing is there, its sign at the right is enough. */
  const shown = $derived(claim !== null && claim.word !== "");

  let width = $state(0);
  /**
   * On phones, and in low windows with large text, the controls of a run have a row of their own, whatever is said beside them: the words have room for every
   * limit, and neither Play nor the picture moves when they change. So has a question beside the limits of what is shown.
   */
  const apart = $derived(controls !== undefined && (layout === "phone" || (small && width > 0 && width < 25 * 16 * settings.textScale)));
  const two = $derived(apart || (small && claim?.question !== undefined && claim.rest.length > 0));

  /**
   * The most that the words have needed at this width and size of the text. Where they take more rows than the line has, in
   * narrow windows and with large text, it keeps that height. Otherwise it would grow with the words, the picture would
   * get another size, the words would go because the view has changed, and all of it would begin again.
   */
  let needed = $state.raw({ of: "", height: 0 });
  const place = $derived(`${width} ${settings.textScale}`);
  const kept = $derived(needed.of === place ? needed.height : 0);
  let words = $state<HTMLElement>();
  // At once and not with an observer: that of the picture would come first, and the words would be gone again.
  $effect(() => {
    void key;
    const height = Math.ceil(words?.getBoundingClientRect().height ?? 0);
    if (height > untrack(() => kept)) needed = { of: place, height };
  });

  /** What waits for an answer, and the values of a tool, are what the user wants to see now; a message gives way to them. */
  const notice = $derived(claim?.question !== undefined || claim?.action?.kind === "end" ? null : session.notice);
  /**
   * A message about a fault stays until the next thing that somebody does, so that the words about the picture come back.
   * Only when a press or a key has ended, or what is pressed could move away from under the finger.
   */
  let faced: typeof session.notice = null;
  const face = () => (faced = session.notice);
  const answer = (e: Event) => {
    if (!faced?.wrong || session.notice !== faced || session.dialog !== null) return;
    if (e instanceof KeyboardEvent ? /^(Tab|Shift|Control|Alt|Meta|Escape)$/.test(e.key) : line.querySelector("[data-test=notice]")?.contains(e.target as Node)) return;
    session.notice = null;
  };

  /** Stop and Go on change places, and the keyboard goes with them, or to the words until the other one is there. */
  const keep = (action: () => void) => void keepFocus(action, () => line.querySelector<HTMLElement>(".ask button") ?? button);
  const act = () => keep(() => claim?.action && content.act?.(claim.action.kind));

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

<svelte:window
  onpointerdown={(e) => open && !line.contains(e.target as Node) && (open = false)}
  onpointerdowncapture={face}
  onkeydowncapture={face}
  onclick={answer}
  onkeyup={answer}
/>

{#snippet parts()}
  {#if about}<span class="hidden-text">{about}: </span>{/if}
  {#if claim?.subject}<i class="nb" data-curve={claim.subject.colour} aria-hidden="true">{claim.subject.number}</i>{/if}
  {#if claim?.sign}<Sign kind={claim.sign} size={20} />{/if}
  <b class="word">{claim?.word}</b>
  {#if claim && claim.rest.length > 0}
    <span class="rest" data-test={claim.sign === "enclosed" && claim.rest.some((part) => part.startsWith("x ")) ? "view" : undefined}>
      {#each claim.rest as part, i (i)}<span>{#if part === NO_VALUE}<Sign kind="undefined" size={14} />{" "}{/if}{part}{i < claim.rest.length - 1 && !part.endsWith(";") ? "," : ""}</span>{" "}{/each}
    </span>
  {/if}
{/snippet}

{#snippet working()}
  {#if work}
    <span class="work">
      <Sign kind="working" size={20} name={work.name} title={work.name} />
      {#if work.share !== null}<span class="s">{Math.round(100 * work.share)} %</span>{/if}
      {#if work.stop}<IconButton icon="stop" label="Stop" onclick={() => keep(() => work.stop?.())} />{/if}
    </span>
  {/if}
{/snippet}

<div class={["below", { two, apart, timed: controls !== undefined }]} data-test="line" bind:this={line} bind:clientWidth={width} style:--kept="{kept}px">
  {#if notice}
    <Notice {session} />
    {@render working()}
    {#if aside && !small}<span class="ask">{@render aside()}</span>{/if}
  {:else}
    {#if claim && shown && claim.sentences.length > 0}
      <button type="button" class={["claim", claim.sign]} bind:this={button} title={open ? undefined : claim.sentences[0]} aria-expanded={session.detailsInSight ? undefined : open} onclick={press}><span class="words" bind:this={words}>{@render parts()}</span></button>
    {:else if claim && shown}
      <p class={["claim", claim.sign]}><span class="words" bind:this={words}>{@render parts()}</span></p>
    {:else if apart}<span class="room"></span>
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
    {@render working()}
    {#if aside}<span class="ask">{@render aside()}</span>{/if}
    {#if controls}<div class="controls">{@render controls()}</div>{/if}
    {#if small && !controls && claim?.action?.kind !== "end" && (session.subject !== null || session.picture === "simulate" || session.picture === "data")}
      <!-- Elsewhere it stands in the bar. On the smallest screens the words need its place; their box and the menu More lead to the details as well. -->
      <span class={{ gives: claim && claim.sentences.length > 0, early: aside }}><IconButton icon="details" label="Details" onclick={() => session.toggleDetails()} /></span>
    {/if}
    {#if open && claim}
      <!-- svelte-ignore a11y_interactive_supports_focus -->
      <div class="box" role="dialog" aria-label={about || claim.word} tabindex="-1" onkeydown={(e) => e.key === "Escape" && (e.preventDefault(), e.stopPropagation(), close())}>
        <ClaimText {claim} headed={false} test="claim">{@render legend?.()}</ClaimText>
        <button type="button" class="btn" onclick={() => ((open = false), session.toggleDetails(true))}><Icon name="details" />Details</button>
      </div>
    {/if}
  {/if}
  <span class="hidden-text" role="status" data-test="said">{said}</span>
</div>

<style>
  .below {
    container-type: inline-size;
    position: relative;
    flex: none;
    display: flex;
    align-items: center;
    gap: 4px 8px;
    min-height: max(var(--line-h), var(--kept));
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
  /* The words wrap before the time of a run gives way. */
  .timed:not(.apart) > .controls {
    flex: none;
    margin-left: auto;
  }
  .two > .controls {
    flex-basis: 100%;
  }
  /* The words of a run stand close above its time. A finger still finds them on the whole height of a button. */
  .apart {
    align-content: space-between;
    gap: 0;
    min-height: calc(6px + max(1.75rem, var(--kept)) + var(--ctl));
    padding-top: 6px;
  }
  .apart > .claim {
    position: relative;
    min-height: 1.75rem;
  }
  /* Without words their row stays, or Play would go up into it. */
  .room {
    min-height: 1.75rem;
  }
  /* Beside them a sign of work goes into no line of its own, and no button makes this one higher. */
  .apart > .claim,
  .apart > .room {
    flex: 1 1 0;
  }
  .apart > :is(.ask, .work) :global(.btn) {
    position: relative;
    height: 1.75rem;
    min-height: 0;
  }
  .apart > button.claim::after,
  .apart > :is(.ask, .work) :global(.btn::after) {
    content: "";
    position: absolute;
    inset: -6px 0 -10px;
  }
  .apart > .controls {
    position: relative;
  }
  .words {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }
  .claim {
    display: flex;
    align-items: center;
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
    /* Three rows on a phone, as for the bounds of a tile, are not higher than the line. */
    line-height: 1.2;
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
  /* Measured without the padding of the line: windows below 340 and 375 pixels with text of the usual size. */
  @container (max-width: 19.95rem) {
    .gives {
      display: none;
    }
  }
  /* With large text on a phone the limits stand below the word, where they need fewer rows than beside it. */
  @container (max-width: 16rem) {
    .words {
      flex-wrap: wrap;
      row-gap: 0;
    }
    .rest {
      flex-basis: 100%;
    }
  }
  /* Beside the time of a run they do so earlier, whatever they say, so that nothing moves with them. */
  @container (max-width: 31rem) {
    .timed:not(.apart) .words {
      flex-wrap: wrap;
      row-gap: 0;
    }
    .timed:not(.apart) .rest {
      flex-basis: 100%;
    }
  }
  /* A third thing in the line leaves less for the words. */
  @container (max-width: 22.15rem) {
    .early {
      display: none;
    }
    /* Three rows, as for the bounds of a tile, keep clear of both borders. */
    .rest {
      font-size: 0.8125rem;
      line-height: 1.15;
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
