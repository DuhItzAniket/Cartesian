// Draws the logo in every form that the application needs. This file is its only source: after a change,
//
//   npm run logo
//
// writes app/icon, src/parts/logo.ts and src-tauri/icons again. It needs the Chromium of the browser tests.
//
// The letter C lies between two circles whose radii have the golden ratio; its ends are round. The lines
// around it are those of a plot: a square is halved as long as the edge of the letter passes through it. Every
// small size has a drawing of its own, with the lines on whole pixels.
import { spawnSync } from "node:child_process";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import { chromium } from "playwright";

const INK = "#141a18";
const LIGHT = "#ffffff";
const RATIO = (1 + Math.sqrt(5)) / 2;
/** Half of the opening of the letter in degrees. */
const OPENING = 46;

/** Outer and inner circle of the letter: centre x, centre y, radius. */
function circles(centre, R) {
  const r = R / RATIO;
  const apart = (R - r) / RATIO;
  // A little to the left, where the eye sees the centre.
  const back = apart * 0.3;
  return [[centre - back, centre, R], [centre - back + apart, centre, r]];
}

/** The round end at an angle: its circle, and where it meets the inner and the outer circle. */
function end([[ox, oy, R], [ix, iy, r]], degrees) {
  const [s, t] = [ix - ox, (degrees * Math.PI) / 180];
  const u = ((R + r) ** 2 - s * s) / (2 * (s * Math.cos(t) + R + r));
  const [cx, cy] = [ix + u * Math.cos(t), iy - u * Math.sin(t)];
  const d = Math.hypot(cx - ox, cy - oy);
  return {
    circle: [cx, cy, u - r],
    inner: [ix + r * Math.cos(t), iy - r * Math.sin(t)],
    outer: [ox + (R * (cx - ox)) / d, oy + (R * (cy - oy)) / d],
  };
}

function letter(pair) {
  const [above, below] = [end(pair, OPENING), end(pair, -OPENING)];
  const f = (values) => values.map((v) => v.toFixed(3)).join(" ");
  const arc = (radius, flags, to) => `A${f([radius, radius])} ${flags} ${f(to)}`;
  const [R, r, q] = [pair[0][2], pair[1][2], above.circle[2]];
  return `M${f(above.outer)}${arc(R, "0 1 0", below.outer)}${arc(q, "0 0 0", below.inner)}${arc(r, "0 1 1", above.inner)}${arc(q, "0 0 0", above.outer)}Z`;
}

function inside(pair, x, y) {
  const within = ([cx, cy, r]) => Math.hypot(x - cx, y - cy) < r;
  if (within(end(pair, OPENING).circle) || within(end(pair, -OPENING).circle)) return true;
  if (!within(pair[0]) || within(pair[1])) return false;
  const [ix, iy] = pair[1];
  return Math.abs((Math.atan2(y - iy, x - ix) * 180) / Math.PI) >= OPENING;
}

/** Borders of the squares as thin rectangles. `over` lengthens the lines that end at the edge of the icon. */
function lines(n, pair, depth, width, over = 0) {
  const fields = 2 ** depth;
  const unit = n / fields;
  const pieces = new Set();
  const halve = (x, y, size, level) => {
    const seen = new Set();
    for (let i = 0; i <= 16; i++) for (let j = 0; j <= 16; j++) seen.add(inside(pair, x + (size * i) / 16, y + (size * j) / 16));
    if (seen.size === 1 || level === depth) {
      const [m, a, b] = [size, x, y].map((v) => Math.round(v / unit));
      for (let i = 0; i < m; i++) for (const p of [`h${a + i},${b}`, `h${a + i},${b + m}`, `v${b + i},${a}`, `v${b + i},${a + m}`]) pieces.add(p);
      return;
    }
    for (const i of [0, 1]) for (const j of [0, 1]) halve(x + (i * size) / 2, y + (j * size) / 2, size / 2, level + 1);
  };
  halve(0, 0, n, 0);
  const g = (v) => String(Number(v.toFixed(3)));
  let path = "";
  for (let at = 1; at < fields; at++) {
    for (const way of "hv") {
      for (let from = 0; from < fields; from++) {
        if (!pieces.has(`${way}${from},${at}`)) continue;
        let to = from;
        while (pieces.has(`${way}${to},${at}`)) to++;
        const [start, stop] = [from === 0 ? -over : from * unit, to === fields ? n + over : to * unit];
        const side = at * unit - width / 2;
        path += way === "h" ? `M${g(start)} ${g(side)}H${g(stop)}v${g(width)}H${g(start)}z` : `M${g(side)} ${g(start)}h${g(width)}V${g(stop)}h${g(-width)}z`;
        from = to;
      }
    }
  }
  return path;
}

