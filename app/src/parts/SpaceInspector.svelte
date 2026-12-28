<script lang="ts">
  import { colourName } from "../appearance/colour.ts";
  import { curveNames } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { Box } from "../engine/types.ts";
  import { basis, count, milliseconds } from "../plot/words.ts";
  import { LEAST_DIMENSION, leastEye, MOST_CELLS, LEAST_CELLS, MOST_DIMENSION, newShape, onlyInFour, opacities, shapeTitle, type Axes } from "../project/space.ts";
  import type { Session } from "../session.svelte.ts";
  import { lookAlong, lookOf, tilted, type Look } from "../space/camera.ts";
  import { cellsFor, isFitted, megabytesFor, normalCells, scaleNote } from "../space/heights.ts";
  import { lookOfSurface, sectionColour, sectionName } from "../space/scene.ts";
  import { axisOf, frameOf } from "../space/section.ts";
  import { capital, facesOf, number, partsName } from "../space/words.ts";
  import FlatSection from "./FlatSection.svelte";
  import Icon from "./Icon.svelte";
  import IconButton from "./IconButton.svelte";
  import Menu from "./Menu.svelte";
  import NumberField from "./NumberField.svelte";
  import Segments from "./Segments.svelte";
  import SpaceStatement from "./SpaceStatement.svelte";
  import Typing from "./Typing.svelte";
  import { equationMenu } from "./equation-menu.ts";

  let { session, headed = true }: { session: Session; headed?: boolean } = $props();
  const space = $derived(session.project.space);
  const { camera, box, section } = $derived(space);
  const entry = $derived(session.entries.find((e) => e.id === session.selected) ?? session.entries[0] ?? null);
  const n = $derived(entry ? session.numberOf(entry.id) : 0);
  const status = $derived(entry && session.told.get(entry.id));
  const formula = $derived(status && "formula" in status ? status.formula : null);
  const result = $derived(status?.kind === "surface" ? status.result : null);
  const shape = $derived(status?.kind === "shape" ? status.result : null);
  const look = $derived(entry && result ? lookOfSurface(session.project, entry, result) : null);
  const notes = $derived(session.editing === entry?.id ? [] : (formula?.warnings ?? []));
  const cells = $derived(entry?.look.cells ?? normalCells(formula?.form ?? "surface"));
  const cuts = $derived(section ? session.entries.filter((e) => session.told.get(e.id)?.kind === "surface").map((e) => ({ e, ...session.space.cutOf(e) })) : []);
  const enclosed = $derived(cuts.length > 0 && cuts.every((c) => session.space.isEnclosed(c.e)));
  const cutAxis = $derived(section ? axisOf(section) : null);
  let width = $state(0);
  const memory = $derived(formula && formula.form !== "curve" ? Math.round(megabytesFor(formula.form, cellsFor(formula.form, box, cells)) / 10) * 10 : 0);

  function side(axis: "x" | "y" | "z", end: "Min" | "Max", value: number) {
    const next: Box = { ...box, [`${axis}${end}`]: value };
    if (!(next[`${axis}Min`] < next[`${axis}Max`])) return session.say({ text: `The box must begin before it ends: ${axis} from ${number(next[`${axis}Min`])} to ${number(next[`${axis}Max`])}.`, wrong: true });
    session.changeSpace({ box: next, autoZ: space.autoZ && axis !== "z" }, `box ${axis}`);
  }
  const provenance = $derived(result ?? shape);
  const drawing = $derived([
    ["contours", "Contours"],
    ["grid", "Grid"],
    ["triangles", "Triangles"],
    ["none", "None"],
  ] as const);
</script>

