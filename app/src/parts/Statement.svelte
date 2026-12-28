<script lang="ts">
  import { count, emptyShare } from "../plot/words.ts";
  import type { Session } from "../session.svelte.ts";
  import Icon from "./Icon.svelte";
  import SpaceStatement from "./SpaceStatement.svelte";

  /** What the picture says about the selected equation. `short` is the line below the plot, which names the `view` if it has to. */
  let { session, short = false, view = null }: { session: Session; short?: boolean; view?: string | null } = $props();
  const equation = $derived(session.entries.find((e) => e.id === session.selected) ?? session.entries[0] ?? null);
  const state = $derived(equation && session.states.get(equation.id));
  const n = $derived(equation ? session.numberOf(equation.id) : 0);
  const tinted = $derived(session.tiles?.id === equation?.id);
  const late = $derived(equation !== null && session.isLate(equation.id));
  /** Below the plot it is a line of text and no part of the order of the headings. */
  const title = $derived(short ? "p" : "h3");
  const others = $derived.by(() => {
    const rest = session.entries.map((_, i) => i + 1).filter((k) => k !== n);
    return rest.length === 0 ? "" : rest.length === 1 ? `Equation ${rest[0]} is` : "The other equations are";
  });
</script>

{#if session.inSpace}<SpaceStatement {session} {short} />
{:else if !equation}
  <div class="say" data-test="statement">
    <Icon name="info" size={24} />
    <svelte:element this={title} class="t">No equation</svelte:element>
    <p>Type one on the left, for example y = sin x.</p>
  </div>
{:else if session.restless && (state?.kind === "enclosed" || state?.kind === "plotting")}
  <div class="say" data-test="statement">
    <Icon name="info" size={24} />
    <svelte:element this={title} class="t">{session.restless === "view" ? "The view is changing" : "A value is changing"}</svelte:element>
    <p>{#if short}The result follows.{:else if late && session.restless === "view"}The plot is not finished. Parts without a result are grey.{:else if late}The plot is not finished. A dotted line is a former curve.{:else}The result follows as soon as the picture is at rest.{/if}</p>
  </div>
{:else if state?.kind === "enclosed" && !session.changing}
  <div class="say enclosed" data-test="statement">
    <Icon name="enclosed" size={24} />
    <svelte:element this={title} class="t">Enclosed</svelte:element>
    {#if state.result.markedCells === 0}
      <p>This view contains no point of equation {n}.</p>
    {:else if short && view}
      <p class="s" data-test="view">{view}</p>
    {:else if short}
      <p>{emptyShare(state.result)} of this view holds no point of equation {n}.</p>
    {:else}
      <p>{#if tinted}The tinted tiles contain no point of equation {n}.{" "}{/if}Every point of its curve in this view lies inside the drawn line.</p>
    {/if}
    {#if !short && tinted && state.result.undefinedTiles > 0}
      <p>In the hatched tiles the formula has no value.</p>
    {/if}
    {#if !short && state.result.uncertainCells > 0}
      <p data-test="uncertain">Where the line is thin, the formula may have no value, for example at a pole. {count(state.result.uncertainCells, "undecided cell")} {state.result.uncertainCells === 1 ? "is" : "are"} of this kind.</p>
    {/if}
    {#if session.isStopped(equation.id)}
      <p>The finer plot was stopped. <button type="button" class="again" onclick={() => session.resume(equation.id)}>Go on</button></p>
    {:else if !short && late}
      <p>A finer plot is being computed.</p>
    {/if}
  </div>
{:else if state?.kind === "problem"}
  <div class="say wrong" data-test="statement">
    <Icon name="warning" size={24} />
    {#if short}
      <svelte:element this={title} class="t">Equation {n} cannot be read</svelte:element>
      <p>{others ? `${others} not affected.` : "It is not computed."}</p>
    {:else}
      <svelte:element this={title} class="t">No result</svelte:element>
      <p>Equation {n} is not computed until it can be read.{#if others}{" "}{others} not affected.{/if}</p>
    {/if}
  </div>
{:else if state?.kind === "refused"}
  <div class="say wrong" data-test="statement">
    <Icon name="warning" size={24} />
    <svelte:element this={title} class="t">No result</svelte:element>
    <p>{state.message}</p>
  </div>
{:else if state?.kind === "hidden"}
  <div class="say" data-test="statement">
    <Icon name="hide" size={24} />
    <svelte:element this={title} class="t">Hidden</svelte:element>
    <p>Equation {n} is not drawn and not computed.</p>
  </div>
{:else if state?.kind === "stopped"}
  <div class="say" data-test="statement">
    <Icon name="stop" size={24} />
    <svelte:element this={title} class="t">Stopped</svelte:element>
    <p>There is no result for equation {n}. <button type="button" class="again" onclick={() => session.resume(equation.id)}>Plot again</button></p>
  </div>
{:else}
  <div class="say" data-test="statement">
    <Icon name="info" size={24} />
    <svelte:element this={title} class="t">{late ? "Plotting" : "\u00a0"}</svelte:element>
    <p>{late ? `The engine has not finished equation ${n}. A dotted line is a former curve; nothing is stated about it.` : "\u00a0"}</p>
  </div>
{/if}

<style>
  .again {
    border: 0;
    background: none;
    padding: 0;
    color: var(--ink);
    text-decoration: underline;
    text-underline-offset: 3px;
    cursor: pointer;
  }
</style>
