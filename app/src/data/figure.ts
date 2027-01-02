// The picture of the data as SVG, and the table with what the chosen law leaves over.
import { curveNames, type Colours } from "../appearance/palettes.ts";
import type { Law } from "../engine/types.ts";
import { lineOf } from "../formula/text.ts";
import { transform } from "../plot/annotations.ts";
import { PLOT_FONT } from "../plot/draw.ts";
import { escape, MILLIMETRES, shared } from "../plot/figure.ts";
import { dots, mark, Occupancy } from "../plot/raster.ts";
import type { Data } from "./data.ts";
import { marksOf, type Chart, type LawCurve, type Mark, type Measure } from "./marks.ts";
import { PALE } from "./paint.ts";

const f = (v: number) => String(Number(v.toFixed(3)));
const fonts = { text: PLOT_FONT.replaceAll('"', "'"), math: "'STIX Two Text', 'STIX Two Math', 'Cambria Math', serif" };

export function chartSvg(chart: Chart, colours: Colours, measure: Measure, { title, caption }: { readonly title: string; readonly caption: string }): string {
  const { size, curve, view } = chart;
  const { width, height } = size;
  const strip = chart.residuals ? chart.strip : 0;
  const ratio = 3;
  const pixels = { width: Math.ceil(width * ratio), height: Math.ceil(height * ratio) };
  const mask = new Uint8Array(pixels.width * pixels.height);
  if (curve) mark(mask, pixels, curve.result, view, 1);
  const occupancy = new Occupancy(mask, pixels, ratio);
  const marks = marksOf(chart, measure, occupancy.free.bind(occupancy));
  const draw = (m: Mark) => markSvg(m, colours);
  return [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${f(width / MILLIMETRES)}mm" height="${f((height + strip) / MILLIMETRES)}mm" viewBox="0 0 ${f(width)} ${f(height + strip)}">`,
    `<title>${escape(title)}</title>`,
    `<desc>${escape(caption)}</desc>`,
    `<clipPath id="plot"><rect width="${f(width)}" height="${f(height)}"/></clipPath>`,
    `<rect width="${f(width)}" height="${f(height + strip)}" fill="${colours.paper}"/>`,
    `<g clip-path="url(#plot)">`,
    ...marks.picture.map(draw),
    ...(curve ? curveParts(chart, curve, colours) : []),
    ...marks.points.map(draw),
    "</g>",
    ...(strip > 0
      ? [
          `<clipPath id="strip"><rect width="${f(width)}" height="${f(strip)}"/></clipPath>`,
          `<g transform="translate(0 ${f(height)})" clip-path="url(#strip)">`,
          `<path d="M0 0H${f(width)}" stroke="${colours.line}" stroke-width="1"/>`,
          ...marks.strip.map(draw),
          "</g>",
        ]
      : []),
    "</svg>",
    "",
  ].join("\n");
}

export function markSvg(m: Mark, colours: Colours): string {
  const colour = colours[m.colour];
  if (m.kind === "line") return `<path d="M${f(m.x1)} ${f(m.y1)}L${f(m.x2)} ${f(m.y2)}" stroke="${colour}" stroke-width="${f(m.width)}"/>`;
  if (m.kind === "ring") {
    const stroke = m.width > 0 ? ` stroke="${colour}" stroke-width="${f(m.width)}"` : "";
    return `<circle cx="${f(m.x)}" cy="${f(m.y)}" r="${f(m.r)}" fill="${m.fill ? colours[m.fill] : "none"}"${stroke}/>`;
  }
  const look = m.math ? `font-family="${fonts.math}" font-style="italic"` : `font-family="${fonts.text}"`;
  return `<text x="${f(m.x)}" y="${f(m.y + 0.34 * m.size)}" ${look} font-size="${f(m.size)}" text-anchor="${m.anchor}" fill="${colour}" stroke="${colours.paper}" stroke-width="${f(m.size / 5)}" stroke-linejoin="round" paint-order="stroke">${escape(m.text)}</text>`;
}

/** The cells of the plotter, and around those that surely belong to the curve the width of its line. Outside the points paler. */
function curveParts({ view, size }: Chart, curve: LawCurve, colours: Colours): string[] {
  const to = transform(view, size);
  const [from, end] = [curve.from, curve.to].map((x) => Math.min(size.width, Math.max(0, to.x(x))));
  if (curve.former) {
    const centres = dots(size, curve.result, view, 5.5);
    return [`<g fill="${colours.ink3}">`, ...centres.map(([x, y]) => `<circle cx="${f(x)}" cy="${f(y)}" r="1.15"/>`), "</g>"];
  }
  const { depth, view: of } = curve.result.settings;
  const n = 2 ** depth;
  const { certain, uncertain } = shared([curve]).runs[0];
  const x = (k: number) => f(to.x(of.xMin + (k / n) * (of.xMax - of.xMin)));
  const y = (k: number) => f(to.y(of.yMin + (k / n) * (of.yMax - of.yMin)));
  const path = (runs: typeof certain) => runs.map(([c, r, l]) => `M${x(c)} ${y(r + 1)}H${x(c + l)}V${y(r)}H${x(c)}z`).join("");
  const colour = colours[curveNames[curve.colour - 1]];
  const cell = ((of.xMax - of.xMin) / n / (view.xMax - view.xMin)) * size.width;
  const shape = `<path d="${path(certain)}" fill="${colour}" stroke="${colour}" stroke-width="${f(Math.max(0, curve.width - cell))}" stroke-linejoin="round"/><path d="${path(uncertain)}" fill="${colour}"/>`;
  const parts = [[0, from, PALE], [from, end, 1], [end, size.width, PALE]].filter(([left, right]) => right > left);
  return [
    `<defs><g id="curve">${shape}</g></defs>`,
    ...parts.map(([left, right, alpha], i) => `<clipPath id="part${i}"><rect x="${f(left)}" width="${f(right - left)}" height="${f(size.height)}"/></clipPath><g clip-path="url(#part${i})" opacity="${alpha}"><use href="#curve"/></g>`),
  ];
}

const quoted = (name: string) => {
  const plain = name.replaceAll("#", " ").trim();
  return /[",;]/.test(plain) ? `"${plain.replaceAll('"', '""')}"` : plain;
};

/** The columns of the data with all digits, and y - f(x) as the engine gives it. This application can read the file again. */
export function tableCsv({ labels, columns }: Data, law: Law | null, note: string): string {
  const names = ["x", "y", "\u03c3"].slice(0, columns.length).map((letter, i) => quoted(labels[i]) || letter);
  const rest = law ? [columns.length > 2 ? "(y - f)/\u03c3" : "y - f"] : [];
  const notes = [note, ...(law ? [`f(x) is the right side of ${lineOf(law.tree)}`] : [])].filter(Boolean);
  return [
    ...notes.map((line) => `# ${line}`),
    [...names, ...rest].join(","),
    ...columns[0].map((_, i) => [...columns.map((c) => c[i]), ...(law ? [law.residuals[i]] : [])].join(",")),
    "",
  ].join("\n");
}