{#snippet view()}
  <section class="sec">
    <h2>View</h2>
    <div class="set">
      <span class="name">Projection</span>
      <Segments label="Projection" options={[["perspective", "Perspective"], ["parallel", "Parallel"]]} value={camera.perspective ? "perspective" : "parallel"} onchange={(v) => session.gaze({ ...camera, perspective: v === "perspective" })} />
      <span class="name">Look along</span>
      <Segments label="Look along" options={[["x", "x"], ["y", "y"], ["z", "z"], ["standard", "Standard"]]} value={lookOf(camera) ?? ("none" as Look)} onchange={(v) => session.gaze(lookAlong(camera, v, false))} />
      <span class="name">Direction</span>
      <div class="unit"><NumberField label="Direction in degrees" value={camera.direction} decimals={1} step={5} onchange={(v) => session.gaze(tilted(camera, v, camera.elevation))} />°</div>
      <span class="name">Elevation</span>
      <div class="unit"><NumberField label="Elevation in degrees" value={camera.elevation} decimals={1} step={5} onchange={(v) => session.gaze(tilted(camera, camera.direction, v))} />°</div>
    </div>
  </section>
{/snippet}

{#snippet origin()}
  {#if provenance}
    <section class="sec">
      <details>
        <summary><Icon name="right" />How it was computed</summary>
        <p class="origin s m" data-test="provenance">{capital(provenance.method)}, engine {provenance.engineVersion}. {provenance.place}, {milliseconds(provenance.engineMilliseconds)}.</p>
      </details>
    </section>
  {/if}
{/snippet}

{#if session.atSection && section}
  {#if headed}
    <div class="head">
      <i class="nb" data-curve={sectionColour(session.project)}>{session.entries.length + 1}</i>
      <h2 class="grow">Section {sectionName(section)}</h2>
      <IconButton icon="close" label="Remove the section" onclick={() => session.toggleSection()} />
    </div>
  {/if}
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div class="scroll" tabindex="0" role="group" aria-label="Properties of the section">
    {#if !headed}<h2 class="hidden-text">Section</h2>{/if}
    <section class="sec">
      <div bind:clientWidth={width}><FlatSection {session} {width} /></div>
      {#if cuts.length === 0}
        <p class="m">There is no surface to cut.</p>
      {:else if enclosed}
        <div class="say enclosed" data-test="section-statement">
          <Icon name="enclosed" size={24} />
          <h3 class="t">Section curve: Enclosed</h3>
          <p>
            {#if cutAxis !== null}With {"xyz"[cutAxis]} fixed, the equation has only {frameOf(section, box).names.join(" and ")}.{:else}In the plane, every point has two coordinates, s and t.{/if}
            The plotter excludes every tinted tile. The solid curve in space shows the cells that are left.
          </p>
        </div>
      {:else}
        <div class="say" data-test="section-statement">
          <Icon name="preview" size={24} />
          <h3 class="t">Section: Preview</h3>
          <p>
            The dotted line is the cut of the triangles. {#if cuts.some((c) => session.space.refused(c.e))}The plotter cannot enclose this section.{:else}The plotter encloses the curve when the plane is at rest.{/if}
          </p>
        </div>
      {/if}
      {#if cutAxis === 2 && entry && !entry.shape}
        <button type="button" class="btn wide" onclick={() => session.openInPlane(entry.id)}><Icon name="graph" />Open in the plane</button>
      {/if}
    </section>
    {#if result}
      <section class="sec"><SpaceStatement session={session} short={false} /></section>
    {/if}
    {@render facts()}
    {@render view()}
  </div>
  {@render foot()}
{:else if entry}
  {#if headed}
    <div class="head">
      <i class="nb" data-curve={entry.colour}>{n}</i>
      <h2 class="grow">{entry.shape ? shapeTitle(entry.shape) : `Surface ${n}`}</h2>
      <Menu label="More for {entry.shape ? "shape" : "surface"} {n}" items={equationMenu(session, entry, !matchMedia("(pointer: coarse)").matches)} />
    </div>
  {/if}
  <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
  <div class="scroll" tabindex="0" role="group" aria-label="Properties of {entry.shape ? "shape" : "surface"} {n}">
    {#if !headed}<h2 class="hidden-text">Result</h2>{/if}
    {#if shape}
      <section class="sec" data-test="slice">
        <h2>This slice</h2>
        {#if shape.slice?.dimension === 3}
          <dl class="kv">
            {#each ["Corners", "Edges", "Faces"] as name, i (name)}<dt>{name}</dt><dd>{count(shape.slice.counts[i])}</dd>{/each}
            <dt>Surface</dt><dd>{number(shape.sliceArea ?? 0, 5)}</dd>
            <dt>Volume</dt><dd>{number(shape.sliceVolume ?? 0, 5)}</dd>
          </dl>
          <p class="m s">{facesOf(shape.slice)}</p>
        {:else}<p class="m">{shape.sliceRefused ?? (shape.slice && shape.slice.dimension >= 0 ? "It only touches the shape." : "It is empty.")}</p>{/if}
      </section>
    {/if}
    <section class="sec">
      <SpaceStatement {session} />
      {#each notes as note, i (i)}
        <p class="note s"><Icon name="info" size={18} /><span>{note.message}</span></p>
      {/each}
      {#if formula && status?.kind === "surface"}
        <details>
          <summary><Icon name="right" />What does this rest on?</summary>
          <ul class="basis">
            <li>The formula was computed in ordinary double precision at the points of a grid. {status.result.facts.missedCells === null ? "Nothing between them was examined, so nothing is excluded." : "Where triangles are and right beside them, nothing else was examined."}</li>
            {#if status.result.facts.missedCells !== null}<li>All other cells were examined with intervals rounded outward, like the tiles in the plane. The rule is the same: a cell is excluded only if the equation holds at no point of it.</li>{/if}
            <li>{status.result.evidence === "Measured" ? "The distance was measured at points on the triangles. It says nothing about parts without triangles." : "The distance between triangles and formula was not measured."}</li>
            <li>Normals, and with them the shading, come from the derivatives of the formula.</li>
            {#each basis(formula, "interval").slice(3) as line (line)}<li>{line}</li>{/each}
          </ul>
        </details>
      {/if}
    </section>
    {#if status?.kind === "problem"}
      <Typing space />
    {:else if entry.shape}
      <section class="sec">
        <h2>The whole shape</h2>
        {#if shape}
          <dl class="kv" data-test="whole">
            {#each shape.body.counts as c, i (i)}<dt>{capital(partsName(i))}</dt><dd>{count(c)}</dd>{/each}
          </dl>
        {/if}
      </section>
      <section class="sec">
        <h2>Shape</h2>
        <div class="set">
          {#if !onlyInFour(entry.shape.kind)}
            <span class="name">Dimensions</span>
            <NumberField label="Dimensions, {LEAST_DIMENSION} to {MOST_DIMENSION}" value={entry.shape.dimension} onchange={(v) => session.adjustShape(entry.id, (s) => newShape(s.kind, v), "dimension")} />
          {/if}
          <span class="name">Size</span>
          <div>
            <NumberField label="Distance of the corners from the centre" value={entry.shape.size} step={0.1} onchange={(v) => v > 0 && v <= 1e6 && session.adjustShape(entry.id, (s) => ({ ...s, size: v, slices: s.slices.map((p) => (p * v) / s.size), eye: (s.eye * v) / s.size }), "size")} />
            <p class="m s">distance of the corners from the centre</p>
          </div>
          <span class="name">Eye</span>
          <div>
            <NumberField label="Distance of the eye along the hidden directions" value={entry.shape.eye} step={0.1} onchange={(v) => session.adjustShape(entry.id, (s) => ({ ...s, eye: v <= 0 ? 0 : Math.max(leastEye(s.size, s.dimension), v) }), "eye")} />
            <p class="m s">{entry.shape.eye > 0 ? `distance along ${entry.shape.dimension === 4 ? "the fourth direction" : "each hidden direction"}; 0 for a parallel projection` : "parallel projection along the hidden directions"}</p>
          </div>
        </div>
      </section>
      {@render colours()}
    {:else}
      {@render facts()}
      <section class="sec">
        <h2>Drawing</h2>
        <div class="set">
          <span class="name">Colour by</span>
          <Segments label="Colour by" options={[["height", "Height"], ["plain", "One colour"]]} value={look?.byHeight ? "height" : "plain"} onchange={(colouring) => session.adjustLook(entry.id, { colouring })} />
          <label class="name" for="opacity">Opacity</label>
          <select id="opacity" class="field" value={String(entry.look.opacity)} onchange={(e) => session.adjustLook(entry.id, { opacity: Number(e.currentTarget.value) })}>
            {#each opacities as o (o)}<option value={String(o)}>{o} %</option>{/each}
          </select>
          <span class="name top">Lines</span>
          <Segments label="Lines on the surface" options={drawing} value={look?.lines ?? "none"} onchange={(lines) => session.adjustLook(entry.id, { lines })} />
          {#if look?.lines === "contours"}
            <span class="name">Every</span>
            <div class="with">
              <NumberField label="Distance of the contours" value={look.step} step={look.step} onchange={(v) => v > 0 && session.adjustLook(entry.id, { contourStep: v }, "contours")} />
              <label class="check"><input type="checkbox" checked={entry.look.contourStep === null} onchange={(e) => session.adjustLook(entry.id, { contourStep: e.currentTarget.checked ? null : look.step })} />Auto</label>
            </div>
          {/if}
        </div>
      </section>
      {@render colours()}
      <section class="sec">
        <h2>Grid of the computation</h2>
        <div class="set">
          <span class="name">Cells</span>
          <div class="with">
            <NumberField label="Cells along the longest side, {LEAST_CELLS} to {MOST_CELLS}" value={cells} step={10} onchange={(v) => session.adjustLook(entry.id, { cells: Math.min(MOST_CELLS, Math.max(LEAST_CELLS, Math.round(v))) }, "cells")} />
            <label class="check"><input type="checkbox" checked={entry.look.cells === null} onchange={(e) => session.adjustLook(entry.id, { cells: e.currentTarget.checked ? null : cells })} />Auto</label>
          </div>
        </div>
        {#if (status?.kind === "surface" ? status.needs : status?.kind === "refused" ? status.megabytes : null) != null}
          <button type="button" class="btn wide" onclick={() => session.space.agree(entry.id)}>Compute with {memory.toLocaleString("en")} MB</button>
        {/if}
        <p class="m s">Along the longest side of the box. {#if memory > 100}About {memory.toLocaleString("en")} MB of memory.{" "}{/if}{result ? `Now ${result.settings.cells.slice(0, result.form === "height" ? 2 : 3).join(" × ")} cells, ${count(result.triangles.length / 3, "triangle")}.` : ""} Twice as many cells take about {formula?.form === "height" ? "four" : "eight"} times as long.</p>
      </section>
    {/if}
    {#if !entry.shape}
      <section class="sec">
        <h2>Box</h2>
        <div class="box">
          {#each ["x", "y", "z"] as const as axis (axis)}
            <span class="math">{axis}</span>
            <NumberField label="Least {axis}" value={box[`${axis}Min`]} onchange={(v) => side(axis, "Min", v)} />
            <span class="m">to</span>
            <NumberField label="Greatest {axis}" value={box[`${axis}Max`]} onchange={(v) => side(axis, "Max", v)} />
          {/each}
        </div>
        <label class="check"><input type="checkbox" checked={space.autoZ} onchange={(e) => session.changeSpace({ autoZ: e.currentTarget.checked })} />Heights chosen from the surface</label>
        <div class="row">
          <button type="button" class="btn" disabled={!result?.facts.bounds} onclick={() => session.boxOnSurfaces(true)}>Fit to the surface</button>
          <button type="button" class="btn" onclick={() => session.boxOnSurfaces(false)}>First box</button>
        </div>
      </section>
      {@render view()}
      <section class="sec">
        <h2>Axes</h2>
        <div class="set">
          <span class="name">Show</span>
          <Segments label="Axes" options={[["box", "Box"], ["cross", "Cross"], ["none", "None"]] as const satisfies readonly (readonly [Axes, string])[]} value={space.axes} onchange={(axes) => session.changeSpace({ axes })} />
          <span class="name">Scale</span>
          <Segments label="Scale of the axes" options={[["true", "True"], ["fit", "Fit each axis"]]} value={isFitted(space.scale, box) ? "fit" : "true"} onchange={(scale) => session.changeSpace({ scale })} />
          {#if scaleNote(space.scale, box)}<span></span><p class="m s">{scaleNote(space.scale, box)}</p>{/if}
        </div>
      </section>
    {:else}
      {@render view()}
    {/if}
    {@render origin()}
  </div>
  {@render foot()}
{:else}
  {#if headed}<div class="head"><h2>No surface</h2></div>{/if}
  <div class="scroll"><Typing space /></div>
{/if}

{#snippet facts()}
  {#if result}
    <section class="sec">
      <h2>Whole surface{#if section}, uncut{/if}</h2>
      <dl class="kv" data-test="facts">
        {#if result.form === "surface"}
          <dt>Mesh</dt><dd>{result.facts.bounds === null ? "empty" : result.facts.closed ? "closed" : "open"}</dd>
          {#if result.facts.components > 1}<dt>Parts</dt><dd>{count(result.facts.components)}</dd>{/if}
          {#if result.facts.holes !== null}<dt>Holes (genus)</dt><dd>{result.facts.holes}</dd>{/if}
        {/if}
        <dt>Area</dt><dd>about {number(result.facts.area, 4)}</dd>
        {#if result.facts.volume !== null}<dt>Volume</dt><dd>about {number(Math.abs(result.facts.volume), 4)}</dd>{/if}
        {#if result.form === "height" && result.facts.bounds}<dt>Heights on the grid</dt><dd>{number(result.facts.bounds.zMin, 4)} to {number(result.facts.bounds.zMax, 4)}</dd>{/if}
      </dl>
      <p class="m s">These numbers belong to the triangles inside the box.</p>
    </section>
  {/if}
{/snippet}

{#snippet colours()}
  <section class="sec">
    <div class="set">
      <span class="name">Colour</span>
      <div class="swatches" role="group" aria-label="Colour">
        {#each [1, 2, 3, 4, 5, 6] as c (c)}
          <button type="button" aria-label="Colour {c}, {colourName(settings.colours[curveNames[c - 1]])}" title={colourName(settings.colours[curveNames[c - 1]])} aria-pressed={entry!.colour === c} onclick={() => session.adjust(entry!.id, { colour: c })}>
            <i data-curve={c}></i>
          </button>
        {/each}
      </div>
    </div>
  </section>
{/snippet}

{#snippet foot()}
  <div class="foot">
    <button type="button" class="btn" onclick={() => (session.dialog = "export")}><Icon name="export" />Export</button>
  </div>
{/snippet}

<style>
  .set .top {
    align-self: start;
    line-height: var(--ctl);
  }
  .wide {
    width: 100%;
    margin-top: 12px;
    white-space: normal;
  }
  .unit,
  .with {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .with > :global(input) {
    flex: 1;
    min-width: 0;
  }
  .box {
    display: grid;
    grid-template-columns: 1.25rem minmax(0, 1fr) auto minmax(0, 1fr);
    gap: 8px;
    align-items: center;
  }
  .math {
    font: italic 400 1.15em var(--math);
  }
  .row {
    flex-wrap: wrap;
    margin-top: 6px;
  }
  .basis {
    padding: 2px 0 0 1.5rem;
    color: var(--ink2);
    font-size: var(--fs-s);
  }
  .basis li + li {
    margin-top: 4px;
  }
  .note {
    display: grid;
    grid-template-columns: 1.5rem minmax(0, 1fr);
    gap: 10px;
    margin-top: 8px;
    color: var(--ink2);
    line-height: 1.35;
  }
  .note > :global(svg) {
    justify-self: center;
  }
  .origin {
    padding-left: 1.5rem;
    overflow-wrap: anywhere;
  }
  .kv + p {
    margin-top: 6px;
  }
  .sec > :global(.say) {
    margin-top: 4px;
  }
</style>
