<script lang="ts">
  import { untrack } from "svelte";
  import { files } from "#files";
  import type { Part } from "../files/types.ts";
  import { placeOfFiles, savedFiles } from "../files/words.ts";
  import { palettes } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import { PLOT_FONT } from "../plot/draw.ts";
  import { cellsCsv, escape, MILLIMETRES, MOST_ROWS, withResolution } from "../plot/figure.ts";
  import { count } from "../plot/words.ts";
  import { shapeTitle } from "../project/space.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import { surfacesOf } from "../space/from-session.ts";
  import { NAME_FONT, paint, toSvg, type Mark } from "../space/marks.ts";
  import { meshOf, meshOfSolid, middleOf, moved, obj, stl, tooFarForStl } from "../space/mesh.ts";
  import { scaleNote } from "../space/heights.ts";
  import { heightFor, sectionName, shapePicture, surfacePicture, type PictureStyle } from "../space/scene.ts";
  import { cutCsv, frameOf, planeWords } from "../space/section.ts";
  import { SurfacePainter } from "../space/surface-gl.ts";
  import { atMost, degrees, missing, number, onlyRounding, seenFrom } from "../space/words.ts";
  import Dialog from "./Dialog.svelte";
  import NumberField from "./NumberField.svelte";
  import Segments from "./Segments.svelte";

  let { session, layout }: { session: Session; layout: string } = $props();
  const POINT = 96 / 72;
  const shape = $derived(session.shapeShown);
  const shaped = $derived(shape ? session.space.shapeOf(shape.id) : null);
  const section = $derived(session.project.space.section);

  let what = $state<"figure" | "mesh" | "data">("figure");
  let format = $state<"svg" | "png">("svg");
  let meshFormat = $state<"stl" | "obj">("stl");
  let table = $state<"line" | "cells">("line");
  let column = $state<"one" | "two" | "other">("one");
  let other = $state(120);
  let points = $state(7);
  let resolution = $state(300);
  let ink = $state<"colour" | "grey">("colour");
  let withAxes = $state(true);
  let withBar = $state(true);
  let withHandle = $state(false);
  let pane = $state<"projection" | "slice">(untrack(() => session.shapePicture));
  // Where every file asks for its own place, one file is enough at first; an SVG file contains the caption.
  let also = $state({ caption: files.asksOnce, project: files.asksOnce });
  let ownCaption = $state<string | null>(null);
  let problem = $state("");
  let saving = $state(false);
  let toOrigin = $state(false);
  let room = $state(0);
  let high = $state(0);
  let desk = $state<HTMLCanvasElement>();

  const all = $derived(surfacesOf(session));
  const surfaces = $derived(all.surfaces.filter((s) => !s.stale));
  const ready = $derived(session.settled && !session.busy);
  const entryOf = (id: number) => session.entries.find((e) => e.id === id)!;
  /** The surface of which the mesh is saved. */
  let chosen = $state(untrack(() => session.selected));
  const mesh = $derived(surfaces.find((s) => s.id === chosen) ?? surfaces[0] ?? null);

  /** The numbers of STL are too coarse for this mesh where it lies. */
  const far = $derived(!shape && mesh !== null && tooFarForStl(mesh.result));

  const millimetres = $derived(column === "one" ? 86 : column === "two" ? 178 : other);
  /** The whole box is shown, as large as it fits, and not a part of it. */
  const complete = $derived.by(() => {
    const { zoom, right, down } = session.project.space.camera;
    return !shape && zoom === 1 && right === 0 && down === 0;
  });
  /** As high as the box needs, or as on the screen, but not wider than twice the height. */
  const proportion = $derived.by(() => {
    const seen = session.spaceSize;
    const width = millimetres * MILLIMETRES;
    if (complete) return heightFor(session.project, surfaces, { ...look, size: { width, height: width } }) / width;
    if (!seen) return 0.75;
    const wide = shape && seen.width >= 560 ? seen.width / 2 : seen.width;
    return Math.min(1.4, Math.max(0.5, seen.height / wide));
  });
  const size = $derived({ width: millimetres * MILLIMETRES, height: millimetres * MILLIMETRES * proportion });
  const chosenColours = $derived((ink === "grey" ? palettes.grey : settings.palette).light);
  /** Nearly white would be seen as a pale rectangle on paper. A ground that somebody chose stays. */
  const colours = $derived(/^#f[0-9a-f]f[0-9a-f]f[0-9a-f]$/i.test(chosenColours.paper) ? { ...chosenColours, paper: "#ffffff" } : chosenColours);
  const fontSize = $derived(points * POINT);

  const measurer = document.createElement("canvas").getContext("2d")!;
  const measure = (text: string, font?: "name") => {
    measurer.font = font ? `italic ${fontSize}px ${NAME_FONT}` : `${fontSize}px ${PLOT_FONT}`;
    return measurer.measureText(text).width;
  };
  const look = $derived<Omit<PictureStyle, "size">>({
    colours, fontSize, measure, line: 0.9, cutWidth: 2.2, flatBar: false, showAxes: withAxes, showBar: withBar, showHandle: withHandle,
  });
  const style = $derived<PictureStyle>({ ...look, size, fit: complete ? "this view" : "every view" });

  const caption = $derived.by(() => {
    const { camera, box } = session.project.space;
    const values = session.parameters.map(({ parameter: p }) => `${p.name} = ${String(p.value).replace("-", "\u2212")}`);
    const note = scaleNote(session.project.space.scale, box);
    const seen = `Seen ${seenFrom(camera)}, ${camera.perspective ? "in perspective" : "in parallel projection"}.`;
    if (shape && shaped) {
      const { dimension, circumradius, eye = 0, slices = [] } = shaped.settings;
      const turns = shape.shape!.turns.map((t) => `${t.from + 1}\u2013${t.to + 1} by ${degrees(t.angle)}`);
      return [
        `${shapeTitle(shape.shape!)}, corners at the distance ${number(circumradius)} from the centre${turns.length > 0 ? `, turned in the planes of the axes ${turns.join(", ")}` : ""}.`,
        pane === "slice" ? `Slice at ${slices.map((v) => number(v)).join(", ")} along ${dimension === 4 ? "the fourth direction" : "the hidden directions"}.` : eye > 0 ? `Projected from the distance ${number(eye)} along the hidden directions.` : "Parallel projection along the hidden directions.",
        seen,
        `Spissitude ${session.engineVersion}.`,
      ].join(" ");
    }
    const list = surfaces.map((s) => `${session.lineOf(entryOf(s.id))}${surfaces.length > 1 ? ` (${session.numberOf(s.id)})` : ""}`);
    const joinedList = list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : (list[0] ?? "");
    const ends = (["x", "y", "z"] as const).map((a) => `${a} ${number(box[`${a}Min`])} to ${number(box[`${a}Max`])}`).join(", ");
    const how = surfaces.map(({ id, result }) => {
      const cells = result.settings.cells.slice(0, result.form === "height" ? 2 : 3).join(" \u00d7 ");
      const { largestDeviation, testPoints } = result.facts;
      const far = result.evidence !== "Measured" ? ", distance to the formula not measured" : `, ${onlyRounding(result) ? "only rounding errors" : `at most ${atMost(largestDeviation!)}`} from the formula at ${count(testPoints)} test points`;
      return `${surfaces.length > 1 ? `Surface ${session.numberOf(id)}: mesh` : "Mesh"} from ${cells} cells${far}. ${missing(result)}`;
    });
    const contours = surfaces.filter((s) => s.lines === "contours").map((s) => number(s.step));
    const cut = section && `Section ${sectionName(section)}, ${all.cuts.length > 0 && all.cuts.every((c) => c.enclosed) ? "curve enclosed by interval subdivision" : "drawn from the triangles"}.`;
    return [
      `${surfaces.length > 1 ? "Surfaces" : "Surface"} ${joinedList}${values.length > 0 ? `, with ${values.join(", ")}` : ""}.`,
      `Box: ${ends}${note ? `, ${note}` : ""}.`,
      contours.length > 0 ? `Contours every ${[...new Set(contours)].join(", ")}.` : "",
      cut || "",
      ...how,
      seen,
      `Applicate ${session.engineVersion}.`,
    ].filter(Boolean).join(" ");
  });
  const text = $derived(ownCaption ?? caption);

  /** The figure with so many pixels per unit: everything behind, the surface, and everything before it. */
  function drawn(ratio: number): { back: Mark[]; front: Mark[]; image: HTMLCanvasElement | null } {
    if (shape) {
      if (!shaped) throw new Error("The shape is not computed yet.");
      return { back: [], front: shapePicture(pane, session.project, shape.colour, shaped, style).marks, image: null };
    }
    const picture = surfacePicture(session.project, surfaces, all.cuts, style);
    const [w, h] = [Math.round(size.width * ratio), Math.round(size.height * ratio)];
    if (w * h > 36e6) throw new Error("The picture would have more than 36 million pixels. Choose a smaller width or resolution.");
    const image = document.createElement("canvas");
    [image.width, image.height] = [w, h];
    const context = image.getContext("2d");
    if (!context) throw new Error("The picture is too large for this device. Choose a smaller width or resolution.");
    const painter = new SurfacePainter(document.createElement("canvas"));
    try {
      painter.drawInto(context, picture.scene, ratio);
    } finally {
      painter.dispose();
    }
    return { back: picture.back, front: picture.front, image };
  }

  function whole(ratio: number): HTMLCanvasElement {
    const { back, front, image } = drawn(ratio);
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = [Math.round(size.width * ratio), Math.round(size.height * ratio)];
    const context = canvas.getContext("2d")!;
    context.fillStyle = colours.paper;
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    paint(context, back);
    if (image) context.drawImage(image, 0, 0, size.width, size.height);
    paint(context, front);
    return canvas;
  }

  const png = async (canvas: HTMLCanvasElement) => {
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("The picture is too large for this device. Choose a smaller width or resolution.");
    return new Uint8Array(await blob.arrayBuffer());
  };

  async function svg(): Promise<string> {
    const { back, front, image } = drawn(resolution / 96);
    const [w, h] = [size.width, size.height].map((v) => String(Number(v.toFixed(3))));
    const address = image && (await dataUrl(await png(image)));
    return [
      `<svg xmlns="http://www.w3.org/2000/svg" width="${Number(millimetres.toFixed(3))}mm" height="${Number((millimetres * proportion).toFixed(3))}mm" viewBox="0 0 ${w} ${h}">`,
      `<title>${escape(session.project.title)}</title>`,
      `<desc>${escape(text)}</desc>`,
      `<clipPath id="picture"><rect width="${w}" height="${h}"/></clipPath>`,
      `<g clip-path="url(#picture)">`,
      `<rect width="${w}" height="${h}" fill="${colours.paper}"/>`,
      ...toSvg(back),
      ...(address ? [`<image width="${w}" height="${h}" href="${address}"/>`] : []),
      ...toSvg(front),
      "</g>",
      "</svg>",
      "",
    ].join("\n");
  }

  const dataUrl = (bytes: Uint8Array<ArrayBuffer>) =>
    new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result as string);
      reader.onerror = () => reject(new Error("The picture could not be put into the drawing."));
      reader.readAsDataURL(new Blob([bytes], { type: "image/png" }));
    });

  // Preview: the finished figure, drawn smaller by the browser. Beside the options it also has to fit into the height,
  // with its border and the line below it.
  const shownHeight = $derived(layout === "phone" ? 220 : layout === "upright" ? 500 : Math.max(60, Math.min(500, high - 110)));
  const shownWidth = $derived(Math.max(60, Math.min(room - 56, layout === "phone" ? 260 : 540, shownHeight / proportion)));

  /** The field is as high as its text, so that it needs no scrollbar beside the one of the options. */
  function fieldHeight(field: HTMLTextAreaElement) {
    void [text, room, settings.textScale];
    field.style.height = "0";
    field.style.height = `${field.scrollHeight + field.offsetHeight - field.clientHeight}px`;
  }
  let previewed = 0;
  $effect(() => {
    void [style, ready, surfaces, shaped, pane, all.cuts];
    if (!desk || room === 0 || what === "data") return;
    const canvas = desk;
    cancelAnimationFrame(previewed);
    previewed = requestAnimationFrame(() => {
      try {
        const picture = whole(Math.max(1, (shownWidth / size.width) * Math.min(devicePixelRatio, 2)));
        [canvas.width, canvas.height] = [picture.width, picture.height];
        canvas.getContext("2d")!.drawImage(picture, 0, 0);
        problem = "";
      } catch (error) {
        problem = messageOf(error);
      }
    });
    return () => cancelAnimationFrame(previewed);
  });

  const enclosed = $derived(all.cuts.flatMap((c) => (c.enclosed ? [{ number: session.numberOf(c.id), result: c.enclosed }] : [])));
  const cutLines = $derived(all.cuts.flatMap((c) => (c.cut ? [{ number: session.numberOf(c.id), cut: c.cut }] : [])));
  const rows = $derived(enclosed.reduce((sum, c) => sum + c.result.markedCells, 0));

  function meshFile(): Uint8Array<ArrayBuffer> {
    const note = `${session.project.title}\n${caption}`;
    if (shape) {
      if (shaped?.slice?.dimension !== 3) throw new Error("The slice is no solid, so there is no shape to save.");
      const solid = meshOfSolid(shaped.slice);
      return meshFormat === "stl" ? stl(solid, session.project.title) : obj(solid, note);
    }
    if (!mesh) throw new Error("There is no surface to save.");
    const whole = meshOf(mesh.result);
    const own = meshFormat === "stl" && far && toOrigin ? moved(whole, middleOf(mesh.result.settings.box)) : whole;
    return meshFormat === "stl" ? stl(own, session.project.title) : obj(own, note);
  }

  async function save() {
    saving = true;
    problem = "";
    try {
      const { title } = session.project;
      // Everything is made before the first file is written, so that a failure leaves no half of a set.
      const parts: Part[] = [];
      if (what === "mesh") parts.push({ ending: meshFormat, content: meshFile() });
      else if (what === "data") {
        const frame = section && frameOf(section, session.project.space.box);
        const content =
          table === "line"
            ? cutCsv(cutLines, `Section ${sectionName(section!)}: lines from the triangles of the mesh, a preview. Points of one line follow each other.\n${caption}`)
            : cellsCsv(enclosed, [`Undecided cells of the section ${sectionName(section!)}: every point of its curve in the box lies in one of them.`, planeWords(frame!), caption].filter(Boolean).join("\n"), frame!.names);
        parts.push({ ending: "csv", content });
      } else {
        parts.push({ ending: format, content: format === "svg" ? await svg() : withResolution(await png(whole(resolution / 96)), resolution / 25.4) });
        if (also.caption) parts.push({ ending: "txt", content: `${text}\n` });
      }
      if (also.project) parts.push({ ending: "cartesian", content: session.text() });
      const saved = await files.save(title, parts);
      if (!saved) return;
      session.dialog = null;
      session.say(savedFiles(files, saved));
    } catch (error) {
      problem = messageOf(error);
    } finally {
      saving = false;
    }
  }
  const possible = $derived(what === "data" ? (table === "line" ? cutLines.length > 0 : enclosed.length > 0 && rows <= MOST_ROWS) : what === "mesh" ? (shape ? shaped?.slice?.dimension === 3 : mesh !== null && mesh.result.triangles.length > 0) : shape ? shaped !== null : surfaces.length > 0);
  const button = $derived(`Save ${(what === "figure" ? format : what === "mesh" ? meshFormat : "csv").toUpperCase()}`);
