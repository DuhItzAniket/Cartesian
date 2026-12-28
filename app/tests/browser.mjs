// Browser tests of the web version in dist/web. Needs `npm run build:web` before.
//
//   node tests/browser.mjs [folder for pictures] [part of the name of a test]
//
// Several parts are separated by |, and `single` stands for the tests that need one size only.
//
// Every flow runs at four sizes in light and dark. CHROMIUM_PATH selects another Chromium than the one of
// Playwright. Pictures are taken only if a folder is given.
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, selectors } from "playwright";
import { build, preview } from "vite";
import { check as checkAndroid } from "../scripts/android-check.mjs";
import { WasmModule } from "../src/engine/wasm-module.ts";

selectors.setTestIdAttribute("data-test");
const [pictures, only = ""] = process.argv.slice(2);
if (pictures) mkdirSync(pictures, { recursive: true });
const root = fileURLToPath(new URL("..", import.meta.url));
const server = await preview({
  root,
  mode: "web",
  preview: { port: 0, strictPort: false },
});
const address = server.resolvedUrls.local[0];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
const axeSource = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

const sizes = {
  computer: { width: 1440, height: 900 },
  tablet: { width: 1024, height: 768 },
  phone: { width: 390, height: 844 },
  "small-phone": { width: 360, height: 640 },
};
const isPhone = (size) => size.includes("phone");

/** Opens the page and collects everything that must not happen. */
async function open(size, scheme = "light", { store = {}, scale = 1, from = address, prepare = async () => {}, ...options } = {}) {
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
  const own = (text) => text.includes("willReadFrequently");
  page.on("console", (m) => ["error", "warning"].includes(m.type()) && !own(m.text()) && faults.push(m.text()));
  page.on("pageerror", (e) => faults.push(String(e)));
  page.on("request", (r) => r.url().startsWith(from) || r.url().startsWith("blob:") || faults.push(`request to ${r.url()}`));
  // For the application this process plays the engine as well, which holds up the first page on a busy machine.
  await page.goto(from, { timeout: 40_000 });
  await page.waitForLoadState("load");
  const press = (locator) => (touch ? locator.tap() : locator.click());
  return { page, context, faults, name, scheme, press, touch };
}

const ANDROID = "Mozilla/5.0 (Linux; Android 15; moto g35 5G; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/159.0.0.0 Mobile Safari/537.36";

let application = null;
/** The page of the application, built once. */
async function applicationServer() {
  const folder = mkdtempSync(join(tmpdir(), "cartesian-app-"));
  await build({ root, mode: "app", logLevel: "error", build: { outDir: folder, emptyOutDir: true } });
  const own = await preview({ root, mode: "app", logLevel: "error", build: { outDir: folder }, preview: { port: 0, strictPort: false } });
  return { address: own.resolvedUrls.local[0], close: async () => (await own.close(), rmSync(folder, { recursive: true, force: true })) };
}

/**
 * Opens the page of the application with stand-ins for its commands: the engine as WebAssembly, and files, looks and
 * the Back button as in src-tauri/src and in the plugin of Tauri for Android. The Rust part has its own tests.
 */
async function openApplication(size = "computer", { scheme = "light", ...options } = {}) {
  application ??= await applicationServer();
  const module = new WasmModule(new WebAssembly.Module(readFileSync(join(root, "src/generated/engine.wasm"))));
  const disk = new Map();
  /** What the user does in the dialogs of the system: the name for a file (null closes the dialog), and so on. */
  const user = { opens: null, names: "", replaces: true, asked: 0 };
  const looks = [];
  const listeners = new Map();
  /** How often the page asked to go into the background. */
  let left = 0;
  const paths = new Map();
  let offered = null;
  const text = (data) => Buffer.from(data, "base64").toString("utf8");
  const place = (name) => {
    user.asked++;
    return user.names === "" ? name : user.names;
  };
  const commands = {
    compute({ request }) {
      const { answer, milliseconds } = module.run(Uint8Array.from(request));
      const version = new TextEncoder().encode(module.version);
      const head = Buffer.alloc(12);
      head.writeDoubleLE(milliseconds);
      head.writeUInt32LE(version.length, 8);
      return [...head, ...version, ...answer];
    },
    cancel() {},
    set_logo() {},
    set_look: (look) => void looks.push(look),
    leave: () => void left++,
    open_file() {
      offered = user.opens;
      return { name: offered, text: disk.get(offered) };
    },
    accept_file({ document }) {
      if (offered) paths.set(document, offered);
      offered = null;
    },
    forget_files() {
      paths.clear();
    },
    save_project({ document, name, data, again }) {
      const chosen = (again && paths.get(document)) || place(`${name}.cartesian`);
      if (chosen === null) return null;
      paths.set(document, chosen);
      disk.set(chosen, text(data));
      return chosen;
    },
    save_files({ name, files: [first, ...others] }) {
      const chosen = place(`${name}.${first.ending}`);
      if (chosen === null) return null;
      const stem = chosen.replace(/\.[^.]*$/, "");
      const saved = { written: [chosen], left: [] };
      disk.set(chosen, text(first.data));
      for (const { ending, data } of others) {
        const there = disk.has(`${stem}.${ending}`);
        saved[there && !user.replaces ? "left" : "written"].push(`${stem}.${ending}`);
        if (!there || user.replaces) disk.set(`${stem}.${ending}`, text(data));
      }
      return saved;
    },
    "plugin:app|register_listener"({ event, handler }) {
      assert.equal(event, "back-button");
      listeners.set(Number(handler.replace("__CHANNEL__:", "")), 0);
    },
  };
  const t = await open(size, scheme, {
    from: application.address,
    async prepare(context) {
      await context.exposeFunction("command", (name, args) => {
        if (!commands[name]) throw new Error(`no command ${name}`);
        return commands[name](args);
      });
      await context.addInitScript(() => {
        const callbacks = (window.callbacks = new Map());
        window.__TAURI_INTERNALS__ = {
          invoke: (name, args) => window.command(name, JSON.parse(JSON.stringify(args ?? {}, (_, v) => (v instanceof Uint8Array ? [...v] : v)))),
          transformCallback(callback) {
            callbacks.set(callbacks.size + 1, callback);
            return callbacks.size;
          },
          unregisterCallback: (id) => callbacks.delete(id),
        };
      });
    },
    ...options,
  });
  /** The Back button. The page closes something or asks to leave; without a listener the system leaves by itself. */
  const back = async () => {
    await t.page.waitForTimeout(60);
    if (listeners.size === 0) return { left: true };
    const before = left;
    for (const [id, index] of listeners) {
      listeners.set(id, index + 1);
      await t.page.evaluate(([id, index]) => window.callbacks.get(id)({ index, message: { canGoBack: false } }), [id, index]);
    }
    // The answer comes over the same way as the question.
    await t.page.waitForTimeout(60);
    return { left: left > before };
  };
  return { ...t, disk, user, looks, listeners, back };
}

async function until(what, test, limit = 15_000) {
  const start = Date.now();
  for (;;) {
    if (await test()) return;
    if (Date.now() - start > limit) throw new Error(`waited in vain for ${what}`);
    await new Promise((resolve) => setTimeout(resolve, 40));
  }
}

const plot = (page) => page.getByRole("application");
/** Waits until every equation has its answer for the present view, and returns the description of the plot. */
async function settled(page) {
  await until("the plots", async () => (await plot(page).getAttribute("data-ready")) === "true");
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  return plot(page).getAttribute("aria-label");
}
const range = (label) =>
  [...label.replaceAll("\u2212", "-").matchAll(/[xy] from (\S+) to ([^,. ]+(?:\.\d+)?)/g)].flatMap((m) => [Number(m[1]), Number(m[2])]);

/** Pixels of the canvas that have exactly the colour with this name. */
const pixelsOf = (page, name) =>
  page.evaluate((variable) => {
    const canvas = document.querySelector("[role=application] canvas");
    const hex = document.documentElement.style.getPropertyValue(`--${variable}`).trim();
    const wanted = [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));
    const { data } = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
    let count = 0;
    for (let i = 0; i < data.length; i += 4) count += wanted.every((v, k) => data[i + k] === v);
    return count;
  }, name);

const picture = async (t, name) => {
  if (pictures) await t.page.screenshot({ path: join(pictures, `${name}-${t.name}-${t.scheme}.png`) });
};
/** Phones widen the page if something is too wide, so the width of the window is compared as well. */
const overflow = async (page) => (await page.evaluate(() => Math.max(document.documentElement.scrollWidth, innerWidth))) - page.viewportSize().width;

