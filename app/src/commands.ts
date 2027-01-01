// Everything that can be done with one step. The list of commands, the menu on phones and the keys use it.
import type { IconName } from "./parts/icons.ts";
import type { Session } from "./session.svelte.ts";
import { zoom } from "./plot/view.ts";
import * as data from "./data/commands.ts";
import { openPictures, pictureIcons, pictureNames } from "./pictures.ts";
import { isEmpty } from "./project/project.ts";
import { shapeNames } from "./project/space.ts";
import * as simulate from "./simulate/commands.ts";
import { closer, lookAlong } from "./space/camera.ts";

export interface Command {
  /** Stays the same whatever the label says, and belongs to one command only. */
  readonly id: string;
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
  const { start, picture } = session;
  /** The pictures with a view of their own, which have no list of equations. */
  const own = picture === "simulate" ? simulate : picture === "data" ? data : null;
  const none = start || own !== null || session.entries.length === 0;
  // A system and data are saved from every picture, whatever its list holds.
  const unsavable = none && (start || (session.project.system === null && session.project.data === null));
  const selected = session.entries.find((e) => e.id === session.selected);
  return [
    { id: "new-project", label: "New project", icon: "file", file: true, run: () => session.newFile() },
    start && !isEmpty(session.project)
      ? { id: "back-to-project", label: "Back to the project", icon: "graph", file: true, run: () => (session.start = false) }
      : { id: "examples", label: "Examples", icon: "graph", file: true, disabled: start, run: () => (session.start = true) },
    { id: "open-file", label: "Open file", icon: "folder", file: true, keys: "Mod+O", run: () => void session.open() },
    { id: "save-project", label: "Save project", icon: "file", file: true, keys: "Mod+S", disabled: unsavable, run: () => void session.save() },
    { id: "save-project-as", label: "Save project under another name", keys: "Mod+Shift+S", disabled: unsavable, minor: true, run: () => void session.save(false) },
    { id: "export-figure", label: "Export figure", icon: "export", keys: "Mod+E", disabled: own ? !own.canExport(session) : none, run: () => (session.dialog = "export") },
    { id: "undo", label: "Undo", icon: "undo", keys: "Mod+Z", disabled: start || !session.canUndo, apart: true, run: () => session.undo() },
    { id: "redo", label: "Redo", icon: "redo", keys: "Mod+Shift+Z", disabled: start || !session.canRedo, run: () => session.redo() },
    { id: "add-equation", label: "Add an equation", icon: "add", disabled: start || own !== null || session.full, minor: true, run: () => session.openDraft() },
    { id: "delete-equation", label: "Delete the selected equation", disabled: none || !selected, minor: true, run: () => selected && session.remove(selected.id) },
    { id: "copy-latex", label: "Copy the selected equation as LaTeX", icon: "copy", disabled: none || !selected || selected.shape !== null, minor: true, run: () => selected && void session.copyLatex(selected.id) },
    ...openPictures.filter((p) => p !== picture).map((p, i) => ({ id: `go-to-${p}`, label: pictureNames[p], icon: pictureIcons[p], disabled: start, apart: i === 0, minor: true, run: () => session.goTo(p) })),
    ...(own ? own.commands(session) : session.inSpace ? inSpace(session, none) : inPlane(session, none)),
    { id: "settings", label: "Settings", icon: "settings", keys: "Mod+,", apart: true, run: () => (session.dialog = "settings") },
    { id: "help", label: "Help", icon: "help", keys: "F1", run: () => (session.dialog = "help") },
  ];
}

function inPlane(session: Session, none: boolean): Command[] {
  const { camera, size, start } = session;
  const zoomBy = (factor: number) => camera && size && session.look(zoom(camera, size, factor), null);
  return [
    { id: "trace", label: "Trace a curve", icon: "trace", keys: "T", disabled: none, apart: true, checked: session.tool === "trace", run: () => session.useTool(session.tool === "trace" ? "select" : "trace") },
    { id: "zoom-rectangle", label: "Zoom to a rectangle", icon: "zoomwindow", keys: "Z", disabled: none, checked: session.tool === "zoom", run: () => session.useTool(session.tool === "zoom" ? "select" : "zoom") },
    { id: "whole-curve", label: "Whole curve", icon: "fit", keys: "F", disabled: none, minor: true, run: () => void session.fit() },
    { id: "zoom-in", label: "Zoom in", icon: "zoomin", keys: "+", disabled: start, minor: true, run: () => zoomBy(1.5) },
    { id: "zoom-out", label: "Zoom out", icon: "zoomout", keys: "\u2212", disabled: start, minor: true, run: () => zoomBy(1 / 1.5) },
    { id: "first-view", label: "First view", keys: "0", disabled: start, minor: true, run: () => session.reset() },
    { id: "tiles", label: "Empty tiles", icon: "tiles", disabled: none || session.tilesTarget === null, minor: true, checked: session.tilesId !== null, run: () => session.toggleTiles() },
    { id: "grid", label: "Grid", icon: "graph", keys: "G", disabled: start, checked: session.project.grid, run: () => session.change({ ...session.project, grid: !session.project.grid }) },
  ];
}

function inSpace(session: Session, none: boolean): Command[] {
  const { start, spaceSize, shapeShown } = session;
  const { camera, section, axes } = session.project.space;
  const zoomBy = (factor: number) => spaceSize && session.gaze(closer(camera, spaceSize, factor));
  return [
    { id: "section", label: "Section plane", icon: "section", keys: "S", disabled: none || shapeShown !== null, minor: true, checked: section !== null, run: () => session.toggleSection() },
    { id: "play", label: "Play", icon: "play", keys: "Space", disabled: shapeShown === null, minor: shapeShown === null, checked: session.playing, run: () => (session.playing = !session.playing) },
    ...Object.entries(shapeNames).map(([kind, name]) => ({ id: `add-${kind}`, label: `Add a shape: ${name}`, icon: "add" as const, disabled: start || session.full, minor: true, run: () => session.addShape(kind as keyof typeof shapeNames) })),
    { id: "standard-view", label: "Standard view", icon: "cube", keys: "0", disabled: none, minor: true, run: () => session.resetSpace() },
    ...(["x", "y", "z"] as const).map((axis) => ({ id: `look-along-${axis}`, label: `Look along ${axis}`, icon: "cube" as const, keys: axis.toUpperCase(), disabled: none, minor: true, run: () => session.gaze(lookAlong(camera, axis)) })),
    { id: "perspective", label: "Perspective", icon: "perspective", keys: "P", disabled: none, checked: camera.perspective, run: () => session.gaze({ ...camera, perspective: !camera.perspective }) },
    { id: "show-everything", label: "Show everything", icon: "fit", keys: "F", disabled: none, minor: true, run: () => session.gaze({ ...camera, zoom: 1, right: 0, down: 0 }) },
    { id: "fit-box", label: "Fit the box to the surface", icon: "fit", disabled: none || shapeShown !== null, run: () => session.boxOnSurfaces(true) },
    { id: "zoom-in", label: "Zoom in", icon: "zoomin", keys: "+", disabled: none, minor: true, run: () => zoomBy(1.5) },
    { id: "zoom-out", label: "Zoom out", icon: "zoomout", keys: "\u2212", disabled: none, minor: true, run: () => zoomBy(1 / 1.5) },
    { id: "axes", label: "Axes", icon: "graph", disabled: none || shapeShown !== null, checked: axes !== "none", run: () => session.changeSpace({ axes: axes === "none" ? "box" : "none" }) },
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
