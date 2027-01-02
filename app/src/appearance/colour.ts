// Colours as #rrggbb, their contrast after WCAG 2.2, and their distance for normal and colour-blind eyes.

export type Triple = readonly [number, number, number];

export function isHex(text: string): boolean {
  return /^#[0-9a-f]{6}$/i.test(text);
}

const toLinear = (c: number) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const toGamma = (c: number) => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);

/** Linear red, green and blue between 0 and 1. */
export function linear(hex: string): Triple {
  if (!isHex(hex)) throw new Error(`Colour ${hex} is not of the form #rrggbb.`);
  const [r, g, b] = [1, 3, 5].map((i) => toLinear(Number.parseInt(hex.slice(i, i + 2), 16) / 255));
  return [r, g, b];
}

const hexOf = (colour: Triple) =>
  `#${colour.map((c) => Math.round(toGamma(Math.min(1, Math.max(0, c))) * 255).toString(16).padStart(2, "0")).join("")}`;

const luminance = ([r, g, b]: Triple) => 0.2126 * r + 0.7152 * g + 0.0722 * b;

/** Contrast ratio between 1 and 21. */
export function contrast(a: string, b: string): number {
  const [x, y] = [luminance(linear(a)), luminance(linear(b))];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

/** The colour of the list with the highest contrast to `ground`. */
export function readableOn(ground: string, choices: readonly string[]): string {
  return choices.reduce((best, c) => (contrast(c, ground) > contrast(best, ground) ? c : best));
}

/** OKLab: lightness and two colour axes. */
function lab([r, g, b]: Triple): Triple {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

function fromLab([L, a, b]: Triple): Triple {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ];
}

const inside = ([r, g, b]: Triple): Triple => [Math.min(1, Math.max(0, r)), Math.min(1, Math.max(0, g)), Math.min(1, Math.max(0, b))];

/** On the straight line between two colours in OKLab. */
export function mixed(a: string, b: string, share: number): string {
  const [p, q] = [lab(linear(a)), lab(linear(b))];
  return hexOf(inside(fromLab([p[0] + share * (q[0] - p[0]), p[1] + share * (q[1] - p[1]), p[2] + share * (q[2] - p[2])])));
}

/** The same hue, paler, between middle grey and nearly white. Darker colours stay darker than lighter ones. */
export function lightened(colour: string): string {
  const [L, a, b] = lab(linear(colour));
  return hexOf(inside(fromLab([0.5 + 0.4 * L, 0.65 * a, 0.65 * b])));
}

/** Brightness times a factor in the values of the screen, as the graphics card does it. */
export const shaded = (colour: string, factor: number) =>
  `#${[1, 3, 5].map((i) => Math.min(255, Math.round(Number.parseInt(colour.slice(i, i + 2), 16) * factor)).toString(16).padStart(2, "0")).join("")}`;

/**
 * The colour with the same hue that is nearest in lightness and has at least `needed` contrast to every
 * ground, or null if there is none.
 */
export function withContrast(colour: string, grounds: readonly string[], needed: number): string | null {
  const enough = (hex: string) => grounds.every((ground) => contrast(hex, ground) >= needed);
  if (enough(colour)) return colour;
  const [L, a, b] = lab(linear(colour));
  for (let step = 1; step <= 100; step++) {
    for (const lightness of [L - step / 100, L + step / 100]) {
      if (lightness < 0 || lightness > 1) continue;
      // Towards black and white there is less room for colour.
      for (const share of [1, 0.7, 0.4, 0]) {
        const candidate = fromLab([lightness, a * share, b * share]);
        if (!candidate.every((c) => c >= -0.001 && c <= 1.001)) continue;
        const hex = hexOf(candidate);
        if (enough(hex)) return hex;
        break;
      }
    }
  }
  return null;
}

const hues = [[15, "pink"], [45, "red"], [75, "orange"], [115, "yellow"], [160, "green"], [205, "teal"], [280, "blue"], [325, "violet"], [360, "pink"]] as const;

/** A colour in words, for people who do not see it. */
export function colourName(hex: string): string {
  const [L, a, b] = lab(linear(hex));
  const shade = L < 0.45 ? "dark " : L > 0.8 ? "light " : "";
  if (Math.hypot(a, b) < 0.03) return L < 0.2 ? "black" : L > 0.97 ? "white" : `${shade}grey`;
  const hue = (Math.atan2(b, a) * 180) / Math.PI + (b < 0 ? 360 : 0);
  const name = hues.find(([end]) => hue <= end)![1];
  if (shade === "light " || (name !== "orange" && name !== "yellow")) return shade + name;
  return name === "yellow" ? "olive" : L < 0.6 ? "brown" : "orange";
}

/** Simulation of dichromacy after Machado, Oliveira and Fernandes (2009), at full strength. */
const visions = {
  normal: [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
  protanopia: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
  deuteranopia: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
  tritanopia: [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.3039]],
} as const;
export type Vision = keyof typeof visions;

/** Distance in OKLab times 100, as an eye with this kind of vision sees it. Below 8 colours look alike. */
export function distance(a: string, b: string, vision: Vision): number {
  const seen = (hex: string) => {
    const [r, g, bl] = linear(hex);
    const [x, y, z] = visions[vision].map((v) => Math.min(1, Math.max(0, v[0] * r + v[1] * g + v[2] * bl)));
    return lab([x, y, z]);
  };
  const [p, q] = [seen(a), seen(b)];
  return 100 * Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);
}
