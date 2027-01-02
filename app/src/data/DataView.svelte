<script lang="ts">
  import { files } from "#files";
  import { settings } from "../appearance/settings.svelte.ts";
  import { closedByBack } from "../back.svelte.ts";
  import { PlotError, type PlotResult } from "../engine/types.ts";
  import { lineOf } from "../formula/text.ts";
  import { zoomGestures } from "../parts/zoom-gestures.ts";
  import { transform, type Covered } from "../plot/annotations.ts";
  import { LatestPlot } from "../plot/latest.ts";
  import { count } from "../plot/words.ts";
  import { rangeText, type Size } from "../plot/view.ts";
  import { MOST_DEPTH } from "../project/project.ts";
  import type { ViewProps } from "../views.ts";
  import ColumnsDialog from "./ColumnsDialog.svelte";
  import { lookAtData, viewOfData } from "./commands.ts";
  import { between, panned, zoomed } from "./frame.ts";
  import { stripIn, type Chart } from "./marks.ts";
  import { chartOf } from "./chart.ts";
  import { DataPainter } from "./paint.ts";
  import { pointClaim } from "./picture.svelte.ts";
  import { decodeTable } from "./table.ts";

  /** The points of `session.project.data`, the curve of the chosen law, and below them what it leaves over. */
  let { session, layout, over }: ViewProps = $props();
  const { laws } = $derived(session);
  const { picture, table } = $derived(laws);
  const small = $derived(layout === "phone" || layout === "flat");

  let frame: HTMLDivElement;
  let canvas: HTMLCanvasElement;
  let painter = $state.raw<DataPainter>();
  let whole = $state.raw<Size | null>(null);
  let fonts = $state(0);
  const fontSize = $derived(13 * settings.textScale);

  const data = $derived(session.project.data);
  const law = $derived(laws.law);
  const strip = $derived(whole && law && picture.residuals ? stripIn(whole.height) : 0);
  const size = $derived(whole && { width: whole.width, height: whole.height - strip });
  const view = $derived(size && (viewOfData(session, size, fontSize, small) ?? { xMin: -5, xMax: 5, yMin: (-5 * size.height) / size.width, yMax: (5 * size.height) / size.width }));

  $effect(() => {
    painter = new DataPainter(canvas);
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width >= 20 && height >= 20) whole = { width, height };
    });
    observer.observe(frame);
    void Promise.all(['13px "Source Sans 3"', '13px "STIX Two Math"'].map((f) => document.fonts.load(f, "0123\u2212x\u{1d465}"))).then(() => fonts++);
    table.choose = () => files.open("csv");
    return () => {
      observer.disconnect();
      picture.seen = null;
      picture.zooming = false;
      table.choose = null;
    };
  });

  // The curve --------------------------------------------------------------------------------------

  let answer = $state.raw<PlotResult | null>(null);
  let final = $state(true);
  /** The view moves, so a quick curve is enough. */
  let moving = $state(false);
  let still: ReturnType<typeof setTimeout> | undefined;
  const plots = $derived(
    new LatestPlot(session.engine, (o) => {
      final = o.final;
      // A view at the limit of the numbers has its points and no curve, and the line says so; everything else is a fault.
      picture.undrawn = "error" in o && o.error instanceof PlotError && o.error.kind === "view";
      if ("result" in o) answer = o.result;
      else if (!picture.undrawn) session.say({ text: o.error instanceof Error ? o.error.message : String(o.error), wrong: true });
    }),
  );
  const wanted = $derived.by(() => {
    if (!law || !size || !view) return null;
    const pixels = Math.max(size.width, size.height) * Math.min(devicePixelRatio, 2);
    const depth = Math.min(MOST_DEPTH, Math.max(9, Math.ceil(Math.log2(pixels / 1.1)) + 1)) - Number(moving);
    return { equation: law.equation, parameters: {}, view, depth, method: "interval" as const, tiles: false };
  });
  $effect(() => {
    if (!wanted) return plots.cancel();
    final = false;
    plots.request(wanted, true);
  });
  $effect(() => () => plots.cancel());
  /** Another view of the same law stays true where it was computed; another law has no place in the picture. */
  const shown = $derived(answer && answer.settings.equation === law?.equation ? answer : null);

  function look(next: NonNullable<typeof view>, group: string | null = "data view") {
    moving = true;
    clearTimeout(still);
    still = setTimeout(() => (moving = false), 180);
    lookAtData(session, next, group);
  }

  // The picture --------------------------------------------------------------------------------------

  /** The tools over the picture. */
  let covered = $state.raw<readonly Covered[]>([]);
  $effect(() => {
    const box = over;
    if (!box || !small) return void (covered = []);
    const observer = new ResizeObserver(() => (covered = [{ left: box.offsetLeft - 4, top: box.offsetTop - 4, width: box.offsetWidth + 8, height: box.offsetHeight + 8 }]));
    observer.observe(box);
    observer.observe(frame);
    return () => observer.disconnect();
  });
  const resting = $derived(!moving && (law === null || final));
  const chart = $derived<Chart | null>(size && view && chartOf(session, { size, view, strip, curve: shown, fontSize }, { live: resting ? "rest" : "moving", covered, finer: resting && devicePixelRatio < 1.5 ? 2 : 1 }));
  let drawing = $state(true);
  let frameRequest = 0;
  $effect(() => {
    void [fonts, settings.colours];
    if (!painter || !chart) return;
    drawing = true;
    frameRequest ||= requestAnimationFrame(() => {
      frameRequest = 0;
      if (chart) painter?.draw(chart, settings.colours, Math.min(devicePixelRatio, 2));
      drawing = false;
    });
  });
  $effect(() => () => {
    cancelAnimationFrame(frameRequest);
    clearTimeout(still);
  });
  $effect(() => {
    picture.seen = size && view && data ? { size, view, curve: final ? shown : null } : null;
  });

  // Hands -------------------------------------------------------------------------------------------

  const pointers = new Map<number, { x: number; y: number }>();
  let pressed: { x: number; y: number; moved: boolean } | null = null;
  let band = $state.raw<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  let dragging = $state(false);

  closedByBack(() => picture.zooming, () => (picture.zooming = false));
  closedByBack(() => picture.picked !== null, () => (picture.picked = null));

  const at = (e: MouseEvent) => {
    const { left, top } = frame.getBoundingClientRect();
    return [e.clientX - left, e.clientY - top] as const;
  };
  const gestures = zoomGestures(
    (factor, x, y) => data && view && size && look(zoomed(view, size, factor, x, Math.min(y, size.height))),
    () => pointers.size,
  );
  /** Centre of the fingers and their mean distance from it. */
  function grip() {
    const all = [...pointers.values()];
    const x = all.reduce((sum, p) => sum + p.x, 0) / all.length;
    const y = all.reduce((sum, p) => sum + p.y, 0) / all.length;
    return { x, y, reach: all.reduce((sum, p) => sum + Math.hypot(p.x - x, p.y - y), 0) / all.length };
  }

  function down(e: PointerEvent) {
    if (e.button !== 0 || !data) return;
    frame.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const [x, y] = at(e);
    pressed = pointers.size === 1 ? { x, y, moved: false } : null;
    band = null;
    dragging = true;
  }
  function move(e: PointerEvent) {
    if (!pointers.has(e.pointerId) || !view || !size) return;
    const [x, y] = at(e);
    const before = grip();
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const after = grip();
    if (pressed && Math.hypot(x - pressed.x, y - pressed.y) > 4) pressed.moved = true;
    if (pointers.size === 1) {
      if (!pressed?.moved) return;
      if (picture.zooming) {
        const inside = (v: number, most: number) => Math.min(most, Math.max(0, v));
        band = { x0: pressed.x, y0: inside(pressed.y, size.height), x1: inside(x, size.width), y1: inside(y, size.height) };
        return;
      }
    }
    const { left, top } = frame.getBoundingClientRect();
    let next = panned(view, size, after.x - before.x, after.y - before.y);
    if (before.reach > 5 && after.reach > 5) next = zoomed(next, size, after.reach / before.reach, after.x - left, Math.min(after.y - top, size.height));
    look(next);
  }
  function up(e: PointerEvent) {
    if (!pointers.delete(e.pointerId)) return;
    dragging = pointers.size > 0;
    if (dragging) return;
    session.endGroup();
    const press = pressed;
    pressed = null;
    if (e.type !== "pointercancel" && press && view && size) {
      if (band) {
        const { x0, y0, x1, y1 } = band;
        if (Math.abs(x1 - x0) > 8 && Math.abs(y1 - y0) > 8) {
          look(between(view, size, x0, y0, x1, y1), null);
          picture.zooming = false;
        }
      } else if (!press.moved && !picture.zooming) pick(press.x, press.y, e.pointerType === "mouse" ? 12 : 24);
    }
    band = null;
  }

  /** The point nearest to a place of the picture, or above or below a place of the strip. */
  function pick(px: number, py: number, reach: number) {
    if (!data || !view || !size) return;
    const to = transform(view, size);
    let nearest: { i: number; away: number } | null = null;
    data.columns[0].forEach((v, i) => {
      const away = Math.hypot(to.x(v) - px, py > size!.height ? 0 : to.y(data!.columns[1][i]) - py);
      if (away < reach && away < (nearest?.away ?? Infinity)) nearest = { i, away };
    });
    const found = (nearest as { i: number } | null)?.i ?? null;
    picture.picked = found === picture.picked ? null : found;
  }
  /** The next point to the left or right, whatever the order of the rows. */
  function step(by: 1 | -1) {
    const x = data!.columns[0];
    const order = x.map((_, i) => i).sort((a, b) => x[a] - x[b] || a - b);
    const next = order[order.indexOf(picture.picked!) + by];
    if (next !== undefined) picture.picked = next;
  }

  function key(e: KeyboardEvent) {
    if (!data || !view || !size || e.ctrlKey || e.metaKey || e.altKey) return;
    const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
    if (way) {
      const far = e.shiftKey ? 160 : 40;
      if (picture.picked !== null && way[0] !== 0) step(way[0] as 1 | -1);
      else look(panned(view, size, -way[0] * far, way[1] * far));
      e.preventDefault();
      return;
    }
    const run = (id: string) => () => own[id]?.();
    const action: Record<string, () => void> = {
      "+": () => look(zoomed(view!, size!, 1.25)),
      "=": () => look(zoomed(view!, size!, 1.25)),
      "-": () => look(zoomed(view!, size!, 0.8)),
      0: run("all"),
      f: run("all"),
      z: () => (picture.zooming = !picture.zooming),
      r: () => law && (picture.residuals = !picture.residuals),
      g: () => session.change({ ...session.project, grid: !session.project.grid }),
      Enter: () => pick(size!.width / 2, size!.height / 2, Infinity),
      Escape: () => {
        band = null;
        if (picture.zooming || picture.picked !== null) laws.end();
      },
    };
    const letter = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (!Object.hasOwn(action, letter)) return;
    action[letter]();
    e.preventDefault();
  }
  const own: Record<string, () => void> = { all: () => session.project.dataView !== null && lookAtData(session, null) };

  // Data from elsewhere -----------------------------------------------------------------------------

  const LARGEST = 4 * 2 ** 20;
  async function drop(e: DragEvent) {
    const file = e.dataTransfer?.files[0];
    if (!file) return;
    e.preventDefault();
    if (file.size > LARGEST) return session.say({ text: "The file is larger than 4 MB.", wrong: true });
    const text = decodeTable(new Uint8Array(await file.arrayBuffer()));
    if (text.startsWith("cartesian-project")) session.load(file.name, text);
    else table.take(file.name, text);
  }
  function paste(e: ClipboardEvent) {
    const text = e.clipboardData?.getData("text/plain") ?? "";
    // A field takes what is pasted into it, and a dialog lies over the page.
    if (e.defaultPrevented || text.trim() === "" || (e.target as HTMLElement).closest?.("input, textarea, dialog") || session.dialog !== null) return;
    e.preventDefault();
    table.take("Data", text);
  }

  const points = $derived(data ? count(data.columns[0].length, "point") : "");
  const description = $derived.by(() => {
    if (!data || !view) return "Plot without data";
    const curve = law && shown ? (laws.closest ? ` Dotted: ${lineOf(law.tree)}, which does not describe the data.` : ` Curve: ${lineOf(law.tree)}.`) : "";
    return `Plot, ${rangeText(view)}. ${points}.${curve}`;
  });
  const said = $derived.by(() => {
    if (!data || picture.picked === null) return "";
    const { word, rest } = pointClaim(data, picture.picked, law);
    return `${word}: ${rest.join(", ")}`;
  });
  /** In the plane, where a press would be; for the tests. */
  const where = $derived(data && view && size ? JSON.stringify({ view, size, strip }) : undefined);
