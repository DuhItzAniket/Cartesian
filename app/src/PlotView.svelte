<script lang="ts">
  import type { PlotResult } from "./engine/types.ts";
  import { Painter, readColours } from "./plot/draw.ts";
  import { firstCamera, pan, zoom, type Camera, type Size } from "./plot/view.ts";

  interface Props {
    /** The view that is shown, or null before the size of the canvas is known. */
    camera: Camera | null;
    size: Size;
    result: PlotResult | null;
    theme: string;
    description: string;
  }
  let { camera = $bindable(), size = $bindable(), result, theme, description }: Props = $props();

  let frame: HTMLDivElement;
  let canvas: HTMLCanvasElement;
  let painter: Painter;
  /** Counts changes of the system between light and dark. */
  let systemTheme = $state(0);
  const pointers = new Map<number, { x: number; y: number }>();

  $effect(() => {
    painter = new Painter(canvas);
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width < 1 || height < 1) return;
      size = { width, height };
      camera ??= firstCamera(size);
    });
    observer.observe(frame);
    const dark = matchMedia("(prefers-color-scheme: dark)");
    const changed = () => systemTheme++;
    dark.addEventListener("change", changed);
    return () => {
      observer.disconnect();
      dark.removeEventListener("change", changed);
    };
  });

  $effect(() => {
    void theme;
    void systemTheme;
    if (!camera) return;
    // Canvases above two pixels per unit cost time and show nothing more.
    painter.draw(camera, size, result, readColours(document.documentElement), Math.min(devicePixelRatio, 2));
  });

  // These listeners must be able to stop the page from scrolling, hence `passive: false`.
  $effect(() => {
    let scale = 1;
    const at = (e: MouseEvent) => {
      const box = frame.getBoundingClientRect();
      return [e.clientX - box.left, e.clientY - box.top] as const;
    };
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      if (!camera) return;
      const lines = e.deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1;
      // Browsers report a pinch on a touchpad as a wheel with small steps and the control key.
      const speed = e.ctrlKey ? 0.01 : 0.0015;
      const delta = Math.max(-400, Math.min(400, e.deltaY * lines));
      camera = zoom(camera, size, Math.exp(-delta * speed), ...at(e));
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
      if (camera && pointers.size === 0) camera = zoom(camera, size, gesture.scale / scale, ...at(gesture));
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
    if (e.button !== 0) return;
    frame.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  }

  /** Centre of the fingers and their mean distance from it. */
  function grip() {
    const all = [...pointers.values()];
    const x = all.reduce((sum, p) => sum + p.x, 0) / all.length;
    const y = all.reduce((sum, p) => sum + p.y, 0) / all.length;
    return { x, y, reach: all.reduce((sum, p) => sum + Math.hypot(p.x - x, p.y - y), 0) / all.length };
  }

  function move(e: PointerEvent) {
    if (!pointers.has(e.pointerId) || !camera) return;
    const before = grip();
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const after = grip();
    const box = frame.getBoundingClientRect();
    let next = pan(camera, after.x - before.x, after.y - before.y);
    if (before.reach > 5 && after.reach > 5) {
      next = zoom(next, size, after.reach / before.reach, after.x - box.left, after.y - box.top);
    }
    camera = next;
  }

  function up(e: PointerEvent) {
    pointers.delete(e.pointerId);
  }

  function key(e: KeyboardEvent) {
    if (!camera || e.ctrlKey || e.metaKey || e.altKey) return;
    const step = e.shiftKey ? 160 : 40;
    const next: Record<string, () => Camera> = {
      ArrowLeft: () => pan(camera!, step, 0),
      ArrowRight: () => pan(camera!, -step, 0),
      ArrowUp: () => pan(camera!, 0, step),
      ArrowDown: () => pan(camera!, 0, -step),
      "+": () => zoom(camera!, size, 1.25),
      "=": () => zoom(camera!, size, 1.25),
      "-": () => zoom(camera!, size, 0.8),
      "0": () => firstCamera(size),
    };
    if (!Object.hasOwn(next, e.key)) return;
    e.preventDefault();
    camera = next[e.key]();
  }
</script>

<div class="view">
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class="frame"
    bind:this={frame}
    role="application"
    aria-roledescription="plot"
    aria-label={description}
    aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown + - 0"
    tabindex="0"
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={up}
    onkeydown={key}
  >
    <canvas bind:this={canvas}></canvas>
  </div>
  <div class="buttons">
    <button aria-label="Zoom in" onclick={() => camera && (camera = zoom(camera, size, 1.5))}>+</button>
    <button aria-label="Zoom out" onclick={() => camera && (camera = zoom(camera, size, 1 / 1.5))}>&minus;</button>
    <button class="reset" onclick={() => (camera = firstCamera(size))}>Reset</button>
  </div>
</div>

<style>
  .view {
    position: relative;
    min-width: 0;
    min-height: 0;
  }
  .frame {
    position: absolute;
    /* Room for the frame of the keyboard focus, which would otherwise cover marked cells. */
    inset: 3px;
    overflow: hidden;
    touch-action: none;
    cursor: grab;
    user-select: none;
    -webkit-user-select: none;
  }
  .frame:active {
    cursor: grabbing;
  }
  .frame:focus-visible {
    outline-offset: 0;
  }
  canvas {
    display: block;
    width: 100%;
    height: 100%;
  }
  .buttons {
    position: absolute;
    top: 12px;
    right: calc(12px + env(safe-area-inset-right));
    display: grid;
    justify-items: end;
    gap: 4px;
  }
  .buttons button {
    width: 44px;
    padding: 0;
    font-size: 20px;
  }
  .buttons .reset {
    width: 60px;
    font-size: 15px;
  }
</style>
