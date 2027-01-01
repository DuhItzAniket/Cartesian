<script lang="ts">
  import { untrack } from "svelte";
  import { files } from "#files";
  import { curveNames, palettes } from "../appearance/palettes.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { Part } from "../files/types.ts";
  import { savedFiles } from "../files/words.ts";
  import { lineOf } from "../formula/text.ts";
  import Dialog from "../parts/Dialog.svelte";
  import NumberField from "../parts/NumberField.svelte";
  import Segments from "../parts/Segments.svelte";
  import { PLOT_FONT } from "../plot/draw.ts";
  import { MILLIMETRES, withResolution } from "../plot/figure.ts";
  import { count } from "../plot/words.ts";
  import { messageOf } from "../session.svelte.ts";
  import { number } from "../space/words.ts";
  import type { ViewProps } from "../views.ts";
  import { colourOf, directionsOf } from "./columns.ts";
  import { requestFor } from "./directions.ts";
  import { nameInPicture } from "./letters.ts";
  import { namesAt, runCsv, runSvg, type RunFigure } from "./figure.ts";
  import { RunPainter, type Field } from "./paint.ts";
  import { rowAfter } from "./time.ts";

  let { session, layout }: ViewProps = $props();
  const sim = $derived(session.simulation);
  const POINT = 96 / 72;

  // The run of the moment at which the dialog was opened. It may go on meanwhile.
  const { run, path, camera, size: screen, axes, system, entry, line } = untrack(() => sim);

  let format = $state<"svg" | "png">("svg");
  let column = $state<"one" | "two" | "other">("one");
  let other = $state(120);
  let points = $state(7);
  let width = $state(0.75);
  let resolution = $state(300);
  let ink = $state<"colour" | "grey">("colour");
  const directions = system && axes && directionsOf(system, axes);
  let show = $state({ directions: untrack(() => directions !== null && sim.arrows), numbers: true, names: true, grid: untrack(() => session.project.grid) });
  let also = $state({ caption: files.asksOnce, project: files.asksOnce, rows: false, latex: false });
  let ownCaption = $state<string | null>(null);
  let problem = $state("");
  let saving = $state(false);

  const millimetres = $derived(column === "one" ? 86 : column === "two" ? 178 : other);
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
    if (!system || !run || !axes || !entry || !line.claim) return "";
    const lines = system.statements.map((s) => lineOf(s.tree)).join("; ");
    const values = system.parameters.map((name, i) => `${lineOf(system.letters[i])} = ${number(run.request.parameters?.[name] ?? Number.NaN, 15)}`);
    const { part, opened } = run;
    const { word, sentences } = line.claim;
    return [
      `${lines}${values.length > 0 ? `, with ${values.join(", ")}` : ""}.`,
      `${axes.upwards.map((c) => lineOf(c.tree)).join(", ")} over ${lineOf(axes.across.tree)}, ${system.independent} from ${number(opened.from)} to ${number(part.endedAt ?? opened.end)}.`,
      `${word}: ${sentences.join(" ")}`,
      `${part.method}, relative tolerance ${number(entry.tolerance)}, ${count(part.counts.steps, "step")}, engine ${part.engineVersion}.`,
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
      lineWidth: width * POINT,
      numbers: show.numbers,
      names: show.names ? [axes.across, axes.upwards].map((c) => [c].flat().map(({ tree }) => nameInPicture(lineOf(tree))).join(", ")) as [string, string] : null,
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
      g.strokeText(n.text, n.x, n.y);
      g.fillText(n.text, n.x, n.y);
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
  let room = $state(0);
  /** As high as its text. */
  function whole(node: HTMLTextAreaElement): void {
    void [text, room, settings.textScale];
    node.style.height = "0";
    node.style.height = `${node.scrollHeight + node.offsetHeight - node.clientHeight}px`;
  }
  const shown = [["directions", "Directions"], ["numbers", "Axis numbers"], ["names", "Axis names"], ["grid", "Grid"]] as const;
  const others = [["project", "Project"], ["rows", "Values as CSV"], ["latex", "System as LaTeX"]] as const;
</script>

<Dialog title="Export figure" kind="page" onclose={() => (session.dialog = null)}>
  <div class="columns">
    <div class="desk">
      <!-- Made by this application; every text in it is escaped. -->
      <div class="sheet" role="img" aria-label="Preview of the figure">{@html svg ?? ""}</div>
      <p class="s m" data-test="figure-size">{Math.round(millimetres)} × {Math.round((millimetres * size.height) / size.width)} mm</p>
    </div>
    <div class="options" bind:clientWidth={room}>
      <div class="set">
        <span class="name">Format</span>
        <Segments label="Format" options={[["svg", "SVG"], ["png", "PNG"]]} value={format} onchange={(v) => (format = v)} />
        {#if format === "png"}
          <span class="name">Resolution</span>
          <select class="field" aria-label="Resolution" bind:value={resolution}>
            {#each [150, 300, 600] as r (r)}<option value={r}>{r} pixels per inch</option>{/each}
          </select>
        {/if}
        <span class="name">Width</span>
        <div>
          <Segments label="Width" options={[["one", "86 mm"], ["two", "178 mm"], ["other", "Other"]]} value={column} onchange={(v) => (column = v)} />
          {#if column === "other"}<div class="row other"><NumberField label="Width in millimetres" value={other} onchange={(v) => (other = Math.min(1000, Math.max(20, v)))} /><span class="m">mm</span></div>{/if}
        </div>
        <span class="name">Text</span>
        <div class="two">
          <select class="field" aria-label="Size of the text" bind:value={points}>
            {#each [6, 7, 8, 9, 10, 12] as p (p)}<option value={p}>{p} pt</option>{/each}
          </select>
          <select class="field" aria-label="Width of the lines" bind:value={width}>
            {#each [0.5, 0.75, 1, 1.5, 2] as w (w)}<option value={w}>Lines {w} pt</option>{/each}
          </select>
        </div>
        <span class="name">Colour</span>
        <Segments label="Colour" options={[["colour", "Colour"], ["grey", "Greyscale"]]} value={ink} onchange={(v) => (ink = v)} />
      </div>
      <div class="set">
        <span class="name top">Show</span>
        <div class="two">
          {#each shown as [key, name] (key)}<label class="check"><input type="checkbox" bind:checked={show[key]} disabled={key === "directions" && !directions} />{name}</label>{/each}
        </div>
      </div>
      <div class="set">
        <span class="name top">Caption</span>
        <div>
          <label class="check"><input type="checkbox" bind:checked={also.caption} />Text file</label>
          <textarea class="field" aria-label="Caption" value={text} {@attach whole} oninput={(e) => (ownCaption = e.currentTarget.value)}></textarea>
        </div>
      </div>
      <div class="set">
        <span class="name top">Also save</span>
        <div>{#each others as [key, name] (key)}<label class="check"><input type="checkbox" bind:checked={also[key]} />{name}</label>{/each}</div>
      </div>
    </div>
  </div>
  {#snippet footer()}
    <span class="grow s bad" role="status">{problem}</span>
    {#if layout !== "phone"}<button type="button" class="btn" onclick={() => (session.dialog = null)}>Cancel</button>{/if}
    <button type="button" class="btn primary" disabled={!figure || saving} onclick={save}>Save {format.toUpperCase()}</button>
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
    padding: 16px;
    overflow: hidden;
  }
  .sheet {
    background: var(--sheet);
    padding: 18px;
    max-width: 100%;
  }
  .sheet > :global(svg) {
    display: block;
    width: auto;
    height: auto;
    min-width: min(34rem, 100%);
    max-width: 100%;
    max-height: 60vh;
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
    padding: 10px 16px 8px;
    gap: 6px;
  }
  :global([data-layout="phone"]) .sheet {
    padding: 8px;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .sheet > :global(svg) {
    max-height: 34vh;
  }
  :global(:is([data-layout="upright"], [data-layout="phone"])) .options {
    overflow: visible;
    padding: 0 16px;
  }
  :global([data-layout="phone"]) .set {
    grid-template-columns: 4.25rem minmax(0, 1fr);
  }
</style>
