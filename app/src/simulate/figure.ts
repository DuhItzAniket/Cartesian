// A run as a vector drawing and as a table. The drawing has the places of the screen.
import type { System } from "../engine/types.ts";
import { lineOf } from "../formula/text.ts";
import { transform, without } from "../plot/annotations.ts";
import { PLOT_FONT } from "../plot/draw.ts";
import { escape, MILLIMETRES } from "../plot/figure.ts";
import { mixed } from "../appearance/colour.ts";
import { viewOf } from "./camera.ts";
import { columnsOf } from "./columns.ts";
import { arrowsOf, clipped, freeBeside, headOf, numbersOf, type Path, type RunScene } from "./paint.ts";

export interface RunFigure extends Pick<RunScene, "camera" | "size" | "colours" | "fontSize" | "grid" | "path" | "across" | "upwards" | "dashedFrom" | "lineWidth" | "field"> {
  readonly numbers: boolean;
  /** Of the axis to the right and the upright one, or null for none. */
  readonly names: readonly [string, string] | null;
  readonly title: string;
  readonly caption: string;
}

/** A name that formulas print in italics. */
const isLetter = (name: string) => /^\p{L}[\u2032-\u2034\u2057]*$/u.test(name);
const f = (v: number) => String(Number(v.toFixed(2)));

/** A path in pieces of drawing commands: before the row `dashedFrom`, and after it. */
function commands({ rows, count, width }: Path, across: number, column: number, { camera, size }: RunFigure, [from, end]: readonly [number, number]): string {
  const out: string[] = [];
  let pen: [number, number] | null = null;
  let broken = true;
  for (let r = from; r < Math.min(end, count); r++) {
    const x = size.width / 2 + (rows[r * width + across] - camera.x) / camera.across;
    const y = size.height / 2 - (rows[r * width + column] - camera.y) / camera.upwards;
    if (!Number.isFinite(x) || !Number.isFinite(y)) {
      pen = null;
      continue;
    }
    if (pen) {
      // Closer points are no more than the width of a hair apart.
      if (Math.abs(x - pen[0]) + Math.abs(y - pen[1]) < 0.15 && r < Math.min(end, count) - 1) continue;
      const part = clipped(...pen, x, y);
      if (part) {
        if (broken || part[0] !== pen[0] || part[1] !== pen[1]) out.push(`M${f(part[0])} ${f(part[1])}`);
        out.push(`L${f(part[2])} ${f(part[3])}`);
      }
      broken = !part || part[2] !== x || part[3] !== y;
    } else broken = true;
    pen = [x, y];
  }
  return out.join("");
}

