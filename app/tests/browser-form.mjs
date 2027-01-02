// Tests of the rules that every screen keeps, whatever it shows: few words, one word of evidence, nothing cut off,
// nothing over the curve, a picture that keeps its size, and everything within reach of the keyboard.
import assert from "node:assert/strict";
import {
  accessible, add, caption, command, edit, example, field, finish, isPhone, line, open, openDetails, overflow, picture, plot, readout, settled, sign, sizes, until,
} from "./browser-tools.mjs";

/**
 * Words that are seen and not only read out: two letters or more outside formulas, units and the name of the project.
 * `but` leaves out parts of the page that have no limit, such as the table of the keys.
 */
export const visibleWords = (page, root = "body", but = "none") =>
  page.evaluate(([root, but]) => {
    const words = [];
    const walk = document.createTreeWalker(document.querySelector(root), NodeFilter.SHOW_TEXT);
    for (let n; (n = walk.nextNode()); ) {
      const e = n.parentElement;
      if (e.closest(`math, svg, style, script, .hidden-text, .title, option:not(:checked), ${but}`) || !n.nodeValue.trim() || !e.checkVisibility()) continue;
      words.push(...n.nodeValue.split(/\s+/).map((w) => w.replace(/[^\p{L}]/gu, "")).filter((w) => w.length > 1 && !["px", "mm", "pt", "ppi", "MB", "ms"].includes(w)));
    }
    return words;
  }, [root, but]);

/** Texts and formulas of which a part lies outside the window or outside a part of the page that does not scroll. */
export const cutTexts = (page, root = "body") =>
  page.evaluate((root) => {
    const out = [];
    const seen = (rects, from, name) => {
      let [x, y] = [false, false];
      for (let up = from; up; up = up.parentElement) {
        const { overflowX, overflowY, position } = getComputedStyle(up);
        const box = up.getBoundingClientRect();
        for (const r of rects) {
          if (!x && /hidden|clip/.test(overflowX) && (r.left < box.left - 1 || r.right > box.right + 1)) return out.push(`${name} in ${up.className || up.tagName}`);
          if (!y && /hidden|clip/.test(overflowY) && (r.top < box.top - 1 || r.bottom > box.bottom + 1)) return out.push(`${name} in ${up.className || up.tagName}`);
        }
        // What scrolls can be reached.
        x ||= /auto|scroll/.test(overflowX) && up.scrollWidth > up.clientWidth;
        y ||= /auto|scroll/.test(overflowY) && up.scrollHeight > up.clientHeight;
        if (position === "fixed") break;
      }
      if (rects.some((r) => (!x && (r.left < -1 || r.right > innerWidth + 1)) || (!y && (r.top < -1 || r.bottom > innerHeight + 1)))) out.push(`${name} outside the window`);
    };
    const top = document.querySelector(root);
    const walk = document.createTreeWalker(top, NodeFilter.SHOW_TEXT);
    for (let n; (n = walk.nextNode()); ) {
      const e = n.parentElement;
      // The name of the project ends in dots, formulas are looked at below, and some words are only read out.
      if (getComputedStyle(e).clipPath === "inset(50%)" || !n.nodeValue.trim() || e.closest("math, svg, style, script, option, .hidden-text, .title, .table") || !e.checkVisibility()) continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      // The rectangle of a line of text is higher than its letters.
      const letters = ({ left, right, top, bottom, height }) => ({ left, right, top: top + 0.12 * height, bottom: bottom - 0.12 * height });
      seen([...range.getClientRects()].filter((r) => r.width > 0).map(letters), e, n.nodeValue.trim());
    }
    for (const e of top.querySelectorAll("math")) {
      if (!e.checkVisibility() || e.closest(".cut, .goes-on")) continue;
      seen([e.getBoundingClientRect()], e.parentElement, e.textContent);
      // Its box ends with the line, whatever is in it. What does not fit shows in the line.
      for (let up = e.parentElement; up && up !== top; up = up.parentElement) {
        const { overflowX } = getComputedStyle(up);
        if (overflowX === "visible") continue;
        if (/hidden|clip/.test(overflowX) && up.scrollWidth > up.clientWidth) out.push(`${e.textContent} is wider than ${up.className || up.tagName} and does not fade out`);
        break;
      }
    }
    return out;
  }, root);

/** What lies over the picture: every visible element outside it that meets its rectangle, apart from the box of a tile or a cell. */
const overPicture = (page, but = "none") =>
  page.evaluate((but) => {
    const plot = document.querySelector("[role=application]");
    const area = plot.getBoundingClientRect();
    const meets = (b) => b.width > 1 && b.height > 1 && b.left < area.right - 1 && b.right > area.left + 1 && b.top < area.bottom - 1 && b.bottom > area.top + 1;
    return [...document.querySelectorAll(".app *")]
      .filter((e) => !plot.contains(e) && !e.contains(plot) && !e.closest(`.hidden-text, [data-test=callout], ${but}`) && e.checkVisibility({ visibilityProperty: true }) && meets(e.getBoundingClientRect()))
      .map((e) => e.ariaLabel ?? e.getAttribute("class") ?? e.tagName);
  }, but);

/** Every text of the page outside details and help that is one of the three words. */
const evidenceWords = (page) =>
  page.evaluate(() => {
    const out = [];
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n; (n = walk.nextNode()); ) if (/^\s*(Enclosed|Measured|Preview)\s*$/.test(n.nodeValue) && !n.parentElement.closest(".hidden-text, .inspector, dialog") && n.parentElement.checkVisibility()) out.push(n.nodeValue.trim());
    return out;
  });

const closeMessage = async (t) => {
  const close = t.page.getByRole("button", { name: "Close the message" });
  if (await close.count()) await t.press(close);
};
const open2 = async (t, name) => {
  await example(t, name);
  await closeMessage(t);
  await settled(t.page);
};
/** The menu of a row, and one of its entries. */
const ofEquation = async (t, n, name) => {
  await t.press(t.page.getByRole("button", { name: `More for equation ${n}` }));
  if (name) await t.press(t.page.getByRole("menuitem", { name, exact: true }));
};
const dialogOf = (t, name) => t.page.getByRole("dialog", { name });
const large = { store: { settings: JSON.stringify({ textSize: 2 }) } };

