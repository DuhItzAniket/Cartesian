<script lang="ts">
  import { untrack } from "svelte";
  import { files } from "#files";
  import { palettes } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { Part } from "../files/types.ts";
  import { placeOfFiles, savedFiles } from "../files/words.ts";
  import { lineOf } from "../formula/text.ts";
  import Dialog from "../parts/Dialog.svelte";
  import NumberField from "../parts/NumberField.svelte";
  import Segments from "../parts/Segments.svelte";
  import { MILLIMETRES, withResolution } from "../plot/figure.ts";
  import { count } from "../plot/words.ts";
  import { rangeText } from "../plot/view.ts";
  import { messageOf } from "../session.svelte.ts";
  import { restText } from "../claims.ts";
  import type { ViewProps } from "../views.ts";
  import { chartOf } from "./chart.ts";
  import { chartSvg, tableCsv } from "./figure.ts";
  import { stripIn } from "./marks.ts";
  import { DataPainter, measure } from "./paint.ts";

  /** The picture as a figure, or the table with the deviations of the chosen law. */
  let { session, layout }: ViewProps = $props();
  const POINT = 96 / 72;
  const { laws } = $derived(session);
  const data = $derived(session.project.data!);
  const law = $derived(laws.law);

  let format = $state<"svg" | "png" | "csv">("svg");
  let column = $state<"one" | "two" | "other">("one");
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
  let room = $state(0);
  let high = $state(0);

  const seen = $derived(laws.picture.seen);
  const ready = $derived(seen !== null && (law === null || !withCurve || seen.curve !== null));
  const millimetres = $derived(column === "one" ? 86 : column === "two" ? 178 : other);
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
      `${data.name}, ${count(data.columns[0].length, "point")}${weighted ? " with standard uncertainties" : ""}.`,
      law && withCurve ? (laws.closest ? `Dotted: ${lineOf(law.tree)}, which does not describe the data.` : `Curve: ${lineOf(law.tree)}${claim ? ` (${claim.word}: ${restText(claim.rest)})` : ""}; paler outside the points.`) : "",
      law && withStrip ? `Below: y \u2212 f(x)${weighted ? ", divided by the uncertainty" : ""}.` : "",
      seen ? `View: ${rangeText(seen.view)}.` : "",
      `Cartesian ${__APP_VERSION__}${laws.state.kind === "found" ? `, engine ${laws.state.result.engineVersion}` : ""}.`,
    ].filter(Boolean).join(" ");
  });
  const text = $derived(ownCaption ?? caption);
  const csv = $derived(tableCsv(data, law, data.name));

  const above = $derived(layout === "phone" || layout === "upright");
  const whole = $derived(figure ? (figure.size.height + figure.strip) / figure.size.width : 1);
  const shownHeight = $derived(layout === "phone" ? 240 : above ? 420 : Math.max(60, Math.min(560, high - 110)));
  const shownWidth = $derived(Math.max(60, Math.min(room - 56, layout === "phone" ? 280 : 560, shownHeight / whole)));
  const share = $derived(shownWidth / (millimetres * MILLIMETRES));
  const preview = $derived(seen && room > 0 ? chartIn(share) : null);
  let painter: DataPainter | undefined;
  function paint(canvas: HTMLCanvasElement) {
    painter = new DataPainter(canvas);
    $effect(() => {
      if (preview) painter!.draw(preview, colours, Math.min(Math.max(devicePixelRatio, 1), 3));
    });
  }
  /** The field is as high as its text. */
  function grown(field: HTMLTextAreaElement) {
    void [text, room, settings.textScale];
    field.style.height = "0";
    field.style.height = `${field.scrollHeight + field.offsetHeight - field.clientHeight}px`;
  }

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

