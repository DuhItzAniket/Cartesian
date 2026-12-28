// Browser test of the web version in dist/web. Needs `npm run build:web` before.
//
//   node tests/browser.mjs [folder for pictures]
//
// CHROMIUM_PATH selects another Chromium than the one of Playwright.
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, selectors } from "playwright";
import { preview } from "vite";

selectors.setTestIdAttribute("data-test");
const pictures = process.argv[2];
if (pictures) mkdirSync(pictures, { recursive: true });
const server = await preview({
  root: fileURLToPath(new URL("..", import.meta.url)),
  mode: "web",
  preview: { port: 0, strictPort: false },
});
const address = server.resolvedUrls.local[0];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });

/** Opens the page and collects everything that must not happen. */
async function open(options) {
  const context = await browser.newContext(options);
  const page = await context.newPage();
  const faults = [];
  // The advice about reading pixels back concerns `curvePixels` below, not the page.
  const own = (text) => text.includes("willReadFrequently");
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !own(m.text()) && faults.push(m.text()));
  page.on("pageerror", (e) => faults.push(String(e)));
  page.on("request", (r) => r.url().startsWith(address) || faults.push(`request to ${r.url()}`));
  await page.goto(address);
  await result(page);
  return { page, context, faults };
}

/** Waits until the page shows a result and no other one follows. */
async function result(page) {
  const label = () => page.getByRole("application").getAttribute("aria-label");
  await page.waitForFunction(() => /marked$/.test(document.querySelector("[role=application]").ariaLabel ?? ""));
  for (let before = null, now = await label(); before !== now; before = now, now = await label()) {
    await page.waitForTimeout(150);
  }
  return label();
}

const range = (label) => label.match(/-?\d+(?:\.\d+)?(?:e[+-]?\d+)?(?= to|, y|, \D)/g)?.map(Number);

/** Pixels of the canvas that have the colour of the curve. */
const curvePixels = (page) =>
  page.evaluate(() => {
    const canvas = document.querySelector("[role=application] canvas");
    const hex = getComputedStyle(document.documentElement).getPropertyValue("--curve").trim();
    const curve = [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));
    const { data } = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
    let count = 0;
    for (let i = 0; i < data.length; i += 4) count += curve.every((v, k) => data[i + k] === v);
    return count;
  });

