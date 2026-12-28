<script lang="ts">
  import { colourName } from "../appearance/colour.ts";
  import { settings } from "../appearance/settings.svelte.ts";
  import type { SurfaceResult } from "../engine/types.ts";
  import { PLOT_FONT } from "../plot/draw.ts";
  import { onStep, stepOf } from "../project/project.ts";
  import { angleOf, turned, type Shape } from "../project/space.ts";
  import type { Session } from "../session.svelte.ts";
  import { closer, Lens, lookAlong, onto, orbit, shifted, tilted, type Look } from "../space/camera.ts";
  import { formerSurfaces, surfacesOf } from "../space/from-session.ts";
  import { coarser } from "../space/latest.ts";
  import { paint, type Mark } from "../space/marks.ts";
  import { sectionName, shapePicture, simplePicture, surfacePicture, type SurfacePicture } from "../space/scene.ts";
  import { offsets } from "../space/section.ts";
  import { NoGraphics, SurfacePainter } from "../space/surface-gl.ts";
  import { inShort, number } from "../space/words.ts";
  import IconButton from "./IconButton.svelte";
  import LookMenu from "./LookMenu.svelte";
  import Segments from "./Segments.svelte";
  import { zoomGestures } from "./zoom-gestures.ts";

  let { session, layout }: { session: Session; layout: string } = $props();
  const phone = $derived(layout === "phone" || layout === "flat");

  let frame: HTMLDivElement;
  let back: HTMLCanvasElement;
  let card = $state<HTMLCanvasElement>();
  let front: HTMLCanvasElement;
  let fonts = $state(0);
  /** `card`: drawn by the graphics card. `none`: there is no WebGL2. `lost`: the card was reset and may come back. */
  let graphics = $state<"card" | "none" | "lost">("card");
  let reason = $state("");
  let painter: SurfacePainter | null = null;
  /** Counts the canvases: a card that does not come back gets a new one. */
  let attempt = $state(0);
  let band = $state.raw<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  let dragging = $state(false);
  /** The picture is being turned or moved. */
  let gazing = $state(false);

  const size = $derived(session.spaceSize);
  const camera = $derived(session.project.space.camera);
  const shape = $derived(session.shapeShown);
  const shaped = $derived(shape ? session.space.shapeOf(shape.id) : null);
  const { surfaces, cuts } = $derived(surfacesOf(session));
  const former = $derived(formerSurfaces(session));
  const both = $derived(size !== null && size.width >= 560);
  const panes = $derived<("projection" | "slice")[]>(both ? ["projection", "slice"] : [session.shapePicture]);
  const fontSize = $derived((phone ? 13 : 14) * settings.choices.textSize);

  // Canvases -----------------------------------------------------------------------------------------

  $effect(() => {
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width >= 20 && height >= 20) session.spaceSize = { width, height };
    });
    observer.observe(frame);
    const wanted = [`400 13px "Source Sans 3"`, `600 13px "Source Sans 3"`, `italic 18px "STIX Two Math"`];
    // The canvas does not wait for fonts by itself.
    void Promise.all(wanted.map((f) => document.fonts.load(f, "0123\u2212xyz"))).then(() => fonts++);
    return () => observer.disconnect();
  });

  $effect(() => {
    void attempt;
    const canvas = card;
    if (!canvas) return;
    const start = () => {
      try {
        painter = new SurfacePainter(canvas);
        graphics = "card";
      } catch (error) {
        painter = null;
        graphics = "none";
        reason = error instanceof NoGraphics ? error.message : String(error);
      }
      ask();
    };
    let given: ReturnType<typeof setTimeout> | undefined;
    const lost = (e: Event) => {
      // Without this the browser would not give the card back.
      e.preventDefault();
      painter = null;
      graphics = "lost";
      given = setTimeout(() => graphics === "lost" && attempt++, 4000);
      ask();
    };
    const restored = () => {
      clearTimeout(given);
      start();
    };
    canvas.addEventListener("webglcontextlost", lost);
    canvas.addEventListener("webglcontextrestored", restored);
    start();
    return () => {
      clearTimeout(given);
      canvas.removeEventListener("webglcontextlost", lost);
      canvas.removeEventListener("webglcontextrestored", restored);
      painter?.dispose();
      painter = null;
    };
  });

  /** Coarse meshes for the drawing without the graphics card. */
  let coarse = $state.raw<ReadonlyMap<number, SurfaceResult>>(new Map());
  const asked = new Map<number, SurfaceResult>();
  $effect(() => {
    if (graphics === "card") return;
    for (const { id, result } of surfaces) {
      if (asked.get(id) === result) continue;
      asked.set(id, result);
      const request = coarser(result.settings, result.form, result.form === "height" ? 2600 : 11_000) ?? result.settings;
      session.engine.surface({ ...request, measure: false }).then(
        (light) => asked.get(id) === result && (coarse = new Map([...coarse, [id, light]])),
        () => {},
      );
    }
  });

  // Drawing ------------------------------------------------------------------------------------------

  let measurer: CanvasRenderingContext2D | null = null;
  function measure(text: string): number {
    measurer ??= document.createElement("canvas").getContext("2d")!;
    measurer.font = `${fontSize}px ${PLOT_FONT}`;
    return measurer.measureText(text).width;
  }

  let frameRequest = 0;
  const ask = () => (frameRequest ||= requestAnimationFrame(draw));
  $effect(() => {
    void [fonts, attempt, coarse, graphics, size, camera, surfaces, cuts, shaped, panes, session.project.space, settings.colours, fontSize, phone, gazing, session.atSection];
    ask();
  });
  $effect(() => () => cancelAnimationFrame(frameRequest));

  let picture: SurfacePicture | null = null;
  let lens = $state.raw<Lens | null>(null);
  /** Pictures after which the next one of the screen came late, one after the other. */
  let lagging = 0;
  let weak = false;
  /** The coarse meshes are seen at this moment. */
  let rough = $state(false);

  /** On phones buttons lie over the right side of the picture, or over its top if it is low; elsewhere the cross of the axes. */
  const low = $derived(size !== null && matchMedia("(max-height: 40rem)").matches);
  const margin = $derived<[number, number, number, number]>(!phone ? [8, 0, 0, 0] : low ? [44, 0, 0, 0] : [0, 56, 0, 0]);

  function draw(now: number): void {
    frameRequest = 0;
    if (!size) return;
    if (!gazing) lagging = 0;
    // Counted from this picture to the next one of the screen, not to the next movement, which may come later.
    else requestAnimationFrame((next) => (lagging = next - now > 25 ? lagging + 1 : 0));
    // On a device that cannot keep up, the moving picture has one pixel per unit and coarse meshes.
    if (lagging > 3) weak = true;
    const light = weak && gazing;
    const ratio = light ? 1 : Math.min(devicePixelRatio, 2);
    const style = { size, colours: settings.colours, fontSize, measure, margin, flatBar: layout === "phone", showBar: size.height > 230 };
    if (shape) {
      picture = null;
      const marks: Mark[] = [];
      fill(back, ratio, []);
      const wide = size.width / panes.length;
      const context = begin(front, ratio);
      panes.forEach((which, i) => {
        if (!shaped) return;
        const pane = shapePicture(which, session.project, shape!.colour, shaped, { ...style, size: { width: wide, height: size!.height }, margin: [both ? 2.8 * fontSize : low ? 46 : 48 + 1.4 * fontSize, phone && !low ? 52 : 0, 0, 0] });
        if (i === 0) lens = pane.lens;
        context.save();
        context.beginPath();
        context.rect(i * wide, 0, wide, size!.height);
        context.clip();
        context.translate(i * wide, 0);
        paint(context, pane.marks);
        context.restore();
      });
      paint(context, marks);
      expose(lens, wide);
      return;
    }
    const drawn = light ? surfacesOf(session, true) : { surfaces, cuts };
    rough = light && drawn.surfaces.some((s, i) => s.result !== surfaces[i]?.result);
    picture = surfacePicture(session.project, drawn.surfaces, drawn.cuts, style);
    lens = picture.lens;
    if (painter && graphics === "card") {
      fill(back, ratio, picture.back);
      painter.draw(picture.scene, ratio, gazing);
    } else fill(back, ratio, [...picture.back, ...simplePicture(picture, coarse)]);
    paint(begin(front, ratio), picture.front);
    expose(lens, size.width);
  }

  function begin(canvas: HTMLCanvasElement, ratio: number): CanvasRenderingContext2D {
    const [w, h] = [Math.round(size!.width * ratio), Math.round(size!.height * ratio)];
    if (canvas.width !== w || canvas.height !== h) [canvas.width, canvas.height] = [w, h];
    const context = canvas.getContext("2d")!;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, size!.width, size!.height);
    return context;
  }

  function fill(canvas: HTMLCanvasElement, ratio: number, marks: readonly Mark[]): void {
    const context = begin(canvas, ratio);
    context.fillStyle = settings.colours.paper;
    context.fillRect(0, 0, size!.width, size!.height);
    paint(context, marks);
  }

  /** What the pixels show, for the test that projects corners by itself. */
  function expose(l: Lens | null, width: number): void {
    if (!l) return;
    const middle = l.see([(l.box.xMin + l.box.xMax) / 2, (l.box.yMin + l.box.yMax) / 2, (l.box.zMin + l.box.zMax) / 2]);
    front.dataset.seen = JSON.stringify({ box: l.box, stretch: l.stretch, scale: l.scale, centre: middle.slice(0, 2), camera, width, handle: picture?.handle?.at ?? null });
  }

  // Movement -----------------------------------------------------------------------------------------

  let gazeTimer: ReturnType<typeof setTimeout> | undefined;
  function gaze(next: typeof camera, group: string | null = "gaze"): void {
    if (group !== null) {
      gazing = true;
      clearTimeout(gazeTimer);
      gazeTimer = setTimeout(() => (gazing = dragging), 160);
    }
    session.gaze(next, group);
  }
  $effect(() => () => clearTimeout(gazeTimer));

  /** Place in the pane under the pointer; both panes move together. */
  const paneWidth = $derived(size ? size.width / (shape ? panes.length : 1) : 1);
  const paneSize = $derived(size ? { width: paneWidth, height: size.height } : null);
  const inPane = (x: number) => (shape ? x % paneWidth : x);
  const at = (e: MouseEvent): [number, number] => {
    const { left, top } = frame.getBoundingClientRect();
    return [e.clientX - left, e.clientY - top];
  };

  const pointers = new Map<number, { x: number; y: number }>();
  let pressed: { x: number; y: number; way: "turn" | "move" | "zoom" | "section" | "deep"; moved: boolean; offset: number } | null = null;

  const gestures = zoomGestures(
    (factor, x, y) => paneSize && gaze(closer(session.project.space.camera, paneSize, factor, inPane(x), y)),
    () => pointers.size,
  );

  function onHandle(x: number, y: number, touch: boolean): boolean {
    const handle = picture?.handle;
    return !!handle && Math.hypot(handle.at[0] - x, handle.at[1] - y) < (touch ? 28 : 16);
  }

  function down(e: PointerEvent) {
    if (e.button !== 0 && e.button !== 2) return;
    frame.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    dragging = true;
    band = null;
    if (pointers.size > 1) {
      pressed = null;
      return;
    }
    const [x, y] = at(e);
    const tool = session.spaceTool;
    const way = !shape && onHandle(x, y, e.pointerType === "touch") ? "section" : e.button === 2 || e.shiftKey || tool === "pan" ? "move" : tool === "zoom" ? "zoom" : shape && (e.ctrlKey || e.metaKey || session.dragsShape) ? "deep" : "turn";
    pressed = { x, y, way, moved: false, offset: session.project.space.section?.offset ?? 0 };
    if (way === "section") session.atSection = true;
  }

  function grip() {
    const all = [...pointers.values()];
    const x = all.reduce((sum, p) => sum + p.x, 0) / all.length;
    const y = all.reduce((sum, p) => sum + p.y, 0) / all.length;
    return { x, y, reach: all.reduce((sum, p) => sum + Math.hypot(p.x - x, p.y - y), 0) / all.length };
  }

  function move(e: PointerEvent) {
    const [x, y] = at(e);
    if (!pointers.has(e.pointerId)) {
      hovered = !shape && e.pointerType === "mouse" && onHandle(x, y, false);
      return;
    }
    if (!paneSize) return;
    const before = grip();
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const after = grip();
    const [dx, dy] = [after.x - before.x, after.y - before.y];
    const now = session.project.space.camera;
    if (pointers.size > 1) {
      const { left, top } = frame.getBoundingClientRect();
      let next = shifted(now, paneSize, dx, dy);
      if (before.reach > 5 && after.reach > 5) next = closer(next, paneSize, after.reach / before.reach, inPane(after.x - left), after.y - top);
      return gaze(next);
    }
    if (!pressed) return;
    if (!pressed.moved && Math.hypot(x - pressed.x, y - pressed.y) <= 3) return;
    // The way that was needed to tell a drag from a click is not lost.
    const [fx, fy] = pressed.moved ? [dx, dy] : [x - pressed.x, y - pressed.y];
    pressed.moved = true;
    if (pressed.way === "turn") gaze(orbit(now, fx, fy));
    else if (pressed.way === "move") gaze(shifted(now, paneSize, fx, fy));
    else if (pressed.way === "zoom") band = { x0: pressed.x, y0: pressed.y, x1: x, y1: y };
    else if (pressed.way === "deep") deep(fx, fy);
    else slide(x - pressed.x, y - pressed.y);
  }

  function up(e: PointerEvent) {
    if (!pointers.delete(e.pointerId)) return;
    dragging = pointers.size > 0;
    if (dragging) {
      pressed = null;
      return;
    }
    gazing = false;
    session.endGroup();
    if (band && paneSize && e.type !== "pointercancel") {
      const [from, to] = [[inPane(band.x0), band.y0], [inPane(band.x0) + band.x1 - band.x0, band.y1]] as [[number, number], [number, number]];
      if (Math.abs(to[0] - from[0]) > 8 && Math.abs(to[1] - from[1]) > 8) {
        gaze(onto(camera, paneSize, from, to), null);
        session.spaceTool = "turn";
      }
    }
    band = null;
    pressed = null;
  }
  let hovered = $state(false);

  /** Moves the section so that its handle follows the pointer. */
  function slide(dx: number, dy: number): void {
    const { section, box } = session.project.space;
    const way = picture?.handle?.way;
    if (!section || !way || !pressed) return;
    const [low, high] = offsets(section.normal, box);
    const along = way[0] ** 2 + way[1] ** 2;
    // Seen from the front, the plane does not move on the screen; then up is towards its normal.
    const by = Math.sqrt(along) * (high - low) > 30 ? (dx * way[0] + dy * way[1]) / along : (-dy / 200) * (high - low);
    const step = stepOf({ name: "", value: 0, min: low, max: high });
    session.cutAt({ offset: onStep(pressed.offset + by, step) }, "section");
  }

  function step(by: number): void {
    const { section, box } = session.project.space;
    if (shape?.shape) {
      const { size: reach, slices } = shape.shape;
      const size = stepOf({ name: "", value: 0, min: -reach, max: reach });
      session.adjustShape(shape.id, (s) => ({ ...s, slices: [Math.min(reach, Math.max(-reach, onStep(slices[0] + 5 * by * size, size))), ...slices.slice(1)] }), "slice");
    } else if (section) {
      const [low, high] = offsets(section.normal, box);
      const size = stepOf({ name: "", value: 0, min: low, max: high });
      session.cutAt({ offset: onStep(section.offset + 5 * by * size, size) }, "section");
    }
  }

  /** By hand and by playing, angles are hundredths of a degree. Finer ones could not be read. */
  const plus = (s: Shape, plane: readonly [number, number], degrees: number) => turned(s, plane, Number((angleOf(s, plane) + degrees).toFixed(2)));

  /** Turns the shape in its chosen planes: sideways in the first, up and down in the second. */
  function deep(dx: number, dy: number): void {
    if (!shape) return;
    session.adjustShape(shape.id, (s) => {
      const [first, second] = s.chosen;
      const next = first ? plus(s, first, 0.4 * dx) : s;
      return second ? plus(next, second, -0.4 * dy) : next;
    }, "shape");
  }

  // Playing: the chosen planes turn by themselves. With reduced motion they go on in single steps, twice a second.
  // The effect depends on the shape that plays and not on its angles, so that playing stays one step of undo.
  const playingId = $derived(session.playing && shape ? shape.id : null);
  $effect(() => {
    const id = playingId;
    if (id === null) return;
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let last = performance.now();
    let request = 0;
    const by = (degrees: number) =>
      session.adjustShape(id, (s) => s.chosen.reduce((next, plane) => plus(next, plane, degrees), s), "play");
    const next = (now: number) => {
      by(Math.min(100, now - last) * 0.001 * session.speed);
      last = now;
      request = requestAnimationFrame(next);
    };
    if (calm) {
      const timer = setInterval(() => by(session.speed / 2), 500);
      return () => (clearInterval(timer), session.endGroup());
    }
    request = requestAnimationFrame(next);
    return () => (cancelAnimationFrame(request), session.endGroup());
  });

  function key(e: KeyboardEvent) {
    if (!paneSize || e.altKey) return;
    const way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (way && (e.ctrlKey || e.metaKey)) {
      if (!shape) return;
      deep(12.5 * way[0], 12.5 * way[1]);
    } else if (way) {
      if (e.shiftKey) gaze(shifted(camera, paneSize, 40 * way[0], 40 * way[1]));
      else gaze(tilted(camera, camera.direction - 5 * way[0], camera.elevation - 5 * way[1]));
    } else {
      if (e.ctrlKey || e.metaKey) return;
      const look = (axis: Look) => () => gaze(lookAlong(camera, axis), null);
      const action: Record<string, () => void> = {
        "+": () => gaze(closer(camera, paneSize!, 1.25)),
        "=": () => gaze(closer(camera, paneSize!, 1.25)),
        "-": () => gaze(closer(camera, paneSize!, 0.8)),
        0: () => session.resetSpace(),
        f: () => gaze({ ...camera, zoom: 1, right: 0, down: 0 }, null),
        x: look("x"),
        y: look("y"),
        z: look("z"),
        p: () => gaze({ ...camera, perspective: !camera.perspective }, null),
        s: () => !shape && session.toggleSection(),
        PageUp: () => step(1),
        PageDown: () => step(-1),
        " ": () => shape && (session.playing = !session.playing),
        Escape: () => {
          band = null;
          session.playing = false;
          session.spaceTool = "turn";
        },
      };
      const name = e.key.length === 1 ? e.key.toLowerCase() : e.key;
      if (!Object.hasOwn(action, name)) return;
      action[name]();
    }
    e.preventDefault();
  }

  // Cross of the axes --------------------------------------------------------------------------------

  const gizmo = $derived.by(() => {
    if (!size) return [];
    const { right, up, eye } = new Lens(camera, { width: 100, height: 100 }, { xMin: 0, xMax: 1, yMin: 0, yMax: 1, zMin: 0, zMax: 1 }, false, [0, 0, 0, 0]);
    return (["x", "y", "z"] as const)
      .flatMap((axis, d) => [1, -1].map((side) => ({ axis, side, x: 48 + 35 * side * right[d], y: 48 - 35 * side * up[d], near: side * eye[d] })))
      .sort((a, b) => a.near - b.near);
  });

  const description = $derived.by(() => {
    const seen = `Seen from ${number(camera.direction, 4)}\u00b0, ${number(camera.elevation, 4)}\u00b0 above.`;
    if (shape) {
      const s = session.states.get(shape.id);
      if (s?.kind !== "shape") return "Picture in space without a shape";
      const parts = s.result.slice;
      return `Picture in space. ${session.lineOf(shape)}. Slice at ${s.result.settings.slices?.map((v) => number(v)).join(", ")}: ${parts && parts.dimension === 3 ? `${parts.counts[0]} corners, ${parts.counts[1]} edges, ${parts.counts[2]} faces` : "no solid"}. ${seen}`;
    }
    const { box, section } = session.project.space;
    const ends = (["x", "y", "z"] as const).map((a) => `${a} from ${number(box[`${a}Min`])} to ${number(box[`${a}Max`])}`).join(", ");
    const parts = session.entries.flatMap((e) => {
      const s = session.states.get(e.id);
      return s?.kind === "surface" ? [`Surface ${session.numberOf(e.id)}: ${session.lineOf(e)}, ${colourName(settings.colours[`curve${e.colour}` as "curve1"])}. ${s.result.evidence}. ${inShort(s.result)}`] : [];
    });
    if (parts.length === 0) parts.push("No surface.");
    return `Picture in space, ${ends}. ${parts.join(" ")}${section ? ` Section ${sectionName(section)}.` : ""} ${seen}`;
  });
