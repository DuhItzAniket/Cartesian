// Systems to start with. Start values are parameters, so that they can be dragged.
import { changeParameter, newProject, type Project } from "../project/project.ts";
import { newSystem, type SystemEntry } from "./system.ts";

export interface SystemExample {
  readonly title: string;
  /** Behind the title in the name of its picture. */
  readonly note: string;
  readonly lines: readonly string[];
  readonly parameters: Readonly<Record<string, number>>;
  readonly settings?: Partial<Omit<SystemEntry, "lines">>;
}

export const systemExamples: readonly SystemExample[] = [
  {
    title: "Pendulum",
    note: "With friction it comes to rest",
    lines: ["θ'' = -(g/l) sin θ - b θ'", "E = θ'^2/2 - (g/l) cos θ"],
    parameters: { g: 9.81, l: 1, b: 0.2, "theta(0)": 2, "theta'(0)": 0 },
  },
  {
    title: "Orbit",
    note: "A body around a fixed mass",
    lines: ["x'' = -x/r^3", "y'' = -y/r^3", "r = sqrt(x^2 + y^2)", "E = (x'^2 + y'^2)/2 - 1/r", "L = x y' - y x'"],
    parameters: { "x(0)": 0.4, "x'(0)": 0, "y(0)": 0, "y'(0)": 2 },
  },
  {
    title: "Throw",
    note: "With the drag of the air, until it lands",
    lines: ["x'' = -k x' v", "y'' = -g - k y' v", "v = sqrt(x'^2 + y'^2)", "y >= 0"],
    parameters: { g: 9.81, k: 0.1, "x(0)": 0, "x'(0)": 3, "y(0)": 0, "y'(0)": 5 },
    settings: { end: 10 },
  },
  {
    title: "Lorenz",
    note: "Three equations without a cycle",
    lines: ["x' = σ(y - x)", "y' = x(ρ - z) - y", "z' = x y - β z", "β = 8/3"],
    parameters: { sigma: 10, rho: 28, "x(0)": 1, "y(0)": 1, "z(0)": 1 },
    settings: { end: 40, rows: 8000 },
  },
  {
    title: "Prey",
    note: "Predators and prey in a closed cycle",
    lines: ["x' = a x - b x y", "y' = -c y + d x y"],
    parameters: { a: 1, b: 1, c: 1, d: 1, "x(0)": 2, "y(0)": 1 },
  },
  { title: "Slopes", note: "One equation and its directions", lines: ["y' = x - y"], parameters: { "y(0)": 1 }, settings: { end: 5 } },
];

/** The next of 1, 2 and 5 times a power of ten, as the end of a slider. */
function above(value: number): number {
  const power = 10 ** Math.floor(Math.log10(value));
  return Number((([1, 2, 5].find((m) => m * power >= value) ?? 10) * power).toPrecision(1));
}

export function projectOfSystem({ title, lines, parameters, settings }: SystemExample): Project {
  const project: Project = { ...newProject([], title), system: { ...newSystem(lines), ...settings }, picture: "simulate" };
  return Object.entries(parameters).reduce((p, [name, value]) => changeParameter(p, name, name.includes("(") ? { value } : { value, min: 0, max: above(2 * value) }), project);
}
