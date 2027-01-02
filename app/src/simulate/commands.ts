import type { Command } from "../commands.ts";
import type { Session } from "../session.svelte.ts";
import { zoomed } from "./camera.ts";
import { directionsOf } from "./columns.ts";

/** True from the commit in which the view works. Then the page has its tab. */
export const ready: boolean = true;

/** The system of the picture. While somebody types it is the one before, as in the picture. */
const inUse = ({ typing, known, system }: Session["simulation"]) => (typing ? known : system);

/** Everything that can be done in the picture of a run, in the order of the list of commands. */
export function commands(session: Session): Command[] {
  const { simulation: run, project } = session;
  const { axes, camera, size } = run;
  const system = inUse(run);
  const none = system === null;
  const zoomBy = (factor: number) => camera && size && run.look(zoomed(camera, size, factor));
  return [
    { id: "play", label: "Play", name: run.playing ? "Pause" : undefined, icon: run.playing ? "pause" : "play", keys: "Space", disabled: run.run === null, minor: true, run: () => run.play() },
    { id: "restart", label: "Back to the start", icon: "restart", keys: "Home", disabled: run.run === null, phone: true, apart: true, run: () => run.span && run.seek(run.span.from) },
    { id: "whole-path", label: "Whole path", icon: "fit", keys: "F", disabled: none, apart: true, run: () => run.showAll() },
    { id: "zoom-in", label: "Zoom in", icon: "zoomin", keys: "+", disabled: none, run: () => zoomBy(1.5) },
    { id: "zoom-out", label: "Zoom out", icon: "zoomout", keys: "\u2212", disabled: none, run: () => zoomBy(1 / 1.5) },
    // Over the time the path is the picture.
    { id: "trail", label: "Path", icon: "trail", keys: "T", disabled: none || axes?.across.kind === "time", checked: !none && run.trail && axes?.across.kind !== "time", run: () => (run.trail = !run.trail) },
    { id: "directions", label: "Directions", icon: "arrows", keys: "D", disabled: !system || !axes || !directionsOf(system, axes), checked: run.arrows && system !== null && axes !== null && directionsOf(system, axes) !== null, run: () => (run.arrows = !run.arrows) },
    { id: "grid", label: "Grid", icon: "grid", keys: "G", apart: true, checked: project.grid, run: () => session.change({ ...project, grid: !project.grid }) },
  ];
}
/** The tools beside the picture by the `id` of their command; null is a gap. `few` are the two that lie over it on phones. */
export const tools: readonly (string | null)[] = ["whole-path", "zoom-in", "zoom-out", null, "trail", "directions"];
export const few: readonly string[] = ["directions", "whole-path"];
/** Of these only what can be used: a button without a use would cover a part of the path. */
export function fewOf({ simulation }: Session): readonly string[] {
  const { axes } = simulation;
  const system = inUse(simulation);
  if (!axes) return [];
  return system && directionsOf(system, axes) ? few : few.filter((id) => id !== "directions");
}
/** There is something to export. */
export const canExport = (session: Session): boolean => (session.simulation.run?.rowCount ?? 0) > 1;
