import { system } from "#system";
import { keep, load } from "../files/store.ts";
import { readableOn } from "./colour.ts";
import { complete, emptyOwn, readPalette, writePalette, type OwnPalette } from "./palette-file.ts";
import { applyColours, paletteKeys, palettes, type Colours, type Mode, type Palette, type PaletteKey } from "./palettes.ts";

export const textSizes = [1, 1.15, 1.3, 1.5, 2] as const;
export const densities = ["compact", "normal", "roomy"] as const;
export const logos = ["ink", "light"] as const;
export const modes = ["system", "light", "dark"] as const;
export const curveWidths = [1, 2, 3, 4] as const;

export type PaletteChoice = PaletteKey | "own";

interface Choices {
  mode: (typeof modes)[number];
  palette: PaletteChoice;
  own: OwnPalette;
  textSize: number;
  density: (typeof densities)[number];
  /** Of curves for which the project names no width. */
  curveWidth: number;
  logo: (typeof logos)[number];
}

const defaults: Choices = {
  mode: "system",
  palette: "standard",
  own: emptyOwn,
  textSize: 1,
  density: "normal",
  curveWidth: 2,
  logo: "ink",
};

function loadChoices(): Choices {
  try {
    const saved = JSON.parse(load("settings") ?? "{}");
    const one = <T>(options: readonly T[], value: unknown, otherwise: T) => (options.includes(value as T) ? (value as T) : otherwise);
    let own = emptyOwn;
    try {
      if (typeof saved.own === "string") own = readPalette(saved.own).palette;
    } catch {
      // No own colours yet.
    }
    return {
      mode: one(modes, saved.mode, defaults.mode),
      palette: one<PaletteChoice>([...paletteKeys, "own"], saved.palette, defaults.palette),
      own,
      textSize: one<number>(textSizes, saved.textSize, 1),
      density: one(densities, saved.density, defaults.density),
      curveWidth: one<number>(curveWidths, saved.curveWidth, defaults.curveWidth),
      logo: one(logos, saved.logo, defaults.logo),
    };
  } catch {
    return defaults;
  }
}

const query = (text: string) => matchMedia(text);

/** Appearance of the application. Every change is shown at once and kept on the device. */
class Settings {
  choices = $state.raw<Choices>(loadChoices());
  #systemDark = $state(false);
  #systemContrast = $state(false);

  constructor() {
    const dark = query("(prefers-color-scheme: dark)");
    const strong = query("(prefers-contrast: more)");
    const read = () => {
      this.#systemDark = dark.matches;
      this.#systemContrast = strong.matches;
    };
    read();
    dark.addEventListener("change", read);
    strong.addEventListener("change", read);
  }

  readonly mode = $derived<Mode>(this.choices.mode === "system" ? (this.#systemDark ? "dark" : "light") : this.choices.mode);
  /** The standard palette gives way if the system asks for more contrast. */
  readonly palette = $derived.by<Palette>(() => {
    const { palette, own } = this.choices;
    if (palette === "own") return complete(own);
    return palettes[palette === "standard" && this.#systemContrast ? "contrast" : palette];
  });
  readonly colours = $derived<Colours>(this.palette[this.mode]);
  readonly systemContrast = $derived(this.#systemContrast);
  /** Size of the standard font of the browser or web view, as a multiple of the usual 16 pixels. */
  #fontOfSystem = $state(1);
  /** Size of the text in relation to a page without any settings. The arrangement of the page follows it. */
  readonly textScale = $derived(this.choices.textSize * this.#fontOfSystem);

  /** Follows the standard font as long as the page is there. */
  watchFont(): () => void {
    const probe = document.body.appendChild(document.createElement("div"));
    probe.setAttribute("aria-hidden", "true");
    // Of the font that stands in the settings of the browser: `medium` does not depend on the style of the page.
    probe.style.cssText = "position: absolute; visibility: hidden; font-size: medium; width: 10em; height: 0";
    const read = () => (this.#fontOfSystem = probe.offsetWidth / 160 || 1);
    read();
    const observer = new ResizeObserver(read);
    observer.observe(probe);
    return () => {
      observer.disconnect();
      probe.remove();
    };
  }

  change(change: Partial<Choices>): void {
    this.choices = { ...this.choices, ...change };
    const { own, ...rest } = this.choices;
    const hasOwn = Object.keys(own.light).length + Object.keys(own.dark).length > 0;
    keep("settings", JSON.stringify({ ...rest, own: hasOwn ? writePalette(own) : null }));
  }

  /** Puts everything into the style sheet. Called before the first picture and after every change. */
  apply(root = document.documentElement): void {
    const { textSize, density, logo } = this.choices;
    applyColours(this.colours, this.mode, root);
    root.style.setProperty("--text-scale", String(textSize));
    root.dataset.density = density;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", this.colours.panel);
    system.setLogo(logo);
    const ground = this.colours.panel;
    system.setLook({ mode: this.choices.mode, dark: readableOn(ground, ["#000000", "#ffffff"]) === "#ffffff", ground });
  }
}

export const settings = new Settings();
