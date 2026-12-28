<script lang="ts">
  import { untrack } from "svelte";
  import { files } from "#files";
  import type { Part } from "../files/types.ts";
  import { palettes } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { Curve } from "../plot/draw.ts";
  import { Painter, PLOT_FONT } from "../plot/draw.ts";
  import { cellsCsv, figureSvg, MILLIMETRES, MOST_ROWS, withResolution } from "../plot/figure.ts";
  import { count } from "../plot/words.ts";
  import { viewOf } from "../plot/view.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import Dialog from "./Dialog.svelte";
  import NumberField from "./NumberField.svelte";
  import Picture from "./Picture.svelte";
  import Segments from "./Segments.svelte";

  let { session, layout }: { session: Session; layout: string } = $props();
  const POINT = 96 / 72;

  let format = $state<"svg" | "png">("svg");
  let column = $state<"one" | "two" | "other">("one");
  let other = $state(120);
  let points = $state(7);
  let line = $state(0.75);
  let resolution = $state(300);
  let ink = $state<"colour" | "grey">("colour");
  let withTiles = $state(untrack(() => session.tiles !== null));
  let withNumbers = $state(true);
  let withGrid = $state(untrack(() => session.project.grid));
  let withLabels = $state(true);
  // Where every file asks for its own place, one file is enough at first; an SVG file contains the caption.
  let also = $state({ caption: files.asksOnce, project: files.asksOnce, cells: false, latex: false });
  let ownCaption = $state<string | null>(null);
  let problem = $state("");
  let saving = $state(false);
  let room = $state(0);
  let high = $state(0);

  const millimetres = $derived(column === "one" ? 86 : column === "two" ? 178 : other);
  // The figure keeps the proportions of the plot, so that it shows the same cells.
  const proportion = $derived(session.size ? session.size.height / session.size.width : 1);
  const size = $derived({ width: millimetres * MILLIMETRES, height: millimetres * MILLIMETRES * proportion });
  const camera = $derived(session.camera && session.size && { ...session.camera, unitsPerPixel: (session.camera.unitsPerPixel * session.size.width) / size.width });
  const colours = $derived((ink === "grey" ? palettes.grey : settings.palette).light);
  /** Only finished results of the present view, in the full depth. A former curve must not get into a figure. */
  const ready = $derived(session.settled && !session.busy && !session.restless);
  const curves = $derived<Curve[]>(
    session.curves
      .filter((c) => !c.stale)
      // Lines keep their proportions: the width in the dialog is that of a curve with the width of the settings.
      .map((c) => ({ ...c, width: (line * POINT * c.width) / settings.choices.curveWidth })),
  );
  const missing = $derived(
    session.project.equations.flatMap((e, i) => (e.shown && session.states.get(e.id)?.kind !== "enclosed" ? [i + 1] : [])),
  );
  /** Lines of the table of cells, and about how many millions of bytes they take. */
  const rows = $derived(curves.reduce((sum, c) => sum + c.result.markedCells, 0));
  const megabytes = $derived(Math.max(0.1, (rows * 80) / 1e6));
  const tiles = $derived(withTiles ? (session.tiles?.result ?? null) : null);
  const fontSize = $derived(points * POINT);

  const caption = $derived.by(() => {
    const list = curves.map((c) => {
      const e = session.project.equations[c.number - 1];
      return `${session.lineOf(e)}${curves.length > 1 ? ` (${c.number})` : ""}`;
    });
    const joined = list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : list[0];
    const values = session.parameters.map(({ parameter: p }) => `${p.name} = ${String(p.value).replace("-", "\u2212")}`);
    const { x, y } = session.ends ?? { x: ["", ""], y: ["", ""] };
    const kinds = new Set(curves.map((c) => `${c.result.settings.method === "affine" ? "interval and affine" : "interval"} subdivision to depth ${c.result.settings.depth}`));
    const how = [...kinds].join("; ");
    return [
      `${curves.length > 1 ? "Curves" : "Curve"} ${joined ?? ""}${values.length > 0 ? `, with ${values.join(", ")}` : ""}.`,
      tiles && session.tiles ? `Tinted tiles contain no point of curve ${session.tiles.number}; + and \u2212 give the sign of left minus right side.` : "",
      `View: x ${x[0]} to ${x[1]}, y ${y[0]} to ${y[1]}.`,
      `${how.charAt(0).toUpperCase()}${how.slice(1)}, Ordinate ${session.engineVersion}.`,
    ]
      .filter(Boolean)
      .join(" ");
  });
  const text = $derived(ownCaption ?? caption);

  /** Size at which the preview fits into its field, in the units of the page. */
  const above = $derived(layout === "phone" || layout === "upright");
  /** Beside the options the preview also has to fit into the height, with its border and the line below it. */
  const shownHeight = $derived(layout === "phone" ? 240 : above ? 520 : Math.max(60, Math.min(520, high - 110)));
  const shownWidth = $derived(Math.max(60, Math.min(room - 56, layout === "phone" ? 260 : 560, shownHeight / proportion)));
  const share = $derived(shownWidth / size.width);

  /** The field is as high as its text, so that it needs no scrollbar beside the one of the options. */
  function whole(field: HTMLTextAreaElement) {
    void [text, room, settings.choices.textSize];
    field.style.height = "0";
    field.style.height = `${field.scrollHeight + field.offsetHeight - field.clientHeight}px`;
  }

  const measure = () => {
    const g = document.createElement("canvas").getContext("2d")!;
    g.font = `${fontSize}px ${PLOT_FONT}`;
    return (t: string) => g.measureText(t).width;
  };

  async function png(): Promise<Uint8Array<ArrayBuffer>> {
    const canvas = document.createElement("canvas");
    const ratio = resolution / 96;
    if (size.width * ratio * size.height * ratio > 36e6) throw new Error("The picture would have more than 36 million pixels. Choose a smaller width or resolution.");
    new Painter(canvas).draw({ camera: camera!, size, ratio, curves, front: null, tiles, grid: withGrid, numbers: withNumbers, tagged: withLabels, colours, fontSize });
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("The picture is too large for this device. Choose a smaller width or resolution.");
    return withResolution(new Uint8Array(await blob.arrayBuffer()), resolution / 25.4);
  }

  async function save() {
    if (!camera) return;
    saving = true;
    problem = "";
    try {
      const { title } = session.project;
      const content =
        format === "png"
          ? await png()
          : figureSvg({ view: viewOf(camera, size), size, curves, tiles, grid: withGrid, numbers: withNumbers, tagged: withLabels, colours, fontSize, title, caption: text }, measure());
      // Everything is made before the first file is written, so that a failure leaves no half of a set.
      const parts: Part[] = [{ ending: format, content }];
      if (also.caption) parts.push({ ending: "txt", content: `${text}\n` });
      if (also.project) parts.push({ ending: "cartesian", content: session.text() });
      if (also.cells && rows <= MOST_ROWS) {
        parts.push({ ending: "csv", content: cellsCsv(curves, `Undecided cells: every point of a curve in the view lies in one of its cells.\n${caption}`) });
      }
      if (also.latex) {
        const lines = curves.map((c) => {
          const reading = session.reading(session.project.equations[c.number - 1].text);
          return reading?.ok ? reading.latex : "";
        });
        parts.push({ ending: "tex", content: `${lines.join("\n")}\n` });
      }
      const saved = await files.save(title, parts);
      if (!saved) return;
      session.dialog = null;
      const list = (names: readonly string[]) => names.join(", ");
      session.say({
        text: `${files.keepsFile ? "Saved" : "Handed to the browser as downloads"}: ${list(saved.written)}.`,
        lines: saved.left.length > 0 ? [`Not written: ${list(saved.left)}.`] : [],
      });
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
      {#if camera && room > 0}
        <div class="sheet">
          <Picture
            label="Preview of the figure"
            size={{ width: shownWidth, height: shownWidth * proportion }}
            camera={{ ...camera, unitsPerPixel: camera.unitsPerPixel / share }}
            curves={curves.map((c) => ({ ...c, width: c.width * share }))}
            {tiles}
            grid={withGrid}
            numbers={withNumbers}
            tagged={withLabels}
            {colours}
            fontSize={fontSize * share}
          />
        </div>
        <p class="s m">
          <span data-test="figure-size">{Math.round(millimetres)} mm × {Math.round(millimetres * proportion)} mm</span>
          <span>shown at {Math.round(share * 100)} %</span>
        </p>
      {/if}
    </div>
    <div class="options">
      <div class="set">
        <span class="name">Format</span>
        <Segments label="Format" options={[["svg", "SVG"], ["png", "PNG"]]} value={format} onchange={(v) => (format = v)} />
        {#if format === "png"}
          <label class="name" for="resolution">Resolution</label>
          <select id="resolution" class="field" bind:value={resolution}>
            {#each [150, 300, 600] as r (r)}<option value={r}>{r} pixels per inch</option>{/each}
          </select>
        {/if}
      </div>
      <div class="set">
        <span class="name">View</span>
        <p>As on screen{#if session.ends}<br /><span class="s m">x {session.ends.x.join(" to ")}, y {session.ends.y.join(" to ")}</span>{/if}</p>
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
          <label class="check"><input type="checkbox" bind:checked={withTiles} disabled={session.tiles === null} />Empty tiles</label>
          <label class="check"><input type="checkbox" bind:checked={withNumbers} />Axis numbers</label>
          <label class="check"><input type="checkbox" bind:checked={withGrid} />Grid</label>
          <label class="check"><input type="checkbox" bind:checked={withLabels} />Curve labels</label>
        </div>
      </div>
      <div class="set">
        <span class="name top">Caption</span>
        <div>
          <label class="check"><input type="checkbox" bind:checked={also.caption} />Save it as a text file</label>
          <textarea class="field" aria-label="Caption" value={text} {@attach whole} oninput={(e) => (ownCaption = e.currentTarget.value)}></textarea>
        </div>
      </div>
      <div class="set">
        <span class="name top">Also save</span>
        <div>
          <label class="check"><input type="checkbox" bind:checked={also.project} />Project file, to repeat the figure</label>
          <label class="check"><input type="checkbox" bind:checked={also.cells} disabled={rows > MOST_ROWS} />Undecided cells as CSV</label>
          {#if rows > MOST_ROWS}
            <p class="s m under">{count(rows)} cells are too many for a table. The limit is {count(MOST_ROWS)}; a smaller depth has fewer.</p>
          {:else if also.cells}
            <p class="s m under">{count(rows, "line")}, about {megabytes.toFixed(megabytes < 10 ? 1 : 0)} MB</p>
          {/if}
          <label class="check"><input type="checkbox" bind:checked={also.latex} />Equations as LaTeX</label>
          {#if Object.values(also).some(Boolean)}
            <p class="s m under">{files.asksOnce ? "The further files get the name of the figure and lie beside it." : "On this device the system asks for the place of every file."}</p>
          {/if}
        </div>
      </div>
    </div>
  </div>
  {#snippet footer()}
    <span class="grow s m say-it" role="status">
      {#if problem}<b class="bad">{problem}</b>
      {:else if !ready}The plots are not finished yet.
      {:else if missing.length > 0}{missing.length === 1 ? "Equation" : "Equations"} {missing.join(", ")} {missing.length === 1 ? "has" : "have"} no result and {missing.length === 1 ? "is" : "are"} not in the figure.
      {:else if format === "svg"}Vector drawing, text stays text. The font is named and not contained.
      {:else}{Math.round((millimetres / 25.4) * resolution)} × {Math.round((millimetres / 25.4) * resolution * proportion)} pixels{/if}
    </span>
    {#if layout !== "phone"}<button type="button" class="btn" onclick={() => (session.dialog = null)}>Cancel</button>{/if}
    <button type="button" class="btn primary" disabled={!ready || saving || curves.length === 0} onclick={save}>Save {format.toUpperCase()}</button>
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
  .say-it {
    min-width: 12rem;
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
