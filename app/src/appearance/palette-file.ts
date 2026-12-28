import { FileError, oneLine, readSections } from "../files/lines.ts";
import { isHex } from "./colour.ts";
import { colourNames, paletteKeys, palettes, type ColourName, type Colours, type Mode, type Palette, type PaletteKey } from "./palettes.ts";

export const PALETTE_VERSION = 1;

/** Colours that a user changed, on top of a ready palette. */
export interface OwnPalette {
  readonly name: string;
  readonly base: PaletteKey;
  readonly light: Partial<Colours>;
  readonly dark: Partial<Colours>;
}

export const emptyOwn: OwnPalette = { name: "Own colours", base: "standard", light: {}, dark: {} };

export function complete(own: OwnPalette): Palette {
  const base = palettes[own.base];
  return { name: own.name, light: { ...base.light, ...own.light }, dark: { ...base.dark, ...own.dark } };
}

const keyOf = (name: ColourName) => name.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

export function writePalette(own: OwnPalette): string {
  const lines = [`cartesian-palette ${PALETTE_VERSION}`, `name = ${oneLine(own.name)}`, `base = ${own.base}`];
  for (const mode of ["light", "dark"] as const) {
    lines.push("", `[${mode}]`);
    for (const name of colourNames) if (own[mode][name]) lines.push(`${keyOf(name)} = ${own[mode][name]}`);
  }
  return `${lines.join("\n")}\n`;
}

/** Reads a palette. Entries that make no sense are left out and named in `notes`. */
export function readPalette(text: string): { palette: OwnPalette; notes: string[] } {
  const notes: string[] = [];
  const sections = readSections(text, "cartesian-palette", PALETTE_VERSION, notes);
  let { name, base }: { name: string; base: PaletteKey } = emptyOwn;
  const colours: Record<Mode, Partial<Record<ColourName, string>>> = { light: {}, dark: {} };
  for (const { heading, line, entries } of sections) {
    if (heading !== "" && heading !== "light" && heading !== "dark") {
      notes.push(`Line ${line}: the part "${heading}" is not known and was skipped.`);
      continue;
    }
    for (const { key, value, line: at } of entries) {
      if (heading === "") {
        if (key === "name") name = value.slice(0, 60) || name;
        else if (key === "base" && (paletteKeys as readonly string[]).includes(value)) base = value as PaletteKey;
        else notes.push(`Line ${at} was skipped: "${key}" is not known here or has an unknown value.`);
        continue;
      }
      const colour = colourNames.find((n) => keyOf(n) === key);
      if (!colour) notes.push(`Line ${at} was skipped: there is no colour "${key}".`);
      else if (!isHex(value)) notes.push(`Line ${at} was skipped: "${value.slice(0, 20)}" is not a colour like #24489a.`);
      else colours[heading as Mode][colour] = value.toLowerCase();
    }
  }
  if (Object.keys(colours.light).length + Object.keys(colours.dark).length === 0) {
    throw new FileError("The file contains no colour.");
  }
  return { palette: { name, base, ...colours }, notes };
}
