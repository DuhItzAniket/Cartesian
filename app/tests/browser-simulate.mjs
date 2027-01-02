// Runs of systems in the browser: every flow at every size, and tests that need one size only.
import assert from "node:assert/strict";
import { accessible, command, download, caption, field, isPhone, line, open, openDetails, overflow, picture, pictures, plot, settled, statement, until } from "./browser-tools.mjs";

/** A project file with a system. `letters` are values of letters, also of start values such as x(0). */
const fileOf = (lines, letters = {}, more = []) =>
  [
    "cartesian-project 3", "title = Test", "application = 0.8.0", "engine = 0.1.0", "",
    "[view]", "picture = simulate", "",
    ...(lines.length > 0 ? ["[system]", ...lines.map((l) => `formula = ${l}`), ...more, ""] : ["[equation 1]", "formula = y = x", ""]),
    ...Object.entries(letters).flatMap(([name, value]) => [`[parameter ${name}]`, `value = ${value}`, ""]),
  ].join("\n");
const pendulum = fileOf(["θ'' = -(g/l) sin θ - b θ'", "E = θ'^2/2 - (g/l) cos θ"], { g: 9.81, l: 1, b: 0.2, "theta(0)": 2, "theta'(0)": 0 });
const orbit = fileOf(["x'' = -x/r^3", "y'' = -y/r^3", "r = sqrt(x^2 + y^2)"], { "x(0)": 0.4, "x'(0)": 0, "y(0)": 0, "y'(0)": 2 });
const lorenz = fileOf(["x' = 10 (y - x)", "y' = x (28 - z) - y", "z' = x y - 8z/3"], { "x(0)": 1, "y(0)": 1, "z(0)": 1 }, ["end = 40", "rows = 8000"]);
/** Nothing to simulate, and an equation in the plane. */
const empty = fileOf([]);

/** Starts the page again with this project, as after the last use of the device. */
async function begin(t, text) {
  await t.page.evaluate((project) => {
    localStorage.clear();
    localStorage.setItem("cartesian.project", project);
  }, text);
  await t.page.reload();
  await t.page.getByRole("application", { name: /^Run/ }).waitFor();
  return settled(t.page);
}
const begun = async (size, scheme, text, options) => {
  const t = await open(size, scheme, { ...options, store: { project: text } });
  await t.page.getByRole("application", { name: /^Run/ }).waitFor();
  await settled(t.page);
  return t;
};
const word = (page) => line(page).locator(".word");
const time = (page) => page.getByRole("slider", { name: "Time", exact: true });
const now = async (page) => Number((await page.getByTestId("time").innerText()).replace("\u2212", "-"));
const row = (page, n) => page.locator("ul[aria-label=System] > li").nth(n - 1);
const lineField = (page, n) => page.getByRole("textbox", { name: `Formula ${n}`, exact: true });
const start = (page, name) => page.getByRole("textbox", { name: `Start value of ${name}`, exact: true });
const number = async (field) => Number((await field.inputValue()).replace("\u2212", "-"));
async function choose(t, axis, name) {
  await t.press(t.page.getByRole("button", { name: axis === "up" ? /^Upright axis/ : /^Axis to the right/ }));
  await t.press(t.page.getByRole("menuitemcheckbox", { name, exact: true }));
  await settled(t.page);
}
/** Where the run is compared and its limits are seen: in the line, on phones as well. */
const limits = (t) => line(t.page).locator(".claim .rest").innerText();
/** The canvases that are seen, on each other, as colours of pixels: how many have the colour of a variable of the page. */
const pixels = (page, names) =>
  page.evaluate((names) => {
    const all = [...document.querySelectorAll("[role=application] canvas")].filter((c) => c.width > 0 && c.style.visibility !== "hidden");
    const whole = document.createElement("canvas");
    [whole.width, whole.height] = [all[0].width, all[0].height];
    const g = whole.getContext("2d");
    for (const c of all) g.drawImage(c, 0, 0);
    const { data } = g.getImageData(0, 0, whole.width, whole.height);
    return names.map((name) => {
      const hex = document.documentElement.style.getPropertyValue(`--${name}`).trim();
      const wanted = [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));
      let count = 0;
      for (let i = 0; i < data.length; i += 4) count += wanted.every((v, k) => data[i + k] === v);
      return count;
    });
  }, names);
const details = async (t, action) => {
  await openDetails(t);
  const result = await action(t.page.getByRole("group", { name: "Properties of the run" }));
  await t.press(t.page.getByRole("button", { name: /^Close/ }).first());
  return result;
};