<Dialog title="Export figure" kind="page" onclose={() => (session.dialog = null)}>
  <div class="columns">
    <div class="desk" bind:clientWidth={room} bind:clientHeight={high}>
      {#if format === "csv"}
        <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
        <pre class="s" tabindex="0" role="region" aria-label="Beginning of the table">{csv.split("\n").slice(0, 40).join("\n")}</pre>
      {:else if preview}
        <div class="sheet" role="img" aria-label="Preview of the figure">
          <canvas {@attach paint} style:width="{shownWidth}px" style:height="{shownWidth * whole}px"></canvas>
        </div>
        <p class="s m" data-test="figure-size">{Math.round(millimetres)} mm × {Math.round(height)} mm</p>
      {/if}
    </div>
    <div class="options">
      <div class="set">
        <span class="name">Format</span>
        <Segments label="Format" options={[["svg", "SVG"], ["png", "PNG"], ["csv", "CSV"]]} value={format} onchange={(v) => (format = v)} />
        {#if format === "png"}
          <label class="name" for="resolution">Resolution</label>
          <select id="resolution" class="field" bind:value={resolution}>
            {#each [150, 300, 600] as r (r)}<option value={r}>{r} pixels per inch</option>{/each}
          </select>
        {/if}
      </div>
      {#if format !== "csv"}
        <div class="set">
          <span class="name">Width</span>
          <div>
            <Segments label="Width" options={[["one", "One column"], ["two", "Two columns"], ["other", "Other"]]} value={column} onchange={(v) => (column = v)} />
            {#if column === "other"}
              <div class="row other"><NumberField label="Width in millimetres" value={other} onchange={(v) => (other = Math.min(1000, Math.max(20, v)))} /><span class="m">mm</span></div>
            {/if}
          </div>
          <span class="name">Text</span>
          <div class="two">
            <select class="field" aria-label="Size of the text" bind:value={points}>
              {#each [6, 7, 8, 9, 10, 12] as p (p)}<option value={p}>{p} pt</option>{/each}
            </select>
            <select class="field" aria-label="Width of the lines" bind:value={line}>
              {#each [0.5, 0.75, 1, 1.5, 2] as w (w)}<option value={w}>Lines {w} pt</option>{/each}
            </select>
          </div>
          <span class="name">Colour</span>
          <Segments label="Colour" options={[["colour", "Colour"], ["grey", "Greyscale"]]} value={ink} onchange={(v) => (ink = v)} />
        </div>
        <div class="set">
          <span class="name top">Show</span>
          <div class="two">
            <label class="check"><input type="checkbox" bind:checked={withCurve} disabled={law === null} />Law</label>
            <label class="check"><input type="checkbox" bind:checked={withStrip} disabled={law === null} />Residuals</label>
            <label class="check"><input type="checkbox" bind:checked={withNumbers} />Axis numbers</label>
            <label class="check"><input type="checkbox" bind:checked={withGrid} />Grid</label>
          </div>
        </div>
        <div class="set">
          <span class="name top">Caption</span>
          <div>
            <label class="check"><input type="checkbox" bind:checked={also.caption} />Save it as a text file</label>
            <textarea class="field" aria-label="Caption" value={text} {@attach grown} oninput={(e) => (ownCaption = e.currentTarget.value)}></textarea>
          </div>
        </div>
      {/if}
      <div class="set">
        <span class="name top">Also save</span>
        <div>
          <label class="check"><input type="checkbox" bind:checked={also.project} />Project file</label>
          {#if also.project || (also.caption && format !== "csv")}<p class="s m under">{placeOfFiles(files, format === "csv" ? "table" : "figure")}</p>{/if}
        </div>
      </div>
    </div>
  </div>
  {#snippet footer()}
    <span class="grow s m" role="status">
      {#if problem}<b class="bad">{problem}</b>{:else if !ready && format !== "csv"}The curve is not finished yet.{/if}
    </span>
    {#if layout !== "phone"}<button type="button" class="btn" onclick={() => (session.dialog = null)}>Cancel</button>{/if}
    <button type="button" class="btn primary" disabled={(!ready && format !== "csv") || saving} onclick={save}>Save {format.toUpperCase()}</button>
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
    background: var(--sheet, var(--raised));
    padding: 18px;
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
  .under {
    padding: 0 0 6px 1.75rem;
  }
  textarea {
    display: block;
    padding: 7px 10px;
    font-size: var(--fs-s);
    line-height: 1.38;
    resize: none;
    overflow: hidden;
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