/** Rules of WCAG 2.2 A and AA, and the good practices of axe. */
async function accessible(t, where) {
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
async function example(t, name) {
  await t.press(t.page.getByRole("button", { name }));
  return settled(t.page);
}
const field = (page, n) => page.getByRole("textbox", { name: `Equation ${n}`, exact: true });
async function edit(t, n, text) {
  if ((await field(t.page, n).count()) === 0) await t.press(t.page.getByRole("button", { name: new RegExp(`^Edit equation ${n}:`) }));
  await field(t.page, n).fill(text);
}
async function add(t, text) {
  await t.press(t.page.getByRole("button", { name: "Type an equation" }));
  const n = (await t.page.locator("ul[aria-label=Equations] > li").count());
  await field(t.page, n).fill(text);
  await field(t.page, n).press("Escape");
}
/** A command of the top bar: a button on large screens, an entry of the menu on phones. */
async function command(t, name) {
  const file = /project|file|Examples/i.test(name);
  if (isPhone(t.name) && !file) {
    await t.press(t.page.getByRole("button", { name: "More", exact: true }));
    await t.press(t.page.getByRole("menuitem", { name, exact: true }));
  } else if (["Export figure", "Settings", "Help"].includes(name)) await t.press(t.page.getByRole("banner").getByRole("button", { name, exact: true }));
  else {
    await t.press(t.page.getByRole("button", { name: /^Project / }));
    await t.press(t.page.getByRole("menuitem", { name: new RegExp(`^${name}`) }).first());
  }
}
async function download(t, action) {
  const [file] = await Promise.all([t.page.waitForEvent("download"), action()]);
  return { name: file.suggestedFilename(), bytes: readFileSync(await file.path()) };
}
/** One of several saved files. The browser may report them in another order than they were saved in. */
const saved = (files, ending) => files.find((f) => f.suggestedFilename().endsWith(`.${ending}`));
const statement = (page) => page.getByTestId("statement");

/** The box of the trace shows a cell of the circle with this radius around the origin. */
async function assertTraced({ page }, radius) {
  await settled(page);
  const text = (await page.getByTestId("callout").innerText()).replaceAll("\u2212", "-");
  const [x0, x1, y0, y1] = [...text.matchAll(/[xy]\s+(\S+) to (\S+)/g)].flatMap((m) => [Number(m[1]), Number(m[2])]);
  const near = Math.hypot(...[[x0, x1], [y0, y1]].map(([a, b]) => (a * b <= 0 ? 0 : Math.min(Math.abs(a), Math.abs(b)))));
  const far = Math.hypot(Math.max(Math.abs(x0), Math.abs(x1)), Math.max(Math.abs(y0), Math.abs(y1)));
  assert.ok(near <= radius + 1e-9 && far >= radius - 1e-9, `the traced cell is between ${near} and ${far}, the circle at ${radius}`);
}

/** Flows that run at every size, in light and dark. */
const flows = {
  async "first start: the circle that a sign test misses, computed here, and examples to open"(t) {
    const { page } = t;
    await page.getByText("1,050,625 points tested: the sign never changes, so nothing is drawn.").waitFor();
    await page.getByText("Sign test only").waitFor();
    // The picture on the left contains the circle, the one on the right nothing but the axes.
    const counts = await page.evaluate(() => {
      const hex = document.documentElement.style.getPropertyValue("--curve1");
      const wanted = [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));
      return [...document.querySelectorAll("figure canvas")].map((c) => {
        const { data } = c.getContext("2d").getImageData(0, 0, c.width, c.height);
        let n = 0;
        for (let i = 0; i < data.length; i += 4) n += wanted.every((v, k) => data[i + k] === v);
        return n;
      });
    });
    assert.ok(counts[0] > 300 && counts[1] === 0, String(counts));
    assert.equal(await overflow(page), 0);
    await until("the small pictures", async () => (await page.locator(".examples canvas").count()) === 5);
    await page.waitForTimeout(100);
    await picture(t, "01-first-start");
    await accessible(t, "first start");
    assert.match(await example(t, /Two curves, two sliders/), /Equation 1: y² = x³ \+ ax \+ b, 99\.\d\d % of the view is empty\. Equation 2:/);
  },

  async "typing: read as, warnings, sliders, a new line"(t) {
    const { page, press } = t;
    // Tap or click, then keys, as people do it: the first one selects the text, so that typing replaces it.
    await page.getByText("Type to replace it").waitFor();
    await press(page.getByRole("textbox", { name: "Equation" }));
    await page.keyboard.type("y = 2x sin 3x");
    assert.equal(await field(page, 1).inputValue(), "y = 2x sin 3x");
    assert.match(await settled(page), /Equation 1: y = 2x sin\(3x\)/);
    assert.equal((await page.getByTestId("read-as").innerText()).normalize("NFKC").replace(/\s/g, ""), "y=2·x·sin\u2061(3·x)");
    await page.getByTestId("evidence").getByText("Enclosed").waitFor({ state: isPhone(t.name) ? "attached" : "visible" });
    await page.waitForTimeout(750);
    await picture(t, "02-typed");
    await accessible(t, "typed");

    await field(page, 1).fill("y = 1/2x");
    await page.getByText("Only one factor belongs to the denominator").waitFor();
    // The note stays when the field is left.
    await field(page, 1).press("Escape");
    await page.getByTestId("noted").waitFor();
    assert.match(await page.getByTestId("noted").getAttribute("title"), /Only one factor/);
    await edit(t, 1, "y = a sin(\u03c9 x) + c_1");
    await settled(page);
    await field(page, 1).press("Escape");
    for (const name of ["a", "omega", "c_1"]) await page.getByRole("slider", { name: `Parameter ${name}` }).waitFor();
    const slider = page.getByRole("slider", { name: "Parameter a" });
    const value = page.getByRole("textbox", { name: "Value of a" });
    assert.equal(await value.inputValue(), "1.00");
    await slider.focus();
    await page.keyboard.press("ArrowRight");
    assert.equal(await value.inputValue(), "1.05");
    await value.fill("-12,5");
    await value.press("Enter");
    assert.equal(await value.inputValue(), "\u221212.50");
    await press(page.getByRole("button", { name: "Range of a" }));
    // A value outside widens the range.
    assert.equal(await page.getByRole("textbox", { name: "Least value of a" }).inputValue(), "\u221212.5");
    await page.getByRole("textbox", { name: "Greatest value of a" }).fill("0");
    await page.getByRole("textbox", { name: "Greatest value of a" }).press("Enter");
    assert.equal(await slider.getAttribute("max"), "0");
    await settled(page);
    await add(t, "x = 3");
    assert.match(await settled(page), /Equation 2: x = 3/);
  },

  async "an equation that cannot be read: place, reason and two proposals"(t) {
    const { page, press } = t;
    await example(t, /Two curves/);
    await edit(t, 2, "(x^2 + y^2 - 9^2 = 0");
    const alert = page.getByRole("alert");
    await alert.getByText("The bracket at the start is not closed.").waitFor();
    await alert.getByText("close before =").waitFor();
    assert.deepEqual(await page.locator("mark").allInnerTexts(), ["(", "="]);
    // The marks lie under the characters of the text.
    const [open, equals] = await page.locator("mark").evaluateAll((all) => all.map((m) => m.getBoundingClientRect().left));
    const box = await field(page, 2).boundingBox();
    assert.ok(open - box.x < 16 && equals - open > 80 && equals < box.x + box.width);
    assert.equal(await field(page, 2).getAttribute("aria-invalid"), "true");
    if (!isPhone(t.name)) assert.match(await statement(page).first().innerText(), /(No result|Equation 2 cannot be read)[\s\S]*Equation 1 is not affected/);
    // The former curve is dotted: no pixel has the colour of a result.
    assert.equal(await pixelsOf(page, "curve2"), 0);
    assert.ok((await pixelsOf(page, "curve1")) > 300);
    await picture(t, "04-error");
    await accessible(t, "error");
    await press(alert.getByRole("button", { name: /close after 9/ }));
    assert.match(await settled(page), /Equation 2: \(x² \+ y² − 9\)² = 0/);
    assert.ok((await pixelsOf(page, "curve2")) > 300);
    await edit(t, 2, "x^2 + y^2");
    await alert.getByText("This is an expression, not an equation.").waitFor();
    await press(alert.getByRole("button", { name: /where it is zero/ }));
    assert.equal(await field(page, 2).inputValue(), "x^2 + y^2 = 0");
  },

  async "tiles of one equation, its bounds, and the graph as a whole"(t) {
    const { page, press } = t;
    await example(t, /Two curves/);
    assert.equal(await overflow(page), 0);
    assert.ok((await pixelsOf(page, "neg")) > 2000 && (await pixelsOf(page, "pos")) > 2000);
    const box = await plot(page).boundingBox();
    const at = { position: { x: 14, y: box.height / 2 - 14 } };
    await (t.touch ? plot(page).tap(at) : plot(page).click(at));
    const call = page.getByTestId("callout");
    await call.getByText("No point of equation 1 here").waitFor();
    const words = (await call.innerText()).replaceAll("\u2212", "-");
    const [low, high] = words.match(/is between\s+(\S+) and (\S+)/).slice(1).map(Number);
    assert.ok(low > 0 && high > low, words);
    await page.waitForTimeout(100);
    await picture(t, "03-graph");
    await accessible(t, "graph");
    await plot(page).press("Escape");
    assert.equal(await call.count(), 0);

    if (isPhone(t.name)) {
      await press(page.getByRole("button", { name: "Hide the empty tiles" }));
    } else {
      await press(page.getByRole("button", { name: /^Equation whose empty tiles are shown/ }));
      await press(page.getByRole("menuitemcheckbox", { name: "Equation 2" }));
      await settled(page);
      // A few pixels at the borders of numbers have the colour by chance.
      assert.ok((await pixelsOf(page, "neg")) < 200, "the circle equation is positive everywhere else");
      await page.getByLabel("Empty tiles of").uncheck();
    }
    await settled(page);
    assert.ok((await pixelsOf(page, "pos")) < 200);
  },

  async "tiles go to a shown equation whatever is hidden, added, selected or deleted, and the page says to which"(t) {
    const { page, press } = t;
    await example(t, /A circle/);
    const list = page.locator("ul[aria-label=Equations]");
    /** The equation with the tiles, by the button, by the words and by the pixels. */
    const owner = async () => {
      await settled(page);
      const tinted = (await pixelsOf(page, "pos")) + (await pixelsOf(page, "neg")) + (await pixelsOf(page, "tile")) > 2000;
      if (isPhone(t.name)) {
        const button = page.locator(".floating button").first();
        const name = await button.getAttribute("aria-label");
        const number = (await button.locator(".nb").count()) ? await button.locator(".nb").innerText() : null;
        assert.ok(number === null || name.endsWith(`of equation ${number}`), name);
        const on = (await button.getAttribute("aria-pressed")) === "true";
        assert.equal(on, tinted, `the button is ${on ? "on" : "off"}`);
        if (on) await page.getByTestId("told").getByText(new RegExp(`no point of equation ${number}`)).waitFor();
        return on ? Number(number) : null;
      }
      const on = await page.getByLabel("Empty tiles of").isChecked();
      assert.equal(on, tinted, `the switch is ${on ? "on" : "off"}`);
      if (!on) return null;
      return Number(await page.locator(".tools .nb").innerText());
    };
    assert.equal(await owner(), 1);
    await press(page.getByRole("button", { name: "Hide curve 1" }));
    assert.equal(await owner(), null);
    await add(t, "y = ln x");
    assert.equal(await owner(), 2, "added while the other one is hidden");
    assert.ok((await pixelsOf(page, "tile")) > 1000, "hatched where ln x has no value");
    await picture(t, "03-tiles-second");
    await press(page.getByRole("button", { name: "Show curve 1" }));
    assert.equal(await owner(), 1, "the selected one");
    await press(page.getByRole("button", { name: "Hide curve 1" }));
    assert.equal(await owner(), 2, "the only one that is shown");
    await press(page.getByRole("button", { name: "Undo", exact: true }).first());
    assert.equal(await owner(), 1);
    // Tapping the row selects it.
    await press(list.locator("> li").nth(1).locator(".nb"));
    assert.equal(await owner(), 2);
    if (!isPhone(t.name)) {
      const choose = async (name) => {
        await press(page.getByRole("button", { name: /^Equation whose empty tiles are shown/ }));
        await press(page.getByRole("menuitemcheckbox", { name }));
      };
      await choose("Equation 1");
      await press(list.locator("> li").nth(1).locator(".nb"));
      assert.equal(await owner(), 1, "the choice of the user counts more than the selection");
      await choose("The selected equation");
      assert.equal(await owner(), 2);
    }
    await press(list.getByRole("button", { name: "More for equation 2" }));
    await press(page.getByRole("menuitem", { name: /^Delete/ }));
    assert.equal(await owner(), 1);
    // The place survives saving and opening.
    await add(t, "x = 1");
    assert.equal(await owner(), 2);
    await page.waitForTimeout(500);
    await page.reload();
    assert.equal(await owner(), 1, "the first equation is selected after a start");
  },

  async "equations: hide, reorder, duplicate, delete, and undo for all of it"(t) {
    const { page, press } = t;
    await example(t, /Two curves/);
    const colours = () => page.locator("ul[aria-label=Equations] > li > .nb").evaluateAll((all) => all.map((e) => e.dataset.curve).join(""));
    const undo = () => press(page.getByRole("button", { name: "Undo", exact: true }).first());
    await press(page.getByRole("button", { name: "Hide curve 2" }));
    await settled(page);
    assert.equal(await pixelsOf(page, "curve2"), 0);
    await undo();
    await settled(page);
    assert.ok((await pixelsOf(page, "curve2")) > 300);
    const menu = async (n, item) => {
      await press(page.locator("ul[aria-label=Equations]").getByRole("button", { name: `More for equation ${n}` }));
      await press(page.getByRole("menuitem", { name: new RegExp(`^${item}`) }));
    };
    await menu(1, "Move down");
    assert.equal(await colours(), "21");
    await undo();
    assert.equal(await colours(), "12");
    await menu(1, "Duplicate");
    assert.equal(await colours(), "123");
    await menu(2, "Delete");
    assert.equal(await colours(), "13");
    const notice = page.getByTestId("notice");
    assert.match(await notice.innerText(), /Equation 2 was deleted/);
    await picture(t, "05-deleted");
    await press(notice.getByRole("button", { name: "Undo" }));
    assert.equal(await colours(), "123");
    for (const text of ["x = 1", "x = 2", "x = 3"]) await add(t, text);
    await settled(page);
    assert.equal(await colours(), "123456");
    assert.equal(await page.getByRole("button", { name: "Type an equation" }).count(), 0);
    for (let i = 1; i <= 6; i++) assert.ok((await pixelsOf(page, `curve${i}`)) > 40, `curve ${i} is seen`);
    await picture(t, "06-six-equations");
  },

  async "project files: save, open, damaged files, recent ones"(t) {
    const { page } = t;
    await example(t, /Two curves/);
    const before = await settled(page);
    const file = await download(t, () => command(t, "Save project"));
    assert.equal(file.name, "Elliptic curve and circle.cartesian");
    const text = file.bytes.toString("utf8");
    assert.match(text, /^cartesian-project 1\ntitle = Elliptic curve and circle\n/);
    const load = async (name, content) => {
      const [chooser] = await Promise.all([page.waitForEvent("filechooser"), command(t, "Open file")]);
      await chooser.setFiles({ name, mimeType: "text/plain", buffer: Buffer.from(content) });
    };
    await load("changed.cartesian", text.replace("value = -4", "value = 2").replace("Elliptic curve and circle", "Changed"));
    await until("the opened file", async () => (await page.getByRole("heading", { level: 1 }).innerText()) === "Cartesian: Changed");
    assert.notEqual(await settled(page), before);
    await load("picture.png", "\u0089PNG");
    await page.getByTestId("notice").getByText("This is no project of Cartesian.").waitFor();
    await load("damaged.cartesian", text.replace("depth = auto", "depth = 99"));
    await page.getByTestId("notice").getByText('"depth" cannot be "99"').waitFor();
    await accessible(t, "notice");
    assert.equal(await settled(page), before);
    await t.press(page.getByRole("button", { name: /^Project / }));
    await t.press(page.getByRole("menuitem", { name: /^changed/ }));
    await until("the recent file", async () => (await page.getByRole("heading", { level: 1 }).innerText()) === "Cartesian: Changed");
    await add(t, "y = x");
    await page.getByRole("button", { name: /^Project .*not saved/ }).waitFor();
  },

  async "figure: SVG and PNG in millimetres, cells as CSV"(t) {
    const { page, press } = t;
    await example(t, /Two curves/);
    await command(t, "Export figure");
    const dialog = page.getByRole("dialog", { name: "Export figure" });
    await dialog.getByText("Vector drawing").waitFor();
    await page.waitForTimeout(100);
    await picture(t, "08-export");
    await accessible(t, "export");
    assert.match(await dialog.getByRole("textbox", { name: "Caption" }).inputValue(), /^Curves y² = x³ \+ ax \+ b \(1\) and .* with a = −4, b = 1\. .*Ordinate \d/);
    await dialog.getByLabel("Save it as a text file").uncheck();
    await dialog.getByLabel("Project file, to repeat the figure").uncheck();
    const svg = await download(t, () => press(dialog.getByRole("button", { name: "Save SVG" })));
    assert.equal(svg.name, "Elliptic curve and circle.svg");
    const text = svg.bytes.toString("utf8");
    assert.match(text, /^<svg [^>]*width="86mm"/);
    // The browser reads it as an image without a fault.
    const valid = await page.evaluate((s) => new DOMParser().parseFromString(s, "image/svg+xml").querySelector("parsererror") === null, text);
    assert.ok(valid);

    await command(t, "Export figure");
    await press(dialog.getByRole("radio", { name: "PNG" }));
    await press(dialog.getByRole("radio", { name: "Greyscale" }));
    await dialog.getByLabel("Save it as a text file").uncheck();
    await dialog.getByLabel("Project file, to repeat the figure").uncheck();
    await dialog.getByLabel("Undecided cells as CSV").check();
    const files = [];
    page.on("download", (d) => files.push(d));
    await press(dialog.getByRole("button", { name: "Save PNG" }));
    await until("two files", () => files.length === 2);
    const png = readFileSync(await saved(files, "png").path());
    assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(41)], [1016, 11811], "86 mm at 300 pixels per inch");
    const csv = readFileSync(await saved(files, "csv").path(), "utf8").split("\n");
    assert.equal(csv[2], "equation,x_min,x_max,y_min,y_max");
    const cells = await page.evaluate(() => document.querySelector("[role=application]").ariaLabel);
    assert.ok(csv.length > 5000 && cells);
  },

  async "appearance: palettes, own colours with a proposal, and everything is kept"(t) {
    const { page, press } = t;
    await example(t, /Two curves/);
    await command(t, "Settings");
    const dialog = page.getByRole("dialog", { name: "Settings" });
    await picture(t, "09-settings");
    await accessible(t, "settings");
    const paper = () => page.evaluate(() => document.documentElement.style.getPropertyValue("--paper"));
    const other = t.scheme === "dark" ? "Light" : "Dark";
    const start = await paper();
    await press(dialog.getByRole("radio", { name: other, exact: true }).first());
    assert.notEqual(await paper(), start);
    await press(dialog.getByRole("radio", { name: "As the system" }));
    assert.equal(await paper(), start);
    for (const [name, file] of [["High contrast", "contrast"], ["Colour-blind safe", "colourblind"], ["Greyscale", "grey"]]) {
      await dialog.getByRole("radio", { name: new RegExp(name) }).check();
      await accessible(t, name);
      await press(dialog.getByRole("button", { name: "Close" }));
      await settled(page);
      assert.ok((await pixelsOf(page, "curve1")) > 300);
      await picture(t, `10-${file}`);
      await accessible(t, `graph in ${name}`);
      await command(t, "Settings");
    }
    await dialog.getByRole("radio", { name: /Standard/ }).check();
    await dialog.getByRole("radio", { name: /Own colours/ }).check();
    await dialog.getByText("All colours are readable").waitFor();
    const value = dialog.getByRole("textbox", { name: "Curve 1, value" });
    await value.fill(await paper());
    await value.press("Enter");
    const report = dialog.getByTestId("contrast");
    await report.getByText(/Curve 1 has a contrast of 1\.\d on .* It needs 3\./).waitFor();
    await report.scrollIntoViewIfNeeded();
    await picture(t, "11-own-colours");
    await accessible(t, "own colours");
    await press(report.getByRole("button", { name: /^Use #/ }));
    await dialog.getByText("All colours are readable").waitFor();
    const chosen = await value.inputValue();
    const file = await download(t, () => press(dialog.getByRole("button", { name: "Save palette" })));
    assert.match(file.bytes.toString("utf8"), new RegExp(`^cartesian-palette 1\\n[^]*curve1 = ${chosen}`));
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), press(dialog.getByRole("button", { name: "Open palette" }))]);
    await chooser.setFiles({ name: "x.palette", mimeType: "text/plain", buffer: Buffer.from(file.bytes.toString("utf8").replace(chosen, "#7a7a7a")) });
    await until("the opened palette", async () => (await value.inputValue()) === "#7a7a7a");
    await press(dialog.getByRole("radio", { name: "Light", exact: true }).last());
    await press(dialog.getByRole("radio", { name: "Roomy" }));
    await press(dialog.getByRole("radio", { name: "4 px" }));
    await press(dialog.getByRole("button", { name: "Close" }));
    await page.waitForTimeout(500);
    await page.reload();
    // Settings and work are still there.
    assert.match(await settled(page), /Equation 1: y² = x³/);
    const kept = await page.evaluate(() => {
      const { style, dataset } = document.documentElement;
      return [style.getPropertyValue("--curve1"), dataset.density, document.querySelector("header svg").dataset.logo];
    });
    assert.deepEqual(kept, ["#7a7a7a", "roomy", "light"]);
  },

  async "text at 200 percent: nothing is cut off and everything can be reached"(t) {
    const { page, press } = t;
    await example(t, /Two curves/);
    await command(t, "Settings");
    const dialog = page.getByRole("dialog", { name: "Settings" });
    await press(dialog.getByRole("radio", { name: "200 %" }));
    assert.equal(await overflow(page), 0);
    await picture(t, "12-large-text-settings");
    await accessible(t, "settings with large text");
    await press(dialog.getByRole("button", { name: "Close" }));
    await settled(page);
    assert.equal(await overflow(page), 0);
    await picture(t, "13-large-text");
    await accessible(t, "graph with large text");
    const { height, width } = await plot(page).boundingBox();
    assert.ok(height > 120 && width > 200, `plot of ${width} x ${height}`);
    // Buttons that lie outside the window or under another part cannot be used.
    const hidden = await page.evaluate(() => {
      const bad = [];
      for (const e of document.querySelectorAll("header button, .floating button, .told button, .tools button")) {
        if (!e.checkVisibility()) continue;
        const { left, right, top, bottom } = e.getBoundingClientRect();
        const hit = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
        if (left < 0 || right > innerWidth || !e.contains(hit)) bad.push(e.ariaLabel ?? e.textContent);
      }
      return bad;
    });
    assert.deepEqual(hidden, []);
  },
};