/** Flows that run at every size, in light and dark. */
export const simulateFlows = {
  async "simulate: an example runs, is compared with a finer run, plays and is scrubbed"(t) {
    const { page, press } = t;
    await command(t, "New project");
    await field(page, 1).press("Escape");
    await press(page.getByRole("radio", { name: "Simulate", exact: true }));
    await settled(page);
    const examples = page.getByRole("list", { name: "Examples" }).getByRole("button");
    assert.deepEqual(await examples.allInnerTexts(), ["Pendulum", "Orbit", "Lorenz", "Prey"]);
    await until("the pictures of the examples", () => page.evaluate(() => [...document.querySelectorAll(".examples canvas")].every((c) => c.width !== 300)));
    assert.equal(await page.getByRole("button", { name: "Play", exact: true }).count(), 0, "without a system there is no time");
    await accessible(t, "the empty picture");
    await picture(t, "simulate-empty");

    await press(examples.nth(1));
    const described = await settled(page);
    assert.match(described, /^Run, y over x\. Measured, max \u0394 \S+( \u00d7 10\S+)?\. x /);
    const close = page.getByRole("button", { name: "Close the message" });
    if (await close.count()) await press(close);
    // One word of evidence, at every size, and its limit beside it.
    assert.equal(await word(page).innerText(), "Measured");
    assert.equal(await page.getByText("Measured", { exact: true }).filter({ visible: true }).count(), 1, "in the line, and nowhere else while the details are closed");
    assert.match(await limits(t), /max \u0394/);
    const box = await time(page).boundingBox();
    assert.ok(box.width >= 100, `the track is ${box.width} px long`);
    assert.equal(await now(page), 20);
    const [drawn] = await pixels(page, ["curve1"]);
    assert.ok(drawn > 50, `${drawn} pixels of the curve`);

    // Play, and hold it somewhere.
    await press(page.getByRole("button", { name: "Play", exact: true }));
    await until("the time to go", async () => (await now(page)) > 0.3 && (await now(page)) < 19);
    await press(page.getByRole("button", { name: "Pause", exact: true }));
    const held = await now(page);
    await page.waitForTimeout(150);
    assert.equal(await now(page), held);
    assert.match(await settled(page), new RegExp(`Measured.*x \\S+, y \\S+\\.$`));
    await time(page).press("End");
    assert.equal(await now(page), 20);
    await time(page).press("PageDown");
    assert.equal(await now(page), 19);
    await time(page).press("ArrowLeft");
    assert.equal(await now(page), 18.9);
    await time(page).press("Home");
    assert.equal(await now(page), 0);
    await time(page).press("PageUp");
    for (let i = 0; i < 3; i++) await time(page).press("PageUp");
    assert.equal(await now(page), 4);
    await settled(page);
    await page.evaluate(() => document.activeElement?.blur());
    await accessible(t, "a run");
    assert.ok((await overflow(page)) <= 0);
    await picture(t, "simulate-orbit");
  },

  async "simulate: a system is typed, with start values, sliders and an error at its place"(t) {
    const { page, press, touch } = t;
    await begin(t, empty);
    assert.equal(await page.getByRole("list", { name: "Examples" }).count(), 0, "an example would close the project with its equation in the plane");
    const first = lineField(page, 1);
    assert.equal(await first.evaluate((e) => e === document.activeElement), !touch, "a touch screen shows its keyboard when it is asked to");
    await press(first);
    await first.pressSequentially("x'' = -k x");
    await first.press("Enter");
    // The next line is open. The one before is printed, with a number, and its start values have names.
    await lineField(page, 2).pressSequentially("E = x'^2 + k x^2");
    await lineField(page, 2).press("Enter");
    await lineField(page, 3).press("Escape");
    await settled(page);
    assert.equal(await row(page, 1).locator("math").count() > 0, true);
    assert.equal(await page.locator("ul[aria-label=System] .nb").count(), 0, "a number belongs to a curve over the time");
    // The start has its time beside it: x has another value while the run plays.
    assert.deepEqual((await row(page, 1).locator(".start .name").allInnerTexts()).map((s) => s.normalize("NFKC").replace(/\s/g, "")), ["x(0)", "x\u2032(0)"]);
    assert.deepEqual([await number(start(page, "x")), await number(start(page, "x\u2032"))], [1, 0]);
    assert.equal(await page.getByRole("slider", { name: /^Parameter/ }).count(), 1, "k, and no slider for a start value");
    await start(page, "x\u2032").fill("2");
    await start(page, "x\u2032").press("Enter");
    await settled(page);
    await time(page).press("Home");
    assert.match(await settled(page), /x 1, x\u2032 2\.$/);
    // Enter in the last field opened a third line, which went when it was left.
    assert.equal(await page.locator("ul[aria-label=System] > li").count(), 2);

    // An error stands at its line. The path before it is dotted, and nothing is stated about it.
    await press(page.getByRole("button", { name: /^Edit formula 2/ }));
    await lineField(page, 2).fill("E = x'^2 + k x^2)");
    await until("the error", async () => (await row(page, 2).getByRole("alert").count()) === 1);
    assert.match(await row(page, 2).getByRole("alert").innerText(), /bracket/);
    assert.equal(await lineField(page, 2).getAttribute("aria-invalid"), "true");
    assert.equal(await word(page).innerText(), "No result");
    assert.match(await settled(page), /Dotted: the run before the last change\.$/);
    assert.deepEqual(await pixels(page, ["curve1"]), [0]);
    await accessible(t, "an error");
    assert.ok((await overflow(page)) <= 0);
    await picture(t, "simulate-error");
    await lineField(page, 2).fill("E = x'^2 + k x^2");
    await lineField(page, 2).press("Escape");
    assert.match(await settled(page), /Measured/);

    // Both axes, and values over the time with a colour of their own.
    await choose(t, "right", "t");
    await choose(t, "up", "x");
    await choose(t, "up", "E");
    assert.match(await settled(page), /^Run, x, x\u2032, E over t\./);
    const colours = await pixels(page, ["curve1", "curve2", "curve3"]);
    assert.ok(colours.every((n) => n > 50), colours.join());
    assert.deepEqual([await row(page, 1).locator(".nb").getAttribute("data-curve"), await row(page, 1).locator(".nb").innerText()], ["1", "1"]);
    await picture(t, "simulate-time");
    assert.ok((await overflow(page)) <= 0);
  },
};