/** Every screen, and how to get there from an empty project. */
export const screens = {
  "empty plane": async (t) => void (await settled(t.page)),
  "empty space": async (t) => {
    await t.press(t.page.getByRole("radio", { name: "Space", exact: true }));
    await until("the pictures", async () => (await t.page.locator(".examples canvas").count()) === 3);
  },
  examples: async (t) => {
    await command(t, "Examples");
    await until("the pictures", async () => (await dialogOf(t, "Examples").locator("canvas").count()) === 15);
  },
  "two curves": async (t) => open2(t, /Two curves/),
  "a shorter form": async (t) => {
    await add(t, "y = sqrt(x) - sqrt(x) + 1/(x+1) - 1/(x+1)");
    await add(t, "y = x(x+3) - 3x");
    await settled(t.page);
    await ofEquation(t, 1, "Simplify");
    await t.page.getByTestId("result").waitFor();
  },
  "the steps of a shorter form": async (t) => {
    await add(t, "x^2 + 2x = 2x + 9 - y^2");
    await settled(t.page);
    await ofEquation(t, 1, "Simplify");
    await t.press(t.page.getByTestId("algebra").getByRole("button", { name: /steps$/ }));
    await t.page.getByRole("button", { name: "Certificate" }).waitFor();
  },
  "a derivative": async (t) => {
    await add(t, "y = tan(x)/4 + log_2 x");
    await settled(t.page);
    await ofEquation(t, 1, "Derivative");
    await t.press(t.page.getByTestId("algebra").getByRole("button", { name: /Measured/ }));
    await settled(t.page);
  },
  "a surface": async (t) => open2(t, /A surface that you turn/),
  "the menu of a surface": async (t) => {
    await open2(t, /A surface that you turn/);
    await ofEquation(t, 1);
  },
  "a section": async (t) => open2(t, /Cut open/),
  "a shape": async (t) => open2(t, /Its projection/),
  "empty system": async (t) => {
    await t.press(t.page.getByRole("radio", { name: "Simulate", exact: true }));
    await until("the pictures", async () => (await t.page.locator(".examples canvas").count()) === 4);
  },
  "a run": async (t) => open2(t, /^Orbit\./),
  "a run with directions": async (t) => open2(t, /^Pendulum\./),
  "a run over the time": async (t) => {
    await open2(t, /^Orbit\./);
    await t.press(t.page.getByRole("button", { name: /^Axis to the right/ }));
    await t.press(t.page.getByRole("menuitemcheckbox", { name: "t", exact: true }));
    for (const name of ["E", "x\u2032"]) {
      await t.press(t.page.getByRole("button", { name: /^Upright axis/ }));
      await t.press(t.page.getByRole("menuitemcheckbox", { name, exact: true }));
    }
    await settled(t.page);
  },
  "a system that cannot be read": async (t) => {
    await open2(t, /^Orbit\./);
    await t.press(t.page.getByRole("button", { name: /^Edit formula 3/ }));
    await t.page.getByRole("textbox", { name: "Formula 3" }).fill("r = sqrt(x^2 + y^2");
    await t.page.getByRole("alert").waitFor();
    await settled(t.page);
  },
  "details of a run": async (t) => {
    await open2(t, /^Orbit\./);
    await openDetails(t);
  },
  "export of a run": async (t) => {
    await open2(t, /^Pendulum\./);
    await command(t, "Export figure");
    await t.page.getByTestId("figure-size").waitFor();
  },
  "empty data": async (t) => {
    await t.press(t.page.getByRole("radio", { name: "Data", exact: true }));
    await until("the picture", async () => (await t.page.locator(".examples canvas").count()) === 1);
  },
  points: async (t) => open2(t, /^Boyle 1662\./),
  "a law": async (t) => {
    await screens.points(t);
    await t.press(t.page.getByRole("button", { name: "Find law", exact: true }));
    await until("the laws", async () => (await t.page.getByRole("list", { name: "Laws" }).count()) === 1, 60_000);
    await settled(t.page);
  },
  "all laws": async (t) => {
    await screens["a law"](t);
    await t.press(t.page.getByRole("button", { name: /^\d+ more$/ }));
  },
  "a table": async (t) => {
    await screens.points(t);
    await t.press(t.page.getByRole("button", { name: "25 points" }));
    await t.press(t.page.getByRole("button", { name: "Add uncertainties \u03c3" }));
  },
  "details of a law": async (t) => {
    await screens["a law"](t);
    await openDetails(t);
  },
  "export of a law": async (t) => {
    await screens["a law"](t);
    await command(t, "Export figure");
    await t.page.getByTestId("figure-size").waitFor();
  },
  "points in the plane": async (t) => {
    await screens["a law"](t);
    await t.press(t.page.getByRole("button", { name: "Draw the law in the plane" }).first());
    await settled(t.page);
  },
  help: async (t) => {
    await command(t, "Help");
    await t.press(t.page.locator("summary", { hasText: "Enclosed and sampled" }));
    await t.page.getByText("1,050,625 points tested").waitFor();
  },
  settings: async (t) => command(t, "Settings"),
  "own colours": async (t) => {
    await command(t, "Settings");
    await dialogOf(t, "Settings").getByRole("radio", { name: /Own colours/ }).check();
    const curve = dialogOf(t, "Settings").getByRole("textbox", { name: "Curve 1, value" });
    await curve.fill("#dddddd");
    await curve.press("Enter");
    await t.page.getByTestId("contrast").getByText(/It needs 3\./).waitFor();
  },
  "check of the device": async (t) => {
    await command(t, "Settings");
    await t.press(t.page.getByRole("button", { name: "Device check" }));
  },
  "export of a figure": async (t) => {
    await open2(t, /Two curves/);
    await command(t, "Export figure");
    await dialogOf(t, "Export figure").getByLabel("Undecided cells as CSV").check();
    await caption(t, dialogOf(t, "Export figure"));
  },
  "export of a surface": async (t) => {
    await open2(t, /Cut open/);
    await command(t, "Export figure");
    await t.press(t.page.getByRole("radio", { name: "Other" }));
  },
  "export of a mesh": async (t) => {
    await open2(t, /Cut open/);
    await command(t, "Export figure");
    await t.press(t.page.getByRole("radio", { name: "3D shape" }));
  },
  "export of a table": async (t) => {
    await open2(t, /Cut open/);
    await command(t, "Export figure");
    await t.press(t.page.getByRole("dialog").getByRole("radio", { name: "Data", exact: true }));
    await until("the first lines", async () => /^surface,line,x,y,z$/m.test(await t.page.getByLabel("First lines of the table").textContent()));
  },
};

