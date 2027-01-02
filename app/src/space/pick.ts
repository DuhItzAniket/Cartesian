// Finds the point of a surface that is seen at a place of the picture, so that an enlarged picture can turn about it.
import type { Triple } from "../engine/types.ts";
import type { Section } from "../project/space.ts";
import { dot, type Lens } from "./camera.ts";
import { fromShares } from "./section.ts";
import type { Surface } from "./surface-gl.ts";

/** The nearest point of the surfaces under this pixel, or null. All triangles are looked at, which takes milliseconds. */
export function pointAt(lens: Lens, surfaces: readonly Surface[], section: Section | null, x: number, y: number): Triple | null {
  const side = section?.hide === "below" ? -1 : 1;
  const hidden = (p: Triple) => section !== null && section.hide !== "nothing" && side * (dot(p, section.normal) - section.offset) > 0;
  let nearest = Infinity;
  let found: Triple | null = null;
  for (const { result, stale } of surfaces) {
    if (stale) continue;
    const { positions, triangles, settings } = result;
    const seen = new Float64Array(positions.length);
    for (let i = 0; i < positions.length; i += 3) seen.set(lens.see(fromShares(settings.box, positions, i)), i);
    for (let t = 0; t < triangles.length; t += 3) {
      const [a, b, c] = [3 * triangles[t], 3 * triangles[t + 1], 3 * triangles[t + 2]];
      // Shares of the three corners in the pixel, on the screen.
      const [ax, ay, bx, by] = [seen[a] - x, seen[a + 1] - y, seen[b] - x, seen[b + 1] - y];
      const [cx, cy] = [seen[c] - x, seen[c + 1] - y];
      const [u, v, w] = [bx * cy - cx * by, cx * ay - ax * cy, ax * by - bx * ay];
      if ((u < 0 || v < 0 || w < 0) && (u > 0 || v > 0 || w > 0)) continue;
      const whole = u + v + w;
      if (whole === 0) continue;
      const depth = (u * seen[a + 2] + v * seen[b + 2] + w * seen[c + 2]) / whole;
      if (depth >= nearest) continue;
      const share = [0, 1, 2].map((d) => (u * positions[a + d] + v * positions[b + d] + w * positions[c + d]) / whole);
      const p = fromShares(settings.box, share);
      if (hidden(p)) continue;
      nearest = depth;
      found = p;
    }
  }
  return found;
}
