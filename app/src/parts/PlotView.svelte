<script lang="ts">
  import { settings } from "../appearance/settings.svelte.ts";
  import Formula from "../formula/Formula.svelte";
  import { hasMath, lineOf } from "../formula/text.ts";
  import type { Free } from "../plot/annotations.ts";
  import { cornerFor, placeNear, transform } from "../plot/annotations.ts";
  import { nearestCell, nextCell, tileAt } from "../plot/cells.ts";
  import { Painter, type Curve, type Scene } from "../plot/draw.ts";
  import { pan, viewOf, zoom } from "../plot/view.ts";
  import { emptyShare, outward } from "../plot/words.ts";
  import type { Session } from "../session.svelte.ts";
  import IconButton from "./IconButton.svelte";

  let { session, layout }: { session: Session; layout: string } = $props();
  const phone = $derived(layout === "phone" || layout === "flat");

  let frame: HTMLDivElement;
  let canvas: HTMLCanvasElement;
  let painter = $state.raw<Painter>();
  let fonts = $state(0);
  let former = $state<HTMLDivElement>();
  let formerAt = $state.raw<{ left: number; top: number; corner: string } | null>(null);
  let legend = $state<HTMLDivElement>();
  let callout = $state<HTMLDivElement>();
  let legendAt = $state.raw<{ left: number; top: number; corner: string } | null>(null);
  let calloutAt = $state.raw<{ left: number; top: number } | null>(null);
  type Covered = { left: number; top: number; width: number; height: number }[];
  let lastCovered: Covered = [];
  let lastLeader: { x: number; from: number; to: number } | null = null;
  let buttons = $state<HTMLDivElement>();
  /** Place of the buttons over the plot. It is measured only when it can change, because that costs a layout of the page. */
  let buttonsAt: Covered[number] | null = null;
  let band = $state.raw<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  let dragging = $state(false);
  const pointers = new Map<number, { x: number; y: number }>();
  let pressed: { x: number; y: number; moved: boolean } | null = null;

  const { camera, size } = $derived({ camera: session.camera, size: session.size });
  const tiles = $derived(session.tiles);
  const tile = $derived(session.shownTile);
  /** The equation of the button for the tiles. */
  const target = $derived.by(() => {
    const e = session.equation(session.tilesTarget);
    return e && { number: session.numberOf(e.id), colour: e.colour };
  });
  const traced = $derived(session.traced);
  const box = $derived(tile ?? (traced && { ...traced, bounds: { view: traced.bounds } }));

  /** Bounds of the tile or cell in the box, rounded outward. */
  const ends = $derived.by(() => {
    if (!box) return null;
    const { xMin, xMax, yMin, yMax } = box.bounds.view;
    // A cell is hardly wider than a pixel; more than two digits of its width say nothing.
    const digits = tile ? 4 : 2;
    return { x: outward(xMin, xMax, digits), y: outward(yMin, yMax, digits) };
  });

  $effect(() => {
    painter = new Painter(canvas);
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width >= 20 && height >= 20) session.resize({ width, height });
    });
    observer.observe(frame);
    // The canvas does not wait for fonts by itself.
    void Promise.all(["400", "600"].map((w) => document.fonts.load(`${w} 13px "Source Sans 3"`, "0123\u2212+"))).then(() => fonts++);
    return () => observer.disconnect();
  });

  $effect(() => {
    const box = buttons;
    void size;
    if (!box) return;
    const measure = () => {
      buttonsAt = { left: box.offsetLeft - 4, top: box.offsetTop - 4, width: box.offsetWidth + 8, height: box.offsetHeight + 8 };
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(box);
    return () => observer.disconnect();
  });

  const fontSize = $derived(13 * settings.textScale);

  /** The scene that the page wants, drawn with the next picture of the screen and not more often. */
  let wanted: Scene | null = null;
  let frameRequest = 0;
  let lateDrawing: ReturnType<typeof setTimeout> | undefined;
  /** The scene of the layers, when they were finished, and how many milliseconds they took. */
  let made: { scene: Scene; at: number; took: number } | null = null;
  /** Late pictures of the present movement, and whether that has happened on this device. */
  let lagging = 0;
  let painted = 0;
  let weak = false;
  let drawn = 0;
  /** A picture that is being made in parts, when it was begun, and how many milliseconds have gone into it. */
  let open: { from: Scene; scene: Scene; parts: ReturnType<Painter["begin"]>; since: number; took: number } | null = null;
  /** The picture on the screen is not yet the one of the page. */
  let drawing = $state(false);
  /** A picture that takes longer than this many milliseconds would hold up the refresh of the screen. */
  const SLOW = 8;
  /** Milliseconds of a refresh that may go into its parts. The rest belongs to the slider and the words of the page. */
  const SHARE = 5;
  /** After this many milliseconds the rest of the picture is made at once, so that the curve does not lag far behind. */
  const LONGEST = 60;

  $effect(() => {
    void [fonts, legend, callout, former, box, session.former, session.changing, phone];
    if (!camera || !size) return;
    wanted = {
      camera,
      size,
      // Canvases above two pixels per unit cost time and show nothing more.
      ratio: Math.min(devicePixelRatio, 2),
      curves: session.curves,
      front: session.selected === null ? null : session.numberOf(session.selected),
      tiles: tiles?.result ?? null,
      grid: session.project.grid,
      numbers: true,
      tagged: true,
      colours: settings.colours,
      fontSize,
      waiting: session.waiting,
      frame: tile?.bounds.view ?? null,
      cross: traced?.bounds ?? null,
    };
    drawing = true;
    frameRequest ||= requestAnimationFrame(paint);
  });
  $effect(() => () => {
    cancelAnimationFrame(frameRequest);
    clearTimeout(lateDrawing);
    session.shows(null);
  });

  const sameCurve = (a: Curve, b: Curve | undefined) =>
    b !== undefined && a.result === b.result && a.stale === b.stale && a.number === b.number && a.colour === b.colour && a.width === b.width;
  /** The layers can serve for the scene, apart from its camera. */
  function fits(old: Scene, now: Scene): boolean {
    const same = (["ratio", "size", "front", "tiles", "colours", "fontSize", "waiting"] as const).every((k) => old[k] === now[k]);
    return same && old.curves.length === now.curves.length && old.curves.every((c, i) => sameCurve(c, now.curves[i]));
  }

  /**
   * While the view moves, the finished picture follows at once, and a new one is made from newer results only as
   * often as the device can do it without a jerk: at most an eighth of the time goes into it. If the view
   * is at rest, a picture that takes long is made over several refreshes; the next one then begins with the newest result.
   */
  function paint(): void {
    frameRequest = 0;
    clearTimeout(lateDrawing);
    if (!painter || !wanted) return;
    const now = performance.now();
    if (open && session.restless !== "view" && open.scene.camera === wanted.camera && open.scene.size === wanted.size && open.scene.colours === wanted.colours) {
      proceed(open, now);
      return;
    }
    open = null;
    drawing = false;
    const moving = session.restless === "view";
    if (session.restless === null) lagging = 0;
    else if (now - painted > 22 && now - painted < 200) lagging++;
    painted = now;
    // One pixel per unit is enough for a picture that moves on a device that cannot keep up.
    if (lagging > 3) weak = true;
    const scene: Scene = weak && session.restless ? { ...wanted, ratio: 1 } : wanted;
    let old = made !== null && fits(made.scene, scene) && (moving || made.scene.camera === scene.camera);
    if (!old && made && moving && made.scene.size === scene.size && made.scene.ratio === scene.ratio && made.took > 2) {
      const rest = made.at + 8 * made.took - now;
      if (rest > 0) {
        old = true;
        lateDrawing = setTimeout(() => (frameRequest ||= requestAnimationFrame(paint)), rest);
      }
    }
    const full = { ...scene, covered: lastCovered, leader: lastLeader };
    if (!old && !moving && made && made.took > SLOW && made.scene.camera === scene.camera && made.scene.size === scene.size) {
      open = { from: wanted, scene: full, parts: painter.begin(full), since: now, took: 0 };
      drawing = true;
      proceed(open, now);
      return;
    }
    const { free } = old ? painter.move(full) : painter.draw(full);
    if (!old) {
      made = { scene, at: now, took: performance.now() - now };
      judge(made.took, 14);
    }
    finish(scene, free, old);
  }

  /** The device is weak if its pictures take longer than `most`. The first ones take longer everywhere. */
  function judge(took: number, most: number): void {
    if (++drawn > 3 && took > most) weak = true;
  }

  /** Does parts of a picture for a share of the refresh, and shows it with the last one. */
  function proceed(job: NonNullable<typeof open>, now: number): void {
    const start = performance.now();
    const share = now - job.since > LONGEST ? Infinity : SHARE;
    let part = job.parts.next();
    while (!part.done && performance.now() - start < share) part = job.parts.next();
    job.took += performance.now() - start;
    // A newer picture may be wanted by now.
    drawing = !part.done || wanted !== job.from;
    if (drawing) frameRequest ||= requestAnimationFrame(paint);
    if (!part.done) return;
    made = { scene: job.scene, at: now, took: job.took };
    // One in parts may take a few refreshes before the curve lags behind.
    judge(job.took, 40);
    open = null;
    finish(job.scene, part.value.free, false);
  }

  function finish(scene: Scene, free: Free, old: boolean): void {
    if (!painter) return;
    const boxes = { covered: lastCovered, leader: lastLeader };
    place(scene, free);
    if (boxes.covered !== lastCovered || boxes.leader !== lastLeader) {
      // Once more with the boxes, so that no number of a curve lies under one.
      const again = { ...scene, covered: lastCovered, leader: lastLeader };
      if (old) painter.move(again);
      else painter.annotate(again);
    }
    // The curves of the layers. The scene may already want others.
    if (made) session.shows({ curves: made.scene.curves, tiles: made.scene.tiles, scaled: painter.scaled });
  }

  /** Puts the boxes where they cover no curve. */
  function place({ size }: Scene, free: Free): void {
    const view = viewOf(wanted!.camera, size);
    let leader: typeof lastLeader = null;
    const covered: Covered = [];
    const clear: Free = (l, t, r, b) => free(l, t, r, b) && !covered.some((c) => l < c.left + c.width && r > c.left && t < c.top + c.height && b > c.top);
    if (buttons && buttonsAt) covered.push(buttonsAt);
    if (box && callout) {
      const calloutSize = { width: callout.offsetWidth, height: callout.offsetHeight };
      const to = transform(view, size);
      const { xMin, xMax, yMin, yMax } = box.bounds.view;
      const around = { left: Math.max(0, to.x(xMin)), right: Math.min(size.width, to.x(xMax)), top: Math.max(0, to.y(yMax)), bottom: Math.min(size.height, to.y(yMin)) };
      const at = placeNear(calloutSize, around, size, clear);
      if (at.left !== calloutAt?.left || at.top !== calloutAt.top) calloutAt = at;
      covered.push({ ...at, ...calloutSize });
      // Straight up or down, if the box stands there.
      const x = Math.max(at.left, around.left) + 16;
      if (tile && x < Math.min(at.left + calloutSize.width, around.right) - 6) {
        const bottom = at.top + calloutSize.height;
        if (bottom < around.top) leader = { x, from: bottom, to: around.top };
        else if (at.top > around.bottom) leader = { x, from: around.bottom, to: at.top };
      }
    }
    if (legend) {
      const legendSize = { width: legend.offsetWidth, height: legend.offsetHeight };
      const corners = ["bottom-left", "bottom-right", "top-left", "top-right"] as const;
      // While the view moves, the box keeps its corner as long as it can.
      const kept = session.restless !== null && corners.find((c) => c === legendAt?.corner);
      const order = kept ? [kept, ...corners.filter((c) => c !== kept)] : corners;
      const at = cornerFor(legendSize, size, clear, order, { left: 44, right: 12, top: 12, bottom: 36 });
      if (at?.corner !== legendAt?.corner || at?.left !== legendAt?.left || at?.top !== legendAt?.top) legendAt = at;
      if (at) covered.push({ ...at, ...legendSize });
    }
    if (former) {
      const formerSize = { width: former.offsetWidth, height: former.offsetHeight };
      const at = cornerFor(formerSize, size, clear, ["top-left", "top-right", "bottom-right", "bottom-left"], { left: 44, right: 12, top: 14, bottom: 36 });
      if (at?.corner !== formerAt?.corner || at?.left !== formerAt?.left || at?.top !== formerAt?.top) formerAt = at;
      if (at) covered.push({ ...at, ...formerSize });
    }
    if (JSON.stringify(covered) !== JSON.stringify(lastCovered)) lastCovered = covered;
    if (JSON.stringify(leader) !== JSON.stringify(lastLeader)) lastLeader = leader;
  }

  $effect(() => {
    // The place in the status line takes over what has no room in the plot.
    session.legendInPlot = legendAt !== null && !phone;
  });

  const at = (e: MouseEvent) => {
    const { left, top } = frame.getBoundingClientRect();
    return [e.clientX - left, e.clientY - top] as const;
  };
  const inPlane = (px: number, py: number): [number, number] => {
    const view = session.view!;
    return [view.xMin + px * camera!.unitsPerPixel, view.yMax - py * camera!.unitsPerPixel];
  };

  // These listeners must be able to stop the page from scrolling, hence `passive: false`.
  $effect(() => {
    let scale = 1;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      if (!session.camera || !session.size) return;
      const lines = e.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1;
      // Browsers report a pinch on a touchpad as a wheel with small steps and the control key.
      const speed = e.ctrlKey ? 0.01 : 0.0015;
      const delta = Math.max(-400, Math.min(400, e.deltaY * lines));
      session.look(zoom(session.camera, session.size, Math.exp(-delta * speed), ...at(e)));
    };
    // Safari and WKWebView on macOS report a pinch on a touchpad by their own events. On touch
    // screens these come in addition to the pointers, which are handled below.
    const gestureStart = (e: Event) => {
      e.preventDefault();
      scale = 1;
    };
    const gestureChange = (e: Event) => {
      e.preventDefault();
      const gesture = e as MouseEvent & { scale: number };
      if (session.camera && session.size && pointers.size === 0) {
        session.look(zoom(session.camera, session.size, gesture.scale / scale, ...at(gesture)));
      }
      scale = gesture.scale;
    };
    const options = { passive: false };
    frame.addEventListener("wheel", wheel, options);
    frame.addEventListener("gesturestart", gestureStart, options);
    frame.addEventListener("gesturechange", gestureChange, options);
    return () => {
      frame.removeEventListener("wheel", wheel);
      frame.removeEventListener("gesturestart", gestureStart);
      frame.removeEventListener("gesturechange", gestureChange);
    };
  });

  function down(e: PointerEvent) {
    if (e.button !== 0 || !camera) return;
    frame.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const [x, y] = at(e);
    pressed = pointers.size === 1 ? { x, y, moved: false } : null;
    band = null;
    dragging = true;
    if (session.tool === "trace" && pointers.size === 1) follow(x, y);
  }

  /** Centre of the fingers and their mean distance from it. */
  function grip() {
    const all = [...pointers.values()];
    const x = all.reduce((sum, p) => sum + p.x, 0) / all.length;
    const y = all.reduce((sum, p) => sum + p.y, 0) / all.length;
    return { x, y, reach: all.reduce((sum, p) => sum + Math.hypot(p.x - x, p.y - y), 0) / all.length };
  }

  function move(e: PointerEvent) {
    if (!camera || !size) return;
    const [x, y] = at(e);
    if (!pointers.has(e.pointerId)) {
      if (session.tool === "trace" && e.pointerType === "mouse") follow(x, y);
      return;
    }
    const before = grip();
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const after = grip();
    if (pressed && !pressed.moved && Math.hypot(x - pressed.x, y - pressed.y) > 4) pressed.moved = true;
    if (pointers.size === 1) {
      if (session.tool === "trace") return follow(x, y);
      if (session.tool === "zoom" && pressed) {
        band = { x0: pressed.x, y0: pressed.y, x1: x, y1: y };
        return;
      }
      if (pressed && !pressed.moved) return;
    }
    const { left, top } = frame.getBoundingClientRect();
    let next = pan(camera, after.x - before.x, after.y - before.y);
    if (before.reach > 5 && after.reach > 5) next = zoom(next, size, after.reach / before.reach, after.x - left, after.y - top);
    session.look(next);
  }

  function up(e: PointerEvent) {
    if (!pointers.delete(e.pointerId)) return;
    dragging = pointers.size > 0;
    if (pointers.size > 0) return;
    session.endGroup();
    const press = pressed;
    pressed = null;
    if (e.type === "pointercancel" || !press) {
      band = null;
      return;
    }
    if (band && camera && size) {
      const [w, h] = [Math.abs(band.x1 - band.x0), Math.abs(band.y1 - band.y0)];
      if (w > 8 && h > 8) {
        const [x, y] = inPlane((band.x0 + band.x1) / 2, (band.y0 + band.y1) / 2);
        const units = camera.unitsPerPixel * Math.max(w / size.width, h / size.height);
        session.look(zoom({ x, y, unitsPerPixel: units }, size, 1), null);
        session.tool = "select";
      }
      band = null;
    } else if (!press.moved && session.tool === "select") click(press.x, press.y);
  }

  /** A click chooses the curve under it, or shows the bounds of the empty tile. */
  function click(px: number, py: number) {
    const [x, y] = inPlane(px, py);
    let nearest: { id: number; away: number } | null = null;
    for (const curve of session.curves) {
      if (curve.stale) continue;
      const cell = nearestCell(curve.result, x, y);
      if (!cell) continue;
      const { view, depth } = curve.result.settings;
      const n = 2 ** depth;
      const cx = view.xMin + ((cell.column + 0.5) / n) * (view.xMax - view.xMin);
      const cy = view.yMin + ((cell.row + 0.5) / n) * (view.yMax - view.yMin);
      const away = Math.hypot(cx - x, cy - y) / camera!.unitsPerPixel;
      if (away < 8 && away < (nearest?.away ?? Infinity)) nearest = { id: session.project.equations[curve.number - 1].id, away };
    }
    if (nearest) {
      session.tile = null;
      session.select(nearest.id);
      return;
    }
    ask(x, y);
  }

  function ask(x: number, y: number) {
    const found = tiles && tileAt(tiles.result, x, y);
    const same = found && tile && found.level === tile.tile.level && found.column === tile.tile.column && found.row === tile.tile.row;
    if (found && !same) void session.askTile(found);
    else session.tile = null;
  }

  function follow(px: number, py: number) {
    const id = session.selected;
    const state = id === null ? null : session.states.get(id);
    if (id === null || state?.kind !== "enclosed") return;
    const [x, y] = inPlane(px, py);
    session.trace = { id, x, y };
  }

  function step(dx: number, dy: number, far: boolean) {
    if (!traced) {
      if (size) follow(size.width / 2, size.height / 2);
      return;
    }
    const by = Math.max(1, Math.round((2 ** traced.result.settings.depth / 200) * (far ? 8 : 1)));
    session.traceCell(traced.id, traced.result, nextCell(traced.result, traced.tile, dx, dy, by));
  }

  function key(e: KeyboardEvent) {
    if (!camera || !size || e.ctrlKey || e.metaKey || e.altKey) return;
    const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
    if (way) {
      if (session.tool === "trace") step(way[0], way[1], e.shiftKey);
      else session.look(pan(camera, -way[0] * (e.shiftKey ? 160 : 40), way[1] * (e.shiftKey ? 160 : 40)));
      e.preventDefault();
      return;
    }
    const tools = { v: "select", h: "pan", z: "zoom", t: "trace" } as const;
    const action: Record<string, () => void> = {
      "+": () => session.look(zoom(camera!, size!, 1.25)),
      "=": () => session.look(zoom(camera!, size!, 1.25)),
      "-": () => session.look(zoom(camera!, size!, 0.8)),
      0: () => session.reset(),
      f: () => void session.fit(),
      g: () => session.change({ ...session.project, grid: !session.project.grid }),
      Enter: () => session.tool === "select" && ask(camera!.x, camera!.y),
      Escape: () => {
        session.tile = null;
        session.trace = null;
        band = null;
        session.tool = "select";
      },
    };
    const letter = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (letter in tools) session.useTool(tools[letter as keyof typeof tools]);
    else if (Object.hasOwn(action, letter)) action[letter]();
    else return;
    e.preventDefault();
  }

  const description = $derived.by(() => {
    if (session.curves.length === 0 || !session.view) return "Plot without a curve";
    // While somebody types, the curve of the former text is seen for a moment, and nothing is said about it.
    const shown = session.curves.filter((c) => session.states.get(session.project.equations[c.number - 1].id)?.kind === "enclosed");
    const [x, y] = [session.ends!.x, session.ends!.y];
    const place = `Plot, x from ${x[0]} to ${x[1]}, y from ${y[0]} to ${y[1]}.`;
    // The results still belong to a former view or value.
    if (session.changing) return place;
    const parts = shown.map((c) => {
      const e = session.project.equations[c.number - 1];
      const empty = c.result.markedCells === 0 ? "no point in this view" : `${emptyShare(c.result)} of the view is empty`;
      return `Equation ${c.number}: ${session.lineOf(e)}, ${empty}.`;
    });
    return [place, ...parts].join(" ");
  });

  const difference = $derived.by(() => {
    const state = tile && session.states.get(tile.id);
    return state && "formula" in state ? state.formula.difference : null;
  });
  /** The formula has values on the chosen tile. */
  const defined = $derived(tile !== null && !Number.isNaN(tile.bounds.low));
  const others = $derived.by(() => {
    const numbers = session.curves.map((c) => c.number).filter((n) => n !== tiles?.number);
    return numbers.length === 1 ? `equation ${numbers[0]}` : "the other equations";
  });
  const chosenColour = $derived(session.equation(tile?.id ?? traced?.id ?? tiles?.id ?? null)?.colour);
