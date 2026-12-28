import { changeEquation, changeParameter, newProject, type Project } from "./project/project.ts";

export interface Example {
  readonly title: string;
  readonly note: string;
  readonly equations: readonly string[];
  readonly parameters?: Readonly<Record<string, number>>;
  /** Width of the first curve, if it is to stand out. */
  readonly width?: number;
  /** Half the width of the view. */
  readonly reach: number;
}

export const examples: readonly Example[] = [
  { title: "Circle", note: "A circle that sign tests miss", equations: ["(x^2 + y^2 - 9)^2 = 0"], reach: 4.5 },
  { title: "Rings", note: "Rings and crossings", equations: ["sin(x^2 + y^2) = cos(xy)"], reach: 5 },
  { title: "Folium", note: "A curve that crosses itself", equations: ["x^3 + y^3 = 6xy"], reach: 5 },
  { title: "Undecided", note: "Filled where undecided", equations: ["e^(sin x + cos y) = sin(e^(x + y))"], reach: 5 },
  {
    title: "Elliptic curve and circle",
    note: "Two curves, two sliders",
    equations: ["y^2 = x^3 + a x + b", "(x^2 + y^2 - 9)^2 = 0"],
    parameters: { a: -4, b: 1 },
    width: 3,
    reach: 5,
  },
];

export function projectOf({ title, equations, parameters, width, reach }: Example): Project {
  let project = newProject(equations, title);
  for (const [name, value] of Object.entries(parameters ?? {})) project = changeParameter(project, name, { value });
  if (width) project = changeEquation(project, project.equations[0].id, { width });
  return { ...project, range: { xMin: -reach, xMax: reach, yMin: -0.9 * reach, yMax: 0.9 * reach } };
}
