// Browser test of the Studio page, with and without its server.
//
//   node studio/tests/test_ui.cjs [--screenshots DIR] [--ctsn model.ctsn]
//
// Needs the npm package playwright and a Chromium build.  With --ctsn the sketch goes through the native
// decoder.  Untrained weights are enough: the test checks the data path and the labels, not the model.
"use strict";

const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

function loadPlaywright() {
  for (const id of ["playwright", path.join(path.dirname(process.execPath), "../lib/node_modules/playwright")]) {
    try {
      return require(id);
    } catch (err) {
      if (err.code !== "MODULE_NOT_FOUND") throw err;
    }
  }
  throw new Error("the npm package playwright is not installed");
}

const STUDIO = path.resolve(__dirname, "..");
const option = (name) => {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : null;
};
const shots = option("--screenshots");
const ctsn = option("--ctsn");

function startServer(extra) {
  const child = spawn("python3", [path.join(STUDIO, "server.py"), "--port", "0", ...extra], { stdio: ["ignore", "pipe", "inherit"] });
  return new Promise((resolve, reject) => {
    let text = "";
    child.on("exit", (code) => reject(new Error(`server exited with ${code}`)));
    child.stdout.on("data", (d) => {
      text += d;
      const m = /(http:\/\/127\.0\.0\.1:\d+)[\s\S]*infer_sketch/.exec(text);
      if (m) resolve({ url: m[1], child });
    });
  });
}

