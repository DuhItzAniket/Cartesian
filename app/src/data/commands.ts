import { tick } from "svelte";
import type { Command } from "../commands.ts";
import type { Session } from "../session.svelte.ts";
import { extentOf } from "./data.ts";
import { zoomed } from "./frame.ts";
import { viewOfPoints } from "./marks.ts";

/** True from the commit in which the view works. Then the page has its tab. */
export const ready: boolean = true;

/** What is seen now: the view that somebody chose, or all points. Null without data or before the picture has a size. */
export function viewOfData(session: Session, size = session.laws.picture.seen?.size, fontSize = 13, buttons = false) {
  const { data, dataView } = session.project;
  return dataView ?? (data && size ? viewOfPoints(extentOf(data), size, fontSize, buttons) : null);
}
export const lookAtData = (session: Session, dataView: Session["project"]["dataView"], group: string | null = null) => session.change({ ...session.project, dataView }, group);

/** Everything that can be done in the picture of the data, in the order of the list of commands. */
export function commands(session: Session): Command[] {
  const { project, laws } = session;
  const none = project.data === null;
  const zoomBy = (factor: number) => {
    const { seen } = laws.picture;
    if (seen) lookAtData(session, zoomed(seen.view, seen.size, factor));
  };
  return [
    { id: "open-data", label: "Open data", icon: "folder", apart: true, run: () => void laws.table.openFile() },
    { id: "data-table", label: "Table", icon: "table", checked: !none && laws.table.open, run: () => (laws.table.open = !laws.table.open) },
    { id: "find-law", label: "Find law", icon: "data", keys: "Mod+Enter", disabled: none || laws.state.kind === "searching" || laws.state.kind === "found", run: () => void laws.find() },
    { id: "draw-law", label: "Draw the law in the plane", icon: "graph", disabled: none || laws.law === null, run: () => drawLaw(session) },
    { id: "all-points", label: "All points", icon: "fit", keys: "F", disabled: none, apart: true, run: () => project.dataView !== null && lookAtData(session, null) },
    { id: "zoom-in", label: "Zoom in", icon: "zoomin", keys: "+", disabled: none, run: () => zoomBy(1.5) },
    { id: "zoom-out", label: "Zoom out", icon: "zoomout", keys: "\u2212", disabled: none, run: () => zoomBy(1 / 1.5) },
    { id: "zoom-rectangle", label: "Zoom to a rectangle", icon: "zoomwindow", keys: "Z", disabled: none, checked: !none && laws.picture.zooming, run: () => (laws.picture.zooming = !laws.picture.zooming) },
    { id: "residuals", label: "Residuals", icon: "residuals", keys: "R", disabled: none || laws.law === null, checked: !none && laws.law !== null && laws.picture.residuals, run: () => (laws.picture.residuals = !laws.picture.residuals) },
    { id: "grid", label: "Grid", icon: "grid", keys: "G", checked: project.grid, run: () => session.change({ ...project, grid: !project.grid }) },
    { id: "remove-data", label: "Remove the data", disabled: none, minor: true, run: () => laws.table.clear() },
  ];
}

export function drawLaw(session: Session, index = session.laws.chosen): void {
  const id = session.laws.draw(index);
  if (id === null) return;
  session.select(id);
  // The button with which it began belongs to the other picture.
  void tick().then(() => document.querySelector<HTMLElement>('ul[aria-label="Equations"] > [aria-current="true"] .formula')?.focus());
}

/** The tools beside the picture by the `id` of their command; null is a gap. `few` are the two that lie over it on phones. */
export const tools: readonly (string | null)[] = ["all-points", "zoom-in", "zoom-out", "zoom-rectangle", null, "residuals"];
export const few: readonly string[] = ["residuals", "all-points"];
/** There is something to export. */
export const canExport = ({ project }: Session): boolean => project.data !== null;
