// Everything that can be done with one step. The list of commands, the menu on phones and the keys use it.
import type { IconName } from "./parts/icons.ts";
import type { Session } from "./session.svelte.ts";
import { zoom } from "./plot/view.ts";
import { shapeNames } from "./project/space.ts";
import { closer, lookAlong } from "./space/camera.ts";

export interface Command {
  readonly label: string;
  readonly icon?: IconName;
  /** As shown; `Mod` is Ctrl, or Cmd on Apple systems. */
  readonly keys?: string;
  readonly disabled?: boolean;
  readonly checked?: boolean;
  /** Only in the list of commands, not in the menu on phones. */
  readonly minor?: boolean;
  /** In the menu of the project, which phones have as well. */
  readonly file?: boolean;
  readonly apart?: boolean;
  readonly run: () => void;
}

const apple = /Mac|iPhone|iPad/.test(globalThis.navigator?.userAgent ?? "");
export const keyText = (keys: string) => (keys.length === 1 ? keys : apple ? keys.replace("Mod+", "\u2318").replace("Shift+", "\u21e7") : keys.replace("Mod", "Ctrl").replaceAll("+", " "));

export function commands(session: Session): Command[] {
  const { start } = session;
  const none = start || session.entries.length === 0;
  const selected = session.entries.find((e) => e.id === session.selected);
  return [
    { label: "New project", icon: "file", file: true, run: () => session.newFile() },
    start && session.project.equations.length > 0
      ? { label: "Back to the project", icon: "graph", file: true, run: () => (session.start = false) }
      : { label: "Examples", icon: "graph", file: true, disabled: start, run: () => (session.start = true) },
    { label: "Open file", icon: "folder", file: true, keys: "Mod+O", run: () => void session.open() },
    { label: "Save project", icon: "file", file: true, keys: "Mod+S", disabled: none, run: () => void session.save() },
    { label: "Save project under another name", keys: "Mod+Shift+S", disabled: none, minor: true, run: () => void session.save(false) },
    { label: "Export figure", icon: "export", keys: "Mod+E", disabled: none, run: () => (session.dialog = "export") },
    { label: "Undo", icon: "undo", keys: "Mod+Z", disabled: start || !session.canUndo, apart: true, run: () => session.undo() },
    { label: "Redo", icon: "redo", keys: "Mod+Shift+Z", disabled: start || !session.canRedo, run: () => session.redo() },
    { label: "Add an equation", icon: "add", disabled: start || session.full, minor: true, run: () => session.openDraft() },
    { label: "Delete the selected equation", disabled: start || !selected, minor: true, run: () => selected && session.remove(selected.id) },
    { label: "Copy the selected equation as LaTeX", icon: "copy", disabled: start || !selected || selected.shape !== null, minor: true, run: () => selected && void session.copyLatex(selected.id) },
    { label: session.inSpace ? "Plane" : "Space", icon: session.inSpace ? "graph" : "cube", disabled: start, apart: true, minor: true, run: () => session.goTo(session.inSpace ? "plane" : "space") },
    ...(session.inSpace ? inSpace(session, none) : inPlane(session, none)),
    { label: "Settings", icon: "settings", keys: "Mod+,", apart: true, run: () => (session.dialog = "settings") },
    { label: "Help", icon: "help", keys: "F1", run: () => (session.dialog = "help") },
  ];
}

