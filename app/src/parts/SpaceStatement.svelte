<script lang="ts">
  import { count } from "../plot/words.ts";
  import type { Session } from "../session.svelte.ts";
  import { normalCells } from "../space/heights.ts";
  import { sectionName } from "../space/scene.ts";
  import { capital, facesOf, inShort, number, partsName } from "../space/words.ts";
  import Icon from "./Icon.svelte";

  /** What the picture in space says about the chosen entry. `short` is the line below it. */
  let { session, short = false }: { session: Session; short?: boolean } = $props();
  const entry = $derived(session.entries.find((e) => e.id === session.selected) ?? session.entries[0] ?? null);
  const state = $derived(entry && session.told.get(entry.id));
  const n = $derived(entry ? session.numberOf(entry.id) : 0);
  /** Below the picture it is a line of text and no part of the order of the headings. */
  const title = $derived(short ? "p" : "h3");
  const late = $derived(entry !== null && session.isLate(entry.id));
  const section = $derived(session.atSection ? session.project.space.section : null);
  const cuts = $derived(session.entries.filter((e) => session.told.get(e.id)?.kind === "surface"));
  const enclosed = $derived(cuts.length > 0 && cuts.every((e) => session.space.isEnclosed(e)));
  const { slice, sliceVolume } = $derived(state?.kind === "shape" ? state.result : { slice: null, sliceVolume: null });
  const measured = $derived(state?.kind === "surface" && !state.moved && state.result.evidence === "Measured");
  const cells = $derived(state?.kind === "surface" && entry ? (entry.look.cells ?? normalCells(state.result.form)) : 0);
</script>

{#snippet asking(megabytes: number)}
  <p data-test="memory">
    {#if short}{megabytes.toLocaleString("en")} MB are needed for {count(cells, "cell")} per side.{:else}With {count(cells, "cell")} along the longest side, the surface needs about {megabytes.toLocaleString("en")} MB of memory. It is not computed before you agree.{/if}
    <button type="button" class="again" onclick={() => session.space.agree(entry!.id)}>Compute anyway</button>
  </p>
{/snippet}

{#if section && cuts.length > 0 && short}
  {#if enclosed}
    <div class="say enclosed" data-test="statement">
      <Icon name="enclosed" size={24} />
      <svelte:element this={title} class="t">Section curve: Enclosed</svelte:element>
      <p>The surface itself is {measured ? "Measured" : "a Preview"}.</p>
    </div>
  {:else}
    <div class="say" data-test="statement">
      <Icon name="preview" size={24} />
      <svelte:element this={title} class="t">Section: Preview</svelte:element>
      <p>{sectionName(section)}. A dotted line is the cut of the triangles.</p>
    </div>
  {/if}
{:else if !entry}
  <div class="say" data-test="statement">
    <Icon name="info" size={24} />
    <svelte:element this={title} class="t">No surface</svelte:element>
    <p>Type an equation with x, y and z, for example z = x*y, or add a shape.</p>
  </div>
{:else if state?.kind === "surface"}
  <div class="say measured" data-test="statement">
    <Icon name={measured ? "measured" : "preview"} size={24} />
    <svelte:element this={title} class="t">{measured ? "Measured" : "Preview"}</svelte:element>
    {#if state.moved}
      <p>The picture belongs to the box before the last change.</p>
    {:else if short}
      {#if state.needs !== null}{@render asking(state.needs)}{/if}
      <p>{inShort(state.result)}</p>
    {:else}
      {#if state.needs !== null}{@render asking(state.needs)}{/if}
      {#each state.result.notes as note (note)}<p>{note}</p>{/each}
      {#if session.space.isStopped(entry.id)}
        <p>The finer surface was stopped. <button type="button" class="again" onclick={() => session.resume(entry.id)}>Go on</button></p>
      {:else if !state.final}<p>{state.coarse || state.result.settings.measure ? "A finer surface is being computed." : "Its distance to the formula is being measured."}</p>{/if}
    {/if}
  </div>
{:else if state?.kind === "shape"}
  <div class="say measured" data-test="statement">
    <Icon name="measured" size={24} />
    {#if short}
      {#if state.result.sliceRefused}
        <svelte:element this={title} class="t">No slice</svelte:element>
        <p>{state.result.sliceRefused}</p>
      {:else if slice?.dimension === 3}
        <svelte:element this={title} class="t">{slice.counts[0]} corners, {slice.counts[1]} edges, {slice.counts[2]} faces</svelte:element>
        <p>{facesOf(slice)}.{#if sliceVolume !== null}{" "}Volume {number(sliceVolume, 5)}.{/if}</p>
      {:else}
        <svelte:element this={title} class="t">No solid slice</svelte:element>
        <p>{slice && slice.dimension >= 0 ? "The slice only touches the shape." : "The slice passes the shape."}</p>
      {/if}
    {:else}
      <svelte:element this={title} class="t">Measured</svelte:element>
      {#if state.result.sliceRefused}<p>There is no slice. {state.result.sliceRefused}</p>{/if}
      <p>{capital(partsName(0))}, edges and faces come from the structure of the shape. The computed distance of every corner from the centre was compared with the exact one: {state.result.largestError === 0 ? "no difference was found" : `the largest error is ${number(state.result.largestError, 2)} of it`}.</p>
      <p>Corners nearer to the plane of the slice than 0.0000003 of the size count as lying in it, because angles and positions are rounded.</p>
      <p>Area and volume of the slice are computed from its corners. Their error is not measured.</p>
    {/if}
  </div>
{:else if state?.kind === "problem"}
  <div class="say wrong" data-test="statement">
    <Icon name="warning" size={24} />
    <svelte:element this={title} class="t">No result</svelte:element>
    <p>Equation {n} is not computed until it can be read.{#if session.entries.length > 1}{" "}The others are not affected.{/if}</p>
  </div>
{:else if state?.kind === "refused"}
  <div class="say wrong" data-test="statement">
    <Icon name="warning" size={24} />
    <svelte:element this={title} class="t">No result</svelte:element>
    <p>{state.message}</p>
    {#if state.megabytes}{@render asking(state.megabytes)}{/if}
  </div>
{:else if state?.kind === "hidden"}
  <div class="say" data-test="statement">
    <Icon name="hide" size={24} />
    <svelte:element this={title} class="t">Hidden</svelte:element>
    <p>{entry.shape ? "Shape" : "Surface"} {n} is not drawn and not computed.</p>
  </div>
{:else if state?.kind === "stopped"}
  <div class="say" data-test="statement">
    <Icon name="stop" size={24} />
    <svelte:element this={title} class="t">Stopped</svelte:element>
    <p>There is no result for equation {n}. <button type="button" class="again" onclick={() => session.resume(entry.id)}>Compute again</button></p>
  </div>
{:else}
  <div class="say" data-test="statement">
    <Icon name="info" size={24} />
    <svelte:element this={title} class="t">{late ? "Computing" : "\u00a0"}</svelte:element>
    <p>{late ? "A grey surface is a former one; nothing is stated about it." : "\u00a0"}</p>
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