</script>

<div class="plot">
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class={["frame", session.tool, { dragging }]}
    bind:this={frame}
    role="application"
    aria-roledescription="plot"
    aria-label={description}
    aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown + - 0 F Enter"
    tabindex="0"
    data-ready={!session.busy && session.settled && !session.changing && !drawing}
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={up}
    onkeydown={key}
  >
    <canvas bind:this={canvas}></canvas>
    {#if band}
      <div
        class="band"
        style:left="{Math.min(band.x0, band.x1)}px"
        style:top="{Math.min(band.y0, band.y1)}px"
        style:width="{Math.abs(band.x1 - band.x0)}px"
        style:height="{Math.abs(band.y1 - band.y0)}px"
      ></div>
    {/if}
  </div>

  {#if tiles && !phone}
    <div
      class={["legend", { away: !legendAt }]}
      bind:this={legend}
      aria-hidden={!legendAt}
      style:left="{legendAt?.left ?? 0}px"
      style:top="{legendAt?.top ?? 0}px"
      data-test="legend"
    >
      <p><i class="nb" data-curve={chosenColour && session.equation(tiles.id)?.colour}>{tiles.number}</i><b>{session.changing === "value" || session.changing === "picture" ? `Equation ${tiles.number} is changing` : `No point of equation ${tiles.number}`}</b></p>
      <p><i class="chip pos">+</i>F &gt; 0</p>
      <p><i class="chip neg">&minus;</i>F &lt; 0</p>
      {#if tiles.result.undefinedTiles > 0}<p><i class="chip none"></i>F has no value</p>{/if}
      {#if layout === "wide"}
        <p class="m">F: left side minus right side.{#if session.curves.length > 1}<br />The tiles say nothing about {others}.{/if}</p>
      {/if}
    </div>
  {/if}

  {#if session.former && !phone}
    <div class={["legend old", { away: !formerAt }]} bind:this={former} style:left="{formerAt?.left ?? 0}px" style:top="{formerAt?.top ?? 0}px">
      <p><span class="dots"></span>{session.former}</p>
    </div>
  {/if}

  {#if box}
    <div class={["callout", { away: !calloutAt }]} bind:this={callout} style:left="{calloutAt?.left ?? 0}px" style:top="{calloutAt?.top ?? 0}px" data-test="callout" role="status">
      {#if tile}
        <b><i class="nb" data-curve={chosenColour}>{tile.number}</i>{defined ? `No point of equation ${tile.number} here` : `Equation ${tile.number} has no value here`}</b>
        <dl>
          <dt>x</dt><dd>{ends?.x.join(" to ")}</dd>
          <dt>y</dt><dd>{ends?.y.join(" to ")}</dd>
          <dt class="f">{#if difference}F = {#if hasMath()}<Formula tree={difference} />{:else}{lineOf(difference)}{/if}{/if}</dt>
          {#if defined}<dt>is between</dt><dd>{outward(tile.bounds.low, tile.bounds.high).join(" and ")}</dd>{/if}
        </dl>
        {#if !defined}<p class="m">The formula is defined at no point of this tile.</p>{/if}
      {:else if traced}
        <b><i class="nb" data-curve={chosenColour}>{traced.number}</i>Undecided cell of equation {traced.number}</b>
        <dl>
          <dt>x</dt><dd>{ends?.x.join(" to ")}</dd>
          <dt>y</dt><dd>{ends?.y.join(" to ")}</dd>
        </dl>
        <p class="m">If the curve has a point here, it lies between these bounds.</p>
      {/if}
    </div>
  {/if}

  {#if phone}
    <div class="floating" bind:this={buttons}>
      <IconButton
        icon="tiles"
        label={target ? `${session.tilesId === null ? "Show" : "Hide"} the empty tiles of equation ${target.number}` : "Empty tiles: no curve is shown"}
        pressed={session.tilesId !== null}
        disabled={target === null}
        equation={target}
        onclick={() => session.toggleTiles()}
      />
      <IconButton icon="zoomin" label="Zoom in" onclick={() => camera && size && session.look(zoom(camera, size, 1.5), null)} />
      <IconButton icon="zoomout" label="Zoom out" onclick={() => camera && size && session.look(zoom(camera, size, 1 / 1.5), null)} />
      <IconButton icon="fit" label="Whole curve" onclick={() => void session.fit()} />
    </div>
  {/if}
</div>

<style>
  .plot {
    position: relative;
    flex: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    background: var(--paper);
  }
  .frame {
    position: absolute;
    /* Room for the frame of the keyboard focus, which would otherwise cover marked cells. */
    inset: 2px;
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
  .pan {
    cursor: grab;
  }
  .dragging:is(.pan, .select) {
    cursor: grabbing;
  }
  .zoom,
  .trace {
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
  .legend,
  .callout {
    position: absolute;
    background: var(--raised);
    border: 1px solid var(--line);
    border-radius: var(--r);
    padding: 8px 12px;
    font-size: var(--fs-s);
    pointer-events: none;
    width: max-content;
    max-width: calc(100% - 16px);
  }
  .legend {
    display: grid;
    gap: 4px;
  }
  .legend p {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .old {
    padding: 7px 12px;
  }
  .dots {
    width: 1.5rem;
    border-top: 3px dotted var(--ink3);
  }
  .legend .m {
    display: block;
    max-width: 14.1rem;
    line-height: 1.3;
  }
  .chip {
    width: 1.25rem;
    height: 1.125rem;
    border: 1px solid var(--tile);
    display: grid;
    place-items: center;
    line-height: 1;
    font-style: normal;
    color: var(--enclosed);
  }
  .pos {
    background: var(--pos);
  }
  .neg {
    background: var(--neg);
  }
  .none {
    background: repeating-linear-gradient(135deg, var(--tile) 0 1px, var(--paper) 1px 5px);
  }
  .away {
    visibility: hidden;
  }
  .callout {
    border-color: var(--ink);
    padding: 10px 12px;
    min-width: 14rem;
    max-width: min(20rem, calc(100% - 16px));
  }
  .callout b {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 3px;
  }
  .callout dl {
    display: grid;
    grid-template-columns: auto auto;
    gap: 2px 16px;
  }
  .callout dt {
    color: var(--ink2);
  }
  .callout dd {
    text-align: right;
  }
  .callout .f {
    grid-column: 1 / -1;
    overflow: hidden;
    white-space: nowrap;
  }
  .callout .f :global(math) {
    font-size: 1.05em;
  }
  .floating {
    position: absolute;
    right: 8px;
    top: 8px;
    display: flex;
    flex-direction: column;
    background: var(--raised);
    border: 1px solid var(--line);
    border-radius: var(--r);
  }
  @media (max-height: 40rem) {
    .floating {
      flex-direction: row;
    }
  }
</style>
