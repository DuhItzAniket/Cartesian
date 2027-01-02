// Lines, areas and texts of a picture in space. The screen, PNG and SVG draw the same list, so that a figure is what was seen.
import { italics } from "../formula/letters.ts";
import { PLOT_FONT } from "../plot/draw.ts";
import { escape } from "../plot/figure.ts";

export type Point = readonly [number, number];

export type Mark =
  | {
      readonly kind: "path";
      /** Places x, y one after the other for every line. */
      readonly lines: readonly (readonly number[])[];
      readonly closed?: boolean;
      readonly fill?: string;
      readonly stroke?: string;
      readonly width?: number;
      readonly opacity?: number;
      readonly dotted?: boolean;
      /** Areas that touch each other show no gap between them. */
      readonly joined?: boolean;
    }
  | { readonly kind: "disc"; readonly at: Point; readonly radius: number; readonly fill: string; readonly stroke?: string; readonly width?: number }
  | {
      readonly kind: "text";
      readonly at: Point;
      readonly text: string;
      readonly size: number;
      readonly fill: string;
      /** Names of axes are set in the letters of formulas. */
      readonly font?: "name";
      readonly bold?: boolean;
      readonly anchor?: "start" | "middle" | "end";
      /** Colour of the border that separates the text from what lies below it. */
      readonly halo?: string;
    };

const NAME_FONT = '"STIX Two Math", serif';
/**
 * In a file a plain letter stays a letter, also in programs without this font. The font for text of the same family has a
 * true italic face.
 */
const NAME_FONT_IN_FILES = "'STIX Two Text', 'STIX Two Math', serif";
/** For `document.fonts`, which loads a font for these characters before a canvas uses it. */
export const nameSample = { font: `18px ${NAME_FONT}`, text: italics("xyz") };

/** Width of a text or of the name of an axis, as `paint` sets it. */
export function widthOf(g: CanvasRenderingContext2D, text: string, size: number, font?: "name"): number {
  g.font = `${size}px ${font ? NAME_FONT : PLOT_FONT}`;
  return g.measureText(font ? italics(text) : text).width;
}

const dots = (width: number) => [width, 2 * width];

export function paint(g: CanvasRenderingContext2D, marks: readonly Mark[]): void {
  g.lineJoin = "round";
  for (const m of marks) {
    g.globalAlpha = m.kind === "path" ? (m.opacity ?? 1) : 1;
    if (m.kind === "text") {
      const text = m.font ? italics(m.text) : m.text;
      g.font = m.font ? `${m.size}px ${NAME_FONT}` : `${m.bold ? 600 : 400} ${m.size}px ${PLOT_FONT}`;
      g.textAlign = m.anchor === "middle" ? "center" : (m.anchor ?? "start");
      g.textBaseline = "alphabetic";
      if (m.halo) {
        g.strokeStyle = m.halo;
        g.lineWidth = m.size / 3;
        g.strokeText(text, ...m.at);
      }
      g.fillStyle = m.fill;
      g.fillText(text, ...m.at);
      continue;
    }
    g.beginPath();
    if (m.kind === "disc") g.arc(m.at[0], m.at[1], m.radius, 0, 2 * Math.PI);
    else {
      for (const line of m.lines) {
        for (let i = 0; i < line.length; i += 2) i === 0 ? g.moveTo(line[0], line[1]) : g.lineTo(line[i], line[i + 1]);
        if (m.closed) g.closePath();
      }
    }
    if (m.fill) {
      g.fillStyle = m.fill;
      g.fill("evenodd");
    }
    const stroke = m.stroke ?? (m.kind === "path" && m.joined ? m.fill : undefined);
    if (stroke) {
      g.strokeStyle = stroke;
      g.lineWidth = m.stroke ? (m.width ?? 1) : 0.7;
      g.lineCap = "round";
      g.setLineDash(m.kind === "path" && m.dotted ? dots(g.lineWidth) : []);
      g.stroke();
    }
  }
  g.globalAlpha = 1;
  g.setLineDash([]);
}

const f = (v: number) => String(Number(v.toFixed(2)));

export function toSvg(marks: readonly Mark[]): string[] {
  const attributes = (fill: string | undefined, stroke: string | undefined, width: number | undefined) =>
    `fill="${fill ?? "none"}"${stroke ? ` stroke="${stroke}" stroke-width="${f(width ?? 1)}" stroke-linejoin="round" stroke-linecap="round"` : ""}`;
  return marks.map((m) => {
    if (m.kind === "disc") return `<circle cx="${f(m.at[0])}" cy="${f(m.at[1])}" r="${f(m.radius)}" ${attributes(m.fill, m.stroke, m.width)}/>`;
    if (m.kind === "text") {
      const font = m.font ? `font-family="${NAME_FONT_IN_FILES}" font-style="italic"` : `font-family="${escape(PLOT_FONT.replaceAll('"', "'"))}"`;
      const halo = m.halo ? ` stroke="${m.halo}" stroke-width="${f(m.size / 3)}" stroke-linejoin="round" paint-order="stroke"` : "";
      return `<text x="${f(m.at[0])}" y="${f(m.at[1])}" ${font} font-size="${f(m.size)}"${m.bold ? ' font-weight="600"' : ""} text-anchor="${m.anchor ?? "start"}" fill="${m.fill}"${halo}>${escape(m.text)}</text>`;
    }
    const d = m.lines
      .map((line) => {
        let text = "";
        for (let i = 0; i < line.length; i += 2) text += `${i === 0 ? "M" : "L"}${f(line[i])} ${f(line[i + 1])}`;
        return text + (m.closed ? "z" : "");
      })
      .join("");
    const stroke = m.stroke ?? (m.joined ? m.fill : undefined);
    const width = m.stroke ? (m.width ?? 1) : 0.7;
    const more = `${m.opacity === undefined ? "" : ` opacity="${f(m.opacity)}"`}${m.dotted ? ` stroke-dasharray="${dots(width).map(f).join(" ")}"` : ""}`;
    return `<path d="${d}" fill-rule="evenodd" ${attributes(m.fill, stroke, width)}${more}/>`;
  });
}