/** Only on phones. */
export const simulatePhone = {
  async "simulate, phone: the formula keys have a derivative, and the keys leave room for the picture"(t) {
    const { page } = t;
    await begin(t, empty);
    await lineField(page, 1).tap();
    const keys = page.getByRole("group", { name: "Formula keys" });
    for (const key of ["x", "derivative", "derivative", "equals", "minus", "x"]) await keys.getByRole("button", { name: key, exact: true }).tap();
    assert.equal(await lineField(page, 1).inputValue(), "x''=-x");
    await until("the word above the keys", async () => (await word(page).count()) === 1);
    await settled(page);
    const box = await plot(page).boundingBox();
    assert.ok(box.height >= 95, `${box.height} px for the picture`);
    await keys.getByRole("button", { name: "Done" }).tap();
    await until("the keys to go", async () => (await keys.count()) === 0);
    assert.deepEqual([await number(start(page, "x")), await word(page).innerText()], [1, "Measured"]);
  },
  async "simulate, phone: the start moves under a finger"(t) {
    const { page, context } = t;
    await begin(t, pendulum);
    const ring = await page.getByRole("button", { name: /^Start:/ }).boundingBox();
    assert.ok(ring.width >= 44 && ring.height >= 44);
    const at = { x: ring.x + ring.width / 2, y: ring.y + ring.height / 2 };
    const devtools = await context.newCDPSession(page);
    const send = (type, touchPoints) => devtools.send("Input.dispatchTouchEvent", { type, touchPoints });
    await send("touchStart", [at]);
    for (let i = 1; i <= 8; i++) await send("touchMove", [{ x: at.x - 6 * i, y: at.y - 4 * i }]);
    await send("touchEnd", []);
    await settled(page);
    const [theta, speed] = [await number(start(page, "θ")), await number(start(page, "θ\u2032"))];
    assert.ok(theta < 1.8 && theta > 0.5 && speed > 0.1, `${theta}, ${speed}`);
    assert.equal(await word(page).innerText(), "Measured");
  },
};