</script>

<div class="plot">
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class={["frame", session.spaceTool, { dragging, handle: hovered }]}
    bind:this={frame}
    {@attach gestures}
    role="application"
    aria-roledescription="picture in space"
    aria-label={description}
    aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown + - 0 F X Y Z P S PageUp PageDown"
    tabindex="0"
    data-ready={!session.busy && session.settled && !gazing}
    data-graphics={graphics}
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={up}
    oncontextmenu={(e) => e.preventDefault()}
    onkeydown={key}
  >
    <canvas bind:this={back}></canvas>
    {#key attempt}<canvas bind:this={card} class={{ off: shape !== null || graphics !== "card" }}></canvas>{/key}
    <canvas bind:this={front}></canvas>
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

  {#if shape?.shape}
    {#each panes as which, i (which)}
      <div class="title" style:left="{i * paneWidth}px" style:max-width="{paneWidth - (i === 0 && !phone ? 110 : phone ? 64 : 0)}px">
        {#if both}
          <h2>{which === "projection" ? "Projection" : "Slice"}</h2>
        {:else}
          <Segments label="Picture of the shape" options={[["projection", "Projection"], ["slice", "Slice"]]} value={session.shapePicture} onchange={(v) => (session.shapePicture = v)} />
        {/if}
        <p class={["s m", { "hidden-text": low && !both }]}>
          {#if which === "projection"}
            {shape.shape.eye > 0 ? `seen from the distance ${number(shape.shape.eye, 4)}` : "parallel projection"}{#if shape.shape.dimension === 4}; the slice is tinted{/if}
          {:else}
            {shape.shape.dimension === 4 ? "s" : "positions"} = {shape.shape.slices.map((v) => number(v, 4)).join(", ")}
          {/if}
        </p>
      </div>
      {#if i > 0}<div class="between" style:left="{i * paneWidth}px"></div>{/if}
    {/each}
    {#if shaped?.slice && shaped.slice.dimension < 3 && panes.includes("slice")}
      <p class="nothing" style:left="{both ? paneWidth : 0}px" style:width="{paneWidth}px">{shaped.slice.dimension < 0 ? "The slice is empty here." : "The slice is flat here."}</p>
    {/if}
  {:else if surfaces.length === 0 && !session.busy && session.settled}
    <p class="nothing">{session.entries.length === 0 ? "Type an equation with x, y and z, for example z = x*y." : "No surface to draw."}</p>
  {/if}

  {#if !phone}
    <!-- A shortcut for the pointer. The same views are in the menu beside the tools and on the keys x, y and z. -->
    <svg class="gizmo" viewBox="0 0 96 96" aria-hidden="true" data-test="gizmo" style:right={shape && both ? `${paneWidth + 8}px` : undefined}>
      {#each gizmo as { axis, side, x, y } (axis + side)}
        {#if side > 0}<path d="M48 48L{x} {y}" />{/if}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <g onclick={() => gaze(axis === "z" ? tilted(camera, 0, 90 * side) : tilted(camera, axis === "x" ? 90 * side : side > 0 ? 180 : 0, 0), null)}>
          <circle cx={x} cy={y} r={side > 0 ? 11 : 5} class={{ far: side < 0 }} />
          {#if side > 0}<text {x} y={y + 4.5}>{axis}</text>{/if}
        </g>
      {/each}
    </svg>
  {/if}

  {#if graphics !== "card" && !shape}
    <div class="notice-graphics s" role="status" data-test="graphics">
      {#if graphics === "lost"}<b>The graphics card was reset.</b> The picture is drawn more simply until it is back.
      {:else if phone}<b>No WebGL2 on this device.</b> The surface is drawn more simply, and a figure cannot be saved.
      {:else}<b>No WebGL2 on this device.</b> The surface is drawn with fewer triangles, without lines and hatching. Numbers, sections, 3D files and tables are not affected; a figure cannot be saved.{#if reason && !reason.includes("no WebGL2")}{" "}{reason}{/if}{/if}
    </div>
  {:else if rough && !shape}
    <div class="notice-graphics s">Fewer triangles while it moves</div>
  {:else if former && !shape}
    <div class="notice-graphics s" role="status"><span class="grey"></span>Grey: {former}</div>
  {/if}

  {#if phone}
    <div class="floating">
      <LookMenu {session} align="right" />
      <IconButton icon="zoomin" label="Zoom in" onclick={() => paneSize && gaze(closer(camera, paneSize, 1.5), null)} />
      <IconButton icon="zoomout" label="Zoom out" onclick={() => paneSize && gaze(closer(camera, paneSize, 1 / 1.5), null)} />
      <IconButton icon="fit" label="Show everything" onclick={() => gaze({ ...camera, zoom: 1, right: 0, down: 0 }, null)} />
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
    inset: 2px;
    overflow: hidden;
    touch-action: none;
    user-select: none;
    -webkit-user-select: none;
    -webkit-touch-callout: none;
    cursor: grab;
  }
  .frame:focus-visible {
    outline: 2px solid var(--ink);
    outline-offset: 0;
  }
  .dragging {
    cursor: grabbing;
  }
  .zoom {
    cursor: crosshair;
  }
  .handle {
    cursor: ns-resize;
  }
  canvas {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
  }
  .off {
    visibility: hidden;
  }
  .band {
    position: absolute;
    border: 1.5px dashed var(--ink);
    pointer-events: none;
  }
  .title {
    position: absolute;
    top: 10px;
    padding: 0 14px;
    pointer-events: none;
  }
  .title :global(.seg) {
    width: max-content;
    pointer-events: auto;
  }
  .between {
    position: absolute;
    top: 0;
    bottom: 0;
    border-left: 1px solid var(--line);
  }
  .nothing {
    position: absolute;
    top: 45%;
    left: 0;
    width: 100%;
    padding: 0 20px;
    text-align: center;
    color: var(--ink2);
    pointer-events: none;
  }
  .gizmo {
    position: absolute;
    right: 8px;
    top: 8px;
    width: 96px;
    height: 96px;
    pointer-events: none;
  }
  .gizmo path {
    stroke: var(--ink2);
    stroke-width: 1.5;
  }
  .gizmo g {
    cursor: pointer;
    pointer-events: auto;
  }
  .gizmo circle {
    fill: var(--raised);
    stroke: var(--ink);
    stroke-width: 1.25;
  }
  .gizmo .far {
    fill: var(--paper);
    stroke: var(--edge);
  }
  .gizmo g:hover circle {
    fill: var(--mark);
  }
  .gizmo text {
    font: italic 400 15px var(--math);
    text-anchor: middle;
    fill: var(--ink);
  }
  .notice-graphics {
    position: absolute;
    left: 12px;
    bottom: 12px;
    max-width: min(24rem, calc(100% - 24px));
    padding: 7px 12px;
    background: var(--raised);
    border: 1px solid var(--line);
    border-radius: var(--r);
  }
  .grey {
    display: inline-block;
    width: 1em;
    height: 0.8em;
    margin-right: 8px;
    background: var(--edge);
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
