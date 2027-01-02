// Everything that can be done with one step. The tools beside the picture, the menu More, the list of commands and the
// keys use it.
import { algebraCommands } from "./algebra/commands.ts";
import type { FormulaNode } from "./engine/types.ts";
import type { IconName } from "./parts/icons.ts";
import type { MenuItem } from "./parts/Menu.svelte";
import type { Session } from "./session.svelte.ts";
import { zoom } from "./plot/view.ts";
import * as data from "./data/commands.ts";
import { openPictures, pictureIcons, pictureNames } from "./pictures.ts";
import { planeName, shapeNames } from "./project/space.ts";
import * as simulate from "./simulate/commands.ts";
import { closer, lookAlong, lookOf } from "./space/camera.ts";

export interface Command {
  /** Stays the same whatever the label says, and belongs to one command only. */
  readonly id: string;
  readonly label: string;
  /** The end of the label, if it is a letter. */
  readonly tree?: FormulaNode;
  /** Name of the button, if it says what a press does now. The label stays the same. */
  readonly name?: string;
  /** For the tooltip and the description, if the label does not say everything. */
  readonly hint?: string;
  readonly icon?: IconName;
  /** As shown; `Mod` is Ctrl, or Cmd on Apple systems. */
  readonly keys?: string;
  readonly disabled?: boolean;
  readonly checked?: boolean;
  /** Only in the list of commands, unless it is a tool that has no button in the present arrangement. */
  readonly minor?: boolean;
  /** In the menu More only on phones, where its button has no place. */
  readonly phone?: boolean;
  /** In the menu of the project, which phones have as well. */
  readonly file?: boolean;
  readonly apart?: boolean;
  /** Number and colour of the equation that it is about, shown at the button of the tool. */
  readonly equation?: { readonly number: number; readonly colour: number } | null;
  /** A choice: the button opens a menu, and `run` does nothing. */
  readonly items?: readonly MenuItem[];
  readonly run: () => void;
}

const apple = /Mac|iPhone|iPad/.test(globalThis.navigator?.userAgent ?? "");
export const keyText = (keys: string) => (keys.length === 1 ? keys : apple ? keys.replace("Mod+", "\u2318").replace("Shift+", "\u21e7") : keys.replace("Mod", "Ctrl").replaceAll("+", " "));
const isSmall = (layout: string) => layout === "phone" || layout === "flat";

export const speeds = [5, 15, 30, 60, 90] as const;
export const speedText = (speed: number) => `${speed} \u00b0/s`;

interface Tools {
  /** `id` of the commands from above; null is a gap. */
  readonly tools: readonly (string | null)[];
  /** The two that lie over the picture on phones. */
  readonly few: readonly string[];
}
/** The tools of the open picture. */
export function toolsOf(session: Session): Tools {
  if (session.picture === "simulate") return { tools: simulate.tools, few: simulate.fewOf(session) };
  if (session.picture === "data") return data;
  if (!session.inSpace) return { tools: ["whole-curve", "zoom-in", "zoom-out", "zoom-rectangle", null, "trace", "tiles", ...(session.project.data ? ["points"] : [])], few: ["tiles", "whole-curve"] };
  const own = session.shapeShown ? "turn-shape" : "section";
  return { tools: ["show-everything", "zoom-in", "zoom-out", "zoom-rectangle", null, "views", own], few: [own, "show-everything"] };
}

export function commands(session: Session): Command[] {
  const { picture } = session;
  /** The pictures with a view of their own, which have no list of equations. */
  const own = picture === "simulate" ? simulate : picture === "data" ? data : null;
  const none = own !== null || session.entries.length === 0;
  // A system and data are saved from every picture, whatever its list holds.
  const unsavable = none && session.project.system === null && session.project.data === null;
  const selected = session.entries.find((e) => e.id === session.selected);
  return [
    { id: "new-project", label: "New project", icon: "file", file: true, run: () => session.newFile() },
    { id: "examples", label: "Examples", file: true, run: () => (session.dialog = "examples") },
    { id: "open-file", label: "Open file", icon: "folder", file: true, keys: "Mod+O", run: () => void session.open() },
    { id: "save-project", label: "Save project", file: true, keys: "Mod+S", disabled: unsavable, run: () => void session.save() },
    { id: "save-project-as", label: "Save project under another name", file: true, keys: "Mod+Shift+S", disabled: unsavable, run: () => void session.save(false) },
    { id: "undo", label: "Undo", icon: "undo", keys: "Mod+Z", disabled: !session.canUndo, apart: true, run: () => session.undo() },
    { id: "redo", label: "Redo", icon: "redo", keys: "Mod+Shift+Z", disabled: !session.canRedo, run: () => session.redo() },
    { id: "export-figure", label: "Export figure", icon: "export", keys: "Mod+E", disabled: own ? !own.canExport(session) : none, run: () => (session.dialog = "export") },
    { id: "add-equation", label: "Add an equation", icon: "add", disabled: own !== null || session.full, minor: true, run: () => session.openDraft() },
    { id: "delete-equation", label: "Delete the selected equation", disabled: none || !selected, minor: true, run: () => selected && session.remove(selected.id) },
    { id: "copy-latex", label: "Copy the selected equation as LaTeX", disabled: none || !selected || selected.shape !== null, minor: true, run: () => selected && void session.copyLatex(selected.id) },
    ...(none ? [] : algebraCommands(session, selected)),
    ...openPictures.filter((p) => p !== picture).map((p, i) => ({ id: `go-to-${p}`, label: pictureNames[p], icon: pictureIcons[p], apart: i === 0, minor: true, run: () => session.goTo(p) })),
    ...(own ? own.commands(session) : session.inSpace ? inSpace(session, none) : inPlane(session, none)),
    { id: "details", label: "Details", icon: "details", keys: "Mod+I", disabled: own === null && session.subject === null, apart: true, phone: true, checked: session.detailsBeside ? session.detailsInSight : undefined, run: () => session.toggleDetails() },
    { id: "commands", label: "Commands", icon: "search", keys: "Mod+K", apart: true, run: () => (session.dialog = "commands") },
    { id: "settings", label: "Settings", icon: "settings", keys: "Mod+,", run: () => (session.dialog = "settings") },
    { id: "help", label: "Help", icon: "help", keys: "F1", run: () => (session.dialog = "help") },
  ];
}

