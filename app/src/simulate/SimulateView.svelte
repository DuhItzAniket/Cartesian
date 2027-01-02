<script lang="ts">
  import { untrack } from "svelte";
  import { settings } from "../appearance/settings.svelte.ts";
  import { curveNames } from "../appearance/palettes.ts";
  import { spoken } from "../claims.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import Icon from "../parts/Icon.svelte";
  import Menu, { type MenuItem } from "../parts/Menu.svelte";
  import { zoomGestures } from "../parts/zoom-gestures.ts";
  import type { Covered } from "../plot/annotations.ts";
  import { gridStep } from "../plot/view.ts";
  import { onStep } from "../project/project.ts";
  import { number } from "../space/words.ts";
  import type { ViewProps } from "../views.ts";
  import { panned, zoomed, type RunCamera } from "./camera.ts";
  import { colourOf, columnsOf, directionsOf, type Column } from "./columns.ts";
  import { LatestField, requestFor } from "./directions.ts";
  import { headOf, RunPainter, type Field, type RunScene } from "./paint.ts";
  import { nameInPicture } from "../formula/letters.ts";
  import { startOf, type StartValue } from "./start.ts";
  import { rowAfter, rowAt } from "./time.ts";

  let { session, layout, over }: ViewProps = $props();
  const sim = $derived(session.simulation);
  const small = $derived(layout === "phone" || layout === "flat");

  let frame: HTMLDivElement;
  let right = $state<HTMLElement>();
  let canvases: HTMLCanvasElement[] = $state([]);
  let painter = $state.raw<RunPainter>();
  let fonts = $state(0);
  let field = $state.raw<Field | null>(null);
  let drawing = $state(false);
  let covered = $state.raw<readonly (Covered & { of: HTMLElement })[]>([]);

  const axes = $derived(sim.axes);
  const camera = $derived(sim.camera);
  const size = $derived(sim.size);
  const path = $derived(sim.path);
  /** Also while a changed text is being read, so that nothing goes and comes back. Null if it cannot be read. */
  const system = $derived(!sim.typing && sim.reading && !sim.reading.ok ? null : sim.known);
  const timed = $derived(axes?.across.kind === "time");
  const row = $derived(path ? rowAt(path, sim.time) : 0);

  $effect(() => {
    painter = new RunPainter(canvases);
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width >= 20 && height >= 20) sim.resize({ width, height });
    });
    observer.observe(frame);
    void Promise.all(['400 13px "Source Sans 3"', '16px "STIX Two Math"'].map((font) => document.fonts.load(font, "0123\u2212\u{1d465}\u2032"))).then(() => fonts++);
    return () => observer.disconnect();
  });

  const unseen = $derived(sim.camera === null);
  // The view follows the run and the axes.
  $effect(() => {
    void [sim.run, sim.size, sim.axes, sim.holding, sim.tools, sim.corner, unseen];
    untrack(() => sim.frame());
  });

  /** While the next run is about to come, the path keeps its looks; then it is dotted. */
  const present = $derived(sim.shown !== null);
  const former = $derived(sim.stale);

  // Directions ---------------------------------------------------------------------------------------

  const latest = $derived(new LatestField(session.engine, (answer) => (field = answer)));
  $effect(() => {
    if ((!sim.reading || sim.typing) && sim.lines.length > 0) return;
    const of = sim.arrows && system && axes && directionsOf(system, axes);
    if (!of || !camera || !size) return latest.ask(null);
    latest.ask(requestFor(system!, sim.lines.join("\n"), session.valuesOf(system!.parameters), of, camera, size));
  });

  // Drawing ------------------------------------------------------------------------------------------

  const agrees = $derived(sim.shown?.part.evidence === "Preview" ? sim.shown.part.agreesUntil : null);
  const dashedFrom = $derived(path && agrees !== null ? rowAfter(path, agrees) : Infinity);

  const speeds = $derived(system && present ? sim.speeds : null);
  const fitting = $derived(camera && sim.arrowTime(camera));
  /** It stays while the arrow is being dragged. */
  let held: number | null = null;
  const scale = $derived.by(() => (sim.holding && held !== null ? held : (held = fitting)));

  const upwards = $derived((axes?.upwards ?? []).map((c) => ({ column: c.index, colour: settings.colours[curveNames[timed ? colourOf(c) - 1 : 0]], name: nameInPicture(lineOf(c.tree)) })));
  const speed = $derived(speeds && scale !== null ? { columns: speeds, time: scale } : null);

  let wanted: RunScene | null = null;
  let request = 0;
  $effect(() => {
    void fonts;
    if (!camera || !size || !painter) return;
    wanted = {
      camera, size, field, former, covered, upwards, speed, dashedFrom, path: axes && path,
      ratio: Math.min(devicePixelRatio, 2),
      colours: settings.colours,
      fontSize: 13 * settings.textScale,
      grid: session.project.grid,
      across: axes?.across.index ?? 0,
      timed: timed === true,
      at: row,
      moving: moving || sim.holding || !sim.settled,
      trail: sim.trail,
      lineWidth: settings.choices.curveWidth,
    };
    drawing = true;
    request ||= requestAnimationFrame(paint);
  });
  function paint(): void {
    request = 0;
    if (!painter || !wanted) return;
    const complete = painter.draw(wanted);
    drawing = !complete;
    if (!complete) request ||= requestAnimationFrame(paint);
  }
  $effect(() => () => cancelAnimationFrame(request));

  $effect(() => {
    if (!sim.playing) return;
    let last = performance.now();
    let next = requestAnimationFrame(function tick(now) {
      // After a pause of the page, as behind another window, the run goes on where it was.
      sim.tick(Math.min(0.1, Math.max(0, now - last) / 1000));
      last = now;
      next = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(next);
  });

  // View ---------------------------------------------------------------------------------------------

  /** Somebody moves or enlarges the picture. */
  let moving = $state(false);
  let still: ReturnType<typeof setTimeout> | undefined;
  /** As in the session: after a movement so many milliseconds pass before anything is decided about the view again. */
  const REST = 180;
  function look(camera: RunCamera): void {
    moving = true;
    clearTimeout(still);
    still = setTimeout(() => (moving = false), REST);
    sim.look(camera);
  }
  $effect(() => () => clearTimeout(still));

  const pointers = new Map<number, { x: number; y: number }>();
  let dragging = $state(false);
  const at = (e: MouseEvent) => {
    const { left, top } = frame.getBoundingClientRect();
    return [e.clientX - left, e.clientY - top] as const;
  };
  const gestures = zoomGestures(
    (factor, x, y) => sim.camera && sim.size && look(zoomed(sim.camera, sim.size, factor, x, y)),
    () => pointers.size,
  );
  function grip() {
    const all = [...pointers.values()];
    const [x, y] = (["x", "y"] as const).map((k) => all.reduce((sum, p) => sum + p[k], 0) / all.length);
    return { x, y, reach: all.reduce((sum, p) => sum + Math.hypot(p.x - x, p.y - y), 0) / all.length };
  }
  function down(e: PointerEvent): void {
    if (e.button !== 0) return;
    frame.setPointerCapture(e.pointerId);
    const [x, y] = at(e);
    pointers.set(e.pointerId, { x, y });
    dragging = true;
  }
  function move(e: PointerEvent): void {
    if (!pointers.has(e.pointerId) || !sim.camera || !sim.size) return;
    const before = grip();
    const [x, y] = at(e);
    pointers.set(e.pointerId, { x, y });
    const after = grip();
    let next = panned(sim.camera, after.x - before.x, after.y - before.y);
    if (before.reach > 5 && after.reach > 5) next = zoomed(next, sim.size, after.reach / before.reach, after.x, after.y);
    look(next);
  }
  function up(e: PointerEvent): void {
    pointers.delete(e.pointerId);
    dragging = pointers.size > 0;
    if (!dragging) session.endGroup();
  }

  /** Steps of the keys through the time, as shares of the run. */
  function key(e: KeyboardEvent): void {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target !== frame) return;
    const pan = { ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
    const action: Record<string, () => void> = {
      " ": () => sim.run && sim.play(),
      ArrowLeft: () => sim.step(-1 / 200),
      ArrowRight: () => sim.step(1 / 200),
      PageDown: () => sim.step(-1 / 20),
      PageUp: () => sim.step(1 / 20),
      Home: () => sim.span && sim.seek(sim.span.from),
      End: () => sim.span && sim.seek(sim.span.to),
      "+": () => camera && size && look(zoomed(camera, size, 1.25)),
      "=": () => camera && size && look(zoomed(camera, size, 1.25)),
      "-": () => camera && size && look(zoomed(camera, size, 0.8)),
      f: () => sim.showAll(),
      0: () => sim.showAll(),
      t: () => !timed && (sim.trail = !sim.trail),
      d: () => (sim.arrows = !sim.arrows),
      g: () => session.change({ ...session.project, grid: !session.project.grid }),
    };
    const name = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (pan && (e.shiftKey || pan[1] !== 0)) {
      if (camera) look(panned(camera, 40 * pan[0], 40 * pan[1]));
    } else if (Object.hasOwn(action, name)) action[name]();
    else return;
    e.preventDefault();
  }

  // The start ----------------------------------------------------------------------------------------

  /** A place that can be moved: the start, or the tip of its speed. Axes that are null keep their value. */
  interface Handle {
    readonly key: string;
    readonly kind: "start" | "speed";
    readonly name: string;
    readonly x: number;
    readonly y: number;
    readonly across: StartValue | null;
    readonly upwards: StartValue | null;
    /** Values per unit of the picture on both axes. */
    readonly per: number;
    /** From where a speed is measured. */
    readonly from: readonly [number, number];
    /** The same place in the picture. */
    readonly root: { readonly x: number; readonly y: number };
  }
  const handles = $derived.by<Handle[]>(() => {
    if (!system || !axes || !camera || !size || (former && !sim.holding)) return [];
    const movable = (c: Column) => (c.kind === "state" ? startOf(system, session.project, c.index - 1) : null);
    const first = (c: Column, start: StartValue | null) => start?.value ?? (path && path.count > 0 ? path.rows[c.index] : Number.NaN);
    const px = (x: number, y: number) => ({ x: size.width / 2 + (x - camera.x) / camera.across, y: size.height / 2 - (y - camera.y) / camera.upwards });
    const said = (c: Column, v: number) => `${lineOf(c.tree)} ${Number.isFinite(v) ? number(v, 4) : "unknown"}`;
    const list: Handle[] = [];
    const x = timed ? null : movable(axes.across);
    for (const c of axes.upwards) {
      const y = movable(c);
      if (c.kind !== "state" || (!timed && axes.across.kind !== "state") || (!x && !y)) continue;
      const place = [timed ? system.from : first(axes.across, x), first(c, y)] as const;
      const names = timed ? said(c, place[1]) : `${said(axes.across, place[0])}, ${said(c, place[1])}`;
      list.push({ key: c.name, kind: "start", name: `Start: ${names}`, ...px(...place), across: x, upwards: y, per: 1, from: [0, 0], root: px(...place) });
      if (!speed) continue;
      const [dx, dy] = speed.columns.map((i) => startOf(system, session.project, i - 1));
      const columns = columnsOf(system);
      const way = [dx, dy].map((s, i) => first(columns[speed.columns[i]], s));
      const [root, tip] = [px(...place), px(place[0] + way[0] * speed.time, place[1] + way[1] * speed.time)];
      // At rest its tip would lie on the start, which could then not be moved.
      if ((dx || dy) && (Math.hypot(tip.x - root.x, tip.y - root.y) > 20 || sim.holding)) {
        list.push({ key: "speed", kind: "speed", name: `Speed at the start: ${said(columns[speed.columns[0]], way[0])}, ${said(columns[speed.columns[1]], way[1])}`, ...tip, across: dx, upwards: dy, per: 1 / speed.time, from: place, root });
      }
    }
    return list.filter((h) => Number.isFinite(h.x) && Number.isFinite(h.y));
  });

  function arrowTo({ root, x, y }: Handle): string {
    const length = Math.hypot(x - root.x, y - root.y) || 1;
    // From the border of the ring.
    const from = [root.x + (9 * (x - root.x)) / length, root.y + (9 * (y - root.y)) / length];
    const head = headOf(from[0], from[1], x, y, 9);
    return `M${from[0]} ${from[1]}L${x} ${y}${head ? `M${head.map(([a, b]) => `${a} ${b}`).join("L")}` : ""}`;
  }

  function put(h: Handle, px: number, py: number): void {
    if (!camera || !size) return;
    const x = (camera.x + (px - size.width / 2) * camera.across - h.from[0]) * h.per;
    const y = (camera.y - (py - size.height / 2) * camera.upwards - h.from[1]) * h.per;
    const [fineX, fineY] = [camera.across, camera.upwards].map((u) => 10 ** Math.floor(Math.log10(u * h.per)));
    let { project } = session;
    if (h.across) project = h.across.put(project, onStep(x, fineX));
    if (h.upwards) project = h.upwards.put(project, onStep(y, fineY));
    if (project !== session.project) session.change(project, `start ${h.kind}`);
  }
  let grabbed: { readonly key: string; readonly dx: number; readonly dy: number } | null = null;
  function grab(e: PointerEvent, h: Handle): void {
    if (e.button !== 0) return;
    e.stopPropagation();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    const [x, y] = at(e);
    grabbed = { key: h.key, dx: h.x - x, dy: h.y - y };
    sim.holding = true;
  }
  function drag(e: PointerEvent, h: Handle): void {
    if (grabbed?.key !== h.key) return;
    const [x, y] = at(e);
    put(h, x + grabbed.dx, y + grabbed.dy);
  }
  function release(): void {
    if (!grabbed) return;
    grabbed = null;
    sim.holding = false;
    session.endGroup();
  }
  $effect(() => () => void (sim.holding = false));
  function push(e: KeyboardEvent, h: Handle): void {
    const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
    if (!way || !camera || e.altKey || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    e.stopPropagation();
    let { project } = session;
    for (const [value, by, units] of [[h.across, way[0], camera.across], [h.upwards, way[1], camera.upwards]] as const) {
      const step = gridStep(units * h.per, e.shiftKey ? 20 : 2);
      if (value && by !== 0) project = value.put(project, onStep(value.value + by * step, step));
    }
    if (project !== session.project) session.change(project, `start ${h.kind}`);
  }

  // Names of the axes --------------------------------------------------------------------------------

  const columns = $derived(sim.known ? columnsOf(sim.known) : []);
  const items = (axis: "across" | "upwards"): MenuItem[] =>
    columns
      .filter((c) => axis === "across" || c.kind !== "time")
      .map((c) => ({
        label: lineOf(c.tree),
        tree: c.tree,
        checked: axis === "across" ? c.name === axes?.across.name : axes?.upwards.some((u) => u.name === c.name) === true,
        action: () => sim.choose(axis, c),
      }));
  /** No number of an axis lies under the button with its name. */
  function corner(node: HTMLElement) {
    const measure = () => {
      const own = frame.getBoundingClientRect();
      const others = covered.filter((c) => c.of !== node);
      const { left, top, width, height } = node.getBoundingClientRect();
      covered = [...others, { of: node, left: left - own.left - 4, top: top - own.top - 4, width: width + 8, height: height + 8 }];
    };
    const observer = new ResizeObserver(measure);
    observer.observe(frame);
    observer.observe(node);
    return () => {
      observer.disconnect();
      covered = covered.filter((c) => c.of !== node);
    };
  }
  $effect(() => (over && small ? untrack(() => corner(over)) : undefined));
  $effect(() => {
    const box = (node: HTMLElement | undefined): Covered | null => {
      const found = covered.find((c) => c.of === node);
      return found ? { left: found.left, top: found.top, width: found.width, height: found.height } : null;
    };
    const [tools, corner] = [small ? box(over) : null, box(right)];
    untrack(() => ([sim.tools, sim.corner] = [tools, corner]));
  });
  $effect(() => () => void (sim.tools = sim.corner = null));

  /** Above the keys of a phone with large text the two tools reach down to the lower corner. */
  const low = $derived(small && size !== null && size.height < 112 + 38 * settings.textScale);

  const description = $derived.by(() => {
    if (!axes || !path) return "Run: nothing is drawn";
    const names = axes.upwards.map((c) => lineOf(c.tree)).join(", ");
    const shown = `Run, ${names} over ${lineOf(axes.across.tree)}.`;
    if (former) return `${shown} Dotted: the run before the last change.`;
    const { claim } = sim.calmLine;
    // While it plays the moment is at the time line, and not read again and again.
    const moment = sim.playing || !present || path.count === 0 ? "" : ` ${[axes.across, ...axes.upwards].map((c) => [lineOf(c.tree), path.rows[row * path.width + c.index]] as const).map(([name, v]) => `${name} ${Number.isFinite(v) ? number(v, 4) : "has no value"}`).join(", ")}.`;
    return `${shown}${claim ? ` ${spoken("", claim)}.` : ""}${moment}`;
  });
</script>

{#snippet nameOf(c: Column)}
  {#if timed && c.kind !== "time" && axes!.upwards.length > 1}<i class="ink" data-curve={colourOf(c)}></i>{/if}{#if hasMath()}<Formula tree={c.tree} />{:else}{lineOf(c.tree)}{/if}
{/snippet}

<div class="plot">
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class={["frame", { dragging }]}
    bind:this={frame}
    {@attach gestures}
    role="application"
    aria-roledescription="plot"
    aria-label={description}
    aria-keyshortcuts="Space ArrowLeft ArrowRight PageUp PageDown Home End Shift+ArrowLeft Shift+ArrowRight ArrowUp ArrowDown + - F"
    tabindex="0"
    data-ready={sim.settled && !drawing && !moving && !sim.playing}
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={up}
    onkeydown={key}
  >
    {#each ["ground", "path", "path", "path", "path", "moment"] as layer, i (i)}<canvas class={layer} bind:this={canvases[i]}></canvas>{/each}
  </div>

  <!-- In a layer of their own, because the target of one at the border is wider than the picture. -->
  <div class="handles">
  {#each handles as h (h.key)}
    <button
      type="button"
      class={["handle", h.kind, { fine: !small }]}
      aria-label={h.name}
      aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown"
      title={h.kind === "speed" && speed ? `Speed. The arrow is as long as the way in ${number(speed.time)}.` : "Start"}
      style:transform="translate({h.x}px, {h.y}px)"
      onpointerdown={(e) => grab(e, h)}
      onpointermove={(e) => drag(e, h)}
      onpointerup={release}
      onpointercancel={release}
      onkeydown={(e) => push(e, h)}
      onkeyup={() => session.endGroup()}
    ></button>
    {#if h.kind === "speed"}
      <svg class="arrow" aria-hidden="true"><path d={arrowTo(h)} /></svg>
    {/if}
  {/each}
  </div>

  {#if axes}
    <div class="axis up" {@attach corner}>
      <Menu label="Upright axis" items={items("upwards")} align="left">
        <span class="hidden-text">Upright axis: </span><span class="names">{#each axes.upwards as c (c.name)}<span>{@render nameOf(c)}</span>{/each}</span><Icon name="down" size={16} />
      </Menu>
    </div>
    {#if !low}
      <div class="axis right" bind:this={right} {@attach corner}>
        <Menu label="Axis to the right" items={items("across")}>
          <span class="hidden-text">Axis to the right: </span><span class="names"><span>{@render nameOf(axes.across)}</span></span><Icon name="down" size={16} />
        </Menu>
      </div>
    {/if}
  {/if}
</div>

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
  .dragging {
    cursor: grabbing;
  }
  canvas {
    position: absolute;
    left: 0;
    top: 0;
    transform-origin: 0 0;
    pointer-events: none;
  }
  .ground,
  .moment {
    width: 100%;
    height: 100%;
  }
  .handles {
    position: absolute;
    inset: 0;
    overflow: hidden;
    pointer-events: none;
  }
  /* The target is larger than what is seen. */
  .handle {
    position: absolute;
    left: -22px;
    top: -22px;
    display: grid;
    place-items: center;
    width: 44px;
    height: 44px;
    padding: 0;
    border: 0;
    border-radius: 50%;
    background: none;
    cursor: grab;
    touch-action: none;
    pointer-events: auto;
  }
  .handle.fine {
    left: -14px;
    top: -14px;
    width: 28px;
    height: 28px;
  }
  .handle:active {
    cursor: grabbing;
  }
  .handle::before {
    content: "";
    width: 14px;
    height: 14px;
    border: 2px solid var(--ink);
    border-radius: 50%;
    background: var(--paper);
  }
  .speed {
    z-index: 1;
  }
  .speed::before {
    content: none;
  }
  .arrow {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
    fill: none;
    stroke: var(--ink);
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .axis {
    position: absolute;
  }
  .up {
    left: 6px;
    top: 6px;
    max-width: calc(100% - 72px);
  }
  .right {
    right: 6px;
    bottom: 6px;
  }
  .axis > :global(.btn) {
    background: var(--raised);
    border-color: var(--line);
    max-width: 100%;
  }
  .names {
    display: flex;
    flex-wrap: wrap;
    gap: 0 12px;
    min-width: 0;
  }
  .names > span {
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }
  .ink {
    width: 14px;
    height: 3px;
    border-radius: 1px;
    forced-color-adjust: none;
  }
</style>
