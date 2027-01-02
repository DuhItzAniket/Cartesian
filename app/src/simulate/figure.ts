// A run as a vector drawing and as a table. The plot has the places of the screen. Its numbers and names stand around it, so
// that none of them gives way to a curve or an arrow.
import type { System } from "../engine/types.ts";
import { lineOf } from "../formula/text.ts";
import { stepFor, transform } from "../plot/annotations.ts";
import { PLOT_FONT } from "../plot/draw.ts";
import { escape, MILLIMETRES } from "../plot/figure.ts";
import { gridLines, label } from "../plot/view.ts";
import { mixed } from "../appearance/colour.ts";
import { viewOf } from "./camera.ts";
import { columnsOf } from "./columns.ts";
import { arrowsOf, clipped, headOf, type Path, type RunScene } from "./paint.ts";

/** `size` is that of the plot, without what stands around it. */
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

/** What stands around the plot, in its units and from its upper left corner. */
export interface Frame {
  /** Widths of the borders. */
  readonly left: number;
  readonly right: number;
  readonly top: number;
  readonly bottom: number;
  readonly ticks: readonly (readonly [x0: number, y0: number, x1: number, y1: number])[];
  readonly texts: readonly { readonly text: string; readonly x: number; /** Of the line of the letters. */ readonly y: number; readonly anchor: "start" | "middle" | "end"; readonly name: boolean }[];
  readonly gridX: readonly number[];
  readonly gridY: readonly number[];
}

export function frameOf({ camera, size, fontSize, numbers, names }: Pick<RunFigure, "camera" | "size" | "fontSize" | "numbers" | "names">, measure: (text: string) => number): Frame {
  const { width, height } = size;
  const view = viewOf(camera, size);
  const to = transform(view, size);
  const [stepX, stepY] = [stepFor(view.xMin, view.xMax, width, 3.4 * fontSize, measure, fontSize), stepFor(view.yMin, view.yMax, height, 2.6 * fontSize, null, 0)];
  const [gridX, gridY] = [gridLines(view.xMin, view.xMax, stepX), gridLines(view.yMin, view.yMax, stepY)];
  const tick = 0.4 * fontSize;
  const wide = Math.max(0, ...gridY.map((y) => measure(label(y, stepY))));
  const end = Math.max(0, ...gridX.map((x) => to.x(x) + measure(label(x, stepX)) / 2 - width));
  const texts: Frame["texts"][number][] = [];
  if (numbers) {
    for (const x of gridX) texts.push({ text: label(x, stepX), x: to.x(x), y: height + tick + fontSize, anchor: "middle", name: false });
    for (const y of gridY) texts.push({ text: label(y, stepY), x: -tick - 0.3 * fontSize, y: to.y(y) + 0.34 * fontSize, anchor: "end", name: false });
  }
  const row = numbers ? tick + 1.3 * fontSize : 0;
  if (names) texts.push({ text: names[1], x: 0, y: -0.6 * fontSize, anchor: "start", name: true }, { text: names[0], x: width, y: height + row + 1.1 * fontSize, anchor: "end", name: true });
  return {
    left: numbers ? wide + tick + 0.5 * fontSize : 1,
    right: numbers ? Math.max(1, end + 1) : 1,
    top: names ? 2 * fontSize : numbers ? 0.5 * fontSize : 1,
    bottom: Math.max(1, row + (names ? 1.5 * fontSize : 0)),
    ticks: numbers ? [...gridX.map((x) => [to.x(x), height, to.x(x), height + tick] as const), ...gridY.map((y) => [-tick, to.y(y), 0, to.y(y)] as const)] : [],
    texts, gridX, gridY,
  };
}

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
  const { camera, size, colours, fontSize, path, field } = figure;
  const { width, height } = size;
  const view = viewOf(camera, size);
  const to = transform(view, size);
  const frame = frameOf(figure, measure);
  const whole = { width: frame.left + width + frame.right, height: frame.top + height + frame.bottom };
  const out = [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${f(whole.width / MILLIMETRES)}mm" height="${f(whole.height / MILLIMETRES)}mm" viewBox="0 0 ${f(whole.width)} ${f(whole.height)}">`,
    `<title>${escape(figure.title)}</title>`,
    `<desc>${escape(figure.caption)}</desc>`,
    `<clipPath id="plot"><rect width="${f(width)}" height="${f(height)}"/></clipPath>`,
    `<rect width="${f(whole.width)}" height="${f(whole.height)}" fill="${colours.paper}"/>`,
    `<g transform="translate(${f(frame.left)} ${f(frame.top)})">`,
    `<g clip-path="url(#plot)">`,
  ];
  const draw = (d: string, attributes: string) => d && out.push(`<path d="${d}" fill="none" ${attributes}/>`);
  if (figure.grid) draw([...frame.gridX.map((x) => `M${f(to.x(x))} 0V${f(height)}`), ...frame.gridY.map((y) => `M0 ${f(to.y(y))}H${f(width)}`)].join(""), `stroke="${colours.grid}" stroke-width="0.75"`);
  if (field) {
    const lines = [...arrowsOf(field, view, size)].map(([x0, y0, x1, y1]) => {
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
  out.push("</g>");
  draw(`M0 0H${f(width)}V${f(height)}H0z${frame.ticks.map(([x0, y0, x1, y1]) => `M${f(x0)} ${f(y0)}L${f(x1)} ${f(y1)}`).join("")}`, `stroke="${colours.axis}" stroke-width="0.9"`);
  const font = (family: string) => `font-family="${escape(family.replaceAll('"', "'"))}"`;
  const put = (names: boolean, attributes: string, look: (text: string) => string) => {
    const texts = frame.texts.filter((t) => t.name === names);
    if (texts.length > 0) out.push(`<g ${attributes}>`, ...texts.map((t) => `<text x="${f(t.x)}" y="${f(t.y)}" text-anchor="${t.anchor}"${look(t.text)}>${escape(t.text)}</text>`), "</g>");
  };
  put(false, `${font(PLOT_FONT)} font-size="${f(fontSize)}" fill="${colours.ink2}"`, () => "");
  // Plain letters: programs without the font would show empty boxes for the characters of formulas.
  put(true, `${font('"STIX Two Text", "STIX Two Math", serif')} font-size="${f(1.3 * fontSize)}" fill="${colours.ink}"`, (text) => (text.split(", ").every(isLetter) ? ' font-style="italic"' : ""));
  out.push("</g>", "</svg>", "");
  return out.join("\n");
}

/** All rows with every digit, as the engine returned them. */
export function runCsv(system: System, { rows, count, width }: Path, note: string): string {
  const columns = columnsOf(system);
  const lines = [...note.split("\n").map((line) => `# ${line}`), columns.map((c) => lineOf(c.tree).replaceAll("\u2032", "'")).join(",")];
  for (let r = 0; r < count; r++) lines.push(columns.map((c) => String(rows[r * width + c.index])).join(","));
  return `${lines.join("\n")}\n`;
}