function inPlane(session: Session, none: boolean): Command[] {
  const { camera, size, project: { data } } = session;
  const zoomBy = (factor: number) => camera && size && session.look(zoom(camera, size, factor), null);
  const target = session.equation(session.tilesTarget);
  const number = target && session.numberOf(target.id);
  return [
    { id: "whole-curve", label: "Whole curve", icon: "fit", keys: "F", disabled: none && !data?.shown, apart: true, minor: true, run: () => void session.fit() },
    { id: "zoom-in", label: "Zoom in", icon: "zoomin", keys: "+", minor: true, run: () => zoomBy(1.5) },
    { id: "zoom-out", label: "Zoom out", icon: "zoomout", keys: "\u2212", minor: true, run: () => zoomBy(1 / 1.5) },
    { id: "zoom-rectangle", label: "Zoom to a rectangle", icon: "zoomwindow", keys: "Z", disabled: none, checked: session.tool === "zoom", run: () => session.useTool(session.tool === "zoom" ? "select" : "zoom") },
    { id: "trace", label: "Trace a curve", icon: "trace", keys: "T", disabled: none, checked: session.tool === "trace", run: () => session.useTool(session.tool === "trace" ? "select" : "trace") },
    {
      id: "tiles", icon: "tiles", disabled: none || target === null, minor: true, checked: session.tilesId !== null,
      label: "Empty tiles",
      name: number === null ? undefined : `${session.tilesId === null ? "Show" : "Hide"} the empty tiles of equation ${number}`,
      equation: target && number !== null && session.lines.length > 1 ? { number, colour: target.colour } : null,
      run: () => session.toggleTiles(),
    },
    ...(data ? [{ id: "points", label: "Points", icon: "points" as const, minor: true, checked: data.shown, run: () => session.change({ ...session.project, data: { ...data, shown: !data.shown } }) }] : []),
    { id: "first-view", label: "First view", keys: "0", run: () => session.reset() },
    { id: "grid", label: "Grid", icon: "grid", keys: "G", checked: session.project.grid, run: () => session.change({ ...session.project, grid: !session.project.grid }) },
  ];
}