</script>

<Dialog title="Export" kind="page" onclose={() => (session.dialog = null)}>
  <div class="columns">
    <div class="desk" bind:clientWidth={room} bind:clientHeight={high}>
      {#if what === "data"}
        <p class="data">A table with the section {section ? sectionName(section) : ""} as text.</p>
      {:else if room > 0}
        <div class="sheet" role="img" aria-label="Preview of the figure"><canvas bind:this={desk} style:width="{shownWidth}px" style:height="{shownWidth * proportion}px"></canvas></div>
        {#if what === "figure"}
          <p class="s m">
            <span data-test="figure-size">{Math.round(millimetres)} mm × {Math.round(millimetres * proportion)} mm</span>
            <span>shown at {Math.round((shownWidth / size.width) * 100)} %</span>
          </p>
        {/if}
      {/if}
    </div>
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div class="options" tabindex="0" role="group" aria-label="Choices for the export">
      <div class="set">
        <span class="name">Save</span>
        <Segments label="What to save" options={shape ? [["figure", "Figure"], ["mesh", "3D shape"]] : [["figure", "Figure"], ["mesh", "3D shape"], ["data", "Data"]]} value={what} onchange={(v) => (what = v)} />
        {#if what === "figure"}
          <span class="name">Format</span>
          <Segments label="Format" options={[["svg", "SVG"], ["png", "PNG"]]} value={format} onchange={(v) => (format = v)} />
          {#if format === "png" || !shape}
            <label class="name" for="resolution">{format === "png" ? "Resolution" : "Surface"}</label>
            <select id="resolution" class="field" bind:value={resolution}>
              {#each [150, 300, 600] as r (r)}<option value={r}>{r} pixels per inch</option>{/each}
            </select>
          {/if}
        {:else if what === "mesh"}
          <span class="name">Format</span>
          <Segments label="Format" options={[["stl", "STL"], ["obj", "OBJ"]]} value={meshFormat} onchange={(v) => (meshFormat = v)} />
          {#if !shape && surfaces.length > 1}
            <label class="name" for="which">Surface</label>
            <select id="which" class="field" value={String(mesh?.id)} onchange={(e) => (chosen = Number(e.currentTarget.value))}>
              {#each surfaces as s (s.id)}<option value={String(s.id)}>{session.numberOf(s.id)}: {session.lineOf(entryOf(s.id))}</option>{/each}
            </select>
          {/if}
          {#if meshFormat === "stl" && far}
            <span class="name top">Place</span>
            <label class="check"><input type="checkbox" bind:checked={toOrigin} />Move the middle of the box to the origin</label>
          {/if}
        {:else}
          <span class="name top">Table</span>
          <div class="choices">
            <label class="check"><input type="radio" name="table" value="line" bind:group={table} disabled={!section} />Points of the cut line, x, y and z</label>
            <label class="check"><input type="radio" name="table" value="cells" bind:group={table} disabled={enclosed.length === 0} />Undecided cells of the plotter</label>
          </div>
        {/if}
      </div>
      {#if what === "figure"}
        <div class="set">
          {#if shape}
            <span class="name">Picture</span>
            <Segments label="Picture of the shape" options={[["projection", "Projection"], ["slice", "Slice"]]} value={pane} onchange={(v) => (pane = v)} />
          {:else}
            <span class="name">View</span>
            <p>As on screen<br /><span class="s m">Direction {number(session.project.space.camera.direction, 4)}°, elevation {number(session.project.space.camera.elevation, 4)}°, {session.project.space.camera.perspective ? "perspective" : "parallel"}</span></p>
          {/if}
        </div>
        <div class="set">
          <span class="name">Width</span>
          <div>
            <Segments label="Width" options={[["one", "One column"], ["two", "Two columns"], ["other", "Other"]]} value={column} onchange={(v) => (column = v)} />
            {#if column === "other"}
              <div class="row other"><NumberField label="Width in millimetres" value={other} onchange={(v) => (other = Math.min(1000, Math.max(20, v)))} /><span class="m">mm</span></div>
            {:else}<p class="s m">86 mm; two columns are 178 mm</p>{/if}
          </div>
          <span class="name">Text</span>
          <select class="field" aria-label="Size of the text" bind:value={points}>
            {#each [6, 7, 8, 9, 10, 12] as p (p)}<option value={p}>{p} pt</option>{/each}
          </select>
          <span class="name">Colour</span>
          <Segments label="Colour" options={[["colour", "Colour"], ["grey", "Greyscale"]]} value={ink} onchange={(v) => (ink = v)} />
        </div>
        <div class="set">
          <span class="name top">Show</span>
          <div class="two">
            {#if !shape}<label class="check"><input type="checkbox" bind:checked={withAxes} disabled={session.project.space.axes === "none"} />Axes</label>{/if}
            <label class="check"><input type="checkbox" bind:checked={withBar} />{shape ? "Scale" : "Colour bar"}</label>
            {#if section && !shape}<label class="check"><input type="checkbox" bind:checked={withHandle} />Name of the section</label>{/if}
          </div>
        </div>
        <div class="set">
          <span class="name top">Caption</span>
          <div>
            <label class="check"><input type="checkbox" bind:checked={also.caption} />Save it as a text file</label>
            <textarea class="field" aria-label="Caption" value={text} {@attach fieldHeight} oninput={(e) => (ownCaption = e.currentTarget.value)}></textarea>
          </div>
        </div>
      {:else}
        <p class="about m">
          {#if what === "mesh"}
            {#if shape}The slice as a closed solid, {shaped?.slice?.dimension === 3 ? count(shaped.slice.counts[2], "face") : "not available here"}.
            {:else if mesh}{count(mesh.result.triangles.length / 3, "triangle")} of the whole surface, uncut. {mesh.result.facts.closed ? "The mesh is closed." : "The mesh is open; a printer needs a closed one."} {missing(mesh.result)}{" "}{#if meshFormat === "stl" && far && !toOrigin}<b>STL has seven digits. So far from the origin, corners move by a noticeable part of a triangle, and some triangles turn over.</b> Move the shape to the origin, or take OBJ.{/if}{/if}
            Lengths are those of the equation; {meshFormat === "stl" ? "STL names no unit" : "OBJ names no unit"}.
          {:else if !section}There is no section. Add one with the tool "Section plane".
          {:else if table === "line"}{count(cutLines.reduce((sum, c) => sum + c.cut.segments.length / 6, 0), "segment")} from the triangles. This is a preview: it follows the mesh, not the formula.
          {:else}{count(rows, "cell")}. Every point of the exact curve in the box lies in one of them.{/if}
        </p>
      {/if}
      <div class="set">
        <span class="name top">Also save</span>
        <div>
          <label class="check"><input type="checkbox" bind:checked={also.project} />Project file, to repeat it</label>
          {#if also.project || (also.caption && what === "figure")}
            <p class="s m under">{placeOfFiles(files, what === "figure" ? "figure" : what === "mesh" ? "shape" : "table")}</p>
          {/if}
        </div>
      </div>
    </div>
  </div>
  {#snippet footer()}
    <span class="grow s m say-it" role="status">
      {#if problem}<b class="bad">{problem}</b>
      {:else if !ready}The picture is not finished yet.
      {:else if what === "figure"}
        {#if format === "png"}{Math.round((millimetres / 25.4) * resolution)} × {Math.round((millimetres / 25.4) * resolution * proportion)} pixels
        {:else if shape}Vector drawing, text stays text. The font is named and not contained.
        {:else}Axes and text are vectors. The shaded surface with its lines is an image, {resolution} pixels per inch.{/if}
      {/if}
    </span>
    {#if layout !== "phone"}<button type="button" class="btn" onclick={() => (session.dialog = null)}>Cancel</button>{/if}
    <button type="button" class="btn primary" disabled={!ready || saving || !possible} onclick={save}>{button}</button>
  {/snippet}
</Dialog>

<style>
  .columns {
    flex: 1;
    display: grid;
    grid-template: minmax(0, 1fr) / minmax(0, 1fr) 26rem;
    min-height: 0;
  }
  .desk {
    display: grid;
    place-items: center;
    align-content: center;
    gap: 14px;
    min-width: 0;
    background: var(--sunk);
    border-right: 1px solid var(--line);
    padding: 16px 0;
    overflow: hidden;
  }
  .sheet {
    background: var(--sheet);
    padding: 18px;
  }
  .desk p {
    display: flex;
    gap: 16px;
  }
  .options {
    overflow: auto;
    padding: 0 20px;
    scrollbar-width: thin;
    scrollbar-color: var(--edge) transparent;
  }
  .set {
    grid-template-columns: 5.25rem minmax(0, 1fr);
    gap: 8px 12px;
    padding: 11px 0;
    border-bottom: 1px solid var(--line);
  }
  .set:last-child {
    border: 0;
  }
  .set .top {
    align-self: start;
    line-height: var(--ctl);
  }
  .two {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0 10px;
  }
  .other {
    margin-top: 6px;
  }
  textarea {
    display: block;
    padding: 7px 10px;
    font-size: var(--fs-s);
    line-height: 1.38;
    resize: none;
    overflow: hidden;
  }
  .under {
    padding: 0 0 6px 1.75rem;
  }
  .say-it {
    min-width: 12rem;
  }
  .choices {
    display: grid;
  }
  .choices input {
    border-radius: 50%;
  }
  .about,
  .data {
    padding: 11px 0;
    border-bottom: 1px solid var(--line);
  }
  .desk .data {
    border: 0;
    padding: 16px;
  }
  .options:focus-visible {
    outline-offset: -2px;
  }
  .bad {
    color: var(--bad);
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .columns {
    display: block;
    overflow: auto;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .desk {
    border-right: 0;
    border-bottom: 1px solid var(--line);
    padding: 10px 0 8px;
    gap: 6px;
  }
  :global([data-layout="phone"]) .sheet {
    padding: 8px;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .options {
    overflow: visible;
    padding: 0 16px;
  }
  :global([data-layout="phone"]) .set {
    grid-template-columns: 4.25rem minmax(0, 1fr);
  }
</style>