const phoneOnly = {
  async "the line below the plot is no heading, whatever it says"(t) {
    const { page, press } = t;
    await example(t, /Two curves/);
    for (const n of [1, 2]) await press(page.getByRole("button", { name: `Hide curve ${n}` }));
    await statement(page).first().getByText("Hidden").waitFor();
    await accessible(t, "a line below the plot");
  },

  async "formula keys take the place of the keyboard, and large targets"(t) {
    const { page } = t;
    // One tap: the text is selected and the keys are there.
    await page.getByRole("textbox", { name: "Equation" }).tap();
    await page.getByRole("button", { name: "x", exact: true }).waitFor();
    assert.equal(await page.getByRole("textbox", { name: "Equation" }).getAttribute("inputmode"), "none");
    const key = (name) => page.getByRole("button", { name, exact: true }).tap();
    // The page never asks for the keyboard of the system in between, not even when the empty line becomes an equation.
    await page.evaluate(() => {
      window.modes = new Set();
      new MutationObserver((all) => all.forEach((m) => m.target.isConnected && window.modes.add(m.target.getAttribute("inputmode")))).observe(document, { subtree: true, attributes: true, attributeFilter: ["inputmode"] });
    });
    for (const name of ["y", "equals", "x", "to the power of", "2", "minus", "sin", "3", "x"]) await key(name);
    assert.equal(await field(page, 1).inputValue(), "y=x^2-sin(3x)");
    assert.equal(await field(page, 1).getAttribute("inputmode"), "none");
    assert.deepEqual(await page.evaluate(() => [...window.modes].filter((mode) => mode !== "none")), []);
    for (let i = 0; i < 2; i++) await key("delete");
    await key("delete");
    assert.equal(await field(page, 1).inputValue(), "y=x^2-", "an empty function goes as a whole");
    await key("square root");
    await key("x");
    assert.match(await settled(page), /Equation 1: y = x² − √\(x\)/);
    await picture(t, "02-keys");
    await accessible(t, "formula keys");
    await key("abc, letters");
    await until("the other keyboard", async () => (await field(page, 1).getAttribute("inputmode")) === "text");
    assert.ok(await field(page, 1).evaluate((e) => e === document.activeElement));
    // The letters are also at hand on the first page, and stay when the first one leads into the graph.
    await field(page, 1).press("Escape");
    await settled(page);
    for (const control of await page.locator("button:visible, input:visible").all()) {
      const { width, height } = await control.boundingBox();
      assert.ok(width >= 24 && height >= 43.5, `${await control.evaluate((e) => e.outerHTML.slice(0, 120))}: ${width} x ${height}`);
    }
  },

  async "pinch, drag, trace and a phone on its side"(t) {
    const { page, context } = t;
    await example(t, /A circle/);
    const start = range(await settled(page));
    const box = await plot(page).boundingBox();
    const touch = await context.newCDPSession(page);
    const [cx, cy] = [box.x + box.width / 2, box.y + box.height / 2];
    const fingers = (d) => [{ x: cx - d, y: cy, id: 0 }, { x: cx + d, y: cy, id: 1 }];
    const send = (type, touchPoints) => touch.send("Input.dispatchTouchEvent", { type, touchPoints });
    await send("touchStart", fingers(40));
    for (const d of [55, 70, 85, 100, 120]) await send("touchMove", fingers(d));
    await send("touchEnd", []);
    const pinched = range(await settled(page));
    const factor = (start[1] - start[0]) / (pinched[1] - pinched[0]);
    assert.ok(Math.abs(factor - 3) < 0.15, `the pinch enlarges ${factor} times`);
    await page.getByRole("button", { name: "Whole curve" }).tap();
    await until("the whole curve", async () => range(await settled(page))[1] > 3.2);
    await page.getByRole("button", { name: "More", exact: true }).tap();
    await page.getByRole("menuitemcheckbox", { name: "Trace a curve" }).tap();
    await send("touchStart", [{ x: box.x + 60, y: cy + 10, id: 0 }]);
    await send("touchMove", [{ x: box.x + 90, y: cy + 20, id: 0 }]);
    await send("touchEnd", []);
    await page.getByTestId("callout").getByText("Undecided cell of equation 1").waitFor();
    await picture(t, "07-trace");
    await assertTraced(t, 3);
    await page.setViewportSize({ width: t.page.viewportSize().height, height: t.page.viewportSize().width });
    await assertTraced(t, 3);
    await page.setViewportSize(sizes[t.name]);
    await settled(page);
    await page.getByTestId("told").getByRole("button", { name: "Done" }).tap();
    await page.setViewportSize({ width: 844, height: 390 });
    await settled(page);
    assert.equal(await overflow(page), 0);
    assert.ok((await plot(page).boundingBox()).height > 250);
    await picture(t, "14-on-its-side");
    await accessible(t, "on its side");
  },
};

/** A phone whose processor is slowed down four times, with two curves and the tiles of one. */
async function slowPhone() {
  const prepare = (context) =>
    context.addInitScript(() => {
      // Time that the page itself works for a refresh of the screen.
      const request = window.requestAnimationFrame.bind(window);
      window.work = [];
      window.requestAnimationFrame = (action) =>
        request((now) => {
          const start = performance.now();
          action(now);
          window.work.push(performance.now() - start);
        });
      window.watch = () => {
        window.work = [];
        window.times = [];
        let last = 0;
        const next = (now) => {
          if (last) window.times.push(now - last);
          last = now;
          window.looking = request(next);
        };
        request(next);
      };
    });
  const t = await open("phone", "light", { scale: 2, prepare });
  await example(t, /Two curves/);
  const devtools = await t.context.newCDPSession(t.page);
  await devtools.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  const send = (type, touchPoints) => devtools.send("Input.dispatchTouchEvent", { type, touchPoints });
  /** Moves a finger to and fro and counts refreshes of the screen that came late, and those with much work. */
  const swipe = async (x, y, way, steps = 150, tell = true) => {
    await t.page.evaluate(() => window.watch());
    await send("touchStart", [{ x, y }]);
    for (let i = 0; i < steps; i++) {
      const [dx, dy] = way(i);
      await send("touchMove", [{ x: x + dx, y: y + dy }]);
      await t.page.waitForTimeout(12);
    }
    await send("touchEnd", []);
    const { times, work } = await t.page.evaluate(() => (cancelAnimationFrame(window.looking), { times: window.times, work: window.work }));
    const late = times.filter((v) => v > 25).length;
    if (tell) console.log(`    ${late} of ${times.length} pictures later than 25 ms, with the processor slowed down four times`);
    return { late, all: times.length, long: work.filter((v) => v > 16).length };
  };
  return { ...t, swipe };
}

/**
 * For tests that measure time. Other work on the machine makes the page only slower, so one of three runs within the
 * limit shows that the page can do it, and work that has really grown fails every time.
 */
async function quietly(run) {
  for (let left = 2; ; left--) {
    try {
      return await run();
    } catch (error) {
      if (left === 0) throw error;
      console.log(`    once more: ${error.message}`);
      await new Promise((resolve) => setTimeout(resolve, 5000));
    }
  }
}

