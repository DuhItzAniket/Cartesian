<script lang="ts">
  import { untrack } from "svelte";
  import { files } from "#files";
  import { curveNames, palettes } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { Part } from "../files/types.ts";
  import { savedFiles, severalDialogs } from "../files/words.ts";
  import { lineOf } from "../formula/text.ts";
  import Check from "../parts/Check.svelte";
  import ExportFrame from "../parts/ExportFrame.svelte";
  import FigureSize from "../parts/FigureSize.svelte";
  import Resolution from "../parts/Resolution.svelte";
  import Segments from "../parts/Segments.svelte";
  import { PLOT_FONT } from "../plot/draw.ts";
  import { columns, MILLIMETRES, withResolution, type Column } from "../plot/figure.ts";
  import { count } from "../plot/words.ts";
  import { messageOf } from "../session.svelte.ts";
  import { number } from "../space/words.ts";
  import type { ViewProps } from "../views.ts";
  import { colourOf, directionsOf } from "./columns.ts";
  import { requestFor } from "./directions.ts";
  import { nameInPicture } from "../formula/letters.ts";
  import { namesAt, runCsv, runSvg, type RunFigure } from "./figure.ts";
  import { RunPainter, type Field } from "./paint.ts";
  import { rowAfter } from "./time.ts";

  let { session, layout }: ViewProps = $props();
  const sim = $derived(session.simulation);
  const POINT = 96 / 72;

  // The run of the moment at which the dialog was opened. It may go on meanwhile.
  const { run, path, camera, size: screen, axes, system, entry, line: said } = untrack(() => sim);

  let format = $state<"svg" | "png">("svg");
  let column = $state<Column>("one");
  let other = $state(120);
  let points = $state(7);
  let line = $state(0.75);
  let resolution = $state(300);
  let ink = $state<"colour" | "grey">("colour");
  const directions = system && axes && directionsOf(system, axes);
  let show = $state({ directions: untrack(() => directions !== null && sim.arrows), numbers: true, names: true, grid: untrack(() => session.project.grid) });
  let also = $state({ caption: files.asksOnce, project: files.asksOnce, rows: false, latex: false });
  let ownCaption = $state<string | null>(null);
  let problem = $state("");
  let saving = $state(false);

  const millimetres = $derived(column === "other" ? other : columns[column]);
  const size = $derived.by(() => {
    const wide = millimetres * MILLIMETRES;
    return { width: wide, height: (wide * (screen?.height ?? 1)) / (screen?.width ?? 1) };
  });
  const own = $derived.by(() => {
    const share = (screen?.width ?? 1) / size.width;
    return camera && { ...camera, across: camera.across * share, upwards: camera.upwards * share };
  });

  let field = $state.raw<Field | null>(null);
  $effect(() => {
    if (!directions || !show.directions || !own || !system) return void (field = null);
    const request = requestFor(system, sim.lines.join("\n"), run!.request.parameters ?? {}, directions, own, size);
    void session.engine.arrows(request).then(
      (answer) => (field = { ...request, arrows: answer.arrows }),
      (error) => (problem = messageOf(error)),
    );
  });

  const caption = $derived.by(() => {
    if (!system || !run || !axes || !entry || !said.claim) return "";
    const lines = system.statements.map((s) => lineOf(s.tree)).join("; ");
    const values = system.parameters.map((name, i) => `${lineOf(system.letters[i])} = ${number(run.request.parameters?.[name] ?? Number.NaN, 15)}`);
    const { part, opened } = run;
    // The time of the last row, which is not the end if the run was stopped or still goes on.
    const last = path && path.count > 0 ? path.rows[(path.count - 1) * path.width] : opened.from;
    const end = part.endedAt ?? last;
    const { word, sentences } = said.claim;
    return [
      `${lines}${values.length > 0 ? `, with ${values.join(", ")}` : ""}.`,
      `${axes.upwards.map((c) => lineOf(c.tree)).join(", ")} over ${lineOf(axes.across.tree)}, ${system.independent} from ${number(opened.from)} to ${number(end)}${part.ended === null ? ` of ${number(opened.end)}` : ""}.`,
      `${word}: ${sentences.join(" ")}`,
      `${part.method}, relative tolerance ${number(entry.tolerance)}, ${count(part.counts.steps, "step")}; the line joins ${count(path?.count ?? 0, "row")}. Engine ${part.engineVersion}.`,
    ].join(" ");
  });
  const text = $derived(ownCaption ?? caption);

  const measure = $derived.by(() => {
    const g = document.createElement("canvas").getContext("2d")!;
    g.font = `${points * POINT}px ${PLOT_FONT}`;
    return (t: string) => g.measureText(t).width;
  });
  const figure = $derived.by<RunFigure | null>(() => {
    if (!own || !axes || !path || !run) return null;
    const colours = ink === "grey" ? palettes.grey.light : settings.palette.light;
    const timed = axes.across.kind === "time";
    const agrees = run.part.evidence === "Preview" ? run.part.agreesUntil : null;
    return {
      camera: own, size, colours, path, field,
      fontSize: points * POINT,
      grid: show.grid,
      across: axes.across.index,
      upwards: axes.upwards.map((c) => ({ column: c.index, colour: colours[curveNames[timed ? colourOf(c) - 1 : 0]], name: "" })),
      dashedFrom: agrees === null ? Infinity : rowAfter(path, agrees),
      lineWidth: line * POINT,
      numbers: show.numbers,
      names: show.names ? [axes.across, axes.upwards].map((c) => [c].flat().map(({ tree }) => lineOf(tree)).join(", ")) as [string, string] : null,
      title: session.project.title,
      caption: text,
    };
  });
  const svg = $derived(figure && runSvg(figure, measure));

  async function png({ size, colours, names, ...f }: RunFigure): Promise<Uint8Array<ArrayBuffer>> {
    const ratio = resolution / 96;
    if (size.width * ratio * size.height * ratio > 36e6) throw new Error("The picture would have more than 36 million pixels. Choose a smaller width or resolution.");
    const painter = new RunPainter(Array.from({ length: 6 }, () => document.createElement("canvas")));
    const places = namesAt({ names, size, fontSize: f.fontSize }, measure);
    const scene = { ...f, size, colours, ratio, former: false, timed: false, at: f.path!.count - 1, trail: true, speed: null, covered: places.map((n) => n.covered), plain: true };
    while (!painter.draw(scene)) await new Promise(requestAnimationFrame);
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(size.width * ratio);
    canvas.height = Math.round(size.height * ratio);
    const g = canvas.getContext("2d")!;
    for (const layer of painter.layers) g.drawImage(layer, 0, 0);
    g.scale(ratio, ratio);
    g.font = `${1.3 * f.fontSize}px "STIX Two Math", ${PLOT_FONT}`;
    g.strokeStyle = colours.paper;
    g.lineWidth = f.fontSize / 4;
    g.lineJoin = "round";
    g.fillStyle = colours.ink;
    for (const n of places) {
      g.textAlign = n.anchor;
      const text = n.text.split(", ").map(nameInPicture).join(", ");
      g.strokeText(text, n.x, n.y);
      g.fillText(text, n.x, n.y);
    }
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("The picture is too large for this device. Choose a smaller width or resolution.");
    return withResolution(new Uint8Array(await blob.arrayBuffer()), resolution / 25.4);
  }

  async function save(): Promise<void> {
    if (!figure || !svg || !system || !path) return;
    saving = true;
    problem = "";
    try {
      const parts: Part[] = [{ ending: format, content: format === "svg" ? svg : await png(figure) }];
      if (also.caption) parts.push({ ending: "txt", content: `${text}\n` });
      if (also.project) parts.push({ ending: "cartesian", content: session.text(await sim.save()) });
      if (also.rows) parts.push({ ending: "csv", content: runCsv(system, path, caption) });
      if (also.latex) parts.push({ ending: "tex", content: `${system.statements.map((s) => s.latex).join("\n")}\n` });
      const saved = await files.save(session.project.title, parts);
      if (!saved) return;
      session.dialog = null;
      session.say(savedFiles(files, saved));
    } catch (error) {
      problem = messageOf(error);
    } finally {
      saving = false;
    }
  }

  const proportion = $derived(size.height / size.width);
  const fitted = ({ width, height }: { width: number; height: number }) => Math.max(60, Math.min(width, height / proportion));
  const status = $derived(format === "svg" ? "Font not embedded" : `${Math.round((millimetres / 25.4) * resolution)} \u00d7 ${Math.round((millimetres / 25.4) * resolution * proportion)} px`);