</script>

<svelte:window ondragover={(e) => e.dataTransfer?.types.includes("Files") && e.preventDefault()} ondrop={drop} onpaste={paste} />

<div class="plot">
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class={["frame", { dragging, zoom: picture.zooming, still: !data }]}
    bind:this={frame}
    {@attach gestures}
    role="application"
    aria-roledescription="plot"
    aria-label={description}
    aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown + - 0 F Enter"
    tabindex="0"
    data-ready={!drawing && !moving && (law === null || final)}
    data-seen={where}
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={up}
    onkeydown={key}
  >
    <canvas bind:this={canvas}></canvas>
    {#if band}
      <div class="band" style:left="{Math.min(band.x0, band.x1)}px" style:top="{Math.min(band.y0, band.y1)}px" style:width="{Math.abs(band.x1 - band.x0)}px" style:height="{Math.abs(band.y1 - band.y0)}px"></div>
    {/if}
  </div>
  <span class="hidden-text" role="status">{said}</span>
</div>

{#if table.asked}{#key table.asked}<ColumnsDialog {session} asked={table.asked} />{/key}{/if}

<style>
  .plot {
    position: absolute;
    inset: 0;
    overflow: hidden;
    background: var(--paper);
  }
  /* The frame of the focus lies around the picture, over what stands beside it, so that it covers nothing of it. */
  .plot:has(> .frame:focus-visible) {
    z-index: 1;
    overflow: visible;
  }
  .frame {
    position: absolute;
    inset: 0;
    overflow: hidden;
    touch-action: none;
    user-select: none;
    -webkit-user-select: none;
    -webkit-touch-callout: none;
  }
  .frame:focus-visible {
    outline: 2px solid var(--ink);
    outline-offset: 0;
  }
  .still {
    cursor: default;
  }
  .dragging {
    cursor: grabbing;
  }
  .zoom {
    cursor: crosshair;
  }
  canvas {
    display: block;
    width: 100%;
    height: 100%;
  }
  .band {
    position: absolute;
    border: 1.5px dashed var(--ink);
    pointer-events: none;
  }
</style>
