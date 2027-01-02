<script lang="ts">
  import { untrack } from "svelte";
  import { files } from "#files";
  import { pointsBelow } from "../data/underlay.ts";
  import type { Part } from "../files/types.ts";
  import { savedFiles, severalDialogs } from "../files/words.ts";
  import { palettes } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { Curve } from "../plot/draw.ts";
  import { Painter, PLOT_FONT } from "../plot/draw.ts";
  import { cellsCsv, columns, figureSvg, MILLIMETRES, MOST_ROWS, withResolution, type Column } from "../plot/figure.ts";
  import { count } from "../plot/words.ts";
  import { viewOf } from "../plot/view.ts";
  import { messageOf, type Session } from "../session.svelte.ts";
  import Check from "./Check.svelte";
  import ExportFrame from "./ExportFrame.svelte";
  import FigureSize from "./FigureSize.svelte";
  import Picture from "./Picture.svelte";
  import Resolution from "./Resolution.svelte";
  import Segments from "./Segments.svelte";

  let { session, layout }: { session: Session; layout: string } = $props();
  const POINT = 96 / 72;

  let format = $state<"svg" | "png">("svg");
  let column = $state<Column>("one");
  let other = $state(120);
  let points = $state(7);
  let line = $state(0.75);
  let resolution = $state(300);
  let ink = $state<"colour" | "grey">("colour");
  let withTiles = $state(untrack(() => session.tiles !== null));
  let withNumbers = $state(true);
  let withGrid = $state(untrack(() => session.project.grid));
  let withLabels = $state(true);
  const { data } = $derived(session.project);
  let withPoints = $state(untrack(() => session.project.data?.shown === true));
  // Where every file asks for its own place, one file is enough at first; an SVG file contains the caption.
  let also = $state({ caption: files.asksOnce, project: files.asksOnce, cells: false, latex: false });
  let ownCaption = $state<string | null>(null);
  let problem = $state("");
  let saving = $state(false);

  const millimetres = $derived(column === "other" ? other : columns[column]);
  // The figure keeps the proportions of the plot, so that it shows the same cells.
  const proportion = $derived(session.size ? session.size.height / session.size.width : 1);
  const size = $derived({ width: millimetres * MILLIMETRES, height: millimetres * MILLIMETRES * proportion });
  const camera = $derived(session.camera && session.size && { ...session.camera, unitsPerPixel: (session.camera.unitsPerPixel * session.size.width) / size.width });
  const colours = $derived((ink === "grey" ? palettes.grey : settings.palette).light);
  /** Only finished results of the present view, in the full depth. A former curve must not get into a figure. */
  const ready = $derived(session.settled && !session.busy && !session.changing);
  const curves = $derived<Curve[]>(
    session.curves
      .filter((c) => !c.stale)
      // Lines keep their proportions: the width in the dialog is that of a curve with the width of the settings.
      .map((c) => ({ ...c, width: (line * POINT * c.width) / settings.choices.curveWidth })),
  );
  const missing = $derived(
    session.plane.flatMap((e, i) => (e.shown && session.states.get(e.id)?.kind !== "enclosed" ? [i + 1] : [])),
  );
  /** Lines of the table of cells, and about how many millions of bytes they take. */
  const rows = $derived(curves.reduce((sum, c) => sum + c.result.markedCells, 0));
  const megabytes = $derived(Math.max(0.1, (rows * 80) / 1e6));
  const tiles = $derived(withTiles ? (session.tiles?.result ?? null) : null);
  const fontSize = $derived(points * POINT);
  const below = (size: number) => (data && withPoints ? pointsBelow(data, size) : null);

  const caption = $derived.by(() => {
    const list = curves.map((c) => {
      const e = session.plane[c.number - 1];
      return `${session.lineOf(e)}${curves.length > 1 ? ` (${c.number})` : ""}`;
    });
    const joined = list.length > 1 ? `${list.slice(0, -1).join(", ")} and ${list.at(-1)}` : list[0];
    const values = session.parameters.map(({ parameter: p }) => `${p.name} = ${String(p.value).replace("-", "\u2212")}`);
    const { x, y } = session.ends ?? { x: ["", ""], y: ["", ""] };
    const kinds = new Set(curves.map((c) => `${c.result.settings.method === "affine" ? "interval and affine" : "interval"} subdivision to depth ${c.result.settings.depth}`));
    const how = [...kinds].join("; ");
    return [
      `${curves.length > 1 ? "Curves" : "Curve"} ${joined ?? ""}${values.length > 0 ? `, with ${values.join(", ")}` : ""}.`,
      curves.some((c) => c.result.markedCells > 0) ? "Every point of a curve in the view lies inside its line." : "",
      curves.some((c) => c.result.uncertainCells > 0) ? "Thin: undecided, may have no value." : "",
      tiles && session.tiles ? `Tinted tiles contain no point of curve ${session.tiles.number}; + and \u2212 give the sign of left minus right side.` : "",
      tiles && tiles.undefinedTiles > 0 ? "Hatched: no value." : "",
      data && withPoints ? `Points: ${data.name}, ${count(data.columns[0].length, "pair")}.` : "",
      `View: x ${x[0]} to ${x[1]}, y ${y[0]} to ${y[1]}.`,
      `${how.charAt(0).toUpperCase()}${how.slice(1)}, Ordinate ${session.engineVersion}.`,
    ]
      .filter(Boolean)
      .join(" ");
  });
  const text = $derived(ownCaption ?? caption);

  /** Width of the preview in the units of the page. */
  const fitted = ({ width, height }: { width: number; height: number }) => Math.max(60, Math.min(width, height / proportion));
  /** What the file does not hold, or why it cannot be saved yet. */
  const status = $derived.by(() => {
    if (!ready) return "The plots are not finished yet.";
    if (missing.length > 0) return `${missing.length === 1 ? "Equation" : "Equations"} ${missing.join(", ")} ${missing.length === 1 ? "has" : "have"} no result and ${missing.length === 1 ? "is" : "are"} not in the figure.`;
    if (format === "svg") return "Font not embedded";
    return `${Math.round((millimetres / 25.4) * resolution)} × ${Math.round((millimetres / 25.4) * resolution * proportion)} px`;
  });

  const measure = () => {
    const g = document.createElement("canvas").getContext("2d")!;
    g.font = `${fontSize}px ${PLOT_FONT}`;
    return (t: string) => g.measureText(t).width;
  };

  async function png(): Promise<Uint8Array<ArrayBuffer>> {
    const canvas = document.createElement("canvas");
    const ratio = resolution / 96;
    if (size.width * ratio * size.height * ratio > 36e6) throw new Error("The picture would have more than 36 million pixels. Choose a smaller width or resolution.");
    new Painter(canvas).draw({ camera: camera!, size, ratio, curves, front: null, tiles, grid: withGrid, numbers: withNumbers, tagged: withLabels, colours, fontSize, below: below(fontSize) });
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
          : figureSvg({ view: viewOf(camera, size), size, curves, tiles, grid: withGrid, numbers: withNumbers, tagged: withLabels, colours, fontSize, title, caption: text, below: below(fontSize) }, measure());
      // Everything is made before the first file is written, so that a failure leaves no half of a set.
      const parts: Part[] = [{ ending: format, content }];
      if (also.caption) parts.push({ ending: "txt", content: `${text}\n` });
      if (also.project) parts.push({ ending: "cartesian", content: session.text() });
      if (also.cells && rows <= MOST_ROWS) {
        parts.push({ ending: "csv", content: cellsCsv(curves, `Undecided cells: every point of a curve in the view lies in one of its cells.\n${caption}`) });
      }
      if (also.latex) {
        const lines = curves.map((c) => {
          const reading = session.reading(session.plane[c.number - 1].text);
          return reading?.ok ? reading.latex : "";
        });
        parts.push({ ending: "tex", content: `${lines.join("\n")}\n` });
      }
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
  caption={text}
  oncaption={(t) => (ownCaption = t)}
  button="Save {format.toUpperCase()}"
  disabled={!ready || saving || curves.length === 0}
  onsave={save}
  onclose={() => (session.dialog = null)}
>
  {#snippet desk(room)}
    {#if camera}
      {const width = $derived(fitted(room))}
      {const share = $derived(width / size.width)}
      <div class="sheet">
        <Picture
          label="Preview of the figure"
          size={{ width, height: width * proportion }}
          camera={{ ...camera, unitsPerPixel: camera.unitsPerPixel / share }}
          curves={curves.map((c) => ({ ...c, width: c.width * share }))}
          {tiles}
          grid={withGrid}
          numbers={withNumbers}
          tagged={withLabels}
          {colours}
          fontSize={fontSize * share}
          below={below(fontSize * share)}
        />
      </div>
      <p class="s m" data-test="figure-size">{Math.round(millimetres)} mm × {Math.round(millimetres * proportion)} mm</p>
    {/if}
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
      <Check name="Empty tiles" bind:checked={withTiles} disabled={session.tiles === null}>Tiles</Check>
      <Check name="Axis numbers" bind:checked={withNumbers}>Numbers</Check>
      <Check name="Grid" bind:checked={withGrid}>Grid</Check>
      <Check name="Curve labels" bind:checked={withLabels}>Labels</Check>
      {#if data}<Check name="Points of the data" bind:checked={withPoints}>Points</Check>{/if}
    </div>
    <span class="name top">Files</span>
    <div class="two">
      <Check name="Caption as a text file" bind:checked={also.caption}>Caption</Check>
      <Check name="Project file, to repeat the figure" bind:checked={also.project}>Project</Check>
      <Check name="Undecided cells as CSV" bind:checked={also.cells} disabled={rows > MOST_ROWS}>Undecided cells</Check>
      <Check name="Equations as LaTeX" bind:checked={also.latex}>LaTeX</Check>
      {#if severalDialogs(files, Object.values(also))}<p class="s m whole" data-test="dialogs">One dialog per file</p>{/if}
      {#if rows > MOST_ROWS}
        <p class="s m whole">{count(rows, "cell")}; a table holds {count(MOST_ROWS)}</p>
      {:else if also.cells}
        <p class="s m whole">{count(rows, "line")}, {megabytes.toFixed(megabytes < 10 ? 1 : 0)} MB</p>
      {/if}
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
</style>
