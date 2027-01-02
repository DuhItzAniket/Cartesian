// What the help shows apart from its sentences: the keys and the less usual notations.
import type { FormulaNode } from "../engine/types.ts";

const apple = /Mac|iPhone|iPad/.test(globalThis.navigator?.userAgent ?? "");

/** As shown; `Mod` is Ctrl, or Cmd on Apple systems. */
export const keyName = (key: string, asApple = apple): string => key.replace(/Mod ?/, asApple ? "\u2318" : "Ctrl ").trimEnd();

/** Keys that only a real keyboard has. The keyboards of phones send letters. */
export const isKeyboard = (e: Pick<KeyboardEvent, "key" | "ctrlKey" | "altKey" | "metaKey">): boolean =>
  e.ctrlKey || e.altKey || e.metaKey || /^(Arrow|F\d|Escape$)/.test(e.key);

/** A heading with rows; the keys of one row are in the order of its words. */
export type KeyTable = readonly [title: string, rows: readonly (readonly [keys: readonly string[], what: string])[]];

const all = "\u2190 \u2192 \u2191 \u2193";
export const keyTables: readonly KeyTable[] = [
  ["Plane", [
    [[all], "move view or traced point"],
    [[`Shift ${all}`], "large steps"],
    [["Enter"], "tile in the middle"],
    [["T", "Z"], "trace, zoom to a rectangle"],
    [["F", "0"], "whole curve, first view"],
    [["G"], "grid"],
  ]],
  ["Space", [
    [[`Drag or ${all}`], "turn"],
    [["with Shift"], "move"],
    [["with Mod"], "turn the shape"],
    [["Page Up", "Page Down"], "section, slice"],
    [["X", "Y", "Z"], "look along; again: from behind"],
    [["S", "P"], "section, perspective"],
    [["F", "0"], "show everything, standard view"],
    [["Space"], "play"],
  ]],
  ["Simulate", [
    [["Space"], "play"],
    [["\u2190 \u2192"], "1/200 of the time"],
    [["Page Up", "Page Down"], "1/20"],
    [["Home", "End"], "start, end"],
    [["\u2191 \u2193", "Shift \u2190 \u2192"], "move view"],
    [["F", "0"], "whole path"],
    [["T", "D"], "path, directions"],
    [["G"], "grid"],
  ]],
  ["Data", [
    [["Mod Enter"], "find law"],
    [["Enter"], "point in the middle"],
    [["\u2190 \u2192"], "next point, or move view"],
    [["Z", "R"], "zoom to a rectangle, residuals"],
    [["F", "0"], "all points"],
    [["G"], "grid"],
  ]],
  ["List", [
    [["Enter"], "next equation"],
    [["Alt \u2191 \u2193"], "move the equation"],
  ]],
  ["Everywhere", [
    [["+", "\u2212"], "zoom"],
    [["Escape"], "close, end the tool"],
    [["Mod K", "Mod I"], "commands, details"],
    [["Mod O", "Mod S"], "open, save"],
    [["Mod Shift S"], "save under another name"],
    [["Mod E"], "export figure"],
    [["Mod Z", "Mod Shift Z"], "undo, redo"],
    [["Mod ,"], "settings"],
    [["F1"], "help"],
  ]],
];

/** The right sides of y = ..., which the reader typesets in the help as everywhere. */
export const notation = ["1/2x", "e^2x", "sin^2 x", "log x", "log_2 x", "cbrt(x)", "x_1 + alpha", "\\frac{x}{2}"] as const;
/** What stands behind the sign of y = ..., as the reader has understood it. */
export function rightOf(tree: FormulaNode): FormulaNode {
  const right = tree.slice(3) as FormulaNode[];
  return right.length === 1 ? right[0] : ["row", ...right];
}
/** In space this is a shape, and its name stands beside it. */
export const shapeTyped = "max(|x|, |y|, |z|, |w|) = 1";
export const systemTyped = "x'' = -x";
