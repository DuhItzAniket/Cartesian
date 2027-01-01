import { changeEquation, changeParameter, newEquation, newProject, type Project } from "./project/project.ts";
import { firstSpace, inPosition, newShape, type Section, type Shape } from "./project/space.ts";

export interface Example {
  readonly title: string;
  /** One word below the small picture. */
  readonly caption: string;
  readonly note: string;
  readonly equations: readonly string[];
  readonly parameters?: Readonly<Record<string, number>>;
  /** Width of the first curve, if it is to stand out. */
  readonly width?: number;
  /** Half the width of the view, or of the box in space. */
  readonly reach: number;
  /** The same for the small picture, if so much would be too fine for it. */
  readonly cardReach?: number;
  /** The picture is one of space, of this shape or of the equations, with this section. */
  readonly space?: { readonly shape?: Shape; readonly section?: Section; readonly view?: { readonly direction: number; readonly elevation: number } };
}

/** The list of an empty picture shows the first four of its kind. */
export const examples: readonly Example[] = [
  { title: "Circle", caption: "Circle", note: "A circle that sign tests miss", equations: ["(x^2 + y^2 - 9)^2 = 0"], reach: 4.5 },
  { title: "Rings", caption: "Rings", note: "Rings and crossings", equations: ["sin(x^2 + y^2) = cos(xy)"], reach: 5, cardReach: 3 },
  { title: "Folium", caption: "Folium", note: "A curve that crosses itself", equations: ["x^3 + y^3 = 6xy"], reach: 5 },
  {
    title: "Elliptic curve and circle",
    caption: "Elliptic",
    note: "Two curves, two sliders",
    equations: ["y^2 = x^3 + a x + b", "(x^2 + y^2 - 9)^2 = 0"],
    parameters: { a: -4, b: 1 },
    width: 3,
    reach: 5,
  },
  { title: "Undecided", caption: "Undecided", note: "Filled where undecided", equations: ["e^(sin x + cos y) = sin(e^(x + y))"], reach: 5 },
  { title: "Two summits", caption: "Summits", note: "A surface that you turn", equations: ["z = (x^2 + 3y^2) e^(1 - x^2 - y^2)"], reach: 2.5, space: {} },
  {
    title: "Surface with five holes",
    caption: "Holes",
    note: "Cut open by a plane that you move",
    equations: ["x^4 + y^4 + z^4 - 5(x^2 + y^2 + z^2) + 11.8 = 0"],
    reach: 2.5,
    space: { section: { normal: [0, 0, 1], offset: 1.5, hide: "above", hatch: true, colour: 2 } },
  },
  {
    title: "Cube in four dimensions",
    caption: "4-cube",
    note: "Its projection and its slices",
    equations: [],
    reach: 1,
    space: { shape: { ...inPosition(newShape("cube"), "corner"), slices: [0.4], chosen: [[0, 3], [2, 3]] }, view: { direction: -28, elevation: 20 } }, // edges cover each other in the standard view
  },
];

export function projectOf({ title, equations, parameters, width, reach, space }: Example): Project {
  if (space) {
    const texts = space.shape ? [""] : equations;
    const list = texts.map((text) => ({ ...newEquation(text, [], "space"), shape: space.shape ?? null }));
    const box = { xMin: -reach, xMax: reach, yMin: -reach, yMax: reach, zMin: -reach, zMax: reach };
    return { ...newProject([], title), equations: list, picture: "space", space: { ...firstSpace, box: space.shape ? firstSpace.box : box, section: space.section ?? null, camera: { ...firstSpace.camera, ...space.view } } };
  }
  let project = newProject(equations, title);
  for (const [name, value] of Object.entries(parameters ?? {})) project = changeParameter(project, name, { value });
  if (width) project = changeEquation(project, project.equations[0].id, { width });
  return { ...project, range: { xMin: -reach, xMax: reach, yMin: -0.9 * reach, yMax: 0.9 * reach } };
}
