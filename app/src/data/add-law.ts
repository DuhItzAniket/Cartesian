// A law of the list becomes an equation of the project, with sliders for its constants.
import type { Law } from "../engine/types.ts";
import { addEquation, changeParameter, LONGEST_FORMULA, type Project } from "../project/project.ts";

/** Never x, y, z and t, which are coordinates, and e and i, which have a meaning of their own. */
const letters = "a b c d k m n p q r s u v w".split(" ");

/**
 * Adds the equation of a law. Its constants become letters that have exactly the fitted values; `used` are the letters of
 * the formulas in the project. If there are not enough letters, the numbers stand in the equation. `id` is null if the
 * list is full. From here on it is an equation like any other: a slider may move it, so nothing that was measured about the law holds.
 */
export function addLaw(project: Project, law: Pick<Law, "letters" | "equation" | "constants">, used: Iterable<string> = []): { project: Project; id: number | null } {
  // Values stay in a project when their letter disappears, and must not change for an equation that comes back.
  const taken = new Set([...used, ...project.parameters.map((p) => p.name)]);
  const free = letters.filter((l) => !taken.has(l));
  const { constants } = law;
  const fits = constants.length <= free.length && constants.every((c) => Number.isFinite(4 * c));
  const text = fits ? law.letters.replace(/\{(\d+)\}/g, (_, i: string) => free[Number(i)]) : law.equation;
  if (text.length > LONGEST_FORMULA) return { project, id: null };
  const added = addEquation(project, text);
  if (added.id === null || !fits) return added;
  const change = (p: Project, value: number, i: number) => {
    const reach = Math.abs(value) || 10;
    return changeParameter(p, free[i], { value, min: value - reach, max: value + reach });
  };
  return { ...added, project: constants.reduce(change, added.project) };
}