/** Tests that need one size only. */
const single = {
  async "while the view moves, nothing is stated about it, and the picture follows a slow plot"() {
    const t = await open("computer");
    const { page } = t;
    // Empty in the first view, with a circle on the right that takes the plotter long to enclose.
    const text = "((x-12)^2+y^2-4) (sin(5 x y)^2+cos(5 x y)^2 - 1/2) = 0";
    await page.keyboard.type(text);
    await settled(page);
    const box = await plot(page).boundingBox();
    const seen = { claims: [], grey: 0, curve: 0 };
    let x = box.x + box.width - 40;
    const y = box.y + box.height / 2;
    await page.mouse.move(x, y);
    await page.mouse.down();
    const start = Date.now();
    while (Date.now() - start < 4000) {
      // To the left, then to and fro without a rest.
      const share = (Date.now() - start) / 2500;
      x = box.x + box.width - 40 - Math.min(1, share) * (box.width - 100) + 5 * Math.sin(Date.now() / 60);
      await page.mouse.move(x, y);
      const words = await page.evaluate(() => [document.querySelector("[data-test=statement]").innerText, document.querySelector("[role=application]").ariaLabel]);
      if (Date.now() - start > 200) seen.claims.push(...words.filter((w) => /no point|empty|Enclosed|lies inside/.test(w)));
      if (share > 1.2) seen.curve = Math.max(seen.curve, await pixelsOf(page, "curve1"));
    }
    assert.deepEqual(seen.claims, []);
    assert.ok(seen.curve > 300, "the circle appears while the pointer still moves");
    await page.mouse.up();
    await settled(page);
    assert.match(await statement(page).innerText(), /Enclosed[\s\S]*Every point of its curve/);
    await finish(t);
  },

  async "while a slider moves, a curve in full colour is at most a moment old"() {
    const t = await open("computer");
    const { page } = t;
    await page.keyboard.type("sin(a x y) = cos(x^2+y^2) + a/9");
    await page.keyboard.press("Escape");
    await settled(page);
    const slider = await page.getByRole("slider", { name: "Parameter a" }).boundingBox();
    const [y, from] = [slider.y + slider.height / 2, slider.x + slider.width * 0.55];
    await quietly(async () => {
      await page.mouse.move(from, y);
      await page.mouse.down();
      await page.evaluate(() => {
        // Which value the slider had when, and to which one the curve in full colour belongs.
        const history = [];
        const ages = (window.ages = []);
        window.longest = 0;
        let before = performance.now();
        const look = () => {
          const now = performance.now();
          window.longest = Math.max(window.longest, now - before);
          before = now;
          const value = document.querySelector("input[type=range]").valueAsNumber;
          if (history.at(-1)?.value !== value) {
            if (history.length > 0) history.at(-1).until = now;
            history.push({ value, until: Infinity });
          }
          // What the pixels show, not what the page would like to show.
          for (const { values: { a } } of JSON.parse(document.querySelector("[role=application] canvas").dataset.solid)) {
            const last = history.findLast((h) => Math.abs(h.value - a) < 1e-9);
            if (last) ages.push(Math.max(0, now - last.until));
          }
          window.looking = requestAnimationFrame(look);
        };
        look();
      });
      for (let i = 0; i < 120; i++) await page.mouse.move(from + i * 0.4, y);
      for (let i = 0; i < 20; i++) {
        await page.mouse.move(from + 48 + i, y);
        await page.waitForTimeout(110);
      }
      const { ages, longest } = await page.evaluate(() => (cancelAnimationFrame(window.looking), { ages: window.ages, longest: window.longest }));
      await page.mouse.up();
      // After 100 ms the page wants the curve dotted, a picture in parts is finished after 60 ms, and both wait for a
      // refresh of the screen. How long one takes depends on what else runs on the machine.
      const [oldest, limit] = [Math.max(0, ...ages), 160 + 3 * Math.max(20, longest)].map(Math.round);
      console.log(`    a curve in full colour was at most ${oldest} ms old; the longest refresh took ${Math.round(longest)} ms`);
      assert.ok(oldest < limit, `a curve in full colour was ${oldest} ms old, more than ${limit}`);
    });
    await settled(page);
    assert.ok((await pixelsOf(page, "curve1")) > 300);
    await finish(t);
  },

  async "nothing is stated about a picture that is still the former one, on a slow computer with a large window"() {
    const t = await open({ width: 1600, height: 1000 }, "light", { scale: 2 });
    const { page } = t;
    await example(t, /Two curves/);
    const devtools = await t.context.newCDPSession(page);
    await devtools.send("Emulation.setCPUThrottlingRate", { rate: 4 });
    await page.evaluate(() => {
      const seen = (window.seen = { claims: 0, silent: 0, wrong: [], old: 0 });
      const frame = document.querySelector("[role=application]");
      const left = new Map();
      let before = {};
      const look = () => {
        const now = performance.now();
        const wanted = Object.fromEntries([...document.querySelectorAll("input[type=range]")].map((e) => [e.ariaLabel.replace("Parameter ", ""), e.valueAsNumber]));
        const text = document.querySelector("ul[aria-label=Equations] input")?.value;
        for (const [name, value] of Object.entries(before)) if (wanted[name] !== value) left.set(`${name} ${value}`, now);
        for (const [name, value] of Object.entries(wanted)) left.delete(`${name} ${value}`);
        before = wanted;
        const words = [document.querySelector("[data-test=statement]").innerText, frame.ariaLabel, document.querySelector("[data-test=legend]")?.innerText ?? ""].join(" ");
        const claims = /Enclosed|no point of|is empty|lies inside/.test(words);
        const first = /Enclosed|no point of equation 1|lies inside|Equation 1:/.test(words);
        seen[claims ? "claims" : "silent"]++;
        for (const { number, equation, values } of JSON.parse(frame.querySelector("canvas").dataset.solid)) {
          const other = Object.entries(values).filter(([name, value]) => name in wanted && Math.abs(wanted[name] - value) > 1e-9);
          for (const [name, value] of other) seen.old = Math.max(seen.old, now - (left.get(`${name} ${value}`) ?? now));
          if (claims && (other.length > 0 || (first && number === 1 && text !== undefined && text !== equation))) seen.wrong.push([words.slice(0, 60), equation, text, JSON.stringify(values), JSON.stringify(wanted)]);
        }
      };
      // After the work of the page for a refresh, when the pixels and the words are those that will be seen.
      const channel = new MessageChannel();
      channel.port1.onmessage = look;
      const next = () => {
        channel.port2.postMessage(0);
        requestAnimationFrame(next);
      };
      next();
    });
    const slider = await page.getByRole("slider", { name: "Parameter a" }).boundingBox();
    const y = slider.y + slider.height / 2;
    for (let k = 0; k < 8; k++) {
      const x = slider.x + slider.width * (0.25 + 0.06 * k);
      await page.mouse.move(x, y);
      await page.mouse.down();
      for (let i = 1; i <= 12; i++) {
        await page.mouse.move(x + 5 * i, y);
        await page.waitForTimeout(14);
      }
      await page.mouse.up();
      // Long enough for the words to come back.
      await page.waitForTimeout(700);
    }
    // A new text in the same line.
    await edit(t, 1, "y = x");
    for (const text of ["y = x^2", "y = x^3", "x^2 + y^2 = 9", "y = sin x"]) {
      await field(page, 1).fill(text);
      await page.waitForTimeout(700);
    }
    const seen = await page.evaluate(() => window.seen);
    console.log(`    ${seen.claims} refreshes with a statement, ${seen.silent} without; a curve in full colour was at most ${Math.round(seen.old)} ms old`);
    assert.deepEqual(seen.wrong, []);
    assert.ok(seen.claims > 50 && seen.silent > 20, "both states were seen");
    await devtools.send("Emulation.setCPUThrottlingRate", { rate: 1 });
    await settled(page);
    assert.match(await statement(page).innerText(), /Enclosed/);
    await finish(t);
  },

  async "a view full of curves still says which part of the plane it shows"() {
    for (const size of ["phone", "small-phone", "tablet", { width: 844, height: 390 }]) {
      const t = await open(size, "light", { scale: 2, isMobile: size !== "tablet", hasTouch: true });
      const { page } = t;
      const view = page.getByTestId("view");
      await page.getByRole("button", { name: /Rings/ }).tap();
      await settled(page);
      // Every axis has numbers here, inside the plot if the borders are full.
      assert.equal(await view.count(), 0, JSON.stringify(size));
      await picture(t, "21-rings");
      await edit(t, 1, "sin(20x) sin(20y) = 0");
      await page.keyboard.press("Escape");
      const [x0, x1, y0, y1] = range(await settled(page));
      await view.waitFor();
      const inside = await page.evaluate(() => {
        const [words, line] = [document.querySelector("[data-test=view]").getBoundingClientRect(), document.querySelector(".told, .strip")];
        const box = line.getBoundingClientRect();
        return line.scrollHeight <= line.clientHeight && line.scrollWidth <= line.clientWidth && words.top >= box.top && words.bottom <= box.bottom;
      });
      assert.ok(inside, `the line has room for the view at ${JSON.stringify(size)}`);
      assert.deepEqual(range(await view.innerText()), [x0, x1, y0, y1]);
      if (size !== "tablet") {
        // The same line without tiles.
        await page.getByRole("button", { name: /^Hide the empty tiles/ }).tap();
        await settled(page);
        assert.ok(await page.evaluate(() => document.querySelector(".told").scrollHeight <= document.querySelector(".told").clientHeight));
        assert.deepEqual(range(await view.innerText()), [x0, x1, y0, y1]);
      }
      await accessible(t, "a full view");
      await picture(t, "22-full");
      await finish(t);
    }
  },

  async "projects with the names of commands, or with the same name, leave the menu as it is"() {
    const text = "cartesian-project 1\ntitle = One\n[equation 1]\nformula = x = 1\n";
    const recent = ["New project.cartesian", "Rename", "A", "A.cartesian"].map((name, i) => ({ name, time: 1.7e12 + i, text: text.replace("One", `Number ${i + 1}`) }));
    for (const size of ["computer", "phone"]) {
      const t = await open(size, "light", { store: { project: text, recent: JSON.stringify(recent) } });
      const { page, press } = t;
      await settled(page);
      for (const [i, name] of [[0, /^New project/], [2, /^A/], [3, /^A/]]) {
        await press(page.getByRole("button", { name: /^Project / }));
        assert.equal(await page.getByRole("menuitem").count(), 10);
        // The first of these names is the command, or the other file.
        await press(page.getByRole("menuitem", { name }).nth(i === 2 ? 0 : 1));
        await until("the project", async () => (await page.getByRole("heading", { level: 1 }).innerText()) === `Cartesian: Number ${i + 1}`).catch(async (e) => {
          throw new Error(`${e.message} ${i}: ${await page.getByRole("heading", { level: 1 }).innerText()}`);
        });
        // The list has changed its order: the opened one is the first.
        await page.evaluate((list) => localStorage.setItem("cartesian.recent", list), JSON.stringify(recent));
        await page.reload();
        await settled(page);
      }
      await finish(t);
    }
  },

  async "the page has room for a larger standard font of the browser"() {
    const t = await open({ width: 1280, height: 760 });
    const { page, context } = t;
    await example(t, /Two curves/);
    const devtools = await context.newCDPSession(page);
    await devtools.send("Page.enable");
    for (const [size, layouts] of [[24, ["phone", "upright", "tablet", "wide"]], [20, ["phone", "upright", "tablet", "wide"]], [16, ["wide"]]]) {
      await devtools.send("Page.setFontSizes", { fontSizes: { standard: size } });
      const seen = new Set();
      for (const width of size === 16 ? [1280] : [700, 900, 1100, 1280, 1340, 1440, 1520, 1600, 1740, 1800, 1860, 1920, 2000]) {
        await page.setViewportSize({ width, height: 900 });
        await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        await settled(page);
        const out = await page.evaluate(() => {
          const out = [];
          for (const line of document.querySelectorAll(".status, .strip, .tools, .top")) {
            const { left, right } = line.getBoundingClientRect();
            for (const e of line.querySelectorAll("*")) {
              const box = e.getBoundingClientRect();
              if (e.checkVisibility() && !e.closest(".hidden-text") && box.width > 0 && (box.left < left - 0.5 || box.right > right + 0.5)) out.push(`${line.className}: ${e.textContent.trim() || e.tagName}`);
            }
          }
          return out;
        });
        assert.deepEqual(out, [], `${width} with a font of ${size}`);
        seen.add(await page.evaluate(() => document.documentElement.dataset.layout));
      }
      for (const layout of seen) assert.ok(layouts.includes(layout), `${layout} with a font of ${size}`);
      assert.ok(seen.has("wide"));
      if (size === 24 && pictures) {
        await page.setViewportSize({ width: 1280, height: 800 });
        await page.waitForTimeout(100);
        await settled(page);
        await page.screenshot({ path: join(pictures, "23-large-font.png") });
      }
    }
    await finish(t);
  },

  async "the traced cell belongs to the picture after every change"() {
    const t = await open("computer");
    const { page } = t;
    await example(t, /A circle/);
    const { x, y, width, height } = await plot(page).boundingBox();
    await page.getByRole("radio", { name: "Trace the selected curve" }).click();
    await page.mouse.move(x + width / 2 + 150, y + height / 2 - 170);
    await assertTraced(t, 3);
    await plot(page).focus();
    for (const action of [
      () => page.keyboard.press("+"),
      () => page.keyboard.press("0"),
      () => page.mouse.wheel(0, -200),
      () => page.setViewportSize({ width: 1300, height: 800 }),
      () => page.keyboard.press("ArrowLeft"),
    ]) {
      await action();
      await page.waitForTimeout(60);
      await assertTraced(t, 3);
    }
    // Other values move the curve away from the cell.
    await edit(t, 1, "x^2 + y^2 = a^2");
    await field(page, 1).press("Escape");
    await page.getByRole("textbox", { name: "Value of a" }).fill("2");
    await page.getByRole("textbox", { name: "Value of a" }).press("Enter");
    await assertTraced(t, 2);
    await finish(t);
  },

  async "functions with a limited domain: hatched, not filled, and poles are thin lines"() {
    const t = await open("computer");
    const { page } = t;
    await page.keyboard.type("y = ln x");
    const words = await settled(page);
    assert.match(words, /99\.\d+ % of the view is empty/);
    const area = await page.evaluate(() => {
      const c = document.querySelector("[role=application] canvas");
      return c.width * c.height;
    });
    assert.ok((await pixelsOf(page, "curve1")) < 0.02 * area);
    assert.ok((await pixelsOf(page, "tile")) > 0.04 * area, "the left half is hatched");
    await statement(page).getByText("In the hatched tiles the formula has no value.").waitFor();
    await page.getByTestId("legend").getByText("F has no value").waitFor();
    await page.keyboard.press("Escape");
    const box = await plot(page).boundingBox();
    await page.mouse.click(box.x + 150, box.y + 300);
    const call = page.getByTestId("callout");
    await call.getByText("Equation 1 has no value here").waitFor();
    if (pictures) await page.screenshot({ path: join(pictures, "17-logarithm.png") });
    await accessible(t, "tile without a value");
    await plot(page).press("Escape");
    await edit(t, 1, "y = tan x");
    await settled(page);
    await page.getByTestId("uncertain").getByText("may have no value").waitFor();
    if (pictures) await page.screenshot({ path: join(pictures, "18-tangent.png") });
    await edit(t, 1, "r = 1 + cos(theta)");
    await field(page, 1).press("Escape");
    await settled(page);
    await page.getByLabel("Properties of equation 1").getByText("Polar coordinates are not supported").waitFor();
    await finish(t);
  },

  async "application: a file that was refused is never overwritten by the next saving"() {
    const project = (title, first = "cartesian-project 1") => `${first}\ntitle = ${title}\n[equation 1]\nformula = x^2 + y^2 = 9\n`;
    const t = await openApplication();
    const { page, disk } = t;
    disk.set("mine.cartesian", project("Mine"));
    disk.set("newer.cartesian", project("Newer", "cartesian-project 2"));
    disk.set("other.cartesian", project("Other"));
    const newer = disk.get("newer.cartesian");
    const notice = page.getByTestId("notice");
    const openFile = async (name) => {
      t.user.opens = name;
      await page.keyboard.press("Control+o");
    };
    await openFile("mine.cartesian");
    await page.getByRole("button", { name: "Project Mine", exact: true }).waitFor();
    await openFile("newer.cartesian");
    await notice.getByText("newer.cartesian was not opened. The file has version 2").waitFor();
    await add(t, "y = x");
    await page.getByTestId("unsaved").waitFor();
    await page.keyboard.press("Control+s");
    await notice.getByText("Saved as mine.cartesian.").waitFor();
    assert.equal(disk.get("newer.cartesian"), newer);
    assert.match(disk.get("mine.cartesian"), /formula = y = x\n/);
    await page.getByTestId("unsaved").waitFor({ state: "detached" });
    // An accepted file is the current one, and a new project belongs to none.
    await openFile("other.cartesian");
    await page.getByRole("button", { name: "Project Other", exact: true }).waitFor();
    await page.keyboard.press("Control+s");
    await notice.getByText("Saved as other.cartesian.").waitFor();
    await command(t, "New project");
    await page.keyboard.type("y = 3");
    await page.keyboard.press("Control+s");
    await notice.getByText("Saved as Untitled.cartesian.").waitFor();
    assert.match(disk.get("other.cartesian"), /title = Other/);

    // Undo leads back to the former project and to its file.
    await page.keyboard.press("Escape");
    while (!(await page.getByRole("button", { name: "Project Other", exact: true }).isVisible())) await page.getByRole("button", { name: "Undo", exact: true }).first().click();
    await add(t, "y = 5");
    await page.keyboard.press("Control+s");
    await notice.getByText("Saved as other.cartesian.").waitFor();
    assert.match(disk.get("other.cartesian"), /title = Other[^]*formula = y = 5\n/);
    assert.match(disk.get("Untitled.cartesian"), /formula = y = 3\n/);
    assert.equal(t.user.asked, 1, "only the new project needed a dialog");
    await finish(t);
  },

  async "application: a figure and its files get the name that the user chooses, with one dialog"() {
    const t = await openApplication();
    const { page, disk, user } = t;
    await example(t, /Two curves/);
    const dialog = page.getByRole("dialog", { name: "Export figure" });
    const exported = async () => {
      await command(t, "Export figure");
      await dialog.getByLabel("Undecided cells as CSV").check();
      await dialog.getByLabel("Equations as LaTeX").check();
      await dialog.getByRole("button", { name: "Save SVG" }).click();
    };
    user.names = "Figure 3.svg";
    await exported();
    const notice = page.getByTestId("notice");
    await notice.getByText("Saved: Figure 3.svg, Figure 3.txt, Figure 3.cartesian, Figure 3.csv, Figure 3.tex.").waitFor();
    assert.equal(user.asked, 1);
    assert.match(disk.get("Figure 3.txt"), /^Curves y²/);
    assert.match(disk.get("Figure 3.cartesian"), /^cartesian-project 1\n/);
    // The copy is not the file of the project: saving asks for a place.
    user.names = "";
    await page.keyboard.press("Control+s");
    await notice.getByText("Saved as Elliptic curve and circle.cartesian.").waitFor();
    assert.equal(user.asked, 2);

    disk.delete("Figure 3.csv");
    disk.set("Figure 3.txt", "mine");
    [user.names, user.replaces] = ["Figure 3.svg", false];
    await exported();
    await notice.getByText("Saved: Figure 3.svg, Figure 3.csv.").waitFor();
    await notice.getByText("Not written: Figure 3.txt, Figure 3.cartesian, Figure 3.tex.").waitFor();
    assert.equal(disk.get("Figure 3.txt"), "mine");

    // Closing the dialog of the system writes nothing, and the window stays open.
    user.names = null;
    const before = disk.size;
    await exported();
    await page.waitForTimeout(100);
    assert.ok(await dialog.isVisible());
    assert.equal(disk.size, before);
    await finish(t);
  },

  async "application on Android: Back closes what was opened last, and leaves only when nothing is open"() {
    const t = await openApplication("phone", { userAgent: ANDROID });
    const { page, press } = t;
    const left = { left: true };
    const closed = { left: false };
    await page.getByText("Type to replace it").waitFor();
    assert.deepEqual(await t.back(), left, "the first page of the first start");
    // The keys for formulas on the first page.
    await page.getByRole("textbox", { name: "Equation" }).tap();
    const keys = page.getByRole("group", { name: "Formula keys" });
    await keys.waitFor();
    assert.deepEqual(await t.back(), closed);
    await keys.waitFor({ state: "detached" });
    assert.deepEqual(await t.back(), left);

    await example(t, /Two curves/);
    assert.deepEqual(await t.back(), left);
    const menu = page.getByRole("menu");
    const dialog = page.getByRole("dialog");
    for (const button of [/^Project /, /^More$/, /^More for equation 1/]) {
      await press(page.getByRole("button", { name: button }));
      await menu.waitFor();
      assert.deepEqual(await t.back(), closed, String(button));
      await menu.waitFor({ state: "detached" });
    }
    const range = page.getByRole("button", { name: "Range of a" });
    await range.tap();
    await page.getByRole("textbox", { name: "Least value of a" }).waitFor();
    assert.deepEqual(await t.back(), closed);
    assert.equal(await range.getAttribute("aria-expanded"), "false");
    for (const name of ["Settings", "Help", "Export figure"]) {
      await command(t, name);
      await dialog.waitFor();
      assert.deepEqual(await t.back(), closed, name);
      await dialog.waitFor({ state: "detached" });
    }
    await plot(page).tap({ position: { x: 14, y: 300 } });
    await page.getByTestId("callout").waitFor();
    assert.deepEqual(await t.back(), closed);
    await page.getByTestId("callout").waitFor({ state: "detached" });
    // One over the other: a tool, then the open line. The last one that was opened goes first.
    await press(page.getByRole("button", { name: "More", exact: true }));
    await press(page.getByRole("menuitemcheckbox", { name: "Trace a curve" }));
    const tracing = page.getByTestId("told").getByText("Drag along the selected curve.");
    await tracing.waitFor();
    await press(page.getByRole("button", { name: "Type an equation" }));
    await keys.waitFor();
    assert.deepEqual(await t.back(), closed);
    await keys.waitFor({ state: "detached" });
    await tracing.waitFor();
    assert.deepEqual(await t.back(), closed);
    await tracing.waitFor({ state: "detached" });
    // The first page over a project leads back to it.
    await command(t, "Examples");
    await page.getByRole("button", { name: "Open file" }).waitFor();
    assert.deepEqual(await t.back(), closed);
    await settled(page);
    assert.deepEqual(await t.back(), left);
    assert.ok(await page.getByRole("button", { name: "Undo", exact: true }).isEnabled());
    // One listener from the start to the end: nothing has to be told to the system in time.
    assert.equal(t.listeners.size, 1);
    await finish(t);
  },

  async "application on Android: the check of the emulator passes on this page and finds every fault"() {
    const APP = "io.github.example.app";
    /** Answers adb in the form of Android 15, for the page as it is, with one fault of the system or the page. */
    async function phone(fault = "") {
      // Half as fine as a phone, so that the pictures are small.
      const scale = 1.3125;
      const bar = 63;
      const upright = { width: 411, height: 860 };
      const t = await openApplication(upright, { userAgent: ANDROID, deviceScaleFactor: scale, hasTouch: true, isMobile: true });
      const { page } = t;
      const s = { front: false, record: 4096, night: false, calls: 0 };
      const names = { 66: "Enter", 61: "Tab", 22: "ArrowRight", 113: "Control", 55: ",", 54: "z", 53: "y" };
      const again = async () => {
        s.record++;
        await page.evaluate(() => localStorage.clear());
        await page.reload();
        await page.locator("header").first().waitFor();
      };
      const call = async (words) => {
        if (fault === "slow" && ++s.calls % 5 === 0) throw new Error("error: device offline");
        const [first, ...rest] = words[0] === "shell" ? words.slice(1) : words;
        const all = [first, ...rest].join(" ");
        if (all.startsWith("am start")) s.front = fault !== "never in front";
        else if (all === "dumpsys activity activities") {
          const resumed = s.front ? `${s.record.toString(16)} u0 ${APP}/.MainActivity` : "77 u0 com.android.launcher/.Home";
          return `  * Hist  #0: ActivityRecord{${s.record.toString(16)} u0 ${APP}/.MainActivity t9}\n  topResumedActivity=ActivityRecord{${resumed} t9}\n`;
        } else if (first === "pidof") return "4242\n";
        else if (all === "input keyevent 4") {
          const { left } = fault === "ignores Back" ? { left: true } : await t.back();
          if (left) s.front = false;
          if (left && fault === "ends with Back") await again();
        } else if (all.startsWith("input tap")) await page.touchscreen.tap(Number(rest[1]) / scale, (Number(rest[2]) - bar) / scale);
        else if (first === "input") {
          if (!(fault === "forgets Undo" && all === "input keycombination 113 54")) await page.keyboard.press(rest.slice(1).map((code) => names[code]).join("+"));
        } else if (all === "dumpsys input_method") return `  mShowRequested=false mInputShown=${fault === "two keyboards"}\n`;
        else if (all === "wm density") return "Physical density: 210\n";
        else if (all === "dumpsys window") return `  InsetsSource id=3 type=statusBars frame=[0,0][540,${bar}] visible=true\n  InsetsSource id=4 type=navigationBars frame=[0,${Math.floor(page.viewportSize().height * scale) + bar}][540,2000] visible=true\n`;
        else if (all === "dumpsys window windows") {
          const dark = fault === "symbols follow the system" ? s.night : t.looks.at(-1).dark;
          return `  Window #3 Window{1f u0 StatusBar}:\n      apr=LIGHT_STATUS_BARS\n  Window #7 Window{4f u0 ${APP}/${APP}.MainActivity}:\n    mAttrs={(0,0)(fillxfill) ty=BASE_APPLICATION\n${dark ? "" : "      apr=LIGHT_STATUS_BARS LIGHT_NAVIGATION_BARS\n"}      bhv=DEFAULT}\n`;
        } else if (all === "exec-out screencap") {
          const png = await page.screenshot();
          // The browser itself reads the picture.
          const [width, height, data] = await page.evaluate(async (bytes) => {
            const map = await createImageBitmap(await (await fetch(`data:image/png;base64,${bytes}`)).blob());
            const canvas = new OffscreenCanvas(map.width, map.height);
            const context = canvas.getContext("2d");
            context.drawImage(map, 0, 0);
            const { data } = context.getImageData(0, 0, map.width, map.height);
            let text = "";
            for (let i = 0; i < data.length; i += 32768) text += String.fromCharCode(...data.subarray(i, i + 32768));
            return [map.width, map.height, btoa(text)];
          }, png.toString("base64"));
          const head = Buffer.alloc(16 + 4 * width * bar, 128);
          head.writeUInt32LE(width, 0);
          head.writeUInt32LE(height + bar, 4);
          return Buffer.concat([head, Buffer.from(data, "base64")]);
        } else if (all.startsWith("cmd uimode night")) {
          s.night = rest.at(-1) === "yes";
          await page.emulateMedia({ colorScheme: s.night ? "dark" : "light" });
        } else if (all.startsWith("settings put system user_rotation")) {
          const turned = rest.at(-1) === "1";
          if (turned && fault === "starts again after turning") await again();
          await page.setViewportSize(turned ? { width: upright.height + 48, height: upright.width - 48 } : upright);
        }
        return "";
      };
      const said = [];
      try {
        await checkAndroid(APP, async (words) => Buffer.from(await call(words)), { say: (line) => said.push(line), limit: fault === "" || fault === "slow" ? 15_000 : 1500, step: 40, calm: 120 });
      } finally {
        await finish(t);
      }
      return said.filter((line) => line.startsWith("ok")).length;
    }
    assert.equal(await phone(), 10);
    const found = {
      "ignores Back": /Back with the keys for formulas left the application/,
      "ends with Back": /Back ended the application/,
      "forgets Undo": /Undo after the return/,
      "symbols follow the system": /symbols: light application on a dark system/,
      "starts again after turning": /started anew|a light page: the same after turning/,
      "never in front": /the application in front/,
      "two keyboards": /keyboard of the system is open/,
    };
    await Promise.all([phone("slow").then((n) => assert.equal(n, 10)), ...["ignores Back", "never in front"].map((f) => assert.rejects(phone(f), found[f], f))]);
    await Promise.all(["ends with Back", "forgets Undo", "two keyboards"].map((f) => assert.rejects(phone(f), found[f], f)));
    await Promise.all(["symbols follow the system", "starts again after turning"].map((f) => assert.rejects(phone(f), found[f], f)));
  },

  async "application: title bar, clock and symbols follow the page and not the system"() {
    for (const [size, scheme] of [["phone", "dark"], ["computer", "light"]]) {
      const t = await openApplication(size, { scheme, userAgent: size === "phone" ? ANDROID : undefined });
      const { page, press } = t;
      const last = () => t.looks.at(-1);
      const shown = () => page.evaluate(() => ({ panel: document.documentElement.style.getPropertyValue("--panel"), mode: document.documentElement.dataset.mode }));
      const agrees = async (mode, dark) => {
        const { panel, mode: page } = await shown();
        assert.deepEqual([page, last()], [dark ? "dark" : "light", { mode, dark, ground: panel }]);
      };
      await page.getByRole("banner").waitFor();
      await agrees("system", scheme === "dark");
      await command(t, "Settings");
      const dialog = page.getByRole("dialog", { name: "Settings" });
      for (const [name, mode] of [["Light", "light"], ["Dark", "dark"], ["Light", "light"]]) {
        await press(dialog.getByRole("radio", { name, exact: true }).first());
        await agrees(mode, mode === "dark");
        // Another mode of the system changes nothing now.
        await page.emulateMedia({ colorScheme: scheme === "dark" ? "light" : "dark" });
        await agrees(mode, mode === "dark");
        await page.emulateMedia({ colorScheme: scheme });
      }
      // After a new start the choice is told again.
      const before = t.looks.length;
      await page.reload();
      await until("the look after the start", () => t.looks.length > before);
      await agrees("light", false);
      await command(t, "Settings");
      await press(dialog.getByRole("radio", { name: "As the system" }));
      await agrees("system", scheme === "dark");
      await page.emulateMedia({ colorScheme: scheme === "dark" ? "light" : "dark" });
      await until("the new mode of the system", () => last().dark !== (scheme === "dark"));
      await agrees("system", scheme !== "dark");
      // Own colours need not be light in the light mode; the symbols stand on them.
      await page.emulateMedia({ colorScheme: "light" });
      await page.evaluate(() => {
        const own = "cartesian-palette 1\nname = Own\nbase = standard\n[light]\npanel = #202428\nink = #ffffff\n";
        localStorage.setItem("cartesian.settings", JSON.stringify({ mode: "light", palette: "own", own }));
      });
      const known = t.looks.length;
      await page.reload();
      await until("the look with own colours", () => t.looks.length > known);
      assert.deepEqual([(await shown()).mode, last()], ["light", { mode: "light", dark: true, ground: "#202428" }]);
      await finish(t);
    }
  },

  async "another project over work that is not saved: a message, and Undo restores everything"() {
    for (const size of ["computer", "phone"]) {
      const t = await open(size);
      const { page, press } = t;
      const title = () => page.getByRole("heading", { level: 1 }).innerText();
      const notice = page.getByTestId("notice");
      const text = await (async () => {
        await example(t, /A circle/);
        const file = await download(t, () => command(t, "Save project"));
        return file.bytes.toString("utf8").replace("title = Circle", "title = From a file");
      })();
      // Nothing is said while nothing is lost.
      await command(t, "New project");
      await page.keyboard.press("Escape");
      assert.equal(await notice.count(), 0);
      await command(t, "Examples");
      await example(t, /Rings/);
      assert.equal(await notice.count(), 0);

      const ways = {
        "New project": () => command(t, "New project"),
        "an example": async () => {
          await command(t, "Examples");
          await press(page.getByRole("button", { name: /Folium|crosses itself/ }));
        },
        "typing on the first page": async () => {
          await command(t, "Examples");
          await page.getByRole("textbox", { name: "Equation" }).fill("y = x");
        },
        "a file": async () => {
          const [chooser] = await Promise.all([page.waitForEvent("filechooser"), command(t, "Open file")]);
          await chooser.setFiles({ name: "other.cartesian", mimeType: "text/plain", buffer: Buffer.from(text) });
        },
        "a recent file": async () => {
          await press(page.getByRole("button", { name: /^Project / }));
          await press(page.getByRole("menuitem", { name: /^Circle/ }));
        },
      };
      for (const [way, go] of Object.entries(ways)) {
        await add(t, "y = a x");
        await page.getByRole("textbox", { name: "Value of a" }).fill("3");
        await page.getByRole("textbox", { name: "Value of a" }).press("Enter");
        await plot(page).press("+");
        const before = [await title(), await settled(page)];
        await go();
        await notice.getByText("The project \u201cRings\u201d was closed. It has changes that are not saved.").waitFor();
        if (way === "New project") {
          await picture(t, "20-closed");
          await accessible(t, "message about a closed project");
          // A later change does not alter where the button leads.
          const line = field(page, 1);
          await line.fill("y = 4");
          if (size === "phone") {
            const [message, keys] = [await notice.boundingBox(), await page.getByRole("group", { name: "Formula keys" }).boundingBox()];
            assert.ok(message.y + message.height <= keys.y, "the message leaves the keys free");
          }
        }
        await press(notice.getByRole("button", { name: "Undo" }));
        assert.deepEqual([await title(), await settled(page)], before, way);
        assert.equal(await page.getByRole("textbox", { name: "Value of a" }).inputValue(), "3.00");
        await press(page.locator("ul[aria-label=Equations]").getByRole("button", { name: "More for equation 2" }));
        await press(page.getByRole("menuitem", { name: /^Delete/ }));
        await press(notice.getByRole("button", { name: "Close the message" }));
      }
      await finish(t);
    }
  },

  async "Undo is still there when the application was ended in the background"() {
    const t = await open("phone");
    const { page, press } = t;
    await example(t, /A circle/);
    await add(t, "y = x");
    await settled(page);
    await page.getByRole("button", { name: "Hide curve 1" }).tap();
    await page.reload();
    await settled(page);
    const undo = page.getByRole("button", { name: "Undo", exact: true });
    await undo.tap();
    await page.getByRole("button", { name: "Hide curve 1" }).waitFor();
    while (await undo.isEnabled()) await undo.tap();
    assert.equal(await page.locator("ul[aria-label=Equations] > li").count(), 0);
    await press(page.getByRole("button", { name: "More", exact: true }));
    await press(page.getByRole("menuitem", { name: "Redo" }));
    assert.match(await settled(page), /Equation 1: \(x² \+ y² − 9\)² = 0/);
    // Also if the examples lie over the project, and a change was made just before.
    const curves = page.locator("ul[aria-label=Equations] > li");
    await add(t, "y = 2x");
    const all = await curves.count();
    await command(t, "Examples");
    await page.getByRole("button", { name: "Open file" }).waitFor();
    await page.reload();
    await settled(page);
    assert.equal(await curves.count(), all);
    await undo.tap();
    assert.equal(await curves.count(), all - 1);
    // Damaged steps are no obstacle.
    await page.evaluate(() => {
      const kept = JSON.parse(localStorage.getItem("cartesian.history"));
      kept.past = [{ title: 1 }];
      // The last event of a page that goes.
      document.addEventListener("visibilitychange", () => localStorage.setItem("cartesian.history", JSON.stringify(kept)));
    });
    await page.reload();
    await settled(page);
    assert.ok(await undo.isDisabled());
    await finish(t);
  },

  async "a message leaves the open line free, also on a phone on its side"() {
    for (const [width, height] of [[844, 390], [667, 375], [390, 844], [320, 568]]) {
      const t = await open({ width, height }, "light", { hasTouch: true, isMobile: true });
      const { page } = t;
      await page.getByRole("button", { name: /A circle/ }).tap();
      await settled(page);
      await page.getByRole("button", { name: "Hide curve 1" }).tap();
      await page.getByRole("button", { name: /^Project / }).tap();
      await page.getByRole("menuitem", { name: "New project" }).tap();
      const [message, line] = [await page.getByTestId("notice").boundingBox(), await field(page, 1).boundingBox()];
      const apart = message.x >= line.x + line.width || message.x + message.width <= line.x || message.y >= line.y + line.height || message.y + message.height <= line.y;
      assert.ok(apart, `${width} x ${height}: ${JSON.stringify([message, line])}`);
      assert.ok(message.x >= 0 && message.x + message.width <= width);
      if (pictures) await page.screenshot({ path: join(pictures, `24-message-${width}.png`) });
      await finish(t);
    }
  },

  async "a button has no tooltip while what it opens is open"() {
    for (const size of ["computer", "tablet", "phone"]) {
      const t = await open(size);
      const { page, press } = t;
      await example(t, /Two curves/);
      const buttons = page.locator("button[aria-expanded]");
      const count = await buttons.count();
      assert.ok(count >= 4, `${count} buttons`);
      for (let i = 0; i < count; i++) {
        const button = buttons.nth(i);
        const name = await button.evaluate((e) => e.ariaLabel ?? e.textContent);
        await press(button);
        assert.equal(await button.getAttribute("aria-expanded"), "true", name);
        assert.equal(await button.evaluate((e) => e.closest("[title]")?.title ?? null), null, name);
        await (t.touch ? page.keyboard.press("Escape") : press(button));
        if ((await button.getAttribute("aria-expanded")) === "true") await press(button);
        assert.equal(await button.getAttribute("aria-expanded"), "false", name);
      }
      await finish(t);
    }
  },

  async "the export window scrolls at one place"() {
    for (const [width, height] of [[1280, 760], [1097, 617], [1024, 768], [1920, 1080], [820, 1180], [900, 500], [390, 844], [360, 640], [844, 390]]) {
      const t = await open({ width, height });
      const { page } = t;
      await example(t, /Two curves/);
      await page.keyboard.press("Control+e");
      const dialog = page.getByRole("dialog", { name: "Export figure" });
      await dialog.getByRole("textbox", { name: "Caption" }).fill("A caption of many words. ".repeat(12));
      await page.waitForTimeout(80);
      const scrolling = await dialog.evaluate((d) =>
        [...d.querySelectorAll("*")].filter((e) => /auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight).map((e) => e.className || e.tagName),
      );
      assert.ok(scrolling.length <= 1, `${width} x ${height}: ${scrolling}`);
      // The whole caption is seen without a scrollbar of its own, and the last option can be reached.
      assert.ok(await dialog.getByRole("textbox", { name: "Caption" }).evaluate((e) => e.scrollHeight <= e.clientHeight));
      await dialog.getByLabel("Equations as LaTeX").check();
      if (width === 1280 && pictures) await page.screenshot({ path: join(pictures, "21-export-end.png") });
      await finish(t);
    }
  },

  async "the search for the whole curve can be stopped and never changes another project"() {
    // A search takes a few hundredths of a second, so its questions to the engine are held back.
    const prepare = (context) =>
      context.addInitScript(() => {
        const post = Worker.prototype.postMessage;
        const kept = [];
        window.hold = false;
        Worker.prototype.postMessage = function (...message) {
          if (window.hold) kept.push(() => post.apply(this, message));
          else post.apply(this, message);
        };
        window.release = () => {
          window.hold = false;
          for (const send of kept.splice(0)) send();
          return true;
        };
      });
    const t = await open("computer", "light", { prepare });
    const { page } = t;
    const status = page.locator(".status");
    const search = async () => {
      await plot(page).focus();
      await page.evaluate(() => (window.hold = true));
      await page.keyboard.press("f");
      await status.getByText("Searching for the whole curve").waitFor();
    };
    await page.keyboard.type("y = x");
    await field(page, 1).fill("(x - 100)^2 + y^2 = 4");
    await field(page, 1).press("Escape");
    const first = range(await settled(page));
    assert.ok(first[0] === -5 && first[1] === 5, String(first));

    await search();
    await status.getByRole("button", { name: "Stop" }).click();
    await status.getByText("Searching for the whole curve").waitFor({ state: "detached" });
    await page.evaluate(() => window.release());
    await page.waitForTimeout(500);
    assert.deepEqual(range(await settled(page)), first, "a search that was stopped");

    await search();
    await command(t, "New project");
    await page.evaluate(() => window.release());
    await page.keyboard.type("y = 2x");
    await settled(page);
    await page.waitForTimeout(500);
    assert.deepEqual(range(await settled(page)), first, "a search of the former project");

    // Without a hand on it, the same search does find the curve.
    await field(page, 1).fill("(x - 100)^2 + y^2 = 4");
    await field(page, 1).press("Escape");
    await settled(page);
    await plot(page).focus();
    await page.keyboard.press("f");
    await until("the whole curve", async () => range(await settled(page))[0] > 90);
    await finish(t);
  },

  async "everything stays inside the window at the scales of common laptops"() {
    // A window of 1280 by 890 at 150 percent, full HD at 125 and 175 percent, and smaller windows.
    for (const [width, height, scale] of [[1280, 890, 1.5], [1536, 864, 1.25], [1097, 617, 1.75], [1280, 720, 1.5], [960, 700, 2], [768, 1024, 2], [700, 500, 1.5], [360, 480, 3]]) {
      const t = await open({ width, height }, "dark", { scale });
      const { page } = t;
      await example(t, /Two curves/);
      assert.equal(await overflow(page), 0);
      const outside = await page.evaluate(() =>
        [...document.querySelectorAll("button, input, canvas")].filter((e) => e.checkVisibility() && !e.closest(".scroll")).flatMap((e) => {
          const { left, right, top, bottom } = e.getBoundingClientRect();
          return left < 0 || top < 0 || right > innerWidth || bottom > innerHeight + 0.5 ? [e.ariaLabel ?? e.textContent ?? e.tagName] : [];
        }),
      );
      assert.deepEqual(outside, [], `${width} x ${height}`);
      // A cell is not wider than about a pixel of the screen.
      const cell = await page.evaluate(() => document.querySelector("[role=application] canvas").width);
      if (width >= 1200) {
        // The line may have left it out for lack of room.
        const depth = Number(/depth (\d+)/.exec(await page.locator(".status").textContent())[1]);
        assert.ok(cell / 2 ** depth <= 1.1, `${cell} pixels, depth ${depth}`);
      }
      await finish(t);
    }
  },

  async "nothing is cut off beside and below the plot at any width of a window, with the longest texts"() {
    const t = await open({ width: 1280, height: 760 }, "light");
    const { page, context } = t;
    // Lines side by side, so that the plot has no room for the explanation of the tiles, and long numbers.
    await page.keyboard.type("sin(40 x) = 0");
    await page.keyboard.press("Escape");
    const project = await page.evaluate(() => new Promise((resolve) => setTimeout(() => resolve(localStorage.getItem("cartesian.project")), 600)));
    const far = project.replace(/^x = .*$/m, "x = -98765.4321 to -98764.1234").replace(/^y = .*$/m, "y = -87654.3219 to -87653.4321");
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.keyboard.press("Control+o")]);
    await chooser.setFiles({ name: "far.cartesian", mimeType: "text/plain", buffer: Buffer.from(far) });
    await until("the far view", async () => range(await settled(page))[0] < -90_000);
    await page.getByRole("button", { name: "Close the message" }).click();
    const devtools = await context.newCDPSession(page);
    /** Parts of the lines around the plot that do not lie completely inside, and what the status line shows. */
    const look = () =>
      page.evaluate(() => {
        const out = [];
        for (const line of document.querySelectorAll(".status, .strip, .tools")) {
          if (line.scrollWidth > line.clientWidth || line.scrollHeight > line.clientHeight) out.push(`${line.className} is too full`);
          const { left, right } = line.getBoundingClientRect();
          for (const e of line.querySelectorAll("*")) {
            const box = e.getBoundingClientRect();
            if (e.checkVisibility() && !e.closest(".hidden-text") && box.width > 0 && (box.left < left - 0.5 || box.right > right + 0.5)) out.push(`${line.className}: ${e.textContent.trim() || e.tagName}`);
          }
        }
        const shown = (part) => document.querySelector(`.status [data-part="${part}"]`)?.checkVisibility() ?? false;
        const device = [...document.querySelectorAll(".status, .strip")].some((e) => e.innerText.includes("This device") || e.querySelector('[aria-label="This device"]'));
        return { out, device, status: document.querySelector(".status") && ["numbers", "equation", "words", "key", "view"].map(shown) };
      });
    const seen = new Set();
    for (const scale of [1, 1.25, 1.5, 1.75]) {
      for (let width = 900; width <= 2000; width += scale === 1 ? 20 : 100) {
        await devtools.send("Emulation.setDeviceMetricsOverride", { width, height: 760, deviceScaleFactor: scale, mobile: false });
        await until(`the width ${width}`, () => page.evaluate((w) => innerWidth === w, width));
        await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        for (const moment of ["while plotting", "at rest"]) {
          if (moment === "at rest") await settled(page);
          const { out, device, status } = await look();
          assert.deepEqual(out, [], `${width} at ${scale}, ${moment}`);
          // On tablets the button Stop takes its place for a moment.
          if (status || moment === "at rest") assert.ok(device, `the device has no name at ${width}, ${moment}`);
          if (!status || moment !== "at rest") continue;
          // What is less important never stays while something more important has gone.
          seen.add(status.map(Number).join(""));
          assert.match(status.map(Number).join(""), /^0*1*$/, `${width} at ${scale}`);
        }
      }
    }
    assert.ok(seen.has("11111") && seen.size >= 3, `the line was full and shorter ones were seen: ${[...seen]}`);
    if (pictures) {
      await devtools.send("Emulation.setDeviceMetricsOverride", { width: 1280, height: 760, deviceScaleFactor: 1.5, mobile: false });
      await settled(page);
      await page.screenshot({ path: join(pictures, "19-status-line.png") });
    }
    await finish(t);
  },

  async "dragging on a slow phone: how many pictures are late"() {
    const t = await slowPhone();
    const box = await plot(t.page).boundingBox();
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    let [dx, dy] = [0, 0];
    await quietly(async () => {
      const { late, all } = await t.swipe(x, y, (i) => [(dx += 4 * Math.sin(i / 12)), (dy += 2 * Math.cos(i / 15))]);
      // Twice the usual value fails only if the work has grown.
      assert.ok(late < 0.35 * all, `${late} of ${all} late`);
    });
    await finish(t);
  },

  async "moving a slider on a slow phone: no picture holds up the screen, and the curve follows"() {
    const t = await slowPhone();
    const { page } = t;
    const slider = page.getByRole("slider", { name: "Parameter a" });
    await slider.scrollIntoViewIfNeeded();
    const box = await slider.boundingBox();
    const [x, y] = [box.x + box.width * 0.3, box.y + box.height / 2];
    // The first movement tells the page how fast the device is.
    await t.swipe(x, y, (i) => [30 * Math.sin(i / 25), 0], 40, false);
    await settled(page);
    await page.evaluate(() => {
      const canvas = document.querySelector("[role=application] canvas");
      window.pictures = 0;
      new MutationObserver((all) => (window.pictures += all.length)).observe(canvas, { attributes: true, attributeFilter: ["data-view"] });
    });
    await quietly(async () => {
      await page.evaluate(() => (window.pictures = 0));
      const { late, all, long } = await t.swipe(x, y, (i) => [60 * Math.sin(i / 25), 0], 250);
      const drawn = await page.evaluate(() => window.pictures);
      console.log(`    ${long} times the page worked longer than 16 ms on a picture; ${drawn} new curves`);
      assert.ok(late < 0.35 * all, `${late} of ${all} late`);
      // 75 percent before the pictures were made in parts.
      assert.ok(long < 0.35 * drawn, `${long} long ones among ${drawn}`);
      assert.ok(drawn > 0.08 * all, "the curve follows the slider");
    });
    await settled(page);
    assert.ok((await pixelsOf(page, "curve1")) > 300);
    await finish(t);
  },

  async "the keyboard of the system covers neither the open line nor the picture"() {
    // Android makes the window smaller; an iPhone only tells the page how much of it can be seen.
    for (const kind of ["smaller window", "covered window"]) {
      const prepare = (context) =>
        context.addInitScript(() => {
          const seen = Object.assign(new EventTarget(), { height: 0, scale: 1 });
          Object.defineProperty(window, "visualViewport", { value: seen });
          window.cover = (height) => {
            seen.height = innerHeight - height;
            seen.dispatchEvent(new Event("resize"));
          };
        });
      const t = await open("phone", "light", kind === "covered window" ? { prepare } : {});
      const { page, press } = t;
      const keyboard = async (height) => {
        if (kind === "covered window") await page.evaluate((h) => window.cover(h), height);
        else await page.setViewportSize({ ...sizes.phone, height: sizes.phone.height - height });
        await page.waitForTimeout(80);
      };
      const bottom = sizes.phone.height - 336;
      await example(t, /Two curves/);
      await add(t, "y = x");
      await press(page.getByRole("button", { name: "Edit equation 3: y = x" }));
      await press(page.getByRole("button", { name: "abc, letters" }));
      await keyboard(336);
      const line = await field(page, 3).boundingBox();
      const picture = await plot(page).boundingBox();
      assert.ok(await field(page, 3).evaluate((e) => e === document.activeElement), "the line is still open");
      assert.ok(line.y >= 48 && line.y + line.height <= bottom, `${kind}: the line from ${line.y} to ${line.y + line.height}, the keyboard at ${bottom}`);
      assert.ok(picture.height > 100 && picture.y + picture.height <= line.y, `${kind}: a picture of ${picture.height}`);
      if (pictures) await page.screenshot({ path: join(pictures, `22-keyboard-${kind.split(" ")[0]}.png`) });
      await page.keyboard.type(" + 1");
      assert.match(await settled(page), /Equation 3: y = x \+ 1/);
      await keyboard(0);
      await field(page, 3).press("Escape");
      await settled(page);
      assert.ok((await plot(page).boundingBox()).height > 250);
      await finish(t);
    }
  },

  async "turning the phone while something is open loses nothing"() {
    const upright = sizes.phone;
    const lying = { width: upright.height, height: upright.width };
    const t = await open("phone");
    const { page, press } = t;
    await example(t, /Two curves/);
    const inside = async (locator, size) => {
      const box = await locator.boundingBox();
      assert.ok(box.x >= 0 && box.y >= 0 && box.x + box.width <= size.width + 0.5 && box.y + box.height <= size.height + 0.5, JSON.stringify({ box, size }));
      assert.equal(await overflow(page), 0);
    };
    const turn = async (size) => {
      await page.setViewportSize(size);
      await page.waitForTimeout(80);
    };
    for (const name of ["Export figure", "Settings", "Help"]) {
      await command(t, name);
      const dialog = page.getByRole("dialog", { name });
      if (name === "Export figure") await dialog.getByRole("textbox", { name: "Caption" }).fill("My caption");
      for (const size of [lying, upright, lying, upright]) {
        await turn(size);
        await inside(dialog, size);
        await inside(dialog.getByRole("button", { name: "Close" }), size);
        for (const button of await dialog.locator("footer button").all()) await inside(button, size);
      }
      if (name === "Export figure") {
        await turn(lying);
        if (pictures) await page.screenshot({ path: join(pictures, "23-export-lying.png") });
        assert.equal(await dialog.getByRole("textbox", { name: "Caption" }).inputValue(), "My caption");
        await turn(upright);
      }
      await press(dialog.getByRole("button", { name: "Close" }));
    }
    // An open line with the keys for formulas, and a tool.
    await press(page.getByRole("button", { name: "Edit equation 1:" }));
    await page.keyboard.type("0*x + ");
    for (const size of [lying, upright]) {
      await turn(size);
      await inside(page.getByRole("group", { name: "Formula keys" }), size);
      await inside(field(page, 1), size);
      assert.match(await field(page, 1).inputValue(), /0\*x \+ $/);
    }
    if (pictures) await page.screenshot({ path: join(pictures, "24-keys-turned.png") });
    await finish(t);
  },

  async "very small and very wide windows show everything"() {
    for (const [width, height] of [[320, 480], [360, 480], [480, 320], [640, 360], [899, 400], [2560, 1080], [3440, 1440], [5120, 1440]]) {
      const t = await open({ width, height });
      const { page } = t;
      const look = async (where) => {
        assert.equal(await overflow(page), 0, `${where} at ${width} x ${height}`);
        const outside = await page.evaluate(() =>
          [...document.querySelectorAll("button, input, canvas, h1")].flatMap((e) => {
            // What lies in a part that scrolls can be reached.
            for (let up = e; up; up = up.parentElement) if (up.scrollHeight > up.clientHeight && /auto|scroll/.test(getComputedStyle(up).overflowY)) return [];
            const { left, right, top, bottom, width } = e.getBoundingClientRect();
            return e.checkVisibility() && width > 1 && (left < -0.5 || top < -0.5 || right > innerWidth + 0.5 || bottom > innerHeight + 0.5) ? [e.ariaLabel || e.textContent || e.tagName] : [];
          }),
        );
        assert.deepEqual(outside, [], `${where} at ${width} x ${height}`);
      };
      await look("the first page");
      await example(t, /Two curves/);
      await look("the graph");
      const box = await plot(page).boundingBox();
      assert.ok(box.height >= 140 && box.width >= 150, `a plot of ${box.width} x ${box.height} in ${width} x ${height}`);
      if (pictures && [320, 480, 899, 5120].includes(width)) await page.screenshot({ path: join(pictures, `25-window-${width}.png`) });
      for (const key of ["Control+e", "Control+,", "F1"]) {
        await page.keyboard.press(key);
        await page.getByRole("dialog").waitFor();
        await page.waitForTimeout(60);
        await look(key);
        await page.keyboard.press("Escape");
      }
      await finish(t);
    }
  },

  async "computer: wheel, drag, rectangle, trace, whole curve"() {
    const t = await open("computer");
    const { page } = t;
    await example(t, /A circle/);
    const { x, y, width, height } = await plot(page).boundingBox();
    const start = range(await settled(page));
    await page.mouse.move(x + width / 4, y + height / 2);
    await page.mouse.wheel(0, -400);
    await until("the wheel", async () => range(await settled(page))[1] !== start[1]);
    const closer = range(await settled(page));
    assert.ok(closer[1] - closer[0] < 0.7 * (start[1] - start[0]), "the wheel enlarges");
    await page.mouse.down();
    await page.mouse.move(x + width / 4 + 100, y + height / 2, { steps: 5 });
    await page.mouse.up();
    const dragged = range(await settled(page));
    assert.ok(dragged[0] < closer[0] && Math.abs(dragged[2] - closer[2]) < 0.02, "the plot follows the pointer");
    await page.getByRole("button", { name: "Whole curve" }).click();
    await until("the whole curve", async () => Math.abs(range(await settled(page))[0] + range(await settled(page))[1]) < 0.1);
    const whole = range(await settled(page));
    assert.ok(whole[2] < -3 && whole[2] > -4.2 && whole[3] > 3, String(whole));
    await page.getByRole("radio", { name: "Zoom to a rectangle" }).click();
    await page.mouse.move(x + width / 2, y + height / 2 - 100);
    await page.mouse.down();
    await page.mouse.move(x + width / 2 + 100, y + height / 2, { steps: 4 });
    await page.screenshot({ path: pictures ? join(pictures, "15-rectangle.png") : undefined });
    await page.mouse.up();
    await until("the rectangle", async () => range(await settled(page))[1] < whole[1] / 2);
    assert.equal(await page.getByRole("radio", { name: "Select", exact: true }).getAttribute("aria-checked"), "true");
    await page.getByRole("button", { name: "Undo" }).click();
    await until("the view before", async () => range(await settled(page))[1] === whole[1]);
    await page.getByRole("radio", { name: "Trace the selected curve" }).click();
    await page.mouse.move(x + width / 2 + 5, y + 30);
    const call = page.getByTestId("callout");
    await call.getByText("Undecided cell of equation 1").waitFor();
    const [y0, y1] = (await call.innerText()).match(/y\s+(\S+) to (\S+)/).slice(1).map(Number);
    assert.ok(y0 > 2.95 && y1 < 3.05 && y0 < y1, `${y0} ${y1}`);
    await finish(t);
  },

  async "keyboard only: from the first page to a changed curve and a saved figure"() {
    const t = await open("computer");
    const { page } = t;
    const key = (k) => page.keyboard.press(k);
    const focused = () => page.evaluate(() => document.activeElement.ariaLabel || document.activeElement.textContent.trim());
    const tabTo = async (name) => {
      for (let i = 0; i < 60; i++) {
        if (name.test(await focused())) return;
        await key("Tab");
      }
      throw new Error(`the focus never came to ${name}`);
    };
    await page.keyboard.type("y^2 = x^3 + a x + 1");
    await settled(page);
    await key("Enter");
    // The tiles belong to the new equation; one of them lies in the middle of the view.
    await page.keyboard.type("y = x + 2");
    await key("Escape");
    assert.match(await settled(page), /Equation 2: y = x \+ 2,/);
    await tabTo(/^Parameter a$/);
    for (let i = 0; i < 4; i++) await key("PageDown");
    const a = Number((await page.getByRole("textbox", { name: "Value of a" }).inputValue()).replace("\u2212", "-"));
    assert.equal(a, -1);
    await tabTo(/^Plot, x from/);
    const frame = await page.evaluate(() => {
      const { outlineWidth, outlineStyle } = getComputedStyle(document.activeElement);
      const box = document.activeElement.getBoundingClientRect();
      const around = document.activeElement.parentElement.getBoundingClientRect();
      return { outlineStyle, wide: Number.parseFloat(outlineWidth), room: Math.min(box.left - around.left, box.top - around.top, around.right - box.right, around.bottom - box.bottom) };
    });
    assert.ok(frame.outlineStyle === "solid" && frame.wide >= 2 && frame.room >= frame.wide, "the frame of the focus covers no part of the plot");
    const before = range(await settled(page));
    await key("ArrowRight");
    await until("the move", async () => range(await settled(page))[0] > before[0]);
    await key("0");
    await until("the first view", async () => range(await settled(page))[0] === before[0]);
    await key("Enter");
    await page.getByTestId("callout").waitFor();
    await key("Escape");
    // Tracing with the arrow keys.
    await key("t");
    await key("ArrowRight");
    const place = async () => (await page.getByTestId("callout").innerText()).match(/x\s+(\S+) to/)[1];
    const first = await place();
    await key("ArrowRight");
    await key("ArrowRight");
    await until("the next cell", async () => (await place()) !== first);
    await key("Escape");
    await key("Control+k");
    await page.keyboard.type("export");
    await key("Enter");
    await page.getByRole("dialog", { name: "Export figure" }).waitFor();
    await tabTo(/^Caption$/);
    const files = [];
    page.on("download", (d) => files.push(d));
    await tabTo(/^Save SVG$/);
    await key("Enter");
    await until("figure, caption and project", () => files.length === 3);
    await page.getByRole("dialog").waitFor({ state: "detached" });
    await key("Control+z");
    await key("Control+Shift+z");
    await key("F1");
    await page.getByRole("dialog", { name: "Help" }).waitFor();
    await key("Escape");
    await finish(t);
  },

  async "every marked cell is seen on the screen, whatever lies in the plot"() {
    // The table of cells is compared with the pixels of the canvas: axes, numbers, tiles, signs, the chosen
    // tile, the lines of the trace and the numbers of the curves may cover none.
    for (const [size, scale] of [["computer", 1], ["phone", 3]]) {
      const t = await open(size, "light", { scale });
      const { page, press } = t;
      await example(t, /Two curves/);
      await add(t, "y = 2x sin 3x");
      await add(t, "xy = 1");
      await settled(page);
      await (t.touch ? plot(page).tap({ position: { x: 14, y: 14 } }) : plot(page).click({ position: { x: 14, y: 14 } }));
      await command(t, "Export figure");
      const dialog = page.getByRole("dialog");
      await dialog.getByLabel("Save it as a text file").uncheck();
      await dialog.getByLabel("Project file, to repeat the figure").uncheck();
      await dialog.getByLabel("Undecided cells as CSV").check();
      const files = [];
      page.on("download", (d) => files.push(d));
      await press(dialog.getByRole("button", { name: "Save SVG" }));
      await until("the table", () => files.length === 2);
      const rows = readFileSync(await saved(files, "csv").path(), "utf8").split("\n").filter((l) => /^\d/.test(l)).map((l) => l.split(",").map(Number));
      assert.ok(rows.length > 10_000);
      const wrong = await page.evaluate((cells) => {
        const canvas = document.querySelector("[role=application] canvas");
        const view = JSON.parse(canvas.dataset.view);
        const { data } = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
        const colours = [1, 2, 3, 4].map((n) => {
          const hex = document.documentElement.style.getPropertyValue(`--curve${n}`);
          return [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16)).join();
        });
        // Which curves mark a pixel.
        const marks = new Map();
        for (const [n, x0, x1, y0, y1] of cells) {
          const px = Math.floor((((x0 + x1) / 2 - view.xMin) / (view.xMax - view.xMin)) * canvas.width);
          const py = Math.floor(((view.yMax - (y0 + y1) / 2) / (view.yMax - view.yMin)) * canvas.height);
          const p = py * canvas.width + px;
          marks.set(p, (marks.get(p) ?? new Set()).add(n));
        }
        let bad = 0;
        for (const [p, set] of marks) {
          const colour = [data[4 * p], data[4 * p + 1], data[4 * p + 2]].join();
          // Any curve may stand for another one that marks the same pixel, but nothing else.
          if (!colours.includes(colour)) bad++;
          else if (set.size === 1 && colours[[...set][0] - 1] !== colour) {
            // The pixel can also belong to a neighbouring cell of the other curve.
            const other = colours.indexOf(colour) + 1;
            const near = [-1, 0, 1].some((dy) => [-1, 0, 1].some((dx) => marks.get(p + dy * canvas.width + dx)?.has(other)));
            if (!near) bad++;
          }
        }
        return [bad, marks.size];
      }, rows);
      assert.equal(wrong[0], 0, `${wrong[0]} of ${wrong[1]} pixels at ${size}`);
      assert.ok(wrong[1] > 3000);
      await finish(t);
    }
  },

  async "a slow plot: former curves are dotted, it can be stopped, and other equations go on"() {
    const t = await open("computer");
    const { page } = t;
    const slow = `0*(${Array.from({ length: 99 }, (_, i) => `(x+${i})^y`).join("+")}) = 0`;
    await example(t, /A circle/);
    const curve = await pixelsOf(page, "curve1");
    await edit(t, 1, slow);
    const line = page.locator(".status");
    await line.getByText("Plotting").waitFor();
    assert.equal(await page.getByTestId("evidence").getByText("Enclosed").count(), 0);
    assert.match(await statement(page).innerText(), /Plotting[\s\S]*nothing is stated about it/);
    assert.equal(await page.getByTestId("cells").innerText(), "none");
    // Until the first quick picture, which is a result for the new equation.
    const former = page.getByText("Equation 1 before the last change");
    if (await former.isVisible()) assert.equal(await pixelsOf(page, "curve1"), 0, "the former curve is no result");
    if (pictures) await page.screenshot({ path: join(pictures, "16-plotting.png") });
    await field(page, 1).press("Escape");
    await add(t, "y = x");
    await until("the other equation", async () => (await pixelsOf(page, "curve2")) > 300);
    await line.getByRole("button", { name: "Stop" }).click();
    await page.getByTestId("evidence").getByText("Stopped").waitFor();
    assert.equal(await line.getByText("Plotting").count(), 0);
    await edit(t, 1, "(x^2 + y^2 - 9)^2 = 0");
    assert.match(await settled(page), /Equation 1: \(x²/);
    assert.ok(Math.abs((await pixelsOf(page, "curve1")) - curve) < 0.1 * curve);
    await finish(t);
  },

  async "an engine that could not be loaded is loaded again"() {
    const context = await browser.newContext({ viewport: sizes.computer });
    const page = await context.newPage();
    let requests = 0;
    await page.route("**/*.wasm", (route) => (++requests <= 3 ? route.fulfill({ status: 503 }) : route.continue()));
    await page.goto(address);
    await page.getByText("The engine could not be loaded").first().waitFor();
    await page.getByRole("button", { name: /A circle/ }).click();
    await until("a plot after the fault", async () => (await plot(page).getAttribute("data-ready")) === "true" && (await pixelsOf(page, "curve1")) > 300);
    await context.close();
  },

  async "the first page can be opened again, and the project is still there"() {
    const t = await open("computer");
    const { page } = t;
    const before = await example(t, /Rings/);
    await command(t, "Examples");
    await page.getByText("One equation, two ways to draw it").waitFor();
    assert.ok(await page.getByRole("button", { name: "Undo" }).isDisabled());
    await command(t, "Back to the project");
    assert.equal(await settled(page), before);
    await finish(t);
  },

  async "high contrast and dark colours as the system"() {
    const t = await open("computer", "dark", { contrast: "more" });
    const { page } = t;
    await example(t, /Two curves/);
    assert.equal(await page.evaluate(() => document.documentElement.style.getPropertyValue("--paper")), "#000000");
    await finish(t);
  },

  async "check of the device and licences"() {
    const t = await open("computer");
    const { page } = t;
    await page.getByRole("button", { name: "Settings" }).click();
    await page.getByRole("button", { name: "Device check" }).click();
    await page.getByRole("button", { name: "Start the check" }).click();
    const lines = page.getByTestId("check");
    await lines.getByText("median of 15").waitFor({ timeout: 60_000 });
    const text = await lines.innerText();
    assert.match(text, /^(\d+) of \1 plots equal/);
    console.log(text.replace(/^/gm, "    "));
    await page.getByRole("button", { name: "About and licences" }).click();
    for (const words of ["Apache License", "Source Sans 3 (OFL-1.1)", "STIX Two Math (OFL-1.1)", "SIL OPEN FONT LICENSE"]) {
      await until(words, async () => (await page.getByTestId("licences").textContent()).toLowerCase().includes(words.toLowerCase()));
    }
    await finish(t);
  },

  async "functions that do not exist are not shown"() {
    const t = await open("computer");
    const { page } = t;
    await example(t, /Two curves/);
    const text = await page.evaluate(() => document.body.innerText + [...document.querySelectorAll("[aria-label]")].map((e) => e.ariaLabel).join());
    for (const word of ["Import", "Explore", "Checks", "Find a formula", "Server", "Boyle", "Measure", "proved"]) {
      assert.ok(!text.includes(word) || (word === "proved" && /not proved/.test(text)), word);
    }
    await finish(t);
  },
};
async function finish(t) {
  const faults = [...t.faults];
  await t.context.close();
  assert.deepEqual(faults, []);
}

let failed = 0;
let done = 0;
async function run(name, step) {
  const sized = /, (light|dark): /.test(name);
  if (!only.split("|").some((part) => (part === "single" ? !sized : name.includes(part)))) return;
  const start = Date.now();
  try {
    await step();
    done++;
    console.log(`ok      ${name} (${Date.now() - start} ms)`);
  } catch (error) {
    failed++;
    console.log(`FAILED  ${name}\n${error.stack}`);
  }
}

for (const [name, step] of Object.entries(single)) await run(name, step);
for (const size of Object.keys(sizes)) {
  for (const scheme of ["light", "dark"]) {
    for (const [name, step] of Object.entries({ ...flows, ...(isPhone(size) ? phoneOnly : {}) })) {
      await run(`${size}, ${scheme}: ${name}`, async () => {
        const t = await open(size, scheme);
        try {
          await step(t);
        } catch (error) {
          if (pictures) await t.page.screenshot({ path: join(pictures, "FAILED.png") }).catch(() => {});
          await t.context.close();
          throw error;
        }
        await finish(t);
      });
    }
  }
}
console.log(`${done} passed, ${failed} failed`);
await browser.close();
await server.close();
await application?.close();
process.exit(failed > 0 ? 1 : 0);