export function runSvg(figure: RunFigure, measure: (text: string) => number): string {
  const { camera, size, colours, fontSize, path, field, names } = figure;
  const { width, height } = size;
  const view = viewOf(camera, size);
  const to = transform(view, size);
  const out = [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${f(width / MILLIMETRES)}mm" height="${f(height / MILLIMETRES)}mm" viewBox="0 0 ${f(width)} ${f(height)}">`,
    `<title>${escape(figure.title)}</title>`,
    `<desc>${escape(figure.caption)}</desc>`,
    `<clipPath id="plot"><rect width="${f(width)}" height="${f(height)}"/></clipPath>`,
    `<g clip-path="url(#plot)">`,
    `<rect width="${f(width)}" height="${f(height)}" fill="${colours.paper}"/>`,
  ];
  const draw = (d: string, attributes: string) => d && out.push(`<path d="${d}" fill="none" ${attributes}/>`);
  const covered = namesAt(figure, measure).map((n) => n.covered);
  const free = without(freeBeside({ ...figure, trail: true, former: false, timed: false }), covered);
  const all = numbersOf(view, size, fontSize, measure, free);
  if (figure.grid) draw([...all.gridX.map((x) => `M${f(to.x(x))} 0V${f(height)}`), ...all.gridY.map((y) => `M0 ${f(to.y(y))}H${f(width)}`)].join(""), `stroke="${colours.grid}" stroke-width="0.75"`);
  if (field) {
    const lines = [...arrowsOf(field, view, size, covered)].map(([x0, y0, x1, y1]) => {
      const head = headOf(x0, y0, x1, y1, 4.5);
      return head ? `M${f(x0)} ${f(y0)}L${f(x1)} ${f(y1)}M${head.map(([x, y]) => `${f(x)} ${f(y)}`).join("L")}` : "";
    });
    draw(lines.join(""), `stroke="${mixed(colours.paper, colours.edge, 0.6)}" stroke-width="0.7" stroke-linecap="round" stroke-linejoin="round"`);
  }
  draw(`M${f(to.x(0))} 0V${f(height)}M0 ${f(to.y(0))}H${f(width)}`, `stroke="${colours.axis}" stroke-width="0.9"`);
  if (path) {
    for (const { column, colour } of figure.upwards) {
      const style = `stroke="${colour}" stroke-width="${f(figure.lineWidth)}" stroke-linejoin="round"`;
      draw(commands(path, figure.across, column, figure, [0, figure.dashedFrom]), `${style} stroke-linecap="round"`);
      if (figure.dashedFrom < path.count) draw(commands(path, figure.across, column, figure, [Math.max(0, figure.dashedFrom - 1), path.count]), `${style} stroke-dasharray="${f(3 * figure.lineWidth)} ${f(2.2 * figure.lineWidth)}"`);
    }
  }
  const font = (family: string) => `font-family="${escape(family.replaceAll('"', "'"))}"`;
  if (figure.numbers) {
    const ticks = [...[...all.bottom, ...all.without!.bottom].map((n) => `M${f(n.tick)} ${n.far ? "0v" : `${f(height)}v-`}${f(n.length)}`), ...[...all.left, ...all.without!.left].map((n) => `M${n.far ? `${f(width)} ${f(n.tick)}h-` : `0 ${f(n.tick)}h`}${f(n.length)}`)];
    draw(ticks.join(""), `stroke="${colours.axis}" stroke-width="0.9"`);
    out.push(
      `<g ${font(PLOT_FONT)} font-size="${f(fontSize)}" fill="${colours.ink2}" stroke="${colours.paper}" stroke-width="${f(fontSize / 5)}" stroke-linejoin="round" paint-order="stroke">`,
      ...[...all.bottom, ...all.left].map((n) => `<text x="${f(n.x)}" y="${f(n.y + 0.34 * fontSize)}" text-anchor="${n.anchor}">${escape(n.text)}</text>`),
      "</g>",
    );
  }
  if (names) {
    out.push(
      // Plain letters: programs without the font would show empty boxes for the characters of formulas.
      `<g ${font('"STIX Two Text", "STIX Two Math", serif')} font-size="${f(1.3 * fontSize)}" fill="${colours.ink}" stroke="${colours.paper}" stroke-width="${f(fontSize / 4)}" stroke-linejoin="round" paint-order="stroke">`,
      ...namesAt(figure, measure).map((n) => `<text x="${f(n.x)}" y="${f(n.y)}" text-anchor="${n.anchor}"${n.text.split(", ").every(isLetter) ? ' font-style="italic"' : ""}>${escape(n.text)}</text>`),
      "</g>",
    );
  }
  out.push("</g>", "</svg>", "");
  return out.join("\n");
}

/** The names of the axes at their ends: upper left and lower right corner. */
export function namesAt({ names, size, fontSize }: Pick<RunFigure, "names" | "size" | "fontSize">, measure: (text: string) => number) {
  if (!names) return [];
  const [right, up] = names;
  const room = (text: string) => 1.5 * measure(text) + fontSize;
  const high = 2 * fontSize;
  return [
    { text: up, x: 0.7 * fontSize, y: 1.4 * fontSize, anchor: "start" as const, covered: { left: 0, top: 0, width: room(up), height: high } },
    { text: right, x: size.width - 0.7 * fontSize, y: size.height - 0.8 * fontSize, anchor: "end" as const, covered: { left: size.width - room(right), top: size.height - high, width: room(right), height: high } },
  ];
}

/** All rows with every digit, as the engine returned them. */
export function runCsv(system: System, { rows, count, width }: Path, note: string): string {
  const columns = columnsOf(system);
  const lines = [...note.split("\n").map((line) => `# ${line}`), columns.map((c) => lineOf(c.tree).replaceAll("\u2032", "'")).join(",")];
  for (let r = 0; r < count; r++) lines.push(columns.map((c) => String(rows[r * width + c.index])).join(","));
  return `${lines.join("\n")}\n`;
}