/** One size is enough. */
export const simulateSingle = {
  async "simulate: the start and its speed are dragged, each drag is one step of Undo, and the view waits"() {
    const t = await begun("computer", "light", orbit);
    const { page } = t;
    const handle = (name) => page.getByRole("button", { name });
    const drag = async (name, dx, dy, during = async () => {}) => {
      const b = await handle(name).boundingBox();
      await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
      await page.mouse.down();
      for (let i = 1; i <= 10; i++) await page.mouse.move(b.x + b.width / 2 + (dx * i) / 10, b.y + b.height / 2 + (dy * i) / 10);
      await during();
      await page.mouse.up();
      const after = await handle(name).boundingBox();
      return [after.x - b.x, after.y - b.y];
    };
    const moved = await drag(/^Start:/, -40, -30, async () => {
      // While the hand moves, the word is the weakest one, and the value is at the hand.
      assert.equal(await word(page).innerText(), "Preview");
      assert.notEqual(await number(start(page, "x")), 0.4);
    });
    assert.ok(Math.abs(moved[0] + 40) <= 1.5 && Math.abs(moved[1] + 30) <= 1.5, `moved by ${moved}`);
    assert.match(await settled(page), /Measured/);
    assert.ok((await number(start(page, "y"))) > 0);
    await page.keyboard.press("Control+z");
    await settled(page);
    assert.deepEqual([await number(start(page, "x")), await number(start(page, "y"))], [0.4, 0]);
    const before = await number(start(page, "y\u2032"));
    await drag(/^Speed at the start:/, 30, 20);
    await settled(page);
    assert.ok((await number(start(page, "x\u2032"))) > 0 && (await number(start(page, "y\u2032"))) < before);
    // By the keyboard as well.
    await page.keyboard.press("Control+z");
    await handle(/^Start:/).focus();
    await page.keyboard.press("ArrowRight");
    assert.ok((await number(start(page, "x"))) > 0.4);
    assert.match(await handle(/^Start:/).getAttribute("aria-label"), /^Start: x 0\.\d+, y 0$/);
    await t.context.close();
    assert.deepEqual(t.faults, []);
  },

  async "simulate: a start value in a line is written anew by dragging, and one that follows from letters stays"() {
    const t = await begun("computer", "light", fileOf(["x'' = -x", "x(0) = 1.5", "x'(0) = a"], { a: 0.5 }));
    const { page } = t;
    const ring = page.getByRole("button", { name: /^Start:/ });
    assert.equal(await ring.getAttribute("aria-label"), "Start: x 1.5, x\u2032 0.5");
    const b = await ring.boundingBox();
    await page.mouse.move(b.x + 14, b.y + 14);
    await page.mouse.down();
    for (let i = 1; i <= 20; i++) await page.mouse.move(b.x + 14 - 5 * i, b.y + 14 - 3 * i);
    await page.mouse.up();
    await settled(page);
    const text = await row(page, 2).getByRole("button", { name: /^Edit formula 2/ }).getAttribute("aria-label");
    const value = Number(/= (\S+)$/.exec(text)[1]);
    assert.ok(value < 1.4 && value > 0.5, text);
    assert.ok(Math.abs((await ring.boundingBox()).y - b.y) < 1, "x' stays");
    assert.match(await settled(page), /Measured/);
    await t.context.close();
    assert.deepEqual(t.faults, []);
  },

  async "simulate: where both runs disagree the word is Preview and the line is dashed"() {
    const t = await begun("computer", "light", lorenz);
    const { page } = t;
    assert.match(await line(page).locator(".claim").innerText(), /Preview\s+agrees to t 21\.\d/);
    await openDetails(t);
    assert.match(await statement(page).innerText(), /Both agree until t = 21\.\d; the line is dashed from there on\./);
    // The gaps are in the picture: the same path without dashes has the same pixels before 21.4 and many more after it.
    await choose(t, "right", "t");
    const ink = () =>
      page.evaluate(() => {
        const [, , , a, b] = document.querySelectorAll("[role=application] canvas");
        const c = a.style.visibility === "hidden" ? b : a;
        const { data, width } = c.getContext("2d").getImageData(0, 0, c.width, c.height);
        const halves = [0, 0];
        for (let i = 3; i < data.length; i += 4) if (data[i] > 0) halves[((i >> 2) % width) * 2 < width ? 0 : 1]++;
        return halves;
      });
    const again = async () => {
      await plot(page).press("+");
      await settled(page);
      await plot(page).press("f");
      await settled(page);
      return ink();
    };
    const dashed = await again();
    await page.evaluate(() => {
      const { setLineDash } = CanvasRenderingContext2D.prototype;
      CanvasRenderingContext2D.prototype.setLineDash = function () {
        setLineDash.call(this, []);
      };
    });
    const solid = await again();
    assert.equal(solid[0], dashed[0]);
    assert.ok(solid[1] > 1.25 * dashed[1], `${dashed} and ${solid}`);
    await t.context.close();
    assert.deepEqual(t.faults, []);
  },

  async "simulate: the end of a run is said in the line, and the track ends there"() {
    for (const [lines, letters, said, at] of [
      [["x'' = -x'", "y'' = -10", "y >= 0"], { "x(0)": 0, "x'(0)": 3, "y(0)": 0, "y'(0)": 5 }, /ends at t = 1,\s+max \u0394/, 1],
      [["x' = x^2"], { "x(0)": 1 }, /unbounded near t = 1\b/, 1],
    ]) {
      const t = await begun("computer", "light", fileOf(lines, letters));
      const { page } = t;
      assert.match(await line(page).locator(".claim").innerText(), said);
      assert.ok(Math.abs((await now(page)) - at) < 0.02, `${await now(page)}`);
      await time(page).press("PageDown");
      assert.ok(Math.abs((await now(page)) - 0.95 * at) < 0.02);
      await t.context.close();
      assert.deepEqual(t.faults, []);
    }
    // On a phone the words have a row of their own, and the track keeps its length.
    const t = await begun("small-phone", "dark", fileOf(["x' = x^2"], { "x(0)": 1 }));
    assert.match(await line(t.page).locator(".claim").innerText(), /unbounded near t = 1/);
    assert.ok((await time(t.page).boundingBox()).width >= 100);
    assert.ok((await overflow(t.page)) <= 0);
    await picture(t, "simulate-end");
    await t.context.close();
    assert.deepEqual(t.faults, []);
  },

  async "simulate: while a value moves nothing flickers, and the word comes back when it rests"() {
    const t = await begun("computer", "light", pendulum);
    const { page } = t;
    await openDetails(t);
    await settled(page);
    const thumb = await page.getByRole("slider", { name: "Parameter b" }).boundingBox();
    await page.evaluate(() => {
      window.seen = new Set();
      const look = () => {
        const line = document.querySelector("[data-test=line]");
        const play = line.querySelector(".play");
        window.seen.add(JSON.stringify([line.querySelector(".word")?.textContent ?? "", play.disabled, Math.round(play.getBoundingClientRect().left), document.querySelectorAll(".handle").length, Math.round(document.querySelector("[data-test=values]").getBoundingClientRect().top)]));
      };
      new MutationObserver(look).observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true });
    });
    await page.mouse.move(thumb.x + thumb.width / 2, thumb.y + thumb.height / 2);
    await page.mouse.down();
    for (let i = 0; i < 40; i++) {
      await page.mouse.move(thumb.x + thumb.width / 2 + i, thumb.y + thumb.height / 2);
      await page.waitForTimeout(10);
    }
    await page.mouse.up();
    assert.match(await settled(page), /Measured/);
    const seen = (await page.evaluate(() => [...window.seen])).map((s) => JSON.parse(s));
    assert.deepEqual(new Set(seen.map((s) => s[0])), new Set(["Preview", "Measured"]));
    assert.equal(new Set(seen.map((s) => JSON.stringify(s.slice(1)))).size, 1, "the button, the handles and the numbers keep their places");
    await t.context.close();
    assert.deepEqual(t.faults, []);
  },

  async "simulate: while somebody types nothing moves and nothing is stated, and a run that ends early moves nothing either"() {
    for (const size of ["computer", "phone"]) {
      const t = await begun(size, "light", fileOf(["x'' = -x"], { "x(0)": 1, "x'(0)": 0 }));
      const { page } = t;
      await t.press(page.getByRole("button", { name: /^Edit formula 1/ }));
      await settled(page);
      const watch = (names) =>
        page.evaluate((names) => {
          const box = (e) => e && [e.getBoundingClientRect()].map((r) => [r.left, r.top, r.width, r.height].map(Math.round).join()).join();
          const look = {
            word: () => document.querySelector("[data-test=line] .word")?.textContent ?? "",
            play: () => box(document.querySelector(".play")),
            picture: () => box(document.querySelector("[role=application]")),
            ring: () => box(document.querySelector(".handle.start")),
            tools: () => `${box(document.querySelector(".tools"))} ${document.querySelectorAll(".tools :enabled").length}`,
            // Numbers, axes and arrows.
            ground: () => document.querySelector("[role=application] canvas").toDataURL(),
          };
          window.seen = Object.fromEntries(names.map((n) => [n, []]));
          window.watching = true;
          requestAnimationFrame(function step() {
            for (const n of names) if (window.seen[n].at(-1) !== look[n]()) window.seen[n].push(look[n]());
            if (window.watching) requestAnimationFrame(step);
          });
        }, names);
      const seen = () => page.evaluate(() => ((window.watching = false), window.seen));
      await watch(["word", "play", "picture", "ring", "tools", "ground"]);
      const field = lineField(page, 1);
      await field.press("End");
      for (const letter of " - 0.3 x' + cos(2t)") {
        await field.pressSequentially(letter);
        await page.waitForTimeout(90);
      }
      const typed = await seen();
      assert.ok(typed.word.length <= 2 && typed.word.at(-1) === "", `the words go with the first letter: ${typed.word}`);
      for (const n of ["play", "picture", "ring", "tools", "ground"]) assert.equal(typed[n].length, 1, `${size}: ${n} ${n === "ground" ? "" : typed[n]}`);
      await until("the words after the pause", async () => (await word(page).count()) === 1);
      await settled(page);
      assert.equal(await word(page).innerText(), "Measured");
      await t.context.close();
      assert.deepEqual(t.faults, []);

      // The words of the end are longer, and Play stays under the pointer that goes for it.
      for (const lines of [["x' = a x^2 - x"], ["x'' = 0", "y'' = -a", "y >= 0"]]) {
        const other = await begun(size, "light", fileOf(lines, { a: 0.5, "x(0)": 1, "y(0)": 1, "x'(0)": 1, "y'(0)": 1 }));
        const places = () => other.page.evaluate(() => [".play", "[role=application]"].map((s) => [document.querySelector(s).getBoundingClientRect()].map((r) => [r.left, r.top, r.width, r.height].map(Math.round).join()).join()).join(" | "));
        const before = await places();
        const slider = other.page.getByRole("slider", { name: "Parameter a" });
        await slider.focus();
        const during = new Set();
        for (let i = 0; i < 20; i++) {
          await slider.press("PageUp");
          during.add(await places());
        }
        await settled(other.page);
        during.add(await places());
        assert.match(await line(other.page).locator(".rest").innerText(), /unbounded near|ends at/);
        assert.deepEqual([...during], [before], `${size}: ${lines}`);
        await other.context.close();
        assert.deepEqual(other.faults, []);
      }
    }
  },

  async "simulate: on phones the sign of work and Stop make no line higher, and no path ends under the name of an axis"() {
    for (const size of ["phone", "small-phone"]) {
      const t = await begun(size, "light", fileOf(["x' = -100000 a (x - cos t)"], { a: 1, "x(0)": 1 }));
      const { page } = t;
      const places = () => page.evaluate(() => [".play", "[role=application]"].map((s) => [document.querySelector(s).getBoundingClientRect()].map((r) => [r.top, r.height].map(Math.round).join()).join()).join(" | "));
      const before = await places();
      await page.evaluate(() => {
        window.seen = new Set();
        window.stops = new Set();
        requestAnimationFrame(function step() {
          window.seen.add([".play", "[role=application]"].map((s) => [document.querySelector(s).getBoundingClientRect()].map((r) => [r.top, r.height].map(Math.round).join()).join()).join(" | "));
          const stop = document.querySelector("[data-test=line] [aria-label=Stop]")?.getBoundingClientRect();
          // A finger finds it on more than what is seen.
          if (stop) for (const y of [stop.top - 5, stop.bottom + 5]) window.stops.add(document.elementFromPoint(stop.left + stop.width / 2, y)?.closest("button")?.ariaLabel ?? "nothing");
          requestAnimationFrame(step);
        });
      });
      const slider = page.getByRole("slider", { name: "Parameter a" });
      await slider.focus();
      for (let i = 0; i < 3; i++) await slider.press("PageUp");
      await line(page).getByRole("button", { name: "Stop" }).waitFor();
      await settled(page);
      assert.deepEqual(await page.evaluate(() => [...window.seen]), [before], size);
      assert.deepEqual(await page.evaluate(() => [...window.stops]), ["Stop"], size);
      await t.context.close();
      assert.deepEqual(t.faults, []);
    }
    for (const size of ["computer", "tablet", "phone", "small-phone", { width: 320, height: 568 }]) {
      for (const [lines, letters] of [[["x' = -x"], { "x(0)": 1 }], [["h' = -0.5 sqrt(h)", "h >= 0.001"], { "h(0)": 1 }], [["x' = -1/(2x)"], { "x(0)": 1 }]]) {
        const t = await begun(size, "light", fileOf(lines, letters));
        const { page } = t;
        // The moment is the lowest and last thing that is drawn on its canvas.
        const over = await page.evaluate(() => {
          const moment = [...document.querySelectorAll("[role=application] canvas")].at(-1);
          const area = moment.getBoundingClientRect();
          const ratio = moment.width / area.width;
          const name = document.querySelector(".axis.right").getBoundingClientRect();
          const [left, top] = [name.left - area.left, name.top - area.top].map((v) => Math.floor(v * ratio));
          const { data } = moment.getContext("2d").getImageData(left, top, moment.width - left, moment.height - top);
          let inside = 0;
          for (let i = 3; i < data.length; i += 4) inside += data[i] > 0;
          return inside;
        });
        // A hair of the time line may pass it.
        assert.ok(over < 130, `${JSON.stringify(size)}, ${lines}: ${over} pixels of the moment under the name of the axis`);
        await t.context.close();
        assert.deepEqual(t.faults, []);
      }
    }
  },

  async "simulate: a pole at a row stops neither the picture nor the details"() {
    for (const [lines, letters] of [[["x' = 1", "q = 1/(x - 1)"], { "x(0)": 0 }], [["x' = -x", "q = 1/(t - 5)"], { "x(0)": 1 }]]) {
      const t = await begun("computer", "light", fileOf(lines, letters));
      const { page } = t;
      assert.match(await line(page).locator(".claim").innerText(), /Preview[^]*q has no value at t = [15]/);
      await openDetails(t);
      assert.match(await page.getByRole("group", { name: "Properties of the run" }).innerText(), /Largest change from the start/);
      await t.context.close();
      assert.deepEqual(t.faults, []);
    }
  },

  async "simulate: a stopped comparison is not being compared, and rows too far apart are no result"() {
    const t = await open("computer", "light", { store: { project: fileOf(["x'' = -36000000 x"], { "x(0)": 1, "x'(0)": 0 }, ["end = 40"]) } });
    const { page, press } = t;
    const rest = () => line(page).locator(".claim").innerText();
    await until("the comparison", () => page.locator('[data-test=line] .work').innerHTML().then((h) => h.includes("Comparing with a finer run")).catch(() => false), 20000);
    const focused = () => page.evaluate(() => document.activeElement?.ariaLabel || document.activeElement?.className || "nothing");
    await line(page).getByRole("button", { name: "Stop" }).press("Enter");
    await until("the keyboard at Go on", async () => (await focused()) === "Go on");
    await page.keyboard.press("Enter");
    await until("the keyboard in the line", async () => /claim/.test(await focused()));
    await press(line(page).getByRole("button", { name: "Stop" }));
    await openDetails(t);
    assert.match(await statement(page).innerText(), /The comparison with a finer run was stopped\. Nothing is known about the error\./);
    assert.doesNotMatch(await page.locator("body").innerText(), /being compared/);
    assert.match(await rest(), /Preview\s+rows too far apart,\s+not compared/);
    await page.keyboard.press("Control+e");
    const text = await (await caption(t, page.getByRole("dialog", { name: "Export figure" }))).inputValue();
    assert.match(text, /was stopped\..*the line joins 2,001 rows/);
    await t.context.close();
    assert.deepEqual(t.faults, []);

    // A run that was stopped on its way ends in the caption where its last row is.
    const half = await open("computer", "light", { store: { project: fileOf(["x'' = -x"], { "x(0)": 1, "x'(0)": 0 }, ["end = 60", "longest-step = 0.000002"]) } });
    await half.press(line(half.page).getByRole("button", { name: "Stop" }));
    await settled(half.page);
    assert.match(await line(half.page).locator(".claim").innerText(), /Preview\s+stopped/);
    await half.page.keyboard.press("Control+e");
    const said = await (await caption(half, half.page.getByRole("dialog", { name: "Export figure" }))).inputValue();
    const [, last] = /, t from 0 to (\d+(?:\.\d+)?) of 60\. Preview: The run was stopped at t = /.exec(said) ?? [];
    assert.ok(Number(last) > 0 && Number(last) < 60, said);
    await half.context.close();

    // 101 Hz at a hundred rows per second would be a clean curve with one period in a second.
    const fast = await begun("phone", "light", fileOf(["x'' = -(202 pi)^2 x"], { "x(0)": 1, "x'(0)": 0 }));
    assert.match(await line(fast.page).locator(".claim").innerText(), /Preview\s+rows too far apart/);
    await picture(fast, "simulate-rows");
    await fast.context.close();
    assert.deepEqual([...t.faults, ...fast.faults], []);
  },

  async "simulate: on phones no handle and no end of the path lies under a tool, and only tools that can be used are there"() {
    for (const [size, text, tools] of [["phone", orbit, 1], ["small-phone", orbit, 1], [{ width: 320, height: 568 }, orbit, 1], ["small-phone", pendulum, 2], ["small-phone", lorenz, 1]]) {
      const t = await begun(size, "light", text, { hasTouch: true, isMobile: true });
      const { page } = t;
      assert.equal(await page.getByRole("group", { name: "Tools" }).getByRole("button").count(), tools);
      assert.equal(await page.getByRole("group", { name: "Tools" }).locator(":disabled").count(), 0);
      const look = () =>
        page.evaluate(() =>
          [...document.querySelectorAll(".handle")].map((b) => {
            const r = b.getBoundingClientRect();
            const on = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
            return b.contains(on) ? "" : `${b.ariaLabel} below ${on?.closest("button")?.ariaLabel ?? on?.className}`;
          }).filter(Boolean),
        );
      assert.deepEqual(await look(), [], JSON.stringify(size));
      await choose(t, "right", "t");
      // The moment at the end of the run is beside the tools and not under them.
      const free = await page.evaluate(() => {
        const box = document.querySelector(".tools").getBoundingClientRect();
        const all = document.querySelectorAll("[role=application] canvas");
        const moment = all[all.length - 1];
        const area = moment.getBoundingClientRect();
        const ratio = moment.width / area.width;
        const { data, width } = moment.getContext("2d").getImageData(0, 0, moment.width, moment.height);
        let inside = 0;
        for (let y = Math.ceil((box.top - area.top) * ratio); y < (box.bottom - area.top) * ratio; y++) for (let x = Math.ceil((box.left - area.left) * ratio); x < Math.min(width, (box.right - area.left) * ratio); x++) if (data[4 * (y * width + x) + 3] > 0) inside++;
        return inside;
      });
      // A hair of the time line may pass it.
      assert.ok(free < 400, `${JSON.stringify(size)}: ${free} pixels of the moment under the tools`);
      await t.context.close();
      assert.deepEqual(t.faults, []);
    }
  },

  async "simulate: a halted run goes on, and a saved one goes on in another page where it was"() {
    // Steps so short that the run takes many seconds on any device.
    const t = await begun("computer", "light", orbit);
    const { page, press } = t;
    await details(t, async (panel) => {
      await panel.getByRole("checkbox", { name: "Longest step: automatic" }).uncheck();
      await panel.getByRole("textbox", { name: "Longest step", exact: true }).fill("0.000002");
      await panel.getByRole("textbox", { name: "Longest step", exact: true }).press("Enter");
    });
    await press(line(page).getByRole("button", { name: "Stop" }));
    const share = async () => page.evaluate(() => getComputedStyle(document.querySelector(".track")).getPropertyValue("--computed"));
    await settled(page);
    const held = await share();
    await page.waitForTimeout(200);
    assert.equal(await share(), held);
    assert.equal(await word(page).innerText(), "Preview");
    await page.keyboard.press("Escape");
    const file = await download(t, () => page.keyboard.press("Control+s"));
    const text = file.bytes.toString("utf8");
    assert.match(text, /\n\[run\]\nbytes = \d+\ndata = /);
    await press(page.getByRole("button", { name: "Close the message" }));
    await press(line(page).getByRole("button", { name: "Go on" }));
    await until("the run to go on", async () => (await share()) !== held || (await word(page).innerText()) === "Measured");
    await press(line(page).getByRole("button", { name: "Stop" })).catch(() => {});
    // The same file in a fresh page: it does not begin at the start.
    const other = await open("computer");
    const choice = other.page.waitForEvent("filechooser");
    await other.page.keyboard.press("Control+o");
    await (await choice).setFiles({ name: "run.cartesian", mimeType: "text/plain", buffer: file.bytes });
    await other.page.getByRole("application", { name: /^Run/ }).waitFor();
    await until("the saved rows", () => other.page.evaluate((held) => parseFloat(getComputedStyle(document.querySelector(".track")).getPropertyValue("--computed")) >= parseFloat(held) - 0.01, held), 4000);
    for (const { context, faults } of [t, other]) {
      await context.close();
      assert.deepEqual(faults, []);
    }
  },

  async "simulate: a figure as SVG and PNG, and the values of the run as a table"() {
    const t = await begun("computer", "light", pendulum);
    const { page, press } = t;
    await page.evaluate(() => document.activeElement?.blur());
    await page.keyboard.press("Control+e");
    const dialog = page.getByRole("dialog", { name: "Export figure" });
    const text = await (await caption(t, dialog)).inputValue();
    assert.match(text, /^θ″ = .*with b = 0\.2, g = 9\.81, l = 1, θ\(0\) = 2, θ′\(0\) = 0\. θ′ over θ, t from 0 to 20\. Measured: Largest difference at the rows to a run with a hundredth of the tolerance: .*No bound of the error.* steps; the line joins 2,001 rows\. Engine /);
    await dialog.getByRole("checkbox", { name: "Values of the run as CSV" }).check();
    await dialog.getByRole("checkbox", { name: "System as LaTeX" }).check();
    await accessible(t, "the export of a run");
    await picture(t, "simulate-export");
    const files = [];
    page.on("download", (f) => files.push(f));
    await press(dialog.getByRole("button", { name: "Save SVG" }));
    await until("five files", () => files.length === 5);
    const { readFileSync } = await import("node:fs");
    const read = async (ending) => readFileSync(await files.find((f) => f.suggestedFilename().endsWith(`.${ending}`)).path());
    const svg = (await read("svg")).toString("utf8");
    assert.match(svg, /^<svg [^>]*width="86mm"/);
    assert.ok(svg.includes("<desc>θ″ = ") && !/NaN|dasharray/.test(svg));
    const table = (await read("csv")).toString("utf8").trim().split("\n").filter((l) => !l.startsWith("#"));
    assert.deepEqual([table[0], table.length], ["t,θ,θ',E", 2002]);
    assert.deepEqual(table[1].split(",").slice(0, 3).map(Number), [0, 2, 0]);
    assert.match((await read("tex")).toString("utf8"), /\\theta''/);
    await page.keyboard.press("Control+e");
    await press(dialog.getByRole("radio", { name: "PNG" }));
    files.length = 0;
    await press(dialog.getByRole("button", { name: "Save PNG" }));
    await until("the picture", () => files.some((f) => f.suggestedFilename().endsWith(".png")));
    const png = await read("png");
    assert.deepEqual([...png.subarray(1, 4)].map((c) => String.fromCharCode(c)).join(""), "PNG");
    assert.equal(png.readUInt32BE(16), Math.round((86 / 25.4) * 300));
    await t.context.close();
    assert.deepEqual(t.faults, []);
  },

  async "simulate: everything is reached with the keyboard alone"() {
    const t = await begun("computer", "light", pendulum);
    const { page } = t;
    await plot(page).focus();
    await page.keyboard.press("Home");
    assert.equal(await now(page), 0);
    await page.keyboard.press("PageUp");
    await page.keyboard.press("ArrowRight");
    assert.equal(await now(page), 1.1);
    await page.keyboard.press("Space");
    await until("the time to go", async () => (await now(page)) > 1.3);
    await page.keyboard.press("Space");
    // The view: with Shift, and zoom. F shows the whole path again.
    const ticks = () => page.evaluate(() => document.querySelector("[role=application] canvas").toDataURL());
    await settled(page);
    const first = await ticks();
    await page.keyboard.press("Shift+ArrowLeft");
    await page.keyboard.press("+");
    await settled(page);
    assert.notEqual(await ticks(), first);
    await page.keyboard.press("f");
    await settled(page);
    assert.equal(await ticks(), first);
    // From the picture on: the handle, both axes, the tools, the line.
    const names = [];
    for (let i = 0; i < 16; i++) {
      await page.keyboard.press("Tab");
      names.push(await page.evaluate(() => document.activeElement.getAttribute("aria-label") ?? document.activeElement.innerText));
    }
    const order = ["Start: θ", "Upright axis", "Axis to the right", "Whole path", "Path", "Directions", "Play", "Time", "End of the run", "Speed"].map((n) => names.findIndex((m) => m.includes(n)));
    assert.ok(order.every((at, i) => at >= 0 && (i === 0 || at > order[i - 1])), `${order} in ${names}`);
    // Lines change places with Alt and the arrows, and Undo brings them back.
    await page.getByRole("button", { name: /^Edit formula 2/ }).focus();
    await page.keyboard.press("Alt+ArrowUp");
    await until("the other order", async () => (await row(page, 1).getByRole("button", { name: /^Edit formula 1: E/ }).count()) === 1);
    await page.keyboard.press("Control+z");
    await until("the former order", async () => (await row(page, 1).getByRole("button", { name: /^Edit formula 1: θ/ }).count()) === 1);
    await t.context.close();
    assert.deepEqual(t.faults, []);
  },

  async "simulate: several lines are pasted at once, and a line is deleted and brought back"() {
    const t = await begun("computer", "light", empty);
    const { page, press } = t;
    await lineField(page, 1).focus();
    await page.evaluate(() => {
      const data = new DataTransfer();
      data.setData("text", "x' = v\r\nv' = -x\n\nE = x^2 + v^2");
      document.activeElement.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
    });
    await lineField(page, 3).press("Escape");
    assert.match(await settled(page), /^Run, v over x\. Measured/);
    await press(page.getByRole("button", { name: "More for formula 3" }));
    await press(page.getByRole("menuitem", { name: "Delete" }));
    assert.equal(await page.locator("ul[aria-label=System] > li").count(), 2);
    await press(page.getByRole("button", { name: "Undo", exact: true }).last());
    assert.equal(await page.locator("ul[aria-label=System] > li").count(), 3);
    await t.context.close();
    assert.deepEqual(t.faults, []);
  },

  async "simulate: no work per refresh that grows with the run"() {
    const t = await begun("computer", "light", fileOf(["x' = 10 (y - x)", "y' = x (28 - z) - y", "z' = x y - 8z/3"], {}, ["end = 40", "rows = 20000"]));
    const { page, press } = t;
    await page.evaluate(() => {
      const { lineTo } = CanvasRenderingContext2D.prototype;
      window.drawn = 0;
      window.most = 0;
      CanvasRenderingContext2D.prototype.lineTo = function (...a) {
        window.drawn++;
        return lineTo.apply(this, a);
      };
      requestAnimationFrame(function look() {
        window.most = Math.max(window.most, window.drawn);
        window.drawn = 0;
        requestAnimationFrame(look);
      });
    });
    await press(page.getByRole("button", { name: "Play", exact: true }));
    await until("the played path", async () => (await now(page)) > 1);
    await page.evaluate(() => (window.most = 0));
    await page.waitForTimeout(1000);
    const most = await page.evaluate(() => window.most);
    assert.ok(most > 0 && most < 2500, `${most} pieces of 20,000 in one refresh`);
    await t.context.close();
    assert.deepEqual(t.faults, []);
  },

  async "simulate: every arrangement, and text twice as large"() {
    const sizes = [{ width: 1440, height: 900 }, { width: 800, height: 1100 }, { width: 740, height: 360 }, { width: 320, height: 568 }, { width: 390, height: 844 }];
    for (const viewport of sizes) {
      for (const text of [1, 2]) {
        if (text === 2 && viewport.height < 500) continue;
        const t = await open(viewport, "light", { store: { project: orbit, ...(text === 2 ? { settings: JSON.stringify({ textSize: 2 }) } : {}) } });
        const { page } = t;
        await page.getByRole("application", { name: /^Run/ }).waitFor();
        await settled(page);
        const where = `${viewport.width} x ${viewport.height}, text ${text}`;
        assert.ok((await overflow(page)) <= 0, where);
        assert.equal(await word(page).innerText(), "Measured", where);
        // Nothing of the line lies on something else or goes over its end.
        const boxes = await page.evaluate(() => {
          const line = document.querySelector("[data-test=line]");
          return [line, ...line.querySelectorAll(".claim, .play, .track, .time")].map((e) => e.getBoundingClientRect()).filter((r) => r.width > 0).map(({ left, right, top, bottom }) => ({ left, right, top, bottom }));
        });
        const [whole, ...parts] = boxes;
        for (const p of parts) assert.ok(p.left >= whole.left - 1 && p.right <= whole.right + 1, `${where}: ${JSON.stringify([whole, p])}`);
        parts.forEach((a, i) => parts.slice(i + 1).forEach((b) => assert.ok(a.right <= b.left + 1 || b.right <= a.left + 1 || a.bottom <= b.top + 1 || b.bottom <= a.top + 1, `${where}: ${JSON.stringify([a, b])}`)));
        if (pictures) await page.screenshot({ path: `${pictures}/simulate-${viewport.width}x${viewport.height}-${text}.png` });
        await t.context.close();
        assert.deepEqual(t.faults, []);
      }
    }
  },

  async "simulate: beside open details the line has room for the track, and what gives way is in the details"() {
    for (const width of [1024, 1100, 1200, 1440]) {
      const t = await begun({ width, height: 768 }, "light", lorenz);
      const { page } = t;
      await openDetails(t);
      await settled(page);
      const { line: whole, parts } = await page.evaluate(() => {
        const line = document.querySelector("[data-test=line]");
        const box = (e) => (({ left, right }) => [left, right])(e.getBoundingClientRect());
        return { line: box(line), parts: [...line.querySelectorAll(".claim, .play, .back, .track, .time, .speed")].filter((e) => e.checkVisibility()).map((e) => [e.className.split(" ")[0], ...box(e)]) };
      });
      const where = `${width}: ${JSON.stringify([whole, parts])}`;
      parts.forEach(([, left, right], i) => assert.ok(left >= whole[0] && right <= whole[1] + 1 && (i === 0 || left >= parts[i - 1][2] - 1), where));
      const track = parts.find(([name]) => name === "track");
      assert.ok(track[2] - track[1] >= 60, where);
      await page.getByRole("combobox", { name: "Speed" }).waitFor();
      await t.context.close();
      assert.deepEqual(t.faults, []);
    }
  },

  async "simulate: a run that came with a file is still in it if the file is saved before anybody looks at the run"() {
    const t = await begun("computer", "light", orbit);
    const first = (await download(t, () => t.page.keyboard.press("Control+s"))).bytes.toString("utf8");
    const other = await open("computer");
    const choice = other.page.waitForEvent("filechooser");
    await other.page.keyboard.press("Control+o");
    await (await choice).setFiles({ name: "run.cartesian", mimeType: "text/plain", buffer: Buffer.from(first.replace("picture = simulate", "picture = plane")) });
    await until("the project", async () => /Orbit|Test/.test(await other.page.getByRole("banner").innerText()));
    const again = (await download(other, () => other.page.keyboard.press("Control+s"))).bytes.toString("utf8");
    const state = (text) => text.slice(text.indexOf("[run]")).trim();
    assert.ok(state(first).length > 1000);
    assert.equal(state(again), state(first));
    for (const { context, faults } of [t, other]) {
      await context.close();
      assert.deepEqual(faults, []);
    }
  },

  async "simulate: few words at rest"() {
    for (const size of ["computer", "phone"]) {
      const t = await begun(size, "light", pendulum);
      const words = await t.page.evaluate(() => {
        const seen = (e) => e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) && !e.closest(".hidden-text, math, .inspector, header, [role=banner], .places, button[aria-haspopup] .names");
        const found = [];
        const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        while (walk.nextNode()) if (walk.currentNode.data.trim() && seen(walk.currentNode.parentElement)) found.push(...(walk.currentNode.data.match(/\p{L}{2,}/gu) ?? []));
        return found;
      });
      assert.deepEqual(words, ["Measured", "max"]);
      await t.context.close();
    }
  },
};
