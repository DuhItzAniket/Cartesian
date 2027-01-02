// The help says what the application does: its formulas are read by the engine, and its keys are those of the commands.
import assert from "node:assert/strict";
import test from "node:test";
import { commands } from "../src/commands.ts";
import { readCall } from "../src/engine/packed.ts";
import { systemCall } from "../src/engine/packed-run.ts";
import type { Place } from "../src/project/space.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import { examples } from "../src/examples.ts";
import { lineOf } from "../src/formula/text.ts";
import { isKeyboard, keyName, keyTables, notation, rightOf, shapeTyped, systemTyped } from "../src/parts/help.ts";
import { openPictures, pictureNames } from "../src/pictures.ts";
import { newProject, type Picture } from "../src/project/project.ts";
import { shapeOf, shapeShort } from "../src/project/space.ts";
import type { Session } from "../src/session.svelte.ts";
import { wasmModule } from "./helpers.ts";

const module = new WasmModule(wasmModule);
const run = { engineVersion: module.version, place: "test", engineMilliseconds: 0 };
const read = (text: string, place: Place = "plane") => {
  const call = readCall(text, place);
  const reading = call.unpack(module.run(call.request).answer, run);
  assert.ok(reading.ok, `${text}: ${reading.ok ? "" : reading.message}`);
  return reading;
};

test("every notation of the help is read as the help shows it", () => {
  const shown = notation.map((text) => [text, lineOf(rightOf(read(`y = ${text}`).tree))]);
  assert.deepEqual(shown, [
    ["1/2x", "1/2 x"], ["e^2x", "e² x"], ["sin^2 x", "sin²(x)"], ["log x", "ln(x)"],
    ["log_2 x", "ln(x)/ln(2)"], ["cbrt(x)", "root_3(x)"], ["x_1 + alpha", "x_1 + α"], ["\\frac{x}{2}", "x/2"],
  ]);
  // Half of x, and not one divided by 2x.
  const half = rightOf(read("y = 1/2x").tree);
  assert.ok(half[0] === "row" && Array.isArray(half[1]) && half[1][0] === "fraction");
  const shape = shapeOf(read(shapeTyped, "space").text);
  assert.equal(shape && shapeShort(shape), "4-cube");
  const system = systemCall(systemTyped);
  assert.equal(system.unpack(module.run(system.request).answer, run).ok, true);
});

test("the keys of the help are those of the commands", () => {
  const session = (place: Picture) =>
    ({
      project: newProject(), picture: place, inSpace: place === "space", entries: [], equation: () => null, selected: null, spaceTool: "turn", tool: "select", shapeShown: null, camera: null,
      simulation: { run: null, span: null, system: null, axes: null, camera: null, size: null, playing: false, trail: true, arrows: true },
      laws: { state: { kind: "ready" }, law: null, table: { open: false }, picture: { zooming: false, residuals: true } },
      canUndo: false, canRedo: false, full: false, tilesTarget: null, tilesId: null, spaceSize: null, size: null, playing: false,
    }) as unknown as Session;
  const named = new Map(keyTables.map(([title, rows]) => [title, new Set(rows.flatMap(([keys]) => keys))]));
  const everywhere = named.get("Everywhere")!;
  for (const place of openPictures) {
    const title = pictureNames[place];
    const keys = commands(session(place)).flatMap((c) => c.keys ?? []).map((k) => k.replaceAll("+", " ").trim() || "+");
    const own = named.get(title)!;
    for (const key of keys) assert.ok(everywhere.has(key) || own.has(key), `${key} is missing in the help for ${title}`);
    for (const key of [...everywhere].filter((k) => k.startsWith("Mod") || k === "F1")) assert.ok(keys.includes(key), `no command has ${key}`);
  }
  assert.deepEqual([keyName("Mod Shift S", false), keyName("Mod Shift S", true), keyName("with Mod", false), keyName("with Mod", true)], ["Ctrl Shift S", "\u2318Shift S", "with Ctrl", "with \u2318"]);
});

test("only keys that the keyboard of a phone does not have show that there is a real one", () => {
  const key = (name: string, more = {}) => isKeyboard({ key: name, ctrlKey: false, altKey: false, metaKey: false, ...more });
  assert.deepEqual(["a", "Enter", "Backspace", "F", "Unidentified"].map((k) => key(k)), [false, false, false, false, false]);
  assert.deepEqual([key("ArrowLeft"), key("Escape"), key("F1"), key("k", { ctrlKey: true }), key("x", { altKey: true })], [true, true, true, true, true]);
});

test("every example has one word below its picture, and an empty list has four or fewer", () => {
  assert.equal(new Set(examples.map((e) => e.caption)).size, examples.length);
  for (const { caption } of examples) assert.match(caption, /^[\p{L}\d-]+$/u);
  assert.deepEqual(examples.filter((e) => !e.space).slice(0, 4).map((e) => e.caption), ["Circle", "Rings", "Folium", "Elliptic"]);
  assert.deepEqual(examples.filter((e) => e.space).map((e) => e.caption), ["Summits", "Holes", "4-cube"]);
});
