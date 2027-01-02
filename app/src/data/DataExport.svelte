<script lang="ts">
  import { untrack } from "svelte";
  import { files } from "#files";
  import { palettes } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { Part } from "../files/types.ts";
  import { savedFiles, severalDialogs } from "../files/words.ts";
  import { lineOf } from "../formula/text.ts";
  import Check from "../parts/Check.svelte";
  import ExportFrame from "../parts/ExportFrame.svelte";
  import FigureSize from "../parts/FigureSize.svelte";
  import Resolution from "../parts/Resolution.svelte";
  import Segments from "../parts/Segments.svelte";
  import { columns, MILLIMETRES, withResolution, type Column } from "../plot/figure.ts";
  import { count } from "../plot/words.ts";
  import { rangeText } from "../plot/view.ts";
  import { messageOf } from "../session.svelte.ts";
  import { restText } from "../claims.ts";
  import type { ViewProps } from "../views.ts";
  import { chartOf } from "./chart.ts";
  import { chartSvg, tableCsv } from "./figure.ts";
  import { MOST_RINGS, stripIn } from "./marks.ts";
  import { DataPainter, measure } from "./paint.ts";

  /** The picture as a figure, or the table with the deviations of the chosen law. */
  let { session, layout }: ViewProps = $props();
  const POINT = 96 / 72;
  const { laws } = $derived(session);
  const data = $derived(session.project.data!);
  const law = $derived(laws.law);

  let format = $state<"svg" | "png" | "csv">("svg");
  let column = $state<Column>("one");
  let other = $state(120);
  let points = $state(7);
  let line = $state(0.75);
  let resolution = $state(300);
  let ink = $state<"colour" | "grey">("colour");
  let withCurve = $state(true);
  let withStrip = $state(untrack(() => session.laws.picture.residuals));
  let withNumbers = $state(true);
  let withGrid = $state(untrack(() => session.project.grid));
  let also = $state({ caption: files.asksOnce, project: files.asksOnce });
  let ownCaption = $state<string | null>(null);
  let problem = $state("");
  let saving = $state(false);

  const seen = $derived(laws.picture.seen);
  const ready = $derived(seen !== null && (law === null || !withCurve || seen.curve !== null));
  const millimetres = $derived(column === "other" ? other : columns[column]);
  // The figure shows the same part of the plane in the same proportions.
  const proportion = $derived(seen ? seen.size.height / seen.size.width : 1);
  const colours = $derived((ink === "grey" ? palettes.grey : settings.palette).light);

  /** The figure in units of 1/96 inch times `share`. */
  function chartIn(share: number) {
    const width = millimetres * MILLIMETRES * share;
    const size = { width, height: width * proportion };
    const strip = law && withStrip ? Math.max(0.16 * width, stripIn(size.height)) : 0;
    const chart = chartOf(session, { size, view: seen!.view, strip, curve: withCurve ? seen!.curve : null, fontSize: points * POINT * share });
    const curve = chart.curve && { ...chart.curve, width: line * POINT * share };
    return { ...chart, curve, numbers: withNumbers, grid: withGrid, picked: null };
  }
  const figure = $derived(seen ? chartIn(1) : null);
  const height = $derived(figure ? (figure.size.height + figure.strip) / MILLIMETRES : 0);

  const caption = $derived.by(() => {
    const claim = laws.state.kind === "found" && law ? laws.line.claim : null;
    const weighted = data.columns.length > 2;
    return [
      `${data.name}, ${count(data.columns[0].length, "point")}${weighted ? ` with standard uncertainties${data.columns[0].length > MOST_RINGS ? ", bars not drawn" : ""}` : ""}.`,
      law && withCurve ? (laws.closest ? `Dotted: ${lineOf(law.tree)}, which does not describe the data.` : `Curve: ${lineOf(law.tree)}${claim ? ` (${claim.word}: ${restText(claim.rest)})` : ""}; paler outside the points.`) : "",
      law && withStrip ? `Below: y \u2212 f(x)${weighted ? ", divided by the uncertainty" : ""}.` : "",
      seen ? `View: ${rangeText(seen.view)}.` : "",
      `Cartesian ${__APP_VERSION__}${laws.state.kind === "found" ? `, engine ${laws.state.result.engineVersion}` : ""}.`,
    ].filter(Boolean).join(" ");
  });
  const text = $derived(ownCaption ?? caption);
  const csv = $derived(tableCsv(data, law, data.name));

  const whole = $derived(figure ? (figure.size.height + figure.strip) / figure.size.width : 1);
  /** Width of the preview in the units of the page. */
  const fitted = ({ width, height }: { width: number; height: number }) => Math.max(60, Math.min(width, height / whole));
  function paint(chart: ReturnType<typeof chartIn>) {
    return (canvas: HTMLCanvasElement) => new DataPainter(canvas).draw(chart, colours, Math.min(Math.max(devicePixelRatio, 2), 3));
  }
  const status = $derived.by(() => {
    if (format === "csv") return count(data.columns[0].length, "row");
    if (!ready) return "The curve is not finished yet.";
    if (format === "svg") return "Font not embedded";
    return `${Math.round((millimetres / 25.4) * resolution)} \u00d7 ${Math.round((millimetres / 25.4) * resolution * whole)} px`;
  });

  async function png(): Promise<Uint8Array<ArrayBuffer>> {
    const canvas = document.createElement("canvas");
    const ratio = resolution / 96;
    if (figure!.size.width * ratio * (figure!.size.height + figure!.strip) * ratio > 36e6) throw new Error("The picture would have more than 36 million pixels. Choose a smaller width or resolution.");
    new DataPainter(canvas).draw(figure!, colours, ratio);
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("The picture is too large for this device. Choose a smaller width or resolution.");
    return withResolution(new Uint8Array(await blob.arrayBuffer()), resolution / 25.4);
  }

  async function save() {
    saving = true;
    problem = "";
    try {
      const title = session.project.title;
      const content = format === "csv" ? csv : format === "png" ? await png() : chartSvg(figure!, colours, measure, { title, caption: text });
      // Everything is made before the first file is written, so that a failure leaves no half of a set.
      const parts: Part[] = [{ ending: format, content }];
      if (also.caption && format !== "csv") parts.push({ ending: "txt", content: `${text}\n` });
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
</script>

<ExportFrame
  title="Export figure"
  {layout}
  {status}
  {problem}
  caption={format === "csv" ? undefined : text}
  oncaption={(t) => (ownCaption = t)}
  button="Save {format.toUpperCase()}"
  disabled={(!ready && format !== "csv") || saving}
  onsave={save}
  onclose={() => (session.dialog = null)}
>
  {#snippet desk(room)}
    {#if format === "csv"}
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <pre class="s" tabindex="0" aria-label="First lines of the table">{csv.split("\n").slice(0, 40).join("\n")}</pre>
    {:else if seen}
      {const width = $derived(fitted(room))}
      <div class="sheet" role="img" aria-label="Preview of the figure">
        <canvas {@attach paint(chartIn(width / (millimetres * MILLIMETRES)))} style:width="{width}px" style:height="{width * whole}px"></canvas>
      </div>
      <p class="s m" data-test="figure-size">{Math.round(millimetres)} mm × {Math.round(height)} mm</p>
    {/if}
  {/snippet}
  {#snippet options()}
    <span class="name">Format</span>
    <Segments label="Format" options={[["svg", "SVG"], ["png", "PNG"], ["csv", "CSV"]]} value={format} onchange={(v) => (format = v)} />
    {#if format !== "csv"}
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
        <Check name="Law" bind:checked={withCurve} disabled={law === null}>Law</Check>
        <Check name="Residuals" bind:checked={withStrip} disabled={law === null}>Residuals</Check>
        <Check name="Axis numbers" bind:checked={withNumbers}>Numbers</Check>
        <Check name="Grid" bind:checked={withGrid}>Grid</Check>
      </div>
    {/if}
    <span class="name top">Files</span>
    <div class="two">
      {#if format !== "csv"}<Check name="Caption as a text file" bind:checked={also.caption}>Caption</Check>{/if}
      <Check name="Project file, to repeat the figure" bind:checked={also.project}>Project</Check>
      {#if severalDialogs(files, [also.project, also.caption && format !== "csv"])}<p class="s m whole" data-test="dialogs">One dialog per file</p>{/if}
    </div>
  {/snippet}
</ExportFrame>

<style>
  .sheet {
    background: var(--sheet);
    padding: 18px;
  }
  :global([data-layout="phone"]) .sheet {
    padding: 8px;
  }
  canvas {
    display: block;
  }
  pre {
    align-self: start;
    justify-self: stretch;
    max-height: 100%;
    margin: 0;
    padding: 0 24px;
    overflow: auto;
    font-family: inherit;
  }
</style>