async function openPage(browser, url) {
  const page = await browser.newPage({ viewport: { width: 1500, height: 950 } });
  const problems = [];
  page.on("pageerror", (e) => problems.push(`page error: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && problems.push(`console: ${m.text()}`));
  await page.goto(url);
  return { page, problems };
}

const tab = (page, name) => page.click(`[data-tab="${name}"]`);
const text = (page, sel) => page.locator(sel).first().innerText();
const waitText = (page, sel, re) =>
  page.waitForFunction(([s, r]) => new RegExp(r).test(document.querySelector(s).innerText), [sel, re.source], { timeout: 60000 });
async function shot(page, name) {
  if (shots) {
    fs.mkdirSync(shots, { recursive: true });
    await page.screenshot({ path: path.join(shots, `${name}.png`), fullPage: true });
  }
}

async function drawStroke(page, points) {
  const box = await page.locator("#sketch-canvas").boundingBox();
  const at = ([x, y]) => [box.x + ((x + 4) / 8) * box.width, box.y + ((4 - y) / 8) * box.height];
  await page.mouse.move(...at(points[0]));
  await page.mouse.down();
  for (const p of points.slice(1)) await page.mouse.move(...at(p));
  await page.mouse.up();
}

const canvasIsPainted = (page, sel) =>
  page.evaluate((s) => {
    const c = document.querySelector(s);
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    const seen = new Set();
    for (let i = 0; i < d.length; i += 4 * 97) seen.add((d[i] << 16) | (d[i + 1] << 8) | d[i + 2]);
    return seen.size > 3;
  }, sel);

async function checkLabs(page) {
  const canvases = {
    interval: ["#interval-canvas"],
    grab: ["#grab-canvas"],
    pendulum: ["#pendulum-rig-canvas", "#pendulum-phase-canvas", "#pendulum-energy-canvas"],
    grchaos: ["#gr-blackhole-canvas", "#chaos-henon-canvas"],
    complex: ["#complex-canvas"],
    polytope4d: ["#poly4d-canvas", "#sketch-canvas"],
  };
  for (const [name, list] of Object.entries(canvases)) {
    await tab(page, name);
    assert.match(await text(page, `#panel-${name} .card-title`), /JavaScript preview/i, `${name} must be labelled`);
    for (const c of list) assert.ok(await canvasIsPainted(page, c), `${c} is blank`);
    await shot(page, `lab-${name}`);
  }
}

// Every control of every lab: move sliders to both ends, press buttons, change options.  Nothing may raise
// an error or leave NaN or undefined on screen.
async function exerciseControls(page) {
  for (const name of ["interval", "grab", "pendulum", "grchaos", "complex", "polytope4d"]) {
    await tab(page, name);
    const panel = page.locator(`#panel-${name}`);
    const check = async (what) => {
      const bad = /.{0,30}(NaN|undefined|\[object).{0,20}/.exec(await panel.innerText());
      assert.equal(bad, null, `${name}, after ${what}: ${bad && bad[0]}`);
    };
    for (const slider of await panel.locator('input[type="range"]').all()) {
      const id = await slider.getAttribute("id");
      const before = await slider.inputValue();
      for (const end of ["min", "max"]) {
        await slider.fill(String(Number(await slider.getAttribute(end)))); // "6.0" is refused
        await check(`${id} = ${end}`);
      }
      await slider.fill(before);
    }
    for (const button of await panel.locator("button:not([disabled])").all()) {
      const id = (await button.getAttribute("id")) || (await button.innerText()).split("\n")[0];
      if (/export|infer|clear/.test(id)) continue; // tested below
      await button.click();
      await check(id);
    }
    for (const box of await panel.locator('input[type="checkbox"]').all()) {
      await box.uncheck();
      await check("unchecking an option");
      await box.check();
    }
  }
}

// Names, contrast (WCAG 2.1 AA) and keyboard use.
async function checkAccessibility(page) {
  for (const name of ["interval", "grab", "pendulum", "grchaos", "complex", "polytope4d", "engines"]) {
    await tab(page, name);
    const found = await page.evaluate(() => {
      const visible = (e) => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== "hidden";
      const rgba = (s) => [...s.match(/[\d.]+/g).map(Number), 1].slice(0, 4);
      const over = (top, below) => below.map((v, i) => top[i] * top[3] + v * (1 - top[3]));
      const luminance = (c) =>
        c.map((v) => ((v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
      const background = (e) => {
        const layers = [];
        for (let n = e; n; n = n.parentElement) layers.push(rgba(getComputedStyle(n).backgroundColor));
        return layers.reverse().reduce((c, l) => over(l, c), [16, 27, 51]); // brightest colour of the page gradient
      };
      const problems = [];
      const named = (e) => e.getAttribute("aria-label") || (e.labels && [...e.labels].some((l) => l.innerText.trim())) || (e.tagName === "BUTTON" && e.innerText.trim());
      for (const e of document.querySelectorAll("button, input, select, textarea, canvas")) {
        if (visible(e) && !named(e)) problems.push(`no name: ${e.id || e.outerHTML.slice(0, 80)}`);
      }
      for (const id of [...document.querySelectorAll("[id]")].map((e) => e.id)) {
        if (document.querySelectorAll(`[id="${id}"]`).length > 1) problems.push(`repeated id: ${id}`);
      }
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const e = walker.currentNode.parentElement;
        if (!walker.currentNode.data.trim() || !visible(e) || e.disabled || e.closest("script, style")) continue;
        const back = background(e);
        const [a, b] = [over(rgba(getComputedStyle(e).color), back), back].map(luminance).sort((x, y) => y - x);
        if ((a + 0.05) / (b + 0.05) < 4.5) problems.push(`contrast ${((a + 0.05) / (b + 0.05)).toFixed(2)}: ${walker.currentNode.data.trim().slice(0, 40)}`);
      }
      return problems;
    });
    assert.deepEqual(found, [], name);
  }

  const active = () => page.evaluate(() => [document.activeElement.dataset.tab, document.querySelector(".lab-panel.active").id]);
  await tab(page, "engines");
  await page.keyboard.press("ArrowRight");
  assert.deepEqual(await active(), ["interval", "panel-interval"]);
  await page.keyboard.press("End");
  assert.deepEqual(await active(), ["engines", "panel-engines"]);
  await page.keyboard.press("3");
  assert.deepEqual(await active(), ["pendulum", "panel-pendulum"]);
  await page.keyboard.press("Control+2");
  assert.deepEqual(await active(), ["pendulum", "panel-pendulum"]);
  await page.keyboard.press("Home");
  assert.equal(await page.locator('.tab-btn[tabindex="0"]').count(), 1);
  await page.locator("#interval-canvas").focus();
  await page.keyboard.press("2"); // digits belong to the tab list only
  assert.equal((await active())[1], "panel-interval");
  const tiles = await text(page, "#metric-tiles-eval");
  for (let i = 0; i < 4; i++) await page.keyboard.press("+");
  assert.notEqual(await text(page, "#metric-tiles-eval"), tiles);
  await page.click("#interval-reset-view");
}

async function checkReducedMotion(browser, url) {
  const context = await browser.newContext({ reducedMotion: "reduce" });
  const page = await context.newPage();
  await page.goto(url);
  await tab(page, "pendulum");
  const before = await text(page, "#metric-pend-time");
  await page.waitForTimeout(400);
  assert.equal(await text(page, "#metric-pend-time"), before);
  assert.equal(await text(page, "#pend-play-pause"), "Resume");
  await page.click("#pend-play-pause");
  await page.waitForFunction((t) => document.querySelector("#metric-pend-time").innerText !== t, before);
  await context.close();
}

async function withServer(browser) {
  const { url, child } = await startServer([]);
  try {
    const { page, problems } = await openPage(browser, url);
    await waitText(page, "#engine-badge", /Server connected/);
    await checkLabs(page);
    await checkAccessibility(page);
    await exerciseControls(page);
    await checkReducedMotion(browser, url);
    await page.reload();
    await waitText(page, "#engine-badge", /Server connected/);

    // Lab 1: the inspector must not claim a certificate.
    await tab(page, "interval");
    assert.doesNotMatch(await text(page, "#panel-interval"), /certified/i);

    // Lab 2: the server evaluates the curve that is on screen, again after a slider moves.
    await tab(page, "grab");
    await waitText(page, "#grab-server-result", /range on/);
    assert.match(await text(page, "#grab-server-result"), /Rust \(Abscissa\)|Python fallback/);
    await page.locator("#grab-p1").fill("3");
    await waitText(page, "#grab-server-result", /3 \* sin/);
    const value = 3 * Math.sin(1);
    assert.ok((await text(page, "#grab-server-result")).includes(value.toPrecision(10).replace(/0+$/, "")));
    await shot(page, "server-grab");
    // Both curve families: the server must evaluate the same function as the page.
    await page.click('[data-family="parabola"]');
    await waitText(page, "#grab-server-result", /\^2/);
    const gap = /at x = 1\s+(\S+)/.exec(await text(page, "#grab-server-result"));
    assert.ok(gap && Number(gap[1]) < 1e-14, `JavaScript and server disagree: ${gap && gap[1]}`);

    // Lab 5: known numbers of zeros and poles.
    await tab(page, "complex");
    for (const [key, zeros, poles] of [["z3-minus-1", 3, 0], ["mobius", 1, 1], ["sin-z", 3, 0], ["z4-plus-1", 4, 0]]) {
      await page.click(`[data-complex="${key}"]`);
      const shown = [await text(page, "#metric-cx-zeros"), await text(page, "#metric-cx-poles")].map(Number);
      assert.deepEqual(shown, [zeros, poles], key);
    }

    // Lab 6: V - E + F is recomputed from the counts.
    await tab(page, "polytope4d");
    for (const w0 of ["0", "0.6", "-1.2"]) {
      await page.locator("#poly4d-w0").fill(w0);
      const [v, e, f, chi] = await Promise.all(["verts", "edges", "faces", "chi"].map(async (m) => Number(await text(page, `#metric-p4-${m}`))));
      assert.ok(v > 3 && e > 5 && f > 3);
      assert.equal(chi, v - e + f);
    }
    assert.match(await text(page, "#sketch-result"), /no neural network/);
    await page.click("#sketch-infer");
    await waitText(page, "#sketch-result", /status\s*fit/);
    assert.match(await text(page, "#sketch-result"), /Template least-squares fit/);
    await shot(page, "server-sketch-fit");
    await drawStroke(page, Array.from({ length: 40 }, (_, i) => [2 * Math.cos(i / 6.3), 2 * Math.sin(i / 6.3)]));
    // The result of the previous sketch must not stay on screen next to the new one.
    assert.doesNotMatch(await text(page, "#sketch-result"), /status/);
    await page.click("#sketch-infer");
    await waitText(page, "#sketch-result", /no fit/);
    await shot(page, "server-sketch-nofit");

    // The exported file holds the drawing; clearing removes it.
    const [download] = await Promise.all([page.waitForEvent("download"), page.click("#sketch-export-json")]);
    const exported = JSON.parse(fs.readFileSync(await download.path(), "utf8"));
    assert.equal(exported.points.length, 64);
    for (const [x, y] of exported.points) assert.ok(Math.abs(Math.hypot(x, y) - 2) < 0.1, `(${x}, ${y})`);
    assert.equal(Buffer.from(exported.raster_u8_b64, "base64").length, 64 * 64);
    await page.click("#sketch-clear");
    assert.match(await text(page, "#metric-sketch-pts"), /^0 pts/);

    // Engine panel.
    await tab(page, "engines");
    assert.match(await text(page, "#engine-table"), /template fit/);
    await page.click("#eval-run");
    await waitText(page, "#eval-result", /range on/);
    await page.fill("#eval-expr", "1/x");
    await page.fill("#eval-lo", "-1");
    await page.click("#eval-run");
    await waitText(page, "#eval-result", /-∞, \+∞/);
    await page.fill("#eval-expr", "foo(x)");
    await page.click("#eval-run");
    await waitText(page, "#eval-result", /unknown function/);
    await page.click("#cert-run");
    await waitText(page, "#cert-result", /accepted/);
    await page.fill("#cert-text", (await page.inputValue("#cert-text")).replace("OPT (var x)", "OPT (int 7)"));
    assert.doesNotMatch(await text(page, "#cert-result"), /accepted/); // a verdict must not outlive its text
    await page.click("#cert-run");
    await waitText(page, "#cert-result", /rejected/);
    await shot(page, "server-engines");

    // The one expected console message is the HTTP 400 for foo(x).
    assert.deepEqual(problems.filter((p) => !/status of 400/.test(p)), []);
    await page.close();
  } finally {
    child.removeAllListeners("exit");
    child.kill();
  }
}

async function withModel(browser) {
  const { url, child } = await startServer(["--ctsn", ctsn]);
  try {
    const { page, problems } = await openPage(browser, url);
    await tab(page, "polytope4d");
    await waitText(page, "#sketch-infer", /CartesiaNet/i);
    await page.click("#sketch-infer");
    await waitText(page, "#sketch-result", /SHA-256/);
    const out = await text(page, "#sketch-result");
    assert.match(out, /C\+\+ runtime/);
    assert.ok(out.includes(path.basename(ctsn)));
    await shot(page, "native-sketch");
    assert.deepEqual(problems, []);
  } finally {
    child.removeAllListeners("exit");
    child.kill();
  }
}

async function withoutServer(browser) {
  const { page, problems } = await openPage(browser, pathToFileURL(path.join(STUDIO, "index.html")).href);
  await waitText(page, "#engine-badge", /JavaScript preview only/);
  await checkLabs(page);
  assert.ok(await page.isDisabled("#sketch-infer"));
  await tab(page, "engines");
  assert.ok(await page.isDisabled("#eval-run"));
  assert.match(await text(page, "#engine-table"), /No server/);
  await shot(page, "offline-engines");
  assert.deepEqual(problems, []);
}

(async () => {
  const browser = await loadPlaywright().chromium.launch();
  try {
    await withServer(browser);
    if (ctsn) await withModel(browser);
    await withoutServer(browser);
  } finally {
    await browser.close();
  }
  console.log(`[studio-ui] OK: with server, ${ctsn ? "with native model, " : ""}and as a static page`);
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
