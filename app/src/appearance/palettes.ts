import { logoColours } from "../parts/logo.ts";
import { contrast, lightened, mixed, readableOn, withContrast } from "./colour.ts";

/**
 * All colours of the application by name. The page uses them as variables of the style sheet
 * (`--paper`), the drawing reads the same object. No other file contains a colour.
 */
export const colourNames = [
  "paper", "panel", "raised", "sunk", "mark", "line", "edge", "ink", "ink2", "ink3",
  "enclosed", "pos", "neg", "tile", "bad", "badGround", "grid", "axis",
  "curve1", "curve2", "curve3", "curve4", "curve5", "curve6",
  "mapLow", "mapHigh",
] as const;
export type ColourName = (typeof colourNames)[number];
export type Colours = Readonly<Record<ColourName, string>>;
export type Mode = "light" | "dark";
export interface Palette {
  readonly name: string;
  readonly light: Colours;
  readonly dark: Colours;
}

export const curveNames = ["curve1", "curve2", "curve3", "curve4", "curve5", "curve6"] as const;

/** What each colour is for, in the words of the settings. */
export const colourLabels: Readonly<Record<ColourName, string>> = {
  paper: "Ground of the plot",
  panel: "Side panels",
  raised: "Fields and selected row",
  sunk: "Under the pointer",
  mark: "Highlighted text",
  line: "Separators",
  edge: "Borders of controls",
  ink: "Text and buttons",
  ink2: "Secondary text",
  ink3: "Hints",
  enclosed: "The word Enclosed, + and \u2212",
  pos: "Tiles with F > 0",
  neg: "Tiles with F < 0",
  tile: "Borders of tiles",
  bad: "Errors",
  badGround: "Ground of errors",
  grid: "Grid",
  axis: "Axes",
  curve1: "Curve 1",
  curve2: "Curve 2",
  curve3: "Curve 3",
  curve4: "Curve 4",
  curve5: "Curve 5",
  curve6: "Curve 6",
  mapLow: "Lowest value on a surface",
  mapHigh: "Highest value on a surface",
};

const list = (text: string): Colours => {
  const values = text.trim().split(/\s+/);
  if (values.length !== colourNames.length) throw new Error("A palette is not complete.");
  return Object.fromEntries(colourNames.map((name, i) => [name, values[i]])) as Colours;
};

const standardLight = list(`
  #fbfcfb #f1f4f2 #ffffff #e4eae7 #dfe7e3 #d3dad6 #78857f #16201c #46524d #5a6661
  #0b6b53 #eef6f2 #cde1d7 #9fc2b4 #a3221b #f8e6e3 #e2e7e4 #5f6c66
  #24489a #8f3204 #c63f87 #86721f #0b7cab #4a1065
  #1d3879 #fce489`);
const standardDark = list(`
  #121716 #1b2220 #27302d #0d1110 #34403b #36403c #7f8d87 #e9efec #b7c2bd #9aa7a1
  #5cc4a2 #17231d #294639 #3a6052 #f29a90 #3a1f1c #262e2b #93a09a
  #639ff0 #d9773f #c47ab4 #efd06c #8adfff #a5bf36
  #1d3879 #fce489`);

export const paletteKeys = ["standard", "contrast", "colourblind", "grey"] as const;
export type PaletteKey = (typeof paletteKeys)[number];

export const palettes: Readonly<Record<PaletteKey, Palette>> = {
  standard: { name: "Standard", light: standardLight, dark: standardDark },
  contrast: {
    name: "High contrast",
    light: list(`
      #ffffff #ffffff #ffffff #e6e6e6 #d9d9d9 #5a5a5a #000000 #000000 #1c1c1c #333333
      #195d6a #f2faf6 #d5e5dd #5f7f72 #8a0f0a #ffe9e7 #b5b5b5 #333333
      #141150 #9d4414 #793fce #482525 #190800 #5c05a2
      #10246b #ffee70`),
    dark: list(`
      #000000 #000000 #101010 #262626 #333333 #a0a0a0 #ffffff #ffffff #ececec #d0d0d0
      #b8fcf8 #050d0a #12261f #4d7d6c #ffb3ab #3a0a07 #4a4a4a #d0d0d0
      #94c1d4 #f75318 #c469f8 #faf247 #35a197 #fdb27a
      #2f52c4 #fff27a`),
  },
  colourblind: {
    name: "Colour-blind safe",
    light: { ...standardLight, enclosed: "#34678a", pos: "#f1f6fa", neg: "#dfe9f2", tile: "#a9bfd1",
      curve1: "#041c70", curve2: "#c4480c", curve3: "#8657e0", curve4: "#5a2a2c", curve5: "#6d1cc6", curve6: "#0c101e" },
    dark: { ...standardDark, enclosed: "#c6fce0", pos: "#16211e", neg: "#24394a", tile: "#456175",
      curve1: "#39affc", curve2: "#e9973a", curve3: "#ada6a7", curve4: "#eedf58", curve5: "#5e90c1", curve6: "#d45847" },
  },
  grey: {
    name: "Greyscale",
    light: list(`
      #ffffff #f3f3f3 #ffffff #e6e6e6 #e0e0e0 #d6d6d6 #7c7c7c #1a1a1a #4a4a4a #5f5f5f
      #2f2f2f #f6f6f6 #e2e2e2 #b4b4b4 #1a1a1a #ececec #e4e4e4 #666666
      #000000 #7c7c7c #474747 #636363 #2a2a2a #555555
      #3a3a3a #e6e6e6`),
    dark: list(`
      #141414 #1e1e1e #2b2b2b #0c0c0c #3a3a3a #3c3c3c #878787 #efefef #bdbdbd #a2a2a2
      #dcdcdc #1a1a1a #353535 #565656 #efefef #333333 #2a2a2a #9a9a9a
      #ffffff #8f8f8f #cfcfcf #a8a8a8 #e6e6e6 #bcbcbc
      #3a3a3a #e6e6e6`),
  },
};

