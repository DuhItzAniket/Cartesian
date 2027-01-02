// Tests of the shorter form and the derivative of an equation, which stand below its row.
import assert from "node:assert/strict";
import {
  accessible, add, ANDROID, download, edit, field, finish, isPhone, line, open, openApplication, overflow, picture, plot, settled, until,
} from "./browser-tools.mjs";
import { cutTexts, visibleWords } from "./browser-form.mjs";

const block = (page) => page.getByTestId("algebra");
const row = (page, n) => page.locator("ul[aria-label=Equations] > li").nth(n - 1);
const more = (page, n) => page.getByRole("button", { name: `More for equation ${n}` });
async function choose(t, n, item) {
  await t.press(more(t.page, n));
  await t.press(t.page.getByRole("menuitem", { name: item, exact: true }));
}
/** A formula as one line of plain characters, without the signs that nobody sees. */
const plain = async (locator) => (await locator.innerText()).normalize("NFKC").replace(/[\s\u2061\u2062]/g, "").replaceAll("\u2212", "-");
const result = (page) => plain(block(page).getByTestId("result"));
const conditions = (page) => plain(block(page).getByTestId("conditions"));
const fold = (page) => block(page).locator("button[aria-expanded]");
const undo = (t) => t.press(t.page.getByRole("button", { name: "Undo", exact: true }).first());
const texts = (page) => page.locator("ul[aria-label=Equations] > li .line[title]").evaluateAll((all) => all.map((e) => e.title));
/** Only one of the three words speaks about a result, and nobody has proved one here. */
const honest = async (page) => assert.doesNotMatch(await block(page).innerText(), /proved|verified|certified|simplest|simplified/i);

/** Every control of the block lies in the window, is large enough for a finger on touch screens, and is not covered. */
async function reachable(t, where) {
  const { page } = t;
  assert.equal(await overflow(page), 0);
  assert.deepEqual(await cutTexts(page), [], `${where} at ${t.name}`);
  for (const button of await block(page).getByRole("button").all()) {
    await button.scrollIntoViewIfNeeded();
    const { box, on, name } = await button.evaluate((e) => {
      const r = e.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return { box: [r.left, r.right, r.width, r.height], on: e.contains(top), name: e.ariaLabel ?? e.textContent };
    });
    assert.ok(on && box[0] >= 0 && box[1] <= page.viewportSize().width, `${where}: ${name} ${box}`);
    if (t.touch) assert.ok(Math.min(box[2], box[3]) >= 36 && box[3] >= (isPhone(t.name) || t.name === "tablet" ? 36 : 28), `${where}: ${name} is ${box[2]} x ${box[3]}`);
  }
  // The curve stays in sight, whatever stands below its equation.
  const seen = await plot(page).boundingBox();
  assert.ok(seen.height >= 0.35 * page.viewportSize().height, `${where}: the picture is ${seen.height} high`);
}

