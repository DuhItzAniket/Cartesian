import type { SurfaceResult } from "../engine/types.ts";
import type { Session } from "../session.svelte.ts";
import { lookOfSurface } from "./scene.ts";
import type { CutLine, Surface } from "./surface-gl.ts";

/**
 * The surfaces of the picture. A former one is grey as soon as it lags behind by a noticeable time. With `rough` the
 * coarse meshes take the place of the fine ones, for a picture that moves on a slow device.
 */
export function surfacesOf(session: Session, rough = false): { surfaces: Surface[]; cuts: CutLine[] } {
  const surfaces: Surface[] = [];
  const cuts: CutLine[] = [];
  for (const e of session.entries) {
    if (e.shape || !e.shown || e.text.trim() === "") continue;
    const mesh = session.space.meshOf(e.id);
    const state = session.states.get(e.id);
    if (!mesh?.result || !state) continue;
    // While somebody types, the surface of the former text stays until a pause, as the curves of the plane do.
    const stale = (state.kind === "problem" && session.typing !== e.id) || state.kind === "refused" || state.kind === "stopped" || (state.kind === "plotting" && session.space.isLate(e.id));
    const result: SurfaceResult = rough && mesh.rough ? mesh.rough : mesh.result;
    surfaces.push({ id: e.id, result, stale, ...lookOfSurface(session.project, e, mesh.result) });
    if (session.project.space.section && !stale) cuts.push(session.space.cutOf(e));
  }
  return { surfaces, cuts };
}

/** What the grey surfaces are, or null if there is none. */
export function formerSurfaces(session: Session): string | null {
  const old = surfacesOf(session).surfaces.filter((s) => s.stale).map((s) => session.numberOf(s.id));
  if (old.length === 0) return null;
  return `${old.length === 1 ? "Surface" : "Surfaces"} ${old.join(", ")} before the last change`;
}
