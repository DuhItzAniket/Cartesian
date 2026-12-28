<script lang="ts">
  import { settings } from "../appearance/settings.svelte.ts";
  import { transform } from "../plot/annotations.ts";
  import type { Curve } from "../plot/draw.ts";
  import { cameraOn, viewOf } from "../plot/view.ts";
  import type { Session } from "../session.svelte.ts";
  import { dot } from "../space/camera.ts";
  import { sectionName } from "../space/scene.ts";
  import { frameOf, fromShares, joined } from "../space/section.ts";
  import Picture from "./Picture.svelte";

  /** The section as a flat picture: the cells of the plotter, or dotted lines from the triangles while something moves. */
  let { session, width }: { session: Session; width: number } = $props();
  const section = $derived(session.project.space.section!);
  const box = $derived(session.project.space.box);
  const frame = $derived(frameOf(section, box));
  const surfaces = $derived(session.entries.filter((e) => session.states.get(e.id)?.kind === "surface"));
  const cuts = $derived(surfaces.map((e) => ({ e, ...session.space.cutOf(e) })));
  /** Stays the same list while only the view turns, so that the flat picture is not drawn again with every movement. */
  let before: Curve[] = [];
  const curves = $derived.by<Curve[]>(() => {
    const now = cuts.flatMap(({ e, enclosed }) => (enclosed ? [{ number: session.numberOf(e.id), colour: section.colour, width: 2, result: enclosed, stale: false }] : []));
    const same = now.length === before.length && now.every((c, i) => c.result === before[i].result && c.number === before[i].number && c.colour === before[i].colour);
    return same ? before : (before = now);
  });
  const ready = $derived(cuts.length > 0 && curves.length === cuts.length);
  const tiles = $derived(curves.find((c) => c.number === session.numberOf(session.selected ?? 0)) ?? curves[0]);

  const size = $derived.by(() => {
    const { view } = frame;
    const share = view ? (view.yMax - view.yMin) / (view.xMax - view.xMin) : 1;
    return { width, height: Math.round(width * Math.min(1.15, Math.max(0.35, share))) };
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
    {#if ready}
      <Picture {label} {size} {camera} {curves} tiles={tiles.result} numbers tagged={curves.length > 1} fontSize={13 * settings.choices.textSize} />
    {:else}
      <svg width={size.width} height={size.height} viewBox="0 0 {size.width} {size.height}" role="img" aria-label={label}>
        <path d={lines.join("")} stroke={settings.colours[`curve${section.colour}` as "curve1"]} />
      </svg>
    {/if}
    <figcaption class="s m">{frame.names[0]} to the right, {frame.names[1]} up{#if frame.names[0] === "s"}, measured in the plane{/if}</figcaption>
  </figure>
{:else}
  <p class="m">The plane does not meet the box.</p>
{/if}

<style>
  figure :global(canvas),
  svg {
    border: 1px solid var(--line);
    background: var(--paper);
  }
  path {
    fill: none;
    stroke-width: 2.5;
    stroke-dasharray: 2.5 4;
  }
  figcaption {
    margin-top: 4px;
  }
</style>
