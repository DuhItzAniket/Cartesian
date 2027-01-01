// What the browser tests share: the web version on a server, a browser, and ways to use the page as people do.
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, selectors } from "playwright";
import { build, preview } from "vite";
import { WasmModule } from "../src/engine/wasm-module.ts";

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
  // The browser takes up windows for files only while somebody listens. A key right after the start would come before that.
  page.on("filechooser", () => {});
  // For the application this process plays the engine as well, which holds up the first page on a busy machine.
  await page.goto(from, { timeout: 40_000 });
  await page.waitForLoadState("load");
  const press = (locator) => (touch ? locator.tap() : locator.click());
  return { page, context, faults, name, scheme, press, touch };
}

export const ANDROID = "Mozilla/5.0 (Linux; Android 15; moto g35 5G; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/159.0.0.0 Mobile Safari/537.36";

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
export async function openApplication(size = "computer", { scheme = "light", ...options } = {}) {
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
      return Buffer.concat([head, version, answer]).toString("base64");
    },
    cancel() {},
    progress: () => 0.5,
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
          async invoke(name, args) {
            const answer = await window.command(name, JSON.parse(JSON.stringify(args ?? {}, (_, v) => (v instanceof Uint8Array ? [...v] : v))));
            // As text, because a surface has millions of bytes.
            return name === "compute" ? Uint8Array.from(atob(answer), (c) => c.charCodeAt(0)).buffer : answer;
          },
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
  [...label.replaceAll("\u2212", "-").matchAll(/[xy] (?:from (\S+) to ([^,. ]+(?:\.\d+)?)|\u2208 \[(\S+), (\S+?)\])/g)].flatMap((m) => [Number(m[1] ?? m[3]), Number(m[2] ?? m[4])]);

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

/** Opens an example: from the list of an empty project, which has four of each picture, or else from the dialog with all. */
export async function example(t, name) {
  const dialog = t.page.getByRole("dialog", { name: "Examples" });
  const open = (await dialog.count()) > 0;
  if (!open && (await t.page.getByRole("button", { name }).count()) === 0) await command(t, "Examples");
  await t.press(((await dialog.count()) > 0 ? dialog : t.page).getByRole("button", { name }));
  return settled(t.page);
}
/** The caption of a figure, which is folded at first. */
export async function caption(t, dialog) {
  const text = dialog.getByRole("textbox", { name: "Caption" });
  if ((await text.count()) === 0) await t.press(dialog.locator("summary", { hasText: "Caption" }));
  return text;
}
export const field = (page, n) => page.getByRole("textbox", { name: `Equation ${n}`, exact: true });
export async function edit(t, n, text) {
  if ((await field(t.page, n).count()) === 0) await t.press(t.page.getByRole("button", { name: new RegExp(`^Edit equation ${n}:`) }));
  await field(t.page, n).fill(text);
}
export async function add(t, text) {
  // An empty list has its line open.
  const line = t.page.getByRole("button", { name: "Type an equation" });
  if (await line.count()) await t.press(line);
  const n = (await t.page.locator("ul[aria-label=Equations] > li").count());
  await field(t.page, n).fill(text);
  await field(t.page, n).press("Escape");
}
/** A command of the page: a button of the bar or a tool where it has one, and an entry of the menu More elsewhere. */
export async function command(t, name) {
  if (!/project|file|Examples/i.test(name)) {
    const button = t.page.getByRole("banner").or(t.page.getByRole("group", { name: "Tools" })).getByRole("button", { name, exact: true });
    if (await button.count()) return t.press(button);
    await t.press(t.page.getByRole("button", { name: "More", exact: true }));
    // The keys of the command stand behind its name on computers.
    await t.press(t.page.locator("[role^=menuitem]").filter({ has: t.page.getByText(name, { exact: true }) }));
  } else {
    await t.press(t.page.getByRole("button", { name: /^Project / }));
    await t.press(t.page.getByRole("menuitem", { name: new RegExp(`^${name}`) }).first());
  }
}
export async function download(t, action) {
  const [file] = await Promise.all([t.page.waitForEvent("download"), action()]);
  return { name: file.suggestedFilename(), bytes: readFileSync(await file.path()) };
}
/** One of several saved files. The browser may report them in another order than they were saved in. */
export const saved = (files, ending) => files.find((f) => f.suggestedFilename().endsWith(`.${ending}`));
/**
 * The details of the chosen entry: opened beside the picture on computers and tablets, where they stay, and over the page
 * elsewhere.
 */
export async function openDetails(t) {
  const inspector = t.page.getByRole("complementary", { name: "Inspector" });
  if (await inspector.count()) return inspector;
  // On the narrowest phones the line has no room for the button beside Play, and the menu More has it.
  const button = t.page.getByRole("button", { name: "Details", exact: true });
  if (await button.count()) await t.press(button);
  else await command(t, "Details");
  const dialog = t.page.getByRole("dialog");
  await inspector.or(dialog).waitFor();
  return (await inspector.count()) ? inspector : dialog;
}
/** The whole sentences in the details. */
export const statement = (page) => page.getByTestId("statement");
/** The line below the picture, and what stands in it, without what is only read out. */
export const line = (page) => page.getByTestId("line");
/** The sign in the row of an entry; its name has the word and the limits. */
export const sign = (page, n) => page.locator("ul[aria-label=Equations] > li").nth(n - 1).getByTestId("evidence").getByRole("img");
/** The values of a tile or a traced cell: a box in the plot of a computer, the line elsewhere. */
export const readout = (t) => (t.name === "computer" ? t.page.getByTestId("callout") : line(t.page).locator(".claim"));

/** Closes the page of a test and fails if something happened that must not. */
export async function finish(t) {
  const faults = [...t.faults];
  await t.context.close();
  assert.deepEqual(faults, []);
}

export async function closeAll() {
  await browser.close();
  await server.close();
  await application?.close();
}