</script>

<ExportFrame
  title="Export figure"
  {layout}
  {status}
  {problem}
  caption={text}
  oncaption={(t) => (ownCaption = t)}
  button="Save {format.toUpperCase()}"
  disabled={!figure || saving}
  onsave={save}
  onclose={() => (session.dialog = null)}
>
  {#snippet desk(room)}
    <!-- Made by this application; every text in it is escaped. -->
    <div class="sheet" role="img" aria-label="Preview of the figure" style:--wide="{fitted(room)}px">{@html svg ?? ""}</div>
    <p class="s m" data-test="figure-size">{Math.round(millimetres)} mm × {Math.round(millimetres * proportion)} mm</p>
  {/snippet}
  {#snippet options()}
    <span class="name">Format</span>
    <Segments label="Format" options={[["svg", "SVG"], ["png", "PNG"]]} value={format} onchange={(v) => (format = v)} />
    {#if format === "png"}<Resolution bind:value={resolution} />{/if}
    <FigureSize bind:column bind:other />
    <label class="name" for="points">Text</label>
    <select id="points" class="field" bind:value={points}>
      {#each [6, 7, 8, 9, 10, 12] as p (p)}<option value={p}>{p} pt</option>{/each}
    </select>
    <label class="name" for="lines">Lines</label>
    <select id="lines" class="field" bind:value={line}>
      {#each [0.5, 0.75, 1, 1.5, 2] as w (w)}<option value={w}>{w} pt</option>{/each}
    </select>
    <span class="name">Colour</span>
    <Segments label="Colour" options={[["colour", "Colour"], ["grey", "Greyscale"]]} value={ink} onchange={(v) => (ink = v)} />
    <span class="name top">Show</span>
    <div class="two">
      <Check name="Directions" bind:checked={show.directions} disabled={!directions}>Directions</Check>
      <Check name="Axis numbers" bind:checked={show.numbers}>Numbers</Check>
      <Check name="Axis names" bind:checked={show.names}>Names</Check>
      <Check name="Grid" bind:checked={show.grid}>Grid</Check>
    </div>
    <span class="name top">Files</span>
    <div class="two">
      <Check name="Caption as a text file" bind:checked={also.caption}>Caption</Check>
      <Check name="Project file, to repeat the figure" bind:checked={also.project}>Project</Check>
      <Check name="Values of the run as CSV" bind:checked={also.rows}>Values</Check>
      <Check name="System as LaTeX" bind:checked={also.latex}>LaTeX</Check>
      {#if severalDialogs(files, Object.values(also))}<p class="s m whole" data-test="dialogs">One dialog per file</p>{/if}
      {#if also.rows}<p class="s m whole">{count(path?.count ?? 0, "row")}</p>{/if}
    </div>
  {/snippet}
</ExportFrame>

<style>
  .sheet {
    background: var(--sheet);
    padding: 18px;
  }
  .sheet > :global(svg) {
    width: var(--wide);
    height: auto;
  }
  :global([data-layout="phone"]) .sheet {
    padding: 8px;
  }
</style>