function inSpace(session: Session, none: boolean): Command[] {
  const { spaceSize, shapeShown } = session;
  const { camera, section, axes } = session.project.space;
  const zoomBy = (factor: number) => spaceSize && session.gaze(closer(camera, spaceSize, factor));
  const use = (tool: "pan" | "zoom") => () => (session.spaceTool = session.spaceTool === tool ? "turn" : tool);
  const look = lookOf(camera);
  const turning = () => session.gaze({ ...camera, perspective: !camera.perspective });
  const [first, second] = shapeShown?.shape?.chosen ?? [];
  const note = (keys: string) => (globalThis.matchMedia?.("(pointer: coarse)").matches ? undefined : keys);
  const views: MenuItem[] = [
    { label: "Standard view", note: note("0"), checked: look === "standard", action: () => session.resetSpace() },
    ...(["x", "y", "z"] as const).map((axis) => ({ label: `Along ${axis}`, tree: ["name", axis, null] as const, note: note(axis.toUpperCase()), checked: look === axis, action: () => session.gaze(lookAlong(camera, axis)) })),
    { label: "Perspective", note: note("P"), apart: true, checked: camera.perspective, action: turning },
    { label: "Move the picture", note: note("Shift"), checked: session.spaceTool === "pan", action: use("pan") },
  ];
  return [
    { id: "show-everything", label: "Show everything", icon: "fit", keys: "F", disabled: none, apart: true, minor: true, run: () => session.gaze({ ...camera, zoom: 1, right: 0, down: 0 }) },
    { id: "zoom-in", label: "Zoom in", icon: "zoomin", keys: "+", disabled: none, minor: true, run: () => zoomBy(1.5) },
    { id: "zoom-out", label: "Zoom out", icon: "zoomout", keys: "\u2212", disabled: none, minor: true, run: () => zoomBy(1 / 1.5) },
    { id: "zoom-rectangle", label: "Zoom to a rectangle", icon: "zoomwindow", disabled: none, checked: session.spaceTool === "zoom", run: use("zoom") },
    { id: "views", label: "Standard views", icon: "views", disabled: none, minor: true, apart: true, items: views, run: () => {} },
    { id: "standard-view", label: "Standard view", icon: "views", keys: "0", disabled: none, minor: true, run: () => session.resetSpace() },
    ...(["x", "y", "z"] as const).map((axis) => ({ id: `look-along-${axis}`, label: `Look along ${axis}`, tree: ["name", axis, null] as const, icon: "views" as const, keys: axis.toUpperCase(), disabled: none, minor: true, run: () => session.gaze(lookAlong(camera, axis)) })),
    { id: "perspective", label: "Perspective", icon: "perspective", keys: "P", disabled: none, checked: camera.perspective, minor: true, run: turning },
    { id: "move-picture", label: "Move the picture", icon: "pan", disabled: none, checked: session.spaceTool === "pan", minor: true, run: use("pan") },
    { id: "section", label: "Section plane", icon: "section", keys: "S", disabled: none || shapeShown !== null, minor: true, checked: section !== null, run: () => session.toggleSection() },
    {
      id: "turn-shape", label: "Dragging turns the shape", icon: "turnshape", disabled: !first, minor: true, checked: session.dragsShape,
      hint: !first ? "Tick a plane first" : `Dragging turns the shape: sideways in ${planeName(first)}${second ? `, up and down in ${planeName(second)}` : ""}`,
      run: () => (session.dragsShape = !session.dragsShape),
    },
    { id: "play", label: "Play", name: session.playing ? "Pause" : undefined, icon: session.playing ? "pause" : "play", keys: "Space", disabled: !first, minor: true, run: () => (session.playing = !session.playing) },
    { id: "speed", label: "Speed of playing", disabled: !shapeShown, phone: true, apart: true, items: shapeShown ? speeds.map((s) => ({ label: speedText(s), checked: s === session.speed, action: () => (session.speed = s) })) : [], run: () => {} },
    ...Object.entries(shapeNames).map(([kind, name]) => ({ id: `add-${kind}`, label: `Add a shape: ${name}`, icon: "add" as const, disabled: session.full, minor: true, run: () => session.addShape(kind as keyof typeof shapeNames) })),
    { id: "fit-box", label: "Fit the box to the surface", disabled: none || shapeShown !== null, apart: true, run: () => session.boxOnSurfaces(true) },
    { id: "axes", label: "Axes", disabled: none || shapeShown !== null, checked: axes !== "none", run: () => session.changeSpace({ axes: axes === "none" ? "box" : "none" }) },
  ];
}

/** The buttons of the bar by arrangement. */
export const inBar = (layout: string): readonly string[] => (isSmall(layout) ? ["undo"] : layout === "upright" ? ["undo", "details"] : ["undo", "redo", "export-figure", "details"]);

/** The menu More: what has no button in this arrangement, in the order of the list of commands. */
export function moreItems(session: Session, layout: string): MenuItem[] {
  const small = isSmall(layout);
  const { tools, few } = toolsOf(session);
  const buttons = new Set<string | null>([...inBar(layout), ...(small ? few : tools)]);
  let apart = false;
  const items: MenuItem[] = [];
  for (const c of commands(session)) {
    apart ||= c.apart === true;
    if (c.file || buttons.has(c.id) || (c.minor && !tools.includes(c.id)) || (c.phone && !small)) continue;
    const above = apart && items.length > 0;
    apart = false;
    if (c.items) items.push(...c.items.map((item, i) => ({ ...item, note: undefined, disabled: c.disabled, apart: i === 0 ? above : false })));
    else items.push({ label: c.label, tree: c.tree, icon: c.icon, note: c.keys && !small ? keyText(c.keys) : undefined, disabled: c.disabled, checked: c.checked, apart: above, action: c.run });
  }
  return items;
}

/** Runs the command that belongs to a key with Ctrl or Cmd, or a function key. Returns whether there was one. */
export function runByKey(session: Session, e: KeyboardEvent): boolean {
  const mod = e.ctrlKey || e.metaKey;
  const letter = e.key.length === 1 ? e.key.toUpperCase() : e.key;
  for (const [key, dialog] of [["K", "commands"], ["I", "details"]] as const) {
    if (!mod || e.altKey || e.shiftKey || letter !== key || session.dialog !== dialog) continue;
    session.dialog = null;
    return true;
  }
  const keys = `${mod ? "Mod+" : ""}${mod && e.shiftKey ? "Shift+" : ""}${letter}`;
  const wanted = keys === "Mod+Y" ? "Mod+Shift+Z" : keys;
  if (!wanted.startsWith("Mod+") && wanted !== "F1") return false;
  const command = commands(session).find((c) => c.keys === wanted);
  if (!command) return false;
  if (wanted === "Mod+K" && session.dialog !== null) session.dialog = "commands";
  else if (!command.disabled && (session.dialog === null || session.dialog === "commands")) command.run();
  return true;
}