/** What must be readable on what: name, grounds, and the least contrast after WCAG 2.2 AA. */
const demands: readonly (readonly [ColourName, readonly ColourName[], number])[] = [
  ["ink", ["paper", "panel", "raised", "sunk", "mark", "pos", "badGround"], 4.5],
  ["ink2", ["paper", "panel", "raised", "sunk", "mark", "pos"], 4.5],
  ["ink3", ["paper", "panel", "raised", "sunk"], 4.5],
  ["enclosed", ["paper", "panel", "raised", "pos", "neg"], 4.5],
  ["bad", ["panel", "raised", "badGround"], 4.5],
  ["edge", ["paper", "panel", "raised"], 3],
  ["axis", ["paper", "mark", "pos", "neg"], 3],
  ...curveNames.map((name) => [name, ["paper", "pos", "neg", "raised"], 3] as const),
];

export interface Weakness {
  readonly name: ColourName;
  readonly ground: ColourName;
  readonly contrast: number;
  readonly needed: number;
  /** A colour of the same hue that is readable on all its grounds, or null. */
  readonly proposal: string | null;
}

/** The colours that are hard to see, each with its worst ground and a proposal. */
export function weaknesses(colours: Colours): Weakness[] {
  return demands.flatMap(([name, grounds, needed]) => {
    const worst = grounds.reduce((a, b) => (contrast(colours[name], colours[b]) < contrast(colours[name], colours[a]) ? b : a));
    const measured = contrast(colours[name], colours[worst]);
    if (measured >= needed) return [];
    const proposal = withContrast(colours[name], grounds.map((g) => colours[g]), needed);
    return [{ name, ground: worst, contrast: measured, needed, proposal }];
  });
}

/** Colour of a number on a ground such as the dot of a curve. */
export function textOn(ground: string, colours: Colours): string {
  return readableOn(ground, [colours.paper, colours.ink, "#000000", "#ffffff"]);
}

/** Colour of a surface that belongs to an equation: its curve colour, lighter, so that shading and lines can be seen on it. */
export const surfaceColour = (curve: number, colours: Colours) => lightened(colours[curveNames[curve - 1]]);

/** Colour of a value from 0 (lowest) to 1. Equal steps of the value are equal steps for the eye. */
export const mapColour = (share: number, colours: Colours) => mixed(colours.mapLow, colours.mapHigh, Math.min(1, Math.max(0, share)));

/** Colour of a place in the fourth direction: from the first curve colour (lowest) to the second. */
export const depthColour = (share: number, colours: Colours) => mixed(colours.curve1, colours.curve2, Math.min(1, Math.max(0, share)));

/** Puts the colours into the variables of the style sheet: `badGround` becomes `--bad-ground`. */
export function applyColours(colours: Colours, mode: Mode, root: HTMLElement): void {
  root.style.setProperty("color-scheme", mode);
  root.dataset.mode = mode;
  for (const name of colourNames) {
    root.style.setProperty(`--${name.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}`, colours[name]);
  }
  // They belong to the logo and to no palette.
  for (const [name, value] of Object.entries(logoColours)) root.style.setProperty(`--logo-${name}`, value);
  // Paper of a printed page, whatever the colours of the application are.
  root.style.setProperty("--sheet", "#ffffff");
  for (const name of curveNames) root.style.setProperty(`--on-${name}`, textOn(colours[name], colours));
}