export const formSingle = {
  async "few words at rest: names and limits, and nothing that explains a control"() {
    for (const size of Object.keys(sizes)) {
      const t = await open(size);
      const { page } = t;
      const count = async (most, needed, root, but) => {
        const words = await visibleWords(page, root, but);
        assert.ok(words.length <= most, `${words.length} words at ${size}: ${words.join(" ")}`);
        for (const word of needed) assert.ok(words.includes(word), `${word} at ${size}`);
      };
      await settled(page);
      await count(12, ["Plane", "Space", "Circle", "Elliptic"]);
      await screens["empty space"](t);
      await count(12, ["Summits", "Holes", "cube"]);
      await screens.examples(t);
      // The names of four pictures and of fifteen examples.
      await count(24, ["Examples", "Undecided", "Pendulum", "Boyle"], "dialog");
      await page.keyboard.press("Escape");
      await t.press(page.getByRole("radio", { name: "Plane", exact: true }));
      await open2(t, /Two curves/);
      await count(10, ["Plane", "Space", "Enclosed", "empty"]);
      await edit(t, 2, "(x^2 + y^2 - 9^2 = 0");
      await page.getByRole("alert").getByText("The bracket at the start is not closed.").waitFor();
      await count(24, ["result", "bracket"]);
      await field(page, 2).press("Escape");
      for (const [name, most, needed] of [[/Cut open/, 14, ["Enclosed", "section", "surface", "Measured"]], [/Its projection/, 24, ["Measured", "shape", "slice", "corners"]]]) {
        await command(t, "Examples");
        await open2(t, name);
        await count(most, needed);
      }
      // Runs and data keep within the limits of their drawings. On phones the limit of a run is in the box of its word.
      await screens["a run"](t);
      await count(12, ["Simulate", "Measured"]);
      await screens["a law"](t);
      await count(14, ["Data", "points", "Measured", "rms", "unknown"]);
      await command(t, "New project");
      if (isPhone(size)) await field(page, 1).press("Escape");
      await screens["empty system"](t);
      await count(12, ["Pendulum", "Orbit", "Lorenz", "Prey"]);
      await screens["empty data"](t);
      await count(12, ["Open", "data", "Boyle"]);
      await command(t, "Examples");
      await open2(t, /Its projection/);
      // The dialogs. In the help the tables of the keys and the notation do not count, and nothing of it is folded open.
      await command(t, "Help");
      await count(250, ["Enclosed", "Measured", "Preview", "Undecided", "sampled"], "dialog", ".keys, .notations");
      await page.keyboard.press("Escape");
      await command(t, "Settings");
      await count(30, ["Appearance", "Mode", "Palette"], "dialog");
      await page.keyboard.press("Escape");
      await command(t, "Export figure");
      await count(30, ["Format", "Font", "embedded"].slice(0, 2), "dialog");
      await page.keyboard.press("Escape");
      await command(t, "Examples");
      await open2(t, /Two curves/);
      await command(t, "Export figure");
      await count(30, ["Format", "Font", "embedded", "Undecided"], "dialog");
      await finish(t);
    }
  },

  async "one visible word of evidence on every screen, and that of the surface beside a section"() {
    for (const size of Object.keys(sizes)) {
      const t = await open(size);
      const { page } = t;
      await settled(page);
      assert.deepEqual(await evidenceWords(page), [], "nothing is stated about nothing");
      for (const [name, word, rest] of [
        [/Two curves/, "Enclosed", /% empty/], [/A surface that you turn/, "Measured", /max/], [/Cut open/, "Enclosed", /section, surface Measured/], [/Its projection/, "Measured", /shape;/], [/^Orbit\./, "Measured", isPhone(size) ? /./ : /max \u0394/],
      ]) {
        await open2(t, name);
        assert.deepEqual(await evidenceWords(page), [word], `${name} at ${size}`);
        assert.equal(await line(page).locator(".word").count(), 1);
        assert.match((await line(page).innerText()).replace(/\s+/g, " "), rest);
      }
      await finish(t);
    }
  },

  async "nothing lies over the curve but the two tools of a phone, also with a tile, a trace, an error and a message"() {
    for (const size of Object.keys(sizes)) {
      const t = await open(size);
      const { page, press } = t;
      const look = async (where) => {
        assert.deepEqual(await overPicture(page, isPhone(size) ? ".floating" : undefined), [], `${where} at ${size}`);
        if (!isPhone(size)) return;
        assert.equal(await page.locator(".floating button").count(), 2);
        // And the picture does not lie over them, also while it has the focus.
        const reached = await page.locator(".floating button").evaluateAll((all) => all.map((e) => {
          const { x, y, width, height } = e.getBoundingClientRect();
          return e.contains(document.elementFromPoint(x + width / 2, y + height / 2));
        }));
        assert.deepEqual(reached, [true, true], `${where} at ${size}`);
      };
      await look("the empty instrument");
      await open2(t, /Two curves/);
      await look("two curves");
      const box = await plot(page).boundingBox();
      const tile = { position: { x: 14, y: box.height - 40 } };
      await (t.touch ? plot(page).tap(tile) : plot(page).click(tile));
      await readout(t).waitFor();
      await look("a tile");
      await page.keyboard.press("Escape");
      await command(t, "Trace a curve");
      const near = { position: { x: box.width * 0.6, y: box.height * 0.4 } };
      await (t.touch ? plot(page).tap(near) : plot(page).hover(near));
      await readout(t).getByText("Undecided", { exact: true }).waitFor();
      await look("a traced cell");
      // On computers the box of the cell is a part of the picture; it has found a place without a curve, or the line has it.
      if (!t.touch) {
        const free = await page.evaluate(() => {
          const canvas = document.querySelector("[role=application] canvas");
          const [box, all] = [document.querySelector("[data-test=callout]")?.getBoundingClientRect(), canvas.getBoundingClientRect()];
          if (!box) return true;
          const ratio = canvas.width / all.width;
          const colours = [1, 2].map((n) => document.documentElement.style.getPropertyValue(`--curve${n}`)).map((hex) => [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16)).join());
          const { data } = canvas.getContext("2d").getImageData((box.left - all.left) * ratio, (box.top - all.top) * ratio, box.width * ratio, box.height * ratio);
          for (let i = 0; i < data.length; i += 4) if (colours.includes([data[i], data[i + 1], data[i + 2]].join())) return false;
          return true;
        });
        assert.ok(free, "the box lies over a curve");
        await page.keyboard.press("Escape");
      } else await press(line(page).getByRole("button", { name: "End trace" }));
      await press(page.getByRole("button", { name: "More for equation 2" }));
      await press(page.getByRole("menuitem", { name: /^Delete/ }));
      await page.getByTestId("notice").waitFor();
      await look("a message");
      await press(page.getByTestId("notice").getByRole("button", { name: "Undo" }));
      await edit(t, 2, "(x^2 + y^2 - 9^2 = 0");
      await page.getByRole("alert").waitFor();
      await look("an error");
      await finish(t);
    }
  },

  async "typing: picture, sheet and sliders stay as they are until a pause, and nothing is stated meanwhile"() {
    for (const [size, scheme] of [["computer", "light"], ["phone", "dark"]]) {
      const t = await open(size, scheme);
      const { page } = t;
      await add(t, "y = x^2");
      await settled(page);
      await edit(t, 1, "y = x^2 + 1");
      await settled(page);
      const ends = (await field(page, 1).inputValue()).length;
      await field(page, 1).evaluate((e, at) => e.setSelectionRange(at, at), ends);
      await page.evaluate(() => {
        const canvas = document.querySelector("[role=application] canvas");
        const colour = (name) => [1, 3, 5].map((i) => Number.parseInt(document.documentElement.style.getPropertyValue(`--${name}`).trim().slice(i, i + 2), 16)).join();
        const names = Object.fromEntries(["paper", "pos", "neg", "mark"].map((n) => [colour(n), n]));
        window.seen = [];
        const look = () => {
          // Ground in the lower right corner, below every curve of this test.
          const { width, height } = canvas;
          const { data } = canvas.getContext("2d").getImageData(width * 0.8, height * 0.7, 30, 30);
          const grounds = new Set();
          for (let i = 0; i < data.length; i += 4) grounds.add(names[[data[i], data[i + 1], data[i + 2]].join()]);
          const input = document.querySelector("ul[aria-label=Equations] input");
          const line = document.querySelector("[data-test=line]").innerText;
          const solid = JSON.parse(canvas.dataset.solid).map((c) => c.equation).join();
          const row = document.querySelector("ul[aria-label=Equations] > li").getBoundingClientRect().height;
          window.seen.push({ text: input.value, claim: /Enclosed/.test(line), solid, ground: ["pos", "neg"].some((n) => grounds.has(n)), squares: grounds.has("mark"), sliders: document.querySelectorAll(".param").length, row, alert: document.querySelector("[role=alert]") !== null });
          window.looking = requestAnimationFrame(look);
        };
        look();
      });
      await page.keyboard.type(" + sin(3x)", { delay: 120 });
      await settled(page);
      await page.waitForTimeout(700);
      const typed = await page.evaluate(() => window.seen.splice(0));
      const where = `at ${size}`;
      assert.ok(new Set(typed.map((s) => s.text)).size >= 8, where);
      assert.deepEqual(typed.filter((s) => !s.ground || s.squares), [], `the ground keeps its tiles ${where}`);
      assert.deepEqual([...new Set(typed.map((s) => s.sliders))], [0], `s and i never get a slider ${where}`);
      assert.equal(new Set(typed.map((s) => s.row)).size, 1, `the row keeps its height ${where}: ${[...new Set(typed.map((s) => s.row))]}`);
      assert.deepEqual(typed.filter((s) => s.alert || (s.claim && s.solid !== s.text)), [], `what is stated is about the text ${where}`);
      // The word goes with the first letter and comes back once, after the last one.
      assert.ok(typed.filter((s, i) => i > 0 && s.claim !== typed[i - 1].claim).length <= 2, `the word does not blink ${where}`);
      // A pause: the former curve is dotted on plain paper, because nothing is being computed.
      await page.keyboard.type(" +");
      await page.getByRole("alert").waitFor();
      await page.waitForTimeout(700);
      const paused = await page.evaluate(() => (cancelAnimationFrame(window.looking), window.seen));
      assert.deepEqual(paused.filter((s) => s.squares), [], `no squares without a computation ${where}`);
      assert.deepEqual([paused.at(-1).solid, paused.at(-1).ground, paused.at(-1).claim], ["", false, false], where);
      // A new letter gets its slider after the pause, and keeps it while the line is open.
      await field(page, 1).fill("y = a x");
      assert.equal(await page.locator(".param").count(), 0);
      // Above the keys of a phone there is no room for it.
      await page.locator("#slider-a").waitFor({ state: isPhone(size) ? "attached" : "visible" });
      await page.keyboard.type(" +");
      await page.getByRole("alert").waitFor();
      assert.equal(await page.locator(".param").count(), 1);
      // Nothing of the former text comes back after the line was emptied.
      await field(page, 1).fill("");
      await page.waitForTimeout(750);
      await page.keyboard.type("y");
      await page.waitForTimeout(250);
      assert.equal(await page.evaluate(() => document.querySelector("[role=application] canvas").dataset.solid), "[]");
      await finish(t);
    }
  },

  async "typing a system: path, rows and sliders stay as they are until a pause, and nothing is stated meanwhile"() {
    for (const [size, scheme] of [["computer", "light"], ["phone", "dark"]]) {
      const t = await open(size, scheme);
      const { page, press } = t;
      await open2(t, /^Pendulum\./);
      await press(page.getByRole("button", { name: /^Edit formula 2/ }));
      const line = page.getByRole("textbox", { name: "Formula 2" });
      await line.evaluate((e) => e.setSelectionRange(e.value.length, e.value.length));
      await page.evaluate(() => {
        window.seen = [];
        const look = () => {
          const row = document.querySelectorAll("ul[aria-label=System] > li")[1];
          const words = document.querySelector("[data-test=line] .word")?.textContent ?? "";
          const label = document.querySelector("[role=application]").ariaLabel;
          window.seen.push({ text: row.querySelector("input").value, words, dotted: /Dotted/.test(label), sliders: [...document.querySelectorAll(".param input[type=range]")].map((e) => e.id).join(), row: row.getBoundingClientRect().height, alert: document.querySelector("[role=alert]") !== null });
          window.looking = requestAnimationFrame(look);
        };
        look();
      });
      await page.keyboard.type(" + sin(3 ", { delay: 110 });
      const typed = await page.evaluate(() => window.seen.splice(0));
      const where = `at ${size}`;
      const first = typed[0];
      assert.ok(new Set(typed.map((s) => s.text)).size >= 6, where);
      // s and i are letters for a moment, and the last texts cannot be read.
      assert.deepEqual(typed.filter((s) => s.dotted || s.alert || s.sliders !== first.sliders || s.row !== first.row), [], where);
      assert.deepEqual(typed.filter((s) => s.words !== "" && s.text !== first.text), [], `nothing is said about a text that is being typed ${where}`);
      await page.getByRole("alert").waitFor();
      const paused = (await page.evaluate(() => (cancelAnimationFrame(window.looking), window.seen))).at(-1);
      assert.deepEqual([paused.dotted, paused.words, paused.sliders], [true, "No result", first.sliders], where);
      await finish(t);
    }
  },

  async "a message takes neither Stop nor the values of a tool away, and one about a fault goes with the next action"() {
    for (const size of ["computer", "phone"]) {
      const t = await open(size);
      const { page, press } = t;
      await open2(t, /Two curves/);
      const words = () => line(page).locator(".word").innerText();
      const notice = page.getByTestId("notice");
      const fail = async () => {
        const [chooser] = await Promise.all([page.waitForEvent("filechooser"), command(t, "Open file")]);
        await chooser.setFiles({ name: "bad.cartesian", mimeType: "text/plain", buffer: Buffer.from("hello") });
        await notice.getByText(/bad\.cartesian was not opened/).waitFor();
        await page.waitForTimeout(400);
      };
      await fail();
      // Looking at it and going to its button is no answer.
      await page.keyboard.press("Tab");
      assert.equal(await notice.count(), 1);
      await command(t, "Trace a curve");
      const box = await plot(page).boundingBox();
      const near = { position: { x: box.width * 0.6, y: box.height * 0.4 } };
      await (t.touch ? plot(page).tap(near) : plot(page).hover(near));
      await readout(t).getByText("Undecided", { exact: true }).waitFor();
      assert.equal(await notice.count(), 0);
      if (t.touch) await press(line(page).getByRole("button", { name: "End trace" }));
      else await plot(page).press("Escape");
      assert.equal(await words(), "Enclosed");
      await fail();
      await press(sign(page, 2));
      await until("the words after the message", async () => (await notice.count()) === 0 && (await words()) === "Enclosed");
      // A message with a way back stays beside a plot that takes long, and so does its button.
      await press(page.getByRole("button", { name: "More for equation 2" }));
      await press(page.getByRole("menuitem", { name: /^Delete/ }));
      await notice.getByText("Equation 2 was deleted.").waitFor();
      const slow = `0*(${Array.from({ length: 99 }, (_, i) => `(x+${i})^y`).join("+")}) = 0`;
      await edit(t, 1, slow);
      await line(page).getByRole("button", { name: "Stop" }).waitFor();
      assert.equal(await notice.count(), 1, "the way back is there as well");
      await press(line(page).getByRole("button", { name: "Stop" }));
      await until("the end of the plot", async () => (await line(page).getByRole("button", { name: "Stop" }).count()) === 0);
      await finish(t);
    }
  },

  async "the claim about equation 1 has its number as soon as a second line is open"() {
    for (const size of ["computer", "phone"]) {
      const t = await open(size);
      const { page } = t;
      await field(page, 1).fill("y = sin x");
      await settled(page);
      assert.equal(await line(page).locator(".nb").count(), 0, "one equation needs none");
      await field(page, 1).press("Enter");
      await field(page, 2).waitFor();
      await settled(page);
      assert.equal(await line(page).locator(".claim .nb").innerText(), "1");
      assert.equal(await page.getByRole("button", { name: "Hide the empty tiles of equation 1" }).locator(".nb").innerText(), "1");
      await finish(t);
    }
  },

  async "space: while a slider moves nothing is stated, and the words do not blink"() {
    const project = "cartesian-project 2\ntitle = T\n[view]\npicture = space\n[equation 1]\nplace = space\nformula = x^2+y^2+a z^2 = 9\n[parameter a]\nvalue = 1\nrange = -5 to 5\n";
    const t = await open("computer", "light", { store: { project } });
    const { page } = t;
    await settled(page);
    await page.evaluate(() => {
      window.log = [];
      const look = () => {
        const line = document.querySelector("[data-test=line]").innerText.replace(/\s+/g, " ").trim();
        const sign = document.querySelector("[data-test=evidence] [role=img]")?.ariaLabel ?? "";
        const now = `${line} # ${sign}`;
        if (window.log.at(-1) !== now) window.log.push(now);
        requestAnimationFrame(look);
      };
      look();
    });
    const b = await page.getByRole("slider", { name: "Parameter a" }).boundingBox();
    const y = b.y + b.height / 2;
    await page.mouse.move(b.x + 60, y);
    await page.mouse.down();
    for (let i = 0; i < 40; i++) {
      await page.mouse.move(b.x + 60 + 2 * i, y);
      await page.waitForTimeout(16);
    }
    const during = await page.evaluate(() => window.log.slice());
    assert.ok(during.length <= 2, during.join("\n"));
    assert.ok(during.every((words, i) => i === 0 || !/Measured|Preview|%/.test(words)), during.join("\n"));
    assert.equal(during.at(-1).trim(), "#", "empty");
    await page.mouse.up();
    assert.match(await settled(page), /Measured/);
    const all = await page.evaluate(() => window.log);
    assert.ok(all.length <= 6, all.join("\n"));
    assert.match(all.at(-1), /^Surface 1: Measured .* # Measured, /);
    await finish(t);
  },

  async "four tabs fit at every width and size of the text, beside the name and the buttons or at the lower border"() {
    for (const textSize of [1, 1.15, 1.5, 2]) {
      const t = await open({ width: 1440, height: 900 }, "light", { store: { settings: JSON.stringify({ textSize }) } });
      const { page } = t;
      await open2(t, /Two summits/);
      for (const width of [1440, 1280, 1200, 1100, 1024, 930, 900, 820, 768, 700, 640, 560, 430, 390, 360, 320]) {
        await page.setViewportSize({ width, height: width < 700 ? 844 : 900 });
        await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
        const { tabs, others, cut, layout } = await page.evaluate(() => {
          const box = (e) => (({ left, right, top, bottom }) => ({ left, right, top, bottom }))(e.getBoundingClientRect());
          const all = [...document.querySelectorAll(".places [role=radio]")];
          return {
            layout: document.documentElement.dataset.layout,
            tabs: all.map(box),
            others: [...document.querySelectorAll("header .left > *, header .right > *")].filter((e) => !e.classList.contains("hidden-text")).map(box),
            cut: all.filter((e) => e.scrollWidth > e.clientWidth + 1 || [...e.querySelectorAll(".word")].some((w) => getComputedStyle(w).clipPath === "none" && (w.getBoundingClientRect().left < e.getBoundingClientRect().left || w.getBoundingClientRect().right > e.getBoundingClientRect().right))).length,
          };
        });
        const where = `${width} px, text ${textSize}, ${layout}: ${JSON.stringify({ tabs, others })}`;
        assert.equal(tabs.length, 4, where);
        assert.equal(cut, 0, where);
        tabs.forEach((a, i) => assert.ok(a.left >= 0 && a.right <= width + 0.5 && a.right - a.left >= 44 && (i === 0 || a.left >= tabs[i - 1].right - 1), where));
        for (const a of tabs) for (const b of others) assert.ok(a.right <= b.left + 0.5 || b.right <= a.left + 0.5 || a.top >= b.bottom || b.top >= a.bottom, where);
        for (const b of others) assert.ok(b.left >= 0 && b.right <= width + 0.5, where);
      }
      await finish(t);
    }
  },

  async "menus: no text meets another one, the border stays free, and a sign stands for one thing"() {
    for (const [size, scale] of [["phone", 1], ["small-phone", 1], ["computer", 1], ["phone", 2]]) {
      const t = await open(size, "light", scale === 2 ? large : {});
      const { page, press } = t;
      await screens["empty space"](t);
      await press(page.getByRole("button", { name: "Add a shape" }));
      const menu = page.getByRole("menu", { name: "Add a shape" });
      await menu.getByRole("menuitem", { name: "Cross-polytope, 4 to 10 dimensions" }).waitFor();
      const { free, meets, signs } = await menu.evaluate((e) => {
        const box = e.getBoundingClientRect();
        const text = (node) => {
          const range = document.createRange();
          range.selectNodeContents(node);
          return [...range.getClientRects()];
        };
        const rows = [...e.querySelectorAll("button")].map((b) => [text(b.querySelector(".grow")), text(b.querySelector(".note"))]);
        return { free: Math.min(box.left, innerWidth - box.right), meets: rows.filter(([a, b]) => a.some((r) => b.some((s) => r.right > s.left - 6 && r.top < s.bottom && s.top < r.bottom))).length, signs: e.querySelectorAll(".sign").length };
      });
      assert.deepEqual([meets, signs], [0, 0], `${size} at ${scale}`);
      assert.ok(free >= 8, `${free} px beside the menu at ${size}`);
      await finish(t);
    }
    const t = await open("phone");
    const { page, press } = t;
    await open2(t, /Two curves/);
    const signsOf = async (button) => {
      await press(button);
      const all = await page.getByRole("menu").locator("button:has(.sign svg)").evaluateAll((all) => all.filter((e) => e.getAttribute("aria-checked") !== "true").map((e) => [e.querySelector(".grow").textContent, e.querySelector(".sign svg").innerHTML]));
      await page.keyboard.press("Escape");
      return all;
    };
    const tab = await page.getByRole("radio", { name: "Plane", exact: true }).locator("svg").innerHTML();
    const all = [["Plane", tab], ...(await signsOf(page.getByRole("button", { name: /^Project / }))), ...(await signsOf(page.getByRole("button", { name: "More", exact: true }))), ...(await signsOf(page.getByRole("button", { name: "More for equation 1" })))];
    const names = new Map();
    for (const [name, sign] of all) names.set(sign, new Set([...(names.get(sign) ?? []), name]));
    assert.deepEqual([...names.values()].filter((set) => set.size > 1).map((set) => [...set]), []);
    await finish(t);
    // For a finger no keys are named in the list of commands, which fills the window.
    const fresh = await open("phone");
    await command(fresh, "Commands");
    const list = fresh.page.getByRole("listbox", { name: "Commands" });
    assert.ok(!/Ctrl/.test(await list.innerText()));
    const { bottom } = await list.evaluate((e) => ({ bottom: e.getBoundingClientRect().bottom }));
    assert.ok(Math.abs(bottom - sizes.phone.height) <= 1, String(bottom));
    await finish(fresh);

    // A letter in a menu is set as in a formula, and read out with the words before it.
    const small = await open("small-phone");
    await open2(small, /^Orbit\./);
    const letters = async () => small.page.getByRole("menu").locator("math").evaluateAll((all) => all.map((e) => [e.textContent.trim(), e.closest("button").ariaLabel]));
    await small.press(small.page.getByRole("button", { name: /^Axis to the right/ }));
    assert.deepEqual((await letters()).map(([, name]) => name), ["t", "x", "x\u2032", "y", "y\u2032", "r", "E", "L"]);
    await small.page.keyboard.press("Escape");
    await open2(small, /Cut open/);
    await small.press(small.page.getByRole("button", { name: "More", exact: true }));
    assert.deepEqual(await letters(), ["x", "y", "z"].map((letter) => [letter, `Along ${letter}`]));
    // The menu is longer than the window. Its lower border goes through an entry, so that nobody takes it for the end.
    const more = small.page.getByRole("menu", { name: "More" });
    const ends = () => more.evaluate((e) => {
      const below = e.getBoundingClientRect().bottom;
      return { goesOn: e.matches(".more-below"), cut: [...e.querySelectorAll("button")].some((b) => b.getBoundingClientRect().top < below - 12 && b.getBoundingClientRect().bottom > below + 12) };
    });
    assert.deepEqual(await ends(), { goesOn: true, cut: true });
    await more.evaluate((e) => e.scrollTo(0, e.scrollHeight));
    await until("the end of the menu", async () => !(await ends()).goesOn);
    assert.ok(await more.getByRole("menuitem", { name: "Help" }).evaluate((e) => e.getBoundingClientRect().bottom <= e.closest("ul").getBoundingClientRect().bottom));
    await finish(small);
  },

  async "details: the six colours stand in one row, and a small section shows nothing beyond its box"() {
    for (const size of Object.keys(sizes)) {
      const t = await open(size);
      const { page } = t;
      await open2(t, /Two curves/);
      const panel = await openDetails(t);
      const tops = await panel.getByRole("group", { name: "Colour" }).getByRole("button").evaluateAll((all) => all.map((e) => Math.round(e.getBoundingClientRect().top)));
      assert.ok(tops.length === 6 && new Set(tops).size === 1, `${tops} at ${size}`);
      await finish(t);
    }
    const t = await open("phone", "dark");
    const { page, press } = t;
    await press(page.getByRole("radio", { name: "Space", exact: true }));
    await add(t, "z = sin(x) cos(y)");
    await settled(page);
    await command(t, "Section plane");
    await press(page.getByRole("radio", { name: "Free" }));
    await settled(page);
    const flat = (await openDetails(t)).getByTestId("flat-section");
    await until("the enclosed curve", async () => (await flat.getAttribute("data-ready")) === "true");
    const { high, mark } = await flat.evaluate((figure) => {
      const canvas = figure.querySelector("canvas");
      const hex = document.documentElement.style.getPropertyValue("--mark").trim();
      const wanted = [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));
      const { data } = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
      let mark = 0;
      for (let i = 0; i < data.length; i += 4) mark += wanted.every((v, k) => data[i + k] === v);
      return { high: canvas.getBoundingClientRect().height, mark };
    });
    assert.ok(high >= 48 && mark < 20, `${high} px high, ${mark} pixels of the squares`);
    assert.deepEqual((await flat.locator("text.name").allTextContents()).map((s) => s.normalize("NFKC")), ["s", "t"]);
    await finish(t);
  },

  async "with the colours of the system, what is pressed, chosen and dragged is still seen"() {
    const t = await open("computer", "light", { forcedColors: "active" });
    const { page } = t;
    await open2(t, /Two curves/);
    await command(t, "Trace a curve");
    const seen = await page.evaluate(() => {
      const at = (selector) => document.querySelector(selector);
      const border = (e, side) => Number.parseFloat(getComputedStyle(e)[`border${side}Width`]);
      const [pressed, other] = [at('.tools [aria-label="Trace a curve"]'), at('.tools [aria-label="Zoom in"]')];
      const rows = [...document.querySelectorAll(".eq")];
      return { pressed: [border(pressed, "Top"), getComputedStyle(pressed).borderTopColor], other: [border(other, "Top"), getComputedStyle(other).borderTopColor], rows: rows.map((e) => border(e, "Left")) };
    });
    assert.ok(seen.pressed[0] === 2 && seen.pressed.join() !== seen.other.join(), JSON.stringify(seen));
    assert.deepEqual(seen.rows, [4, 0]);
    // Without a visible thumb two places of it would look the same.
    const slider = page.getByRole("slider", { name: "Parameter a" });
    const clip = await slider.boundingBox();
    const shots = [];
    for (const key of ["Home", "PageUp"]) {
      if (key === "Home") await slider.evaluate((e) => ((e.value = e.min), e.dispatchEvent(new Event("input", { bubbles: true }))));
      else for (let i = 0; i < 6; i++) await slider.press(key);
      await settled(page);
      await page.mouse.move(700, 300);
      await plot(page).focus();
      shots.push(await page.screenshot({ clip: { ...clip, width: clip.width / 2 } }));
    }
    assert.ok(!shots[0].equals(shots[1]), "the thumb of a slider is seen");
    await picture(t, "forced-colours");
    // The time of a run: how far it is played, and Play. And the chosen law.
    await command(t, "Examples");
    await open2(t, /^Orbit\./);
    const time = page.getByRole("slider", { name: "Time", exact: true });
    await time.press("Home");
    for (let i = 0; i < 8; i++) await time.press("PageUp");
    await settled(page);
    const track = await page.locator(".track").boundingBox();
    const colours = await page.screenshot({ clip: { x: track.x + 4, y: track.y + track.height / 2 - 1, width: 1, height: 2 } });
    assert.ok(!colours.equals(await page.screenshot({ clip: { x: track.x + track.width - 20, y: track.y + track.height / 2 - 1, width: 1, height: 2 } })), "the played part differs from the rest");
    assert.ok((await page.locator(".play > span").evaluate((e) => Number.parseFloat(getComputedStyle(e).borderTopWidth))) >= 2);
    await picture(t, "forced-colours-run");
    await command(t, "Examples");
    await screens["all laws"](t);
    assert.deepEqual(await page.locator(".law").evaluateAll((all) => all.slice(0, 2).map((e) => Number.parseFloat(getComputedStyle(e).borderLeftWidth))), [4, 0]);
    await picture(t, "forced-colours-laws");
    await finish(t);
  },

  async "a window that was only looked at does not write its project over that of another one"() {
    const t = await open("computer");
    const first = t.page;
    await open2(t, /Two curves/);
    await first.waitForTimeout(600);
    // It goes into the background, as with a new tab, and keeps its project once.
    const hide = (page) => page.evaluate(() => dispatchEvent(new Event("pagehide")));
    await hide(first);
    const second = await t.context.newPage();
    await second.goto(first.url());
    await settled(second);
    await second.getByRole("button", { name: /^Edit equation 1/ }).click();
    await second.getByRole("textbox", { name: "Equation 1" }).fill("y = x");
    await second.waitForTimeout(700);
    await hide(first);
    await first.reload();
    assert.match(await settled(first), /Equation 1: y = x,/);
    await second.close();
    // What was done since goes onto the device at once.
    await edit(t, 1, "y = 2x");
    await hide(first);
    assert.match(await first.evaluate(() => localStorage.getItem("cartesian.project")), /formula = y = 2x/);
    await finish(t);
  },

  async "a number is seen with all its digits, or dots stand at its end and the tooltip has it"() {
    for (const more of [{}, large]) {
      for (const size of Object.keys(sizes)) {
        const t = await open(size, "light", more);
        const { page } = t;
        const where = `at ${size}${more === large ? " with large text" : ""}`;
        await open2(t, /Cut open/);
        await t.press(page.getByRole("radio", { name: "Free" }));
        for (const [name, value] of [["x", "-0.125"], ["y", "0.333"], ["z", "-1.5"]]) {
          const factor = page.getByRole("textbox", { name: `Factor of ${name}` });
          await factor.fill(value);
          await factor.press("Enter");
        }
        const factors = await page.getByRole("textbox", { name: /^Factor of/ }).evaluateAll((all) => all.map((e) => [e.value, e.scrollWidth - e.clientWidth, e.title]));
        assert.deepEqual(factors, [["\u22120.125", 0, ""], ["0.333", 0, ""], ["\u22121.5", 0, ""]], where);
        await finish(t);
      }
    }
    const t = await open("phone");
    const { page } = t;
    await add(t, "y = a x");
    const value = page.getByRole("textbox", { name: "Value of a" });
    for (const typed of ["0.000012345678", "1.23456789012", "-12345.678901234", "62.873456789", "-0.0444913456", "1406.9040393239127", "1.25"]) {
      await value.fill(typed);
      await value.press("Enter");
      const whole = typed.replace("-", "\u2212");
      assert.equal(await value.inputValue(), whole, "a field in use has all digits");
      await value.evaluate((e) => e.blur());
      const [shown, title, over] = await value.evaluate((e) => [e.value, e.title, e.scrollWidth - e.clientWidth]);
      assert.equal(over, 0);
      if (shown === whole) assert.equal(title, "");
      else {
        // The digits that fit, at least six of those that count if they are no leading zeros, and never a point before the dots.
        assert.equal(title, whole);
        assert.match(shown, /^\u2212?\d+\.\d+\u2026$/);
        assert.ok(whole.startsWith(shown.slice(0, -1)));
        if (Math.abs(Number(typed)) >= 1) assert.ok(shown.replace(/\D/g, "").length >= 6, shown);
      }
    }
    await finish(t);
    // Three columns of a table in the narrow sheet of a tablet have room for the pressures of Boyle.
    for (const size of Object.keys(sizes)) {
      const t = await open(size);
      await screens["a table"](t);
      const cells = await t.page.locator("[data-cell]").evaluateAll((all) => all.map((e) => [e.value, e.scrollWidth - e.clientWidth, getComputedStyle(e).textOverflow]));
      assert.ok(cells.some(([value]) => value === "30.5625") && cells.length > 30, size);
      assert.deepEqual(cells.filter(([, over, end]) => over > 0 || end !== "ellipsis"), [], size);
      await finish(t);
    }
  },

  async "a steep line has no steps on a screen with one pixel per unit, and every row of pixels has its colour"() {
    const t = await open("computer");
    const { page } = t;
    await add(t, "y = 4.37 x + 0.3");
    await command(t, "Hide the empty tiles of equation 1");
    await settled(page);
    await page.waitForTimeout(150);
    const { rows, most, full } = await page.evaluate(() => {
      const canvas = document.querySelector("[role=application] canvas");
      const { width, height } = canvas;
      const view = JSON.parse(canvas.dataset.view);
      const { data } = canvas.getContext("2d").getImageData(0, 0, width, height);
      const of = (name) => [1, 3, 5].map((i) => Number.parseInt(document.documentElement.style.getPropertyValue(`--${name}`).trim().slice(i, i + 2), 16));
      const [line, paper] = [of("curve1"), of("paper")];
      // The middle of the line in every row, from the share of its colour in the pixels. Rows with an axis or a number are left out.
      const middles = [];
      let full = 0;
      // The disc with the number of the curve stands near the lower border.
      for (let y = 0; y < 0.6 * height; y++) {
        let [sum, at, other] = [0, 0, false];
        // What the line should be, for the part of the row in which it is looked for.
        const near = ((view.yMax - ((y + 0.5) / height) * (view.yMax - view.yMin) - 0.3) / 4.37 - view.xMin) / (view.xMax - view.xMin) * width;
        for (let x = Math.max(0, Math.round(near) - 12); x < Math.min(width, near + 12); x++) {
          const p = 4 * (y * width + x);
          const share = (paper[0] - data[p]) / (paper[0] - line[0]);
          if (Math.abs(share) < 0.02) continue;
          // A mixture of both colours and nothing else.
          if ([1, 2].some((k) => Math.abs(paper[k] + share * (line[k] - paper[k]) - data[p + k]) > 4)) other = true;
          [sum, at] = [sum + share, at + share * x];
          if (share > 0.99) full++;
        }
        if (!other && sum > 0) middles.push([y, at / sum]);
      }
      const n = middles.length;
      const mean = (k) => middles.reduce((s, m) => s + m[k], 0) / n;
      const [my, mx] = [mean(0), mean(1)];
      const slope = middles.reduce((s, [y, x]) => s + (y - my) * (x - mx), 0) / middles.reduce((s, [y]) => s + (y - my) ** 2, 0);
      return { rows: n, most: Math.max(...middles.map(([y, x]) => Math.abs(x - mx - slope * (y - my)))), full: full / n };
    });
    assert.ok(rows > 300 && full >= 1, `${rows} rows, ${full} pixels in full colour each`);
    assert.ok(most < 0.4, `the line is up to ${most.toFixed(2)} pixels beside its middle`);
    await finish(t);
  },

  async "the heading of the details and the line name the entry that they are about, also beside a new line"() {
    for (const size of ["computer", "phone"]) {
      const t = await open(size);
      const { page } = t;
      await page.getByRole("textbox", { name: "Equation 1" }).fill("y = sin x");
      await settled(page);
      if (size === "computer") {
        await openDetails(t);
        await page.getByRole("button", { name: /^Edit equation 1/ }).click();
      }
      await field(page, 1).press("Enter");
      await field(page, 2).waitFor();
      await settled(page);
      if (size === "phone") await page.keyboard.press("Control+i");
      const place = size === "phone" ? page.getByRole("dialog") : page.getByRole("complementary", { name: "Inspector" });
      await place.getByRole("group", { name: "Properties of equation 1" }).waitFor();
      assert.equal(await place.getByRole("heading", { name: /^Equation \d$/ }).innerText(), "Equation 1");
      assert.equal(await place.getByRole("group", { name: /^Properties/ }).getAttribute("aria-label"), "Properties of equation 1");
      await finish(t);
    }
  },

  async "the picture keeps its size while values, errors, tiles and dialogs come and go"() {
    for (const size of Object.keys(sizes)) {
      const t = await open(size);
      const { page, press } = t;
      await open2(t, /Two curves/);
      await page.evaluate(() => {
        const plot = document.querySelector("[role=application]");
        const sizes = (window.sizes = new Set());
        // After every layout, not only at the end of a change.
        const look = () => {
          const { x, y, width, height } = plot.getBoundingClientRect();
          sizes.add(JSON.stringify([x, y, width, height]));
          requestAnimationFrame(look);
        };
        look();
      });
      const same = async (what) => assert.equal(await page.evaluate(() => window.sizes.size), 1, `${what} at ${size}: ${await page.evaluate(() => [...window.sizes].join(" "))}`);
      const slider = page.getByRole("slider", { name: "Parameter a" });
      await slider.focus();
      for (let i = 0; i < 12; i++) await page.keyboard.press(i < 8 ? "ArrowRight" : "PageDown");
      await settled(page);
      await same("a slider");
      await (t.touch ? plot(page).tap({ position: { x: 14, y: 200 } }) : plot(page).click({ position: { x: 14, y: 200 } }));
      if (size === "computer") {
        await readout(t).waitFor();
        await page.keyboard.press("Escape");
      } else await press(line(page).getByRole("button", { name: "Close", exact: true }));
      await press(sign(page, 2));
      await press(page.getByRole("button", { name: "Hide curve 2" }));
      await line(page).getByText("Hidden", { exact: true }).waitFor();
      await press(page.getByRole("button", { name: "Show curve 2" }));
      await settled(page);
      await same("a tile and a hidden curve");
      for (const name of ["Help", "Settings", "Export figure", "Examples"]) {
        await command(t, name);
        await page.getByRole("dialog").waitFor();
        await page.keyboard.press("Escape");
        await page.getByRole("dialog").waitFor({ state: "detached" });
      }
      await same("dialogs");
      // On phones the details are a dialog. Beside the picture they take a part of its width, and nothing else changes it.
      if (size === "computer" || size === "tablet") {
        // Above the keys of a phone there is less room for the picture; here an error changes nothing.
        await edit(t, 2, "(x^2 + y^2 - 9^2 = 0");
        await page.getByRole("alert").waitFor();
        await field(page, 2).press("Escape");
        await settled(page);
        await same("an error");
      } else {
        await openDetails(t);
        await page.keyboard.press("Escape");
        await same("the details");
      }
      await finish(t);
    }
    // The pictures of a run and of data, whose line has a track or the numbers of a point.
    for (const size of Object.keys(sizes)) {
      const t = await open(size);
      const { page, press } = t;
      const measure = () => plot(page).evaluate((e) => JSON.stringify(Object.values(e.getBoundingClientRect().toJSON())));
      await open2(t, /^Pendulum\./);
      const run = await measure();
      await press(page.getByRole("button", { name: "Play", exact: true }));
      await page.waitForTimeout(200);
      await press(page.getByRole("button", { name: "Pause", exact: true }));
      const slider = page.getByRole("slider", { name: "Parameter b" });
      for (let i = 0; i < 5; i++) {
        await slider.press("ArrowRight");
        assert.equal(await measure(), run, `a value at ${size}`);
      }
      await settled(page);
      assert.equal(await measure(), run, `a run at ${size}`);
      await command(t, "Examples");
      await screens["a law"](t);
      const law = await measure();
      await plot(page).focus();
      await page.keyboard.press("Enter");
      await line(page).getByText(/^Point \d+$/).waitFor();
      assert.equal(await measure(), law, `a point at ${size}`);
      await finish(t);
    }
  },

  async "a formula that does not fit gets smaller letters, and fades out if that is not enough"() {
    const texts = ["y = 0.33333333333333333 x + 2", "sin(x y) cos(x+y) = x^2 - 1/2", "y = 3 sin(2 pi x) cos(5x) - 1", "y = 123456789 sin(x) + b"];
    const seen = { whole: 0, smaller: 0, faded: 0 };
    for (const more of [{}, large]) {
      for (const size of Object.keys(sizes)) {
        const t = await open(size, "light", more);
        const { page } = t;
        for (const text of texts) await add(t, text);
        await settled(page);
        const rows = await page.locator(".eq .line").evaluateAll((all) => all.map((e) => ({ over: e.scrollWidth - e.clientWidth, cut: e.classList.contains("cut"), mask: getComputedStyle(e).maskImage, share: Number(e.style.getPropertyValue("--shrink")) })));
        assert.equal(rows.length, texts.length);
        rows.forEach(({ over, cut, mask, share }, i) => {
          const where = `${texts[i]} at ${size}${more === large ? ", large" : ""}: ${over} px too wide, letters ${share}`;
          assert.equal(cut, over > 0, where);
          assert.equal(mask !== "none", cut, where);
          assert.ok(share >= 0.8 && share <= 1 && (!cut || share === 0.8), where);
          seen[cut ? "faded" : share < 1 ? "smaller" : "whole"]++;
        });
        await finish(t);
      }
    }
    assert.ok(Object.values(seen).every((n) => n > 2), JSON.stringify(seen));
  },

  async "a line of a system and a law that do not fit get smaller letters as well, and fade out if that is not enough"() {
    const lines = ["x'' = -0.123456789012345 sin(x) cos(x) - 1234567.8 x' + sqrt(x^2 + x'^2)", "y' = 1/(1 + x^2 + y^2 + x^2 y^2 + 123456 x y) - y"];
    const project = `cartesian-project 3\ntitle = T\n[view]\npicture = simulate\n[system]\n${lines.map((l) => `formula = ${l}\n`).join("")}end = 1\n`;
    for (const more of [1, 2]) {
      for (const size of Object.keys(sizes)) {
        const t = await open(size, "light", { store: { project, ...(more === 2 ? large.store : {}) } });
        const { page } = t;
        await settled(page);
        const look = async (count, what) => {
          await until("the size of the letters", () => page.locator(".eq .line").evaluateAll((all) => all.every((e) => e.style.getPropertyValue("--shrink") !== "")));
          const rows = await page.locator(".eq .line").evaluateAll((all) => all.map((e) => ({ over: e.scrollWidth - e.clientWidth, cut: e.classList.contains("cut"), low: e.firstElementChild.offsetHeight > e.clientHeight, mask: getComputedStyle(e).maskImage !== "none", share: Number(e.style.getPropertyValue("--shrink")) })));
          assert.ok(rows.length >= count, what);
          for (const { over, cut, low, mask, share } of rows) assert.ok(cut === (over > 0 || low) && mask === cut && share >= 0.8 && share <= 1, `${what} at ${size}, text ${more}: ${JSON.stringify(rows)}`);
        };
        await look(2, "a system");
        await command(t, "Examples");
        await screens["all laws"](t);
        await look(5, "laws");
        await finish(t);
      }
    }
  },

  async "a function stands apart from its factor in the row, and brackets close to what they enclose"() {
    const t = await open("computer");
    const { page } = t;
    await add(t, "y = a sin(3x) + 2 cos(x)");
    await add(t, "(x^2 + y^2 - 9)^2 = 0");
    await add(t, "y = ((x + 1)/2)^2");
    await settled(page);
    const rows = page.locator(".eq .line");
    assert.equal(await rows.nth(0).locator("mspace").count(), 2);
    const gaps = await rows.nth(0).evaluate((e) => [...e.querySelectorAll("mspace")].map((m) => m.getBoundingClientRect().width));
    assert.ok(gaps.every((g) => g > 2), gaps.join());
    const stretched = (i) => rows.nth(i).locator("mo[fence=true]").evaluateAll((all) => all.map((e) => e.getAttribute("stretchy")).join());
    assert.deepEqual([await stretched(1), await stretched(2)], ["false,false", "true,true"]);
    await finish(t);
  },

  async "the help has no scroll bar on a laptop of the usual size and on a tablet, and the page of its keys fits"() {
    const t = await open("computer");
    const { page } = t;
    await page.keyboard.press("Escape");
    await page.keyboard.press("F1");
    const help = page.getByRole("group", { name: "Help" });
    await until("the formulas", async () => (await help.locator("table math").count()) === 8);
    const { high, seen } = await help.evaluate((e) => ({ high: e.scrollHeight, seen: e.clientHeight }));
    assert.ok(high <= seen, `${high} of ${seen}`);
    await finish(t);
    // A tablet has no keys to show, and the foot stays in one line.
    const tablet = await open("tablet");
    await command(tablet, "Help");
    const all = tablet.page.getByRole("group", { name: "Help" });
    await until("the formulas", async () => (await all.locator("table math").count()) === 8);
    assert.ok(await all.evaluate((e) => e.scrollHeight <= e.clientHeight), "the help scrolls on a tablet");
    await finish(tablet);
  },

  async "keyboard only: an example, the fold of the help, the settings, and the focus comes back"() {
    const t = await open("computer");
    const { page } = t;
    const key = (k) => page.keyboard.press(k);
    const focused = () => page.evaluate(() => document.activeElement.ariaLabel || document.activeElement.textContent.trim());
    const tabTo = async (name, by = "Tab") => {
      for (let i = 0; i < 40; i++) {
        if (name.test(await focused())) return;
        await key(by);
      }
      throw new Error(`the focus never came to ${name}`);
    };
    // From the open line the examples come next.
    assert.equal(await focused(), "Equation 1");
    await key("Tab");
    assert.match(await focused(), /^Circle\./);
    await tabTo(/^Folium\./);
    const outline = await page.evaluate(() => getComputedStyle(document.activeElement).outlineStyle);
    assert.equal(outline, "solid");
    await key("Enter");
    assert.match(await settled(page), /Equation 1: x³ \+ y³ = 6xy/);
    await tabTo(/^Plot, x from/);
    await key("F1");
    await tabTo(/^Enclosed and sampled$/);
    await key("Enter");
    await page.getByText("1,050,625 points tested").waitFor();
    await tabTo(/^Licences$/);
    await key("Enter");
    await until("the licences", async () => (await page.getByTestId("licences").textContent()).length > 1000);
    await key("Escape");
    assert.match(await focused(), /^Plot, x from/, "the focus is where it was");
    await key("Control+,");
    await tabTo(/^System$/);
    await key("ArrowRight");
    await key("ArrowRight");
    assert.equal(await page.evaluate(() => document.documentElement.dataset.mode), "dark");
    await tabTo(/^Normal$/);
    await key("ArrowLeft");
    assert.equal(await page.evaluate(() => document.documentElement.dataset.density), "compact");
    await key("Escape");
    assert.match(await focused(), /^Plot, x from/);
    await finish(t);
  },

  async "a copy of the last project that cannot be read stays until something else is in the plane"() {
    const t = await open("computer", "light", { store: { project: "cartesian-project 99\n" } });
    const { page } = t;
    const kept = () => page.evaluate(() => localStorage.getItem("cartesian.project"));
    await settled(page);
    await page.waitForTimeout(600);
    await page.evaluate(() => dispatchEvent(new Event("pagehide")));
    assert.equal(await kept(), "cartesian-project 99\n");
    await page.keyboard.type("y = x");
    await until("the new copy", async () => /formula = y = x/.test(await kept()));
    await finish(t);
  },
};

/** One test for each size, so that several processes can share them. */
for (const size of Object.keys(sizes)) {
  formSingle[`no text is cut off on any screen at ${size}, with text at 100 and 200 percent`] = async () => {
    for (const more of [{}, large]) {
      for (const [name, go] of Object.entries(screens)) {
        const t = await open(size, "light", more);
        const { page } = t;
        const where = `${name}${more === large ? " with large text" : ""}`;
        try {
          await go(t);
          await page.waitForTimeout(60);
          assert.equal(await overflow(page), 0, where);
          const root = (await page.getByRole("dialog").count()) > 0 ? "dialog" : "body";
          assert.deepEqual(await cutTexts(page, root), [], where);
          if (more === large) await accessible(t, where);
        } catch (error) {
          await picture(t, `FAILED-${name}`);
          error.message = `${where} at ${size}: ${error.message}`;
          throw error;
        }
        await finish(t);
      }
    }
  };
}