const steps = {
  async "computer: plot, equation, wheel, drag, keyboard, depth"() {
    const { page, context, faults } = await open({ viewport: { width: 1280, height: 800 }, colorScheme: "light" });
    const first = await result(page);
    assert.match(first, /^Plot of \(x\^2 \+ y\^2 - 9\)\^2 = 0/);
    assert.ok((await curvePixels(page)) > 1000);
    await page.getByText("Enclosed.").waitFor();
    assert.match(await page.getByTestId("time").innerText(), /^\d+\.\d ms$/);
    assert.match(await page.getByTestId("share").innerText(), /^\d\.\d\d %, \d+ cells$/);
    if (pictures) await page.screenshot({ path: join(pictures, "web-light.png") });

    const field = page.getByLabel("Equation in x and y");
    await field.fill("y = x*");
    await page.getByRole("alert").filter({ hasText: "Character 7:" }).waitFor();
    assert.equal(await curvePixels(page), 0, "the old curve must disappear");
    await field.fill("x^2 + y^2 = -1");
    await page.getByText("Empty.").waitFor();
    await field.fill("y = sin(x)");
    assert.match(await result(page), /^Plot of y = sin\(x\)/);

    const plot = page.getByRole("application");
    const { x, y, width, height } = await plot.boundingBox();
    const start = range(await result(page));
    await page.mouse.move(x + width / 4, y + height / 2);
    await page.mouse.wheel(0, -400);
    const closer = range(await result(page));
    assert.ok(closer[1] - closer[0] < 0.7 * (start[1] - start[0]), "the wheel enlarges");
    await page.mouse.down();
    await page.mouse.move(x + width / 4 + 100, y + height / 2, { steps: 5 });
    await page.mouse.up();
    const dragged = range(await result(page));
    assert.ok(dragged[0] < closer[0] && Math.abs(dragged[2] - closer[2]) < 1e-9, "the plot follows the pointer");
    await plot.focus();
    await page.keyboard.press("ArrowRight");
    assert.ok(range(await result(page))[0] > dragged[0]);
    await page.keyboard.press("0");
    assert.deepEqual(range(await result(page)), start);
    await page.getByRole("button", { name: "Zoom in" }).click();
    assert.ok(range(await result(page))[1] < start[1]);
    await page.getByRole("button", { name: "Reset" }).click();
    assert.deepEqual(range(await result(page)), start);

    const cells = async () => Number((await page.getByTestId("share").innerText()).match(/(\d+) cells/)[1]);
    const before = await cells();
    await page.getByLabel(/^Depth/).fill("10");
    await page.getByText("Depth 10", { exact: true }).waitFor();
    await result(page);
    assert.ok((await cells()) > 2 * before);
    assert.deepEqual(faults, []);
    await context.close();
  },

  async "dark colours, by the system and by choice"() {
    const { page, context, faults } = await open({ viewport: { width: 1280, height: 800 }, colorScheme: "dark" });
    const paper = () => page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--paper"));
    assert.match(await paper(), /#14181b/);
    assert.ok((await curvePixels(page)) > 1000);
    if (pictures) await page.screenshot({ path: join(pictures, "web-dark.png") });
    await page.getByLabel("Colours").selectOption("light");
    assert.match(await paper(), /#fff/);
    assert.ok((await curvePixels(page)) > 1000);
    assert.deepEqual(faults, []);
    await context.close();
  },

  async "phone, 390 pixels: layout, pinch, rotation"() {
    const phone = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 3 };
    const { page, context, faults } = await open(phone);
    const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.equal(await overflow(), 0);
    const plot = page.getByRole("application");
    const box = await plot.boundingBox();
    assert.ok(box.height > 300 && box.width >= 388, `plot of ${box.width} x ${box.height}`);
    for (const control of await page.locator("button:visible, select:visible, input:visible, summary:visible").all()) {
      const { width, height } = await control.boundingBox();
      assert.ok(width >= 40 && height >= 40, `${await control.evaluate((e) => e.outerHTML)}: ${width} x ${height}`);
    }
    if (pictures) await page.screenshot({ path: join(pictures, "web-phone.png") });

    const start = range(await result(page));
    const touch = await context.newCDPSession(page);
    const [cx, cy] = [box.x + box.width / 2, box.y + box.height / 2];
    const fingers = (d) => [{ x: cx - d, y: cy, id: 0 }, { x: cx + d, y: cy, id: 1 }];
    await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: fingers(40) });
    for (const d of [55, 70, 85, 100, 120]) {
      await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: fingers(d) });
    }
    await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    const pinched = range(await result(page));
    const factor = (start[1] - start[0]) / (pinched[1] - pinched[0]);
    assert.ok(Math.abs(factor - 3) < 0.1, `the pinch enlarges ${factor} times`);

    await page.setViewportSize({ width: 844, height: 390 });
    await result(page);
    assert.equal(await overflow(), 0);
    assert.ok((await plot.boundingBox()).height > 300);
    if (pictures) await page.screenshot({ path: join(pictures, "web-phone-wide.png") });
    assert.deepEqual(faults, []);
    await context.close();
  },

  async "check of the device and licences"() {
    const { page, context, faults } = await open({ viewport: { width: 1280, height: 800 } });
    await page.getByText("Check this device").click();
    await page.getByRole("button", { name: "Start the check" }).click();
    const lines = page.getByTestId("check");
    await lines.getByText("median of 15").waitFor({ timeout: 60_000 });
    const text = await lines.innerText();
    assert.match(text, /^(\d+) of \1 plots equal/);
    console.log(text.replace(/^/gm, "    "));
    await page.getByText("Licences", { exact: true }).click();
    await page.getByTestId("licences").getByText("Apache License").first().waitFor();
    assert.deepEqual(faults, []);
    await context.close();
  },
};

let failed = 0;
for (const [name, step] of Object.entries(steps)) {
  try {
    await step();
    console.log(`ok      ${name}`);
  } catch (error) {
    failed++;
    console.log(`FAILED  ${name}\n${error.stack}`);
  }
}
await browser.close();
await server.close();
process.exit(failed > 0 ? 1 : 0);
