<script lang="ts">
  import { settings } from "../appearance/settings.svelte.ts";
  import { transform } from "../plot/annotations.ts";
  import { italics } from "../formula/letters.ts";
  import type { Curve } from "../plot/draw.ts";
  import { cameraOn, viewOf } from "../plot/view.ts";
  import type { Session } from "../session.svelte.ts";
  import { dot, stepFor } from "../space/camera.ts";
  import { label as numbered } from "../plot/view.ts";
  import { sectionColour, sectionName } from "../space/scene.ts";
  import { frameOf, fromShares, joined } from "../space/section.ts";
  import Picture from "./Picture.svelte";

  /** The section as a flat picture: the cells of the plotter, or dotted lines from the triangles while something moves. */
  let { session, width }: { session: Session; width: number } = $props();
  const section = $derived(session.project.space.section!);
  const colour = $derived(sectionColour(session.project));
  const box = $derived(session.project.space.box);
  const frame = $derived(frameOf(section, box));
  const surfaces = $derived(session.entries.filter((e) => session.states.get(e.id)?.kind === "surface"));
  const cuts = $derived(surfaces.map((e) => ({ e, ...session.space.cutOf(e) })));
  /** Stays the same list while only the view turns, so that the flat picture is not drawn again with every movement. */
  let before: Curve[] = [];
  const curves = $derived.by<Curve[]>(() => {
    const now = cuts.flatMap(({ e, enclosed }) => (enclosed ? [{ number: session.numberOf(e.id), colour, width: 2, result: enclosed, stale: false }] : []));
    const same = now.length === before.length && now.every((c, i) => c.result === before[i].result && c.number === before[i].number && c.colour === before[i].colour);
    return same ? before : (before = now);
  });
  const ready = $derived(cuts.length > 0 && curves.length === cuts.length);
  const tiles = $derived(curves.find((c) => c.number === session.numberOf(session.selected ?? 0)) ?? curves[0]);

  const size = $derived.by(() => {
    const { view } = frame;
    const share = view ? (view.yMax - view.yMin) / (view.xMax - view.xMin) : 1;
    const wide = width - margin;
    // As high as the strip that was computed, or a little higher, so that it can be seen.
    return { width: wide, height: Math.max(48, Math.round(wide * Math.min(1.15, share))) };
  });

  // The numbers stand outside, where they cover no cell and keep their places while the section moves.
  const fontSize = $derived(13 * settings.textScale);
  const margin = $derived(Math.round(3.2 * fontSize));
  const ticks = $derived.by(() => {
    if (!camera) return [];
    const view = viewOf(camera, size);
    const to = transform(view, size);
    const side = (low: number, high: number, length: number) => {
      const step = stepFor(high - low, Math.max(2, length / (4 * fontSize)));
      const first = Math.ceil(low / step - 1e-9);
      return Array.from({ length: Math.max(0, Math.floor(high / step + 1e-9) - first + 1) }, (_, i) => ({ value: (first + i) * step, text: numbered((first + i) * step, step) }));
    };
    const [right, up] = frame.names;
    // The names of the coordinates stand at the ends, where a number gives way to them.
    const ends = [
      { text: right, x: width, y: size.height, dx: 0, dy: 0, at: [width - 1, size.height + 4 + fontSize], anchor: "end", name: true },
      { text: up, x: margin, y: 0, dx: 0, dy: 0, at: [margin - 7, 0.6 * fontSize], anchor: "end", name: true },
    ];
    const clear = (t: { at: number[]; anchor: string; text: string }) => (t.anchor === "middle" ? t.at[0] + 0.3 * fontSize * t.text.length < width - 1.1 * fontSize : t.at[1] > 1.7 * fontSize);
    return [
      ...[
      ...side(view.xMin, view.xMax, size.width).map(({ value, text }) => ({ text, x: margin + to.x(value), y: size.height, dx: 0, dy: 4, at: [Math.min(margin + to.x(value), width - 0.3 * fontSize * text.length), size.height + 4 + fontSize], anchor: "middle" })),
      ...side(view.yMin, view.yMax, size.height).map(({ value, text }) => ({ text, x: margin, y: to.y(value), dx: -4, dy: 0, at: [margin - 7, Math.min(size.height, Math.max(0.7 * fontSize, to.y(value) + 0.35 * fontSize))], anchor: "end" })),
      ].filter(clear).map((t) => ({ ...t, name: false })),
      ...ends,
    ];
  });
  const camera = $derived(frame.view && cameraOn(frame.view, size));
  const label = $derived(`Section ${sectionName(section)} as a flat picture, ${frame.names.join(" and ")} from left to right and from below to above`);

  /** Lines of the mesh in the coordinates of the plane. */
  const lines = $derived.by(() => {
    if (ready || !camera) return [];
    const to = transform(viewOf(camera, size), size);
    const { origin, u, v } = frame.plane;
    return cuts.flatMap(({ cut }) =>
      cut
        ? joined(cut).map((line) =>
            line
              .map((share, i) => {
                const p = fromShares(cut.settings.box, share);
                const w = [p[0] - origin[0], p[1] - origin[1], p[2] - origin[2]] as const;
                return `${i ? "L" : "M"}${to.x(dot(w, u)).toFixed(1)} ${to.y(dot(w, v)).toFixed(1)}`;
              })
              .join(""),
          )
        : [],
    );
  });
</script>

{#if camera && width > 40}
  <figure data-test="flat-section" data-ready={ready}>
    <svg class="numbers" width={width} height={size.height + 1.6 * fontSize} aria-hidden="true">
      {#each ticks as t (`${t.anchor}${t.text}`)}
        <path d="M{t.x} {t.y}l{t.dx} {t.dy}" />
        <text class={{ name: t.name }} x={t.at[0]} y={t.at[1]} text-anchor={t.anchor} font-size={t.name ? 1.25 * fontSize : fontSize}>{t.name ? italics(t.text) : t.text}</text>
      {/each}
    </svg>
    <div class="inside" style:left="{margin}px">
    {#if ready}
      <Picture {label} {size} {camera} {curves} smooth bounded tiles={tiles.result} tagged={curves.length > 1} {fontSize} />
    {:else}
      <svg width={size.width} height={size.height} viewBox="0 0 {size.width} {size.height}" role="img" aria-label={label}>
        <path d={lines.join("")} stroke={settings.colours[`curve${colour}` as "curve1"]} />
      </svg>
    {/if}
    </div>
  </figure>
{:else}
  <p class="m">The plane does not meet the box.</p>
{/if}

<style>
  figure {
    position: relative;
  }
  /* The name of the upright coordinate stands a little above the picture. */
  .numbers {
    overflow: visible;
  }
  .inside {
    position: absolute;
    top: 0;
  }
  .inside :global(canvas),
  .inside svg {
    outline: 1px solid var(--line);
    background: var(--paper);
  }
  .numbers path {
    stroke: var(--edge);
    stroke-width: 1;
    stroke-dasharray: none;
  }
  .numbers text {
    fill: var(--ink2);
  }
  path {
    fill: none;
    stroke-width: 2.5;
    stroke-dasharray: 2.5 4;
  }
  .numbers .name {
    font-family: var(--math);
    fill: var(--ink);
  }
</style>
