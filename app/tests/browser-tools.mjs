// What the browser tests share: the web version on a server, a browser, and ways to use the page as people do.
import assert from "node:assert/strict";
import { mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, selectors } from "playwright";
import { preview } from "vite";

selectors.setTestIdAttribute("data-test");
export const [pictures, only = ""] = process.argv.slice(2);
if (pictures) mkdirSync(pictures, { recursive: true });
export const root = fileURLToPath(new URL("..", import.meta.url));
export const server = await preview({
  root,
  mode: "web",
  preview: { port: 0, strictPort: false },
});
export const address = server.resolvedUrls.local[0];
export const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const axeSource = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

export const sizes = {
  computer: { width: 1440, height: 900 },
  tablet: { width: 1024, height: 768 },
  phone: { width: 390, height: 844 },
  "small-phone": { width: 360, height: 640 },
};
export const isPhone = (size) => size.includes("phone");

/** Opens the page and collects everything that must not happen. */
export async function open(size, scheme = "light", { store = {}, scale = 1, from = address, prepare = async () => {}, ...options } = {}) {
  const viewport = typeof size === "string" ? sizes[size] : size;
  const name = typeof size === "string" ? size : "other";
  const touch = isPhone(name) || name === "tablet";
  const context = await browser.newContext({
    viewport,
    colorScheme: scheme,
    hasTouch: touch,
    isMobile: isPhone(name),
    deviceScaleFactor: scale,
    acceptDownloads: true,
    reducedMotion: "reduce",
    ...options,
  });
  await context.addInitScript((entries) => {
    if (sessionStorage.getItem("prepared")) return;
    sessionStorage.setItem("prepared", "yes");
    for (const [key, value] of Object.entries(entries)) localStorage.setItem(`cartesian.${key}`, value);
  }, store);
  await prepare(context);
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  const faults = [];
  // The advice about reading pixels back concerns this file, not the page.
  // So does the remark of the software drawing that reading a picture back takes time.
  const own = (text) => text.includes("willReadFrequently") || text.includes("GL Driver Message");
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !own(m.text()) && faults.push(m.text()));
  page.on("pageerror", (e) => faults.push(String(e)));
  page.on("request", (r) => r.url().startsWith(from) || r.url().startsWith("blob:") || faults.push(`request to ${r.url()}`));
  await page.goto(from);
  await page.waitForLoadState("load");
  const press = (locator) => (touch ? locator.tap() : locator.click());
  return { page, context, faults, name, scheme, press, touch };
}

export async function until(what, test, limit = 15_000) {
  const start = Date.now();
  for (;;) {
    if (await test()) return;
    if (Date.now() - start > limit) throw new Error(`waited in vain for ${what}`);
    await new Promise((resolve) => setTimeout(resolve, 40));
  }
}

export const plot = (page) => page.getByRole("application");
/** Waits until every equation has its answer for the present view, and returns the description of the plot. */
export async function settled(page) {
  await until("the plots", async () => (await plot(page).getAttribute("data-ready")) === "true");
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  return plot(page).getAttribute("aria-label");
}
export const range = (label) =>
  [...label.replaceAll("\u2212", "-").matchAll(/[xy] from (\S+) to ([^,. ]+(?:\.\d+)?)/g)].flatMap((m) => [Number(m[1]), Number(m[2])]);

/** Pixels of the canvas that have exactly the colour with this name. */
export const pixelsOf = (page, name) =>
  page.evaluate((variable) => {
    const canvas = document.querySelector("[role=application] canvas");
    const hex = document.documentElement.style.getPropertyValue(`--${variable}`).trim();
    const wanted = [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));
    const { data } = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
    let count = 0;
    for (let i = 0; i < data.length; i += 4) count += wanted.every((v, k) => data[i + k] === v);
    return count;
  }, name);

export const picture = async (t, name) => {
  if (pictures) await t.page.screenshot({ path: join(pictures, `${name}-${t.name}-${t.scheme}.png`) });
};
/** Phones widen the page if something is too wide, so the width of the window is compared as well. */
export const overflow = async (page) => (await page.evaluate(() => Math.max(document.documentElement.scrollWidth, innerWidth))) - page.viewportSize().width;

/** Rules of WCAG 2.2 A and AA, and the good practices of axe. */
export async function accessible(t, where) {
  await t.page.evaluate(axeSource + ";0").catch(() => {});
  // The policy of the page forbids scripts from elsewhere; axe is brought in by the browser itself.
  const session = await t.context.newCDPSession(t.page);
  await session.send("Runtime.evaluate", { expression: axeSource });
  const { result } = await session.send("Runtime.evaluate", {
    expression: `axe.run(document, { resultTypes: ["violations"] }).then((r) => JSON.stringify(r.violations.map((v) => [v.id, v.nodes.map((n) => n.target.join(" ") + ": " + n.failureSummary)])))`,
    awaitPromise: true,
    returnByValue: true,
  });
  // The name of the button of a formula is the formula in words; axe compares it with the letters of the
  // printed one, where x² is x2.
  const printed = ([rule, nodes]) => [rule, rule === "label-content-name-mismatch" ? nodes.filter((n) => !/formula|Edit equation/.test(n)) : nodes];
  const violations = JSON.parse(result.value).map(printed).filter(([, nodes]) => nodes.length > 0);
  assert.deepEqual(violations, [], `${where} at ${t.name}, ${t.scheme}`);
}

/** Opens an example from the first page. */
export async function example(t, name) {
  await t.press(t.page.getByRole("button", { name }));
  return settled(t.page);
}
export const field = (page, n) => page.getByRole("textbox", { name: `Equation ${n}`, exact: true });
export async function edit(t, n, text) {
  if ((await field(t.page, n).count()) === 0) await t.press(t.page.getByRole("button", { name: new RegExp(`^Edit equation ${n}:`) }));
  await field(t.page, n).fill(text);
}
export async function add(t, text) {
  await t.press(t.page.getByRole("button", { name: "Type an equation" }));
  const n = (await t.page.locator("ul[aria-label=Equations] > li").count());
  await field(t.page, n).fill(text);
  await field(t.page, n).press("Escape");
}
/** A command of the top bar: a button on large screens, an entry of the menu on phones. */
export async function command(t, name) {
  const file = /project|file|Examples/i.test(name);
  // Large text leads to the arrangement of a phone on a tablet as well.
  const more = await t.page.getByRole("banner").getByRole("button", { name: "More", exact: true }).count();
  if (more > 0 && !file) {
    await t.press(t.page.getByRole("button", { name: "More", exact: true }));
    await t.press(t.page.getByRole("menuitem", { name, exact: true }));
  } else if (["Export figure", "Settings", "Help"].includes(name)) await t.press(t.page.getByRole("banner").getByRole("button", { name, exact: true }));
  else {
    await t.press(t.page.getByRole("button", { name: /^Project / }));
    await t.press(t.page.getByRole("menuitem", { name: new RegExp(`^${name}`) }).first());
  }
}
export async function download(t, action) {
  const [file] = await Promise.all([t.page.waitForEvent("download"), action()]);
  return { name: file.suggestedFilename(), bytes: readFileSync(await file.path()) };
}
export const statement = (page) => page.getByTestId("statement");

/** Closes the page of a test and fails if something happened that must not. */
export async function finish(t) {
  const faults = [...t.faults];
  await t.context.close();
  assert.deepEqual(faults, []);
}