/** Drawings by the size in pixels up to which they are used. */
const drawings = [
  { most: 20, depth: 2, width: 1, opacity: 0.42, halo: 1.4, R: 0.37 },
  { most: 32, depth: 2, width: 1, opacity: 0.46, halo: 2.2, R: 0.355 },
  { most: 64, depth: 3, width: 1, opacity: 0.4, halo: 2.6, R: 0.34 },
  { most: 128, depth: 4, width: 1, opacity: 0.38, halo: 4, R: 0.335 },
  { most: Infinity, n: 512, depth: 5, width: 2.4, opacity: 0.42, halo: 13, R: 0.335 },
];
const CORNER = 0.195;

function parts(pixels) {
  const drawing = drawings.find((d) => pixels <= d.most);
  const n = drawing.n ?? pixels;
  const pair = circles(n / 2, n * drawing.R);
  return { ...drawing, n, letter: letter(pair), lines: lines(n, pair, drawing.depth, drawing.width) };
}

function icon(pixels, { shown = pixels, ground = INK, sign = LIGHT, faint = 1 } = {}) {
  const { n, lines, letter, opacity, halo } = parts(pixels);
  const crisp = n < 512 ? ' shape-rendering="crispEdges"' : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${n} ${n}" width="${shown}" height="${shown}"><clipPath id="edge"><rect width="${n}" height="${n}" rx="${n * CORNER}"/></clipPath><g clip-path="url(#edge)"><rect width="${n}" height="${n}" fill="${ground}"/><path d="${lines}" fill="${sign}" opacity="${opacity * faint}"${crisp}/><path d="${letter}" fill="${sign}" stroke="${ground}" stroke-width="${halo}" stroke-linejoin="round"/><path d="${letter}" fill="${sign}"/></g></svg>\n`;
}

const alone = letter(circles(256, 168));
const mark = (colour) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="66 76 360 360" width="512" height="512"><path d="${alone}" fill="${colour}"/></svg>\n`;
/** Android shows 72 of the 108 units of these pictures; the 512 units of the icon fill these 72. */
const android = (content) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-128 -128 768 768" width="432" height="432">${content}</svg>\n`;
const LIGHT_LINES = 0.3 / 0.42;

const write = (name, content) => writeFileSync(name, content);
mkdirSync("icon/desktop", { recursive: true });
write("icon/icon.svg", icon(512));
write("icon/icon-light.svg", icon(512, { ground: LIGHT, sign: INK, faint: LIGHT_LINES }));
write("icon/icon-small.svg", icon(32));
write("icon/mark-black.svg", mark(INK));
write("icon/mark-white.svg", mark(LIGHT));
{
  const { letter, halo, opacity, depth, width } = parts(512);
  const far = lines(512, circles(256, 512 * 0.335), depth, width, 128);
  write("icon/android-background.svg", android(`<rect x="-128" y="-128" width="768" height="768" fill="${INK}"/><path d="${far}" fill="${LIGHT}" opacity="${opacity}"/>`));
  write("icon/android-foreground.svg", android(`<path d="${letter}" fill="${LIGHT}" stroke="${INK}" stroke-width="${halo}" stroke-linejoin="round"/><path d="${letter}" fill="${LIGHT}"/>`));
  write("icon/android-monochrome.svg", android(`<path d="${letter}" fill="#000000"/>`));
}
write("icon/icon.json", `${JSON.stringify({ default: "icon.svg", bg_color: INK, android_bg: "android-background.svg", android_fg: "android-foreground.svg", android_fg_scale: 100, android_monochrome: "android-monochrome.svg" }, null, 2)}\n`);
{
  const { n, letter, lines, halo, opacity } = parts(32);
  const shape = { n, corner: n * CORNER, letter, lines, halo, opacity };
  write("src/parts/logo.ts", `// Made by scripts/logo.mjs. Do not change it here.\nexport const logoColours = { ink: "${INK}", light: "${LIGHT}" } as const;\nexport const logo = ${JSON.stringify(shape, null, 2)} as const;\n`);
}

// Pictures of the desktop files.
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const page = await browser.newPage();
/** The drawing as PNG and as rows of red, green, blue, alpha. */
async function render(svg, size) {
  const { png, rows } = await page.evaluate(async ([svg, size]) => {
    const image = new Image();
    image.src = `data:image/svg+xml;base64,${btoa(svg)}`;
    await image.decode();
    const canvas = Object.assign(document.createElement("canvas"), { width: size, height: size });
    const g = canvas.getContext("2d");
    g.drawImage(image, 0, 0, size, size);
    return { png: canvas.toDataURL("image/png").split(",")[1], rows: [...g.getImageData(0, 0, size, size).data] };
  }, [svg, size]);
  return { size, png: Buffer.from(png, "base64"), rows };
}
const sizes = new Map();
for (const size of [16, 20, 24, 32, 40, 48, 64, 128, 256, 512, 1024]) sizes.set(size, await render(icon(size, { shown: size }), size));
const light = await render(icon(128, { ground: LIGHT, sign: INK, faint: LIGHT_LINES }), 128);
await browser.close();

/** Older resource compilers of Windows accept PNG only for the largest picture; the others are bitmaps. */
function bitmap({ size, rows }) {
  const head = Buffer.alloc(40);
  [40, size, 2 * size].forEach((v, i) => head.writeUInt32LE(v, 4 * i));
  head.writeUInt16LE(1, 12);
  head.writeUInt16LE(32, 14);
  const pixels = Buffer.alloc(4 * size * size);
  const maskRow = 4 * Math.ceil(size / 32);
  const mask = Buffer.alloc(maskRow * size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const from = 4 * (y * size + x);
      const row = size - 1 - y;
      const [r, g, b, a] = rows.slice(from, from + 4);
      pixels.set([b, g, r, a], 4 * (row * size + x));
      if (a === 0) mask[row * maskRow + (x >> 3)] |= 128 >> (x & 7);
    }
  }
  return Buffer.concat([head, pixels, mask]);
}
{
  const list = [16, 20, 24, 32, 40, 48, 64, 128, 256].map((s) => ({ s, data: s === 256 ? sizes.get(s).png : bitmap(sizes.get(s)) }));
  const head = Buffer.alloc(6 + 16 * list.length);
  head.writeUInt16LE(1, 2);
  head.writeUInt16LE(list.length, 4);
  let offset = head.length;
  list.forEach(({ s, data }, i) => {
    const at = 6 + 16 * i;
    head[at] = head[at + 1] = s % 256;
    head.writeUInt16LE(1, at + 4);
    head.writeUInt16LE(32, at + 6);
    head.writeUInt32LE(data.length, at + 8);
    head.writeUInt32LE(offset, at + 12);
    offset += data.length;
  });
  write("icon/desktop/icon.ico", Buffer.concat([head, ...list.map((l) => l.data)]));
}
{
  // Kinds of the format of macOS: 16, 32, 128, 256, 512 at one and at two pixels per unit.
  const kinds = { icp4: 16, icp5: 32, ic11: 32, ic12: 64, ic07: 128, ic13: 256, ic08: 256, ic14: 512, ic09: 512, ic10: 1024 };
  const block = (kind, data) => {
    const head = Buffer.alloc(8);
    head.write(kind, "ascii");
    head.writeUInt32BE(data.length + 8, 4);
    return Buffer.concat([head, data]);
  };
  write("icon/desktop/icon.icns", block("icns", Buffer.concat(Object.entries(kinds).map(([kind, s]) => block(kind, sizes.get(s).png)))));
}
for (const [name, s] of [["32x32", 32], ["128x128", 128], ["128x128@2x", 256], ["icon", 512]]) write(`icon/desktop/${name}.png`, sizes.get(s).png);
write("icon/desktop/window-light.png", light.png);
for (const old of ["icon/icon-ink.svg", "icon/mark-green.svg", "src-tauri/icons/window-ink.png"]) rmSync(old, { force: true });

process.exit(spawnSync(process.execPath, ["scripts/icons.mjs"], { stdio: "inherit" }).status ?? 1);
