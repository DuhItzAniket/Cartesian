<script lang="ts">
  import { untrack } from "svelte";
  import { files } from "#files";
  import type { Part } from "../files/types.ts";
  import { savedFiles, severalDialogs } from "../files/words.ts";
  import { palettes } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import { cellsCsv, columns, escape, MILLIMETRES, MOST_ROWS, withResolution, type Column } from "../plot/figure.ts";
  import { count } from "../plot/words.ts";
  import { shapeTitle } from "../project/space.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import { surfacesOf } from "../space/from-session.ts";
  import { paint, toSvg, widthOf, type Mark } from "../space/marks.ts";
  import { meshOf, meshOfSolid, middleOf, moved, obj, stl, tooFarForStl } from "../space/mesh.ts";
  import { scaleNote } from "../space/heights.ts";
  import { heightFor, sectionName, shapePicture, surfacePicture, type PictureStyle } from "../space/scene.ts";
  import { cutCsv, frameOf, planeWords } from "../space/section.ts";
  import { SurfacePainter } from "../space/surface-gl.ts";
  import { atMost, degrees, missing, number, onlyRounding, seenFrom } from "../space/words.ts";
  import Check from "./Check.svelte";
  import ExportFrame from "./ExportFrame.svelte";
  import FigureSize from "./FigureSize.svelte";
  import Resolution from "./Resolution.svelte";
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
  let column = $state<Column>("one");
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
  /** The preview, and its width in the units of the page. */
  let sheet = $state<HTMLCanvasElement>();
  let shownWidth = $state(0);

  const all = $derived(surfacesOf(session));
  const surfaces = $derived(all.surfaces.filter((s) => !s.stale));
  const ready = $derived(session.settled && !session.busy);
  const entryOf = (id: number) => session.entries.find((e) => e.id === id)!;
  /** The surface of which the mesh is saved. */
  let chosen = $state(untrack(() => session.selected));
  const mesh = $derived(surfaces.find((s) => s.id === chosen) ?? surfaces[0] ?? null);

  /** The numbers of STL are too coarse for this mesh where it lies. */
  const far = $derived(!shape && mesh !== null && tooFarForStl(mesh.result));

  const millimetres = $derived(column === "other" ? other : columns[column]);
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
  const measure = (text: string, font?: "name") => widthOf(measurer, text, fontSize, font);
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

  // Preview: the finished figure, drawn smaller by the browser.
  const fitted = ({ width, height }: { width: number; height: number }) => Math.max(60, Math.min(width, height / proportion));
  let previewed = 0;
  $effect(() => {
    void [style, ready, surfaces, shaped, pane, all.cuts, shownWidth];
    if (!sheet || what === "data") return;
    const canvas = sheet;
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

  /** The table as text. `few`: its first lines only, for the preview. */
  function tableFile(few = false): string | Uint8Array<ArrayBuffer> {
    const frame = frameOf(section!, session.project.space.box);
    if (table === "line") return cutCsv(cutLines, `Section ${sectionName(section!)}: lines from the triangles of the mesh, a preview. Points of one line follow each other.\n${caption}`);
    const list = few ? enclosed.slice(0, 1).map(({ number, result }) => ({ number, result: { ...result, cells: result.cells.slice(0, 64), markedCells: Math.min(32, result.markedCells) } })) : enclosed;
    return cellsCsv(list, [`Undecided cells of the section ${sectionName(section!)}: every point of its curve in the box lies in one of them.`, planeWords(frame), caption].filter(Boolean).join("\n"), frame.names);
  }
  const firstLines = $derived.by(() => {
    if (what !== "data" || !section || !possible) return "";
    const text = tableFile(true);
    return (typeof text === "string" ? text : new TextDecoder().decode(text)).split("\n", 18).join("\n");
  });

  async function save() {
    saving = true;
    problem = "";
    try {
      const { title } = session.project;
      // Everything is made before the first file is written, so that a failure leaves no half of a set.
      const parts: Part[] = [];
      if (what === "mesh") parts.push({ ending: meshFormat, content: meshFile() });
      else if (what === "data") {
        parts.push({ ending: "csv", content: tableFile() });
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

  /** What the file does not hold, or why it cannot be saved yet. */
  const status = $derived.by(() => {
    if (!ready) return "The picture is not finished yet.";
    if (what !== "figure") return "";
    if (format === "png") return `${Math.round((millimetres / 25.4) * resolution)} × ${Math.round((millimetres / 25.4) * resolution * proportion)} px`;
    return shape ? "Font not embedded" : "Surface as image, font not embedded";
  });
  /** What is in the mesh or the table, with its limits. */
  const facts = $derived.by<readonly string[]>(() => {
    if (what === "mesh") {
      const unit = `${meshFormat.toUpperCase()} names no unit.`;
      if (shape) return [shaped?.slice?.dimension === 3 ? `Slice, closed solid, ${count(shaped.slice.counts[2], "face")}.` : "The slice is no solid.", unit];
      if (!mesh) return ["No surface."];
      const { triangles, facts } = mesh.result;
      return [`${count(triangles.length / 3, "triangle")}, uncut, ${facts.closed ? "closed" : "open: no solid"}.`, missing(mesh.result), unit];
    }
    if (!section) return ["No section."];
    if (table === "line") return [`${count(cutLines.reduce((sum, c) => sum + c.cut.segments.length / 6, 0), "segment")}. Preview: from the triangles, not from the formula.`];
    return [`${count(rows, "cell")}. Every point of the exact curve in the box lies in one of them.`, ...(rows > MOST_ROWS ? [`A table holds ${count(MOST_ROWS)}.`] : [])];
  });
</script>

<ExportFrame
  title="Export"
  {layout}
  {status}
  {problem}
  caption={what === "figure" ? text : undefined}
  oncaption={(t) => (ownCaption = t)}
  {button}
  disabled={!ready || saving || !possible}
  onsave={save}
  onclose={() => (session.dialog = null)}
>
  {#snippet desk(room)}
    {#if what === "data"}
      <div class="table"><pre aria-label="First lines of the table">{firstLines}</pre></div>
    {:else}
      {const width = $derived(fitted(room))}
      <div class="sheet" role="img" aria-label="Preview of the figure">
        <canvas bind:this={sheet} bind:clientWidth={shownWidth} style:width="{width}px" style:height="{width * proportion}px"></canvas>
      </div>
      {#if what === "figure"}<p class="s m" data-test="figure-size">{Math.round(millimetres)} mm × {Math.round(millimetres * proportion)} mm</p>{/if}
    {/if}
  {/snippet}
  {#snippet options()}
    <div class="whole">
      <Segments label="What to save" options={shape ? [["figure", "Figure"], ["mesh", "3D shape"]] : [["figure", "Figure"], ["mesh", "3D shape"], ["data", "Data"]]} value={what} onchange={(v) => (what = v)} />
    </div>
    {#if what === "figure"}
      <span class="name">Format</span>
      <Segments label="Format" options={[["svg", "SVG"], ["png", "PNG"]]} value={format} onchange={(v) => (format = v)} />
      {#if format === "png" || !shape}<Resolution bind:value={resolution} />{/if}
      {#if shape}
        <span class="name">Picture</span>
        <Segments label="Picture of the shape" options={[["projection", "Projection"], ["slice", "Slice"]]} value={pane} onchange={(v) => (pane = v)} />
      {/if}
      <FigureSize bind:column bind:other />
      <label class="name" for="points">Text</label>
      <select id="points" class="field" bind:value={points}>
        {#each [6, 7, 8, 9, 10, 12] as p (p)}<option value={p}>{p} pt</option>{/each}
      </select>
      <span class="name">Colour</span>
      <Segments label="Colour" options={[["colour", "Colour"], ["grey", "Greyscale"]]} value={ink} onchange={(v) => (ink = v)} />
      <span class="name top">Show</span>
      <div class="two">
        {#if !shape}<Check name="Axes" bind:checked={withAxes} disabled={session.project.space.axes === "none"}>Axes</Check>{/if}
        <Check name={shape ? "Scale" : "Colour bar"} bind:checked={withBar}>{shape ? "Scale" : "Colour bar"}</Check>
        {#if section && !shape}<Check name="Name of the section" bind:checked={withHandle}>Section</Check>{/if}
      </div>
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
        <span class="name">Place</span>
        <Check name="Move the middle of the box to the origin" bind:checked={toOrigin}>Move the middle of the box to the origin</Check>
      {/if}
    {:else}
      <span class="name">Table</span>
      <Segments label="Table" options={[["line", "Cut line", "Points of the cut line, x, y and z"], ["cells", "Undecided cells", "Undecided cells of the plotter"]]} value={table} onchange={(v) => (table = v)} />
    {/if}
    {#if what !== "figure"}
      <div class="whole facts m">
        {#each facts as fact (fact)}<p>{fact}</p>{/each}
        {#if what === "mesh" && meshFormat === "stl" && far && !toOrigin}<p class="bad"><b>STL has seven digits: so far from the origin corners move, and some triangles turn over.</b></p>{/if}
      </div>
    {/if}
    <span class="name top">Files</span>
    <div class="two">
      {#if what === "figure"}<Check name="Caption as a text file" bind:checked={also.caption}>Caption</Check>{/if}
      <Check name="Project file, to repeat it" bind:checked={also.project}>Project</Check>
      {#if severalDialogs(files, [what === "figure" && also.caption, also.project])}<p class="s m whole" data-test="dialogs">One dialog per file</p>{/if}
    </div>
  {/snippet}
</ExportFrame>

<style>
  .sheet {
    background: var(--sheet);
    padding: 18px;
  }
  .table {
    width: calc(100% - 32px);
    padding: 12px 14px;
    background: var(--paper);
  }
  /* Long lines fade out at the end, so that nobody takes the visible part for all of them. */
  pre {
    margin: 0;
    overflow: hidden;
    mask-image: linear-gradient(to left, transparent, currentColor 2rem);
    color: var(--ink2);
    font: 0.8125rem/1.5 ui-monospace, Menlo, Consolas, monospace;
  }
  .facts {
    display: grid;
    gap: 4px;
    line-height: 1.35;
  }
  .bad {
    color: var(--bad);
  }
  :global([data-layout="phone"]) .sheet {
    padding: 8px;
  }
</style>