function inPlane(session: Session, none: boolean): Command[] {
  const { camera, size, start } = session;
  const zoomBy = (factor: number) => camera && size && session.look(zoom(camera, size, factor), null);
  return [
    { label: "Trace a curve", icon: "trace", keys: "T", disabled: none, apart: true, checked: session.tool === "trace", run: () => session.useTool(session.tool === "trace" ? "select" : "trace") },
    { label: "Zoom to a rectangle", icon: "zoomwindow", keys: "Z", disabled: none, checked: session.tool === "zoom", run: () => session.useTool(session.tool === "zoom" ? "select" : "zoom") },
    { label: "Whole curve", icon: "fit", keys: "F", disabled: none, minor: true, run: () => void session.fit() },
    { label: "Zoom in", icon: "zoomin", keys: "+", disabled: start, minor: true, run: () => zoomBy(1.5) },
    { label: "Zoom out", icon: "zoomout", keys: "\u2212", disabled: start, minor: true, run: () => zoomBy(1 / 1.5) },
    { label: "First view", keys: "0", disabled: start, minor: true, run: () => session.reset() },
    { label: "Empty tiles", icon: "tiles", disabled: none || session.tilesTarget === null, minor: true, checked: session.tilesId !== null, run: () => session.toggleTiles() },
    { label: "Grid", icon: "graph", keys: "G", disabled: start, checked: session.project.grid, run: () => session.change({ ...session.project, grid: !session.project.grid }) },
  ];
}

function inSpace(session: Session, none: boolean): Command[] {
  const { start, spaceSize, shapeShown } = session;
  const { camera, section, axes } = session.project.space;
  const zoomBy = (factor: number) => spaceSize && session.gaze(closer(camera, spaceSize, factor));
  return [
    { label: "Section plane", icon: "section", keys: "S", disabled: none || shapeShown !== null, minor: true, checked: section !== null, run: () => session.toggleSection() },
    { label: "Play", icon: "play", keys: "Space", disabled: shapeShown === null, minor: shapeShown === null, checked: session.playing, run: () => (session.playing = !session.playing) },
    ...Object.entries(shapeNames).map(([kind, name]) => ({ label: `Add a shape: ${name}`, icon: "add" as const, disabled: start || session.full, minor: true, run: () => session.addShape(kind as keyof typeof shapeNames) })),
    { label: "Standard view", icon: "cube", keys: "0", disabled: none, minor: true, run: () => session.resetSpace() },
    ...(["x", "y", "z"] as const).map((axis) => ({ label: `Look along ${axis}`, icon: "cube" as const, keys: axis.toUpperCase(), disabled: none, minor: true, run: () => session.gaze(lookAlong(camera, axis)) })),
    { label: "Perspective", icon: "perspective", keys: "P", disabled: none, checked: camera.perspective, run: () => session.gaze({ ...camera, perspective: !camera.perspective }) },
    { label: "Show everything", icon: "fit", keys: "F", disabled: none, minor: true, run: () => session.gaze({ ...camera, zoom: 1, right: 0, down: 0 }) },
    { label: "Fit the box to the surface", icon: "fit", disabled: none || shapeShown !== null, run: () => session.boxOnSurfaces(true) },
    { label: "Zoom in", icon: "zoomin", keys: "+", disabled: none, minor: true, run: () => zoomBy(1.5) },
    { label: "Zoom out", icon: "zoomout", keys: "\u2212", disabled: none, minor: true, run: () => zoomBy(1 / 1.5) },
    { label: "Axes", icon: "graph", disabled: none || shapeShown !== null, checked: axes !== "none", run: () => session.changeSpace({ axes: axes === "none" ? "box" : "none" }) },
  ];
}

/** Runs the command that belongs to a key with Ctrl or Cmd, or a function key. Returns whether there was one. */
export function runByKey(session: Session, e: KeyboardEvent): boolean {
  const mod = e.ctrlKey || e.metaKey;
  const letter = e.key.length === 1 ? e.key.toUpperCase() : e.key;
  if (mod && !e.altKey && letter === "K") {
    session.dialog = session.dialog === "commands" ? null : "commands";
    return true;
  }
  const keys = `${mod ? "Mod+" : ""}${mod && e.shiftKey ? "Shift+" : ""}${letter}`;
  const wanted = keys === "Mod+Y" ? "Mod+Shift+Z" : keys;
  if (!wanted.startsWith("Mod+") && wanted !== "F1") return false;
  const command = commands(session).find((c) => c.keys === wanted);
  if (!command) return false;
  if (!command.disabled && (session.dialog === null || session.dialog === "commands")) command.run();
  return true;
}