export const algebraFlows = {
  async "simplify: the result with its condition, Replace and Add, each one step of undo"(t) {
    const { page, press } = t;
    await add(t, "y = 1/x - 1/x");
    await settled(page);
    await choose(t, 1, "Simplify");
    await block(page).getByText("1 step", { exact: true }).waitFor();
    assert.equal(await result(page), "y=0");
    // What the former expression needed stands behind the result without a question.
    assert.equal(await conditions(page), "x≠0");
    assert.equal(await block(page).evaluate((e) => e === document.activeElement && e.getAttribute("aria-label")), "Equation 1 simplified");
    assert.equal((await block(page).locator("[id^=algebra-]").textContent()).replace(/\s+/g, " ").trim(), "y = 0 where x ≠ 0. 1 step");
    assert.deepEqual(await visibleWords(page, "[data-test=algebra]"), ["step", "Replace", "Add"]);
    await settled(page);
    assert.ok((await visibleWords(page)).length <= 14, (await visibleWords(page)).join(" "));
    await honest(page);
    await reachable(t, "a result");
    await picture(t, "40-simplified");
    await accessible(t, "a simplified equation");

    await press(block(page).getByRole("button", { name: "Replace" }));
    await block(page).waitFor({ state: "detached" });
    assert.match(await settled(page), /Equation 1: y = 0/);
    assert.deepEqual(await texts(page), ["y = 0"]);
    // The formula alone cannot carry the condition, so the message says it once more.
    const notice = line(page).getByTestId("notice");
    await notice.getByText("Equal where x ≠ 0; drawn elsewhere too.").waitFor();
    assert.ok(await more(page, 1).evaluate((e) => e === document.activeElement), "the focus stays with the equation");
    await picture(t, "40-replaced");
    await press(notice.getByRole("button", { name: "Undo" }));
    assert.deepEqual(await texts(page), ["y = 1/x - 1/x"]);
    assert.equal(await block(page).count(), 0, "what was taken over does not come back");

    await choose(t, 1, "Simplify");
    await press(block(page).getByRole("button", { name: "Add" }));
    await notice.getByText("Equal where x ≠ 0; drawn elsewhere too.").waitFor();
    assert.deepEqual(await texts(page), ["y = 1/x - 1/x", "y = 0"]);
    assert.ok(await more(page, 2).evaluate((e) => e === document.activeElement), "the focus goes to the new equation");
    await undo(t);
    assert.deepEqual(await texts(page), ["y = 1/x - 1/x"]);
  },

  async "simplify: the steps as formulas, left minus right side as F, and the certificate as a file"(t) {
    const { page, press } = t;
    await add(t, "x^2 + 2x = 2x + 9 - y^2");
    await settled(page);
    await choose(t, 1, "Simplify");
    await fold(page).waitFor();
    assert.equal(await result(page), "x2-9+y2=0");
    assert.equal(await block(page).getByTestId("conditions").count(), 0);
    const count = Number((await fold(page).innerText()).match(/^(\d+) steps$/)[1]);
    assert.ok(count > 6);
    assert.equal(await block(page).getByRole("listitem").count(), 0, "folded at first");
    await press(fold(page));
    const steps = block(page).getByRole("listitem");
    // Two steps, a button for the others, and two. In front of them F, so that nobody takes its forms for the equation.
    assert.equal(await steps.count(), 6);
    assert.equal(await plain(steps.first()), "F=x2+2x-(2x+9-y2)");
    assert.match(await plain(steps.nth(1)), /^x2\+2x\+\(-\(2x\+9-y2\)\)a-b=a\+\(-b\)$/);
    assert.match(await plain(steps.last()), /^x2-9\+y2/);
    const sentence = block(page).getByText("Replayed by this application, not by Lean.");
    await sentence.waitFor();
    await honest(page);
    await settled(page);
    await page.waitForTimeout(100);
    // The result is still seen above its steps.
    const [top, seen] = [(await plot(page).boundingBox()).y, await block(page).getByTestId("result").boundingBox()];
    assert.ok(seen.y >= 48 && top >= 0 && seen.y + seen.height < page.viewportSize().height, JSON.stringify(seen));
    await picture(t, "41-steps");
    await reachable(t, "the steps");
    await accessible(t, "steps");
    await press(block(page).getByRole("button", { name: `Show ${count - 4} more steps` }));
    assert.equal(await steps.count(), count + 1);
    await reachable(t, "all steps");
    // For axioma-check: nothing but the steps, and no carriage return.
    const file = await download(t, () => press(block(page).getByRole("button", { name: "Certificate" })));
    const text = file.bytes.toString("utf8");
    assert.equal(file.name, "certificate equation 1.txt");
    assert.match(text, /^ORIG \(sub \(add .*\)\nOPT .*\nSTEPS (\d+)\n(STEP [^\n]* \| [^\n]* \| [^\n]*\n)+$/);
    assert.equal(text.match(/^STEP /gm).length, Number(text.match(/^STEPS (\d+)/m)[1]));
    assert.ok(text.match(/^STEP /gm).length >= count && !text.includes("\r"));
    assert.equal(await block(page).count(), 1, "the block stays while the file is saved");
  },

  async "derivative: compared with a second method, in the plane and in space"(t) {
    const { page, press } = t;
    await add(t, "y = a ln x + sin 3x");
    await settled(page);
    await choose(t, 1, "Derivative");
    await fold(page).waitFor();
    // A fraction is read with its parts in two lines.
    assert.match(await result(page), /^dydx=/);
    assert.equal(await conditions(page), "x>0");
    assert.match((await fold(page).innerText()).replace(/\s+/g, " "), /^Measured max Δ (?:0|[\d.]+( × 10\S+)?), \d\d points$/);
    await honest(page);
    await settled(page);
    await reachable(t, "a derivative");
    await picture(t, "42-derivative");
    await accessible(t, "a derivative");
    await press(fold(page));
    await block(page).getByText(/^Largest relative difference to a second method at these points, absolute where the formula is 0\. Elsewhere it can be larger\.$/).waitFor();
    await picture(t, "42-derivative-open");
    await accessible(t, "the comparison of a derivative");
    // A slider changes no formula.
    await page.getByRole("slider", { name: "Parameter a" }).focus();
    await page.keyboard.press("ArrowRight");
    await settled(page);
    assert.equal(await conditions(page), "x>0");
    await press(block(page).getByRole("button", { name: "Add" }));
    await line(page).getByTestId("notice").getByText("The derivative where x > 0; drawn elsewhere too.").waitFor();
    assert.match((await texts(page))[1], /^y = /);
    assert.match(await settled(page), /Equation 2: y = /);

    await press(page.getByRole("radio", { name: "Space", exact: true }));
    await add(t, "z = x^2 y + y");
    await settled(page);
    for (const [letter, slope] of [["x", "∂z∂x=2xy"], ["y", "∂z∂y=x2+1"]]) {
      await choose(t, 1, `Derivative in ${letter}`);
      await until(`the slope in ${letter}`, async () => (await block(page).count()) === 1 && (await result(page)) === slope);
    }
    await settled(page);
    await reachable(t, "a derivative in space");
    await picture(t, "42-derivative-space");
    await press(block(page).getByRole("button", { name: "Replace" }));
    assert.deepEqual(await texts(page), ["z = x^2 + 1"]);
    await settled(page);
    await undo(t);
    assert.deepEqual(await texts(page), ["z = x^2 y + y"]);
  },

  async "algebra: nothing shorter, a refusal, and a block that goes with its equation"(t) {
    const { page, press } = t;
    await add(t, "y = x/x");
    await settled(page);
    await choose(t, 1, "Simplify");
    await block(page).getByText("No shorter form found by ring rules", { exact: true }).waitFor();
    assert.deepEqual(await block(page).getByRole("button").evaluateAll((all) => all.map((e) => e.ariaLabel)), ["Close"]);
    await press(block(page).getByRole("button", { name: "Close" }));
    await block(page).waitFor({ state: "detached" });
    assert.ok(await more(page, 1).evaluate((e) => e === document.activeElement));

    await edit(t, 1, "y = (x^2+1)^2 - (x^2-1)^2");
    await field(page, 1).press("Escape");
    await settled(page);
    await choose(t, 1, "Simplify");
    await block(page).getByText("No shorter form found by ring rules, search stopped at its limit", { exact: true }).waitFor();
    await reachable(t, "nothing shorter");
    await picture(t, "43-unchanged");
    await accessible(t, "nothing shorter");
    // With the first letter of another text nothing is stated about the former one any more.
    await edit(t, 1, "y = cbrt x");
    await block(page).waitFor({ state: "detached" });
    await field(page, 1).press("Escape");
    await settled(page);
    await choose(t, 1, "Derivative");
    await block(page).getByText("No usable formula for this derivative.").waitFor();
    await reachable(t, "a refusal");
    await picture(t, "43-refused");
    await accessible(t, "a refused derivative");
    // The sign in the row is that of the curve, which has nothing to do with the refusal.
    assert.match(await row(page, 1).getByTestId("evidence").getByRole("img").getAttribute("aria-label"), /^Enclosed/);

    // Only a function has a derivative, and a text that cannot be read has nothing.
    await edit(t, 1, "x^2 + y^2 = 9 + 0");
    await field(page, 1).press("Escape");
    await settled(page);
    await press(more(page, 1));
    assert.equal(await page.getByRole("menuitem", { name: "Simplify" }).isEnabled(), true);
    assert.equal(await page.getByRole("menuitem", { name: /^Derivative/ }).count(), 0);
    await picture(t, "43-menu");
    await page.keyboard.press("Escape");
    // One block at a time, and it goes with its equation and its picture.
    await add(t, "y = x + x");
    await settled(page);
    await choose(t, 1, "Simplify");
    await until("the first block", async () => (await row(page, 1).getByTestId("algebra").count()) === 1);
    await choose(t, 2, "Simplify");
    await until("the second block", async () => (await row(page, 2).getByTestId("algebra").count()) === 1);
    assert.equal(await block(page).count(), 1);
    await press(page.getByRole("radio", { name: "Space", exact: true }));
    await press(page.getByRole("radio", { name: "Plane", exact: true }));
    await settled(page);
    assert.equal(await block(page).count(), 0);
  },
};

/** Searches that never end, in the worker of the page: no equation that is allowed takes long enough for a test. */
const endless = async (context) => {
  await context.addInitScript(() => {
    window.Worker = class extends Worker {
      postMessage(message, transfer) {
        const job = message.request && new DataView(message.request.buffer, message.request.byteOffset).getUint32(0, true);
        if (window.endless && (job === 10 || job === 11)) window.held = (window.held ?? 0) + 1;
        else super.postMessage(message, transfer);
      }
      terminate() {
        window.ended = (window.ended ?? 0) + 1;
        super.terminate();
      }
    };
  });
};

export const algebraSingle = {
  async "algebra with the keyboard only: the menu, the commands, the block and the way back"() {
    const t = await open("computer");
    const { page } = t;
    await add(t, "y = x(x+3) - 3x");
    await settled(page);
    await more(page, 1).focus();
    await page.keyboard.press("Enter");
    const focused = () => page.evaluate(() => document.activeElement.ariaLabel ?? document.activeElement.textContent.trim());
    await until("the menu", async () => (await focused()) === "Hide curve");
    for (let i = 0; i < 12 && (await focused()) !== "Simplify"; i++) await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Enter");
    await until("the block", async () => (await focused()) === "Equation 1 simplified");
    const order = [];
    for (let i = 0; i < 4; i++) {
      await page.keyboard.press("Tab");
      order.push(await focused());
    }
    assert.deepEqual(order, ["7 steps", "Replace", "Add", "Close"]);
    for (let i = 0; i < 3; i++) await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Enter");
    await block(page).getByRole("button", { name: "Show 3 more steps" }).waitFor();
    // Escape closes the block from anywhere in it, and the keys go on where they were.
    await page.keyboard.press("Escape");
    await block(page).waitFor({ state: "detached" });
    assert.equal(await focused(), "More for equation 1");
    // The same from the list of commands.
    await page.keyboard.press("Control+k");
    await page.keyboard.type("deriv");
    await page.getByRole("option", { name: "Derivative" }).waitFor();
    assert.equal(await page.getByRole("option").count(), 1);
    await page.keyboard.press("Enter");
    await until("the derivative", async () => (await focused()) === "Derivative of equation 1");
    assert.equal(await result(page), "dydx=2x");
    await finish(t);
  },

  async "algebra: a long result is seen whole at every size, the fold moves no button, and a form that is longer on paper is none"() {
    for (const size of ["computer", "tablet", { width: 900, height: 700 }, "phone", "small-phone"]) {
      const t = await open(size);
      const { page, press } = t;
      const where = JSON.stringify(size);
      await add(t, "(x^2 + y^2 - 1)^3 = x^2 y^3 + sin(3x) e^(-x/2) + 4x - x - 3x + 0 y");
      await settled(page);
      await choose(t, 1, "Simplify");
      await fold(page).waitFor();
      const shown = block(page).getByTestId("result");
      assert.equal(await shown.evaluate((e) => e.classList.contains("goes-on") || e.scrollWidth > e.clientWidth + 1), false, `${where}: ${await plain(shown)}`);
      const write = async (text) => {
        await edit(t, 1, text);
        await field(page, 1).press("Escape");
        await settled(page);
      };
      await press(block(page).getByRole("button", { name: "Close" }));
      await write("y = x^2 sin(3x) e^(-x/2) + ln x");
      await choose(t, 1, "Derivative");
      await fold(page).waitFor();
      await settled(page);
      assert.equal(await block(page).getByTestId("result").evaluate((e) => e.classList.contains("goes-on")), false, where);
      // An upright d beside a slanted letter, no fraction in an exponent, and no minus that leads a numerator.
      const form = await block(page).getByTestId("result").evaluate((e) => ({
        upright: [...e.querySelectorAll("mfrac mi[mathvariant=normal]")].map((m) => m.textContent).join(),
        raised: e.querySelectorAll("msup > :last-child mfrac, msup > :last-child .frac").length,
        led: [...e.querySelectorAll("mfrac > :first-child")].filter((m) => /^[\s\u2061\u2062]*\u2212/.test(m.textContent)).length,
      }));
      assert.deepEqual(form, { upright: "d,d", raised: 0, led: 0 }, where);
      const replace = block(page).getByRole("button", { name: "Replace" });
      const place = async () => {
        const [a, b] = [await replace.boundingBox(), await block(page).getByTestId("result").boundingBox()];
        return [a.x - b.x, a.y - b.y].map(Math.round);
      };
      const before = await place();
      await press(fold(page));
      await block(page).getByRole("button", { name: "Copy as LaTeX" }).waitFor();
      assert.deepEqual(await place(), before, `${where}: the button stays beside the result`);
      await write("(x^2+y^2-1)^3 = x^2 y^3 + (x+y)^2 - x^2 - 2x y - y^2");
      await choose(t, 1, "Simplify");
      await block(page).getByText("No shorter form found").first().waitFor();
      assert.equal(await block(page).getByRole("button", { name: "Replace" }).count(), 0);
      await finish(t);
    }
  },

  async "algebra: long work has a sign and Stop, and the engine goes on afterwards"() {
    for (const size of ["computer", "small-phone"]) {
      const t = await open(size, "light", { prepare: endless });
      const { page, press } = t;
      await add(t, "y = x + x");
      await settled(page);
      await page.evaluate(() => (window.endless = true));
      await choose(t, 1, "Simplify");
      await block(page).getByRole("img", { name: "Simplifying" }).waitFor();
      await reachable(t, "a long search");
      await picture(t, "44-working");
      await accessible(t, "a long search");
      const before = await page.evaluate(() => window.ended ?? 0);
      await press(block(page).getByRole("button", { name: "Stop" }));
      await block(page).waitFor({ state: "detached" });
      assert.equal(await page.evaluate(() => window.ended), before + 1, "nobody computes for an answer that nobody wants");
      // An equation that changes ends its search as well.
      await choose(t, 1, "Derivative");
      await block(page).getByRole("img", { name: "Deriving" }).waitFor();
      await edit(t, 1, "y = x + x + 1");
      await until("the end of the search", async () => (await page.evaluate(() => window.ended)) === before + 2);
      await page.evaluate(() => (window.endless = false));
      await field(page, 1).press("Escape");
      assert.match(await settled(page), /Equation 1: y = x \+ x \+ 1/);
      await choose(t, 1, "Simplify");
      await until("the result", async () => (await block(page).count()) === 1 && (await fold(page).count()) === 1);
      assert.equal(await result(page), "y=2x+1");
      await finish(t);
    }
  },

  async "algebra with large text on phones: nothing is cut off, and everything can be pressed"() {
    for (const size of ["phone", "small-phone"]) {
      const t = await open(size, "light", { store: { settings: JSON.stringify({ textSize: 2 }) } });
      const { page, press } = t;
      await add(t, "y = sqrt(x) - sqrt(x) + 1/(x+1) - 1/(x+1) + 2x");
      await settled(page);
      await choose(t, 1, "Simplify");
      await fold(page).waitFor();
      assert.equal(await conditions(page), "x≥0,x+1≠0");
      await press(fold(page));
      await settled(page);
      assert.equal(await overflow(page), 0);
      assert.deepEqual(await cutTexts(page), []);
      await picture(t, "45-large-text");
      await press(block(page).getByRole("button", { name: "Replace" }));
      await until("the new equation", async () => (await texts(page))[0] === "y = 2*x");
      await finish(t);
    }
  },

  async "algebra in the application: Back closes the block, and the certificate goes into a file"() {
    const t = await openApplication("phone", { userAgent: ANDROID });
    const { page, press } = t;
    await add(t, "y = 2x + 3x");
    await settled(page);
    await choose(t, 1, "Simplify");
    await press(fold(page));
    await press(block(page).getByRole("button", { name: "Certificate" }));
    await line(page).getByTestId("notice").getByText("Saved: certificate equation 1.txt.").waitFor();
    assert.match(t.disk.get("certificate equation 1.txt"), /^ORIG .*\nOPT \(mul \(int 5\) \(var x\)\)\nSTEPS 2\n/);
    assert.deepEqual(await t.back(), { left: false });
    await block(page).waitFor({ state: "detached" });
    await finish(t);
  },

  async "algebra with six equations: Add says that there is no room, and the result stays"() {
    const t = await open("computer");
    const { page, press } = t;
    for (let i = 1; i <= 6; i++) await add(t, `y = x + x + ${i}`);
    await settled(page);
    await choose(t, 6, "Simplify");
    await press(block(page).getByRole("button", { name: "Add" }));
    await line(page).getByTestId("notice").getByText("The plane holds 6 equations. Delete one to add another.").waitFor();
    assert.equal(await result(page), "y=2x+6");
    await finish(t);
  },
};
