// The picture of data in the browser: every flow at every size, and tests that need one size only.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { accessible, caption as captionOf, command, download, field, finish, isPhone, line, open, openDetails, overflow, picture, plot, root, saved, settled, until } from "./browser-tools.mjs";

/** The columns of a case of testdata/laws.txt as a file. */
const stored = (name) => {
  const text = readFileSync(join(root, "testdata/laws.txt"), "utf8").replaceAll("\r", "");
  const columns = text.split(/^case /m).find((part) => part.startsWith(`${name}\n`)).split("\n").slice(1).filter((l) => /^[-\d]/.test(l)).map((l) => l.split(" "));
  return columns[0].map((_, i) => columns.map((c) => c[i]).join(",")).join("\n");
};
const boyle = /^Boyle 1662/;

/** Opens the picture of the data of a new project. */
async function atData(t) {
  await command(t, "New project");
  // The open line for an equation hides the pictures on phones.
  await field(t.page, 1).press("Escape");
  await t.press(t.page.getByRole("radio", { name: "Data", exact: true }));
  await settled(t.page);
}
async function openFile(t, name, text) {
  const [chooser] = await Promise.all([t.page.waitForEvent("filechooser"), t.press(t.page.getByRole("button", { name: "Open data" }))]);
  await chooser.setFiles({ name, mimeType: "text/csv", buffer: Buffer.from(text) });
}
const findLaw = (t) => t.press(t.page.getByRole("button", { name: "Find law", exact: true }));
const laws = (page) => page.getByRole("list", { name: "Laws" }).getByRole("listitem");
const points = (page) => page.getByRole("button", { name: /^[\d,]+ points?$/ });
/** Waits for the answer of a search, whatever it is. */
async function answered(t) {
  await until("the answer", async () => (await line(t.page).locator(".word").count()) === 1, 60_000);
  return settled(t.page);
}
const cell = (page, letter, row) => page.getByRole("textbox", { name: `${letter}, row ${row}`, exact: true });
const words = async (page) => (await line(page).locator(".claim").innerText()).replace(/\s+/g, " ");

/** What the page says about its picture, and pixels of the curve: in its full colour, and in a part of it. */
const seen = (page) =>
  page.evaluate(() => {
    const frame = document.querySelector("[role=application]");
    const canvas = frame.querySelector("canvas");
    const { view, size, strip } = JSON.parse(frame.dataset.seen);
    const colour = (name) => [1, 3, 5].map((i) => Number.parseInt(document.documentElement.style.getPropertyValue(`--${name}`).trim().slice(i, i + 2), 16));
    const [full, paper] = [colour("curve1"), colour("paper")];
    const pale = full.map((v, k) => 0.4 * v + 0.6 * paper[k]);
    const { data } = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
    const ratio = canvas.width / size.width;
    const at = { full: [], pale: [] };
    for (let i = 0; i < data.length; i += 4) {
      const place = [((i / 4) % canvas.width) / ratio, Math.floor(i / 4 / canvas.width) / ratio];
      if (full.every((v, k) => data[i + k] === v)) at.full.push(place);
      else if (pale.every((v, k) => Math.abs(data[i + k] - v) <= 1.5)) at.pale.push(place);
    }
    return { view, size, strip, ...at };
  });
const placeOf = ({ view, size }, x, y) => [((x - view.xMin) / (view.xMax - view.xMin)) * size.width, ((view.yMax - y) / (view.yMax - view.yMin)) * size.height];
const pairsOf = (text) => text.split("\n").map((l) => l.split(",").map(Number));

export const dataFlows = {
  async "data: the law of Boyle from its points to the plane"(t) {
    const { page } = t;
    await atData(t);
    assert.equal(await plot(page).getAttribute("aria-label"), "Plot without data");
    await picture(t, "40-data-empty");
    await accessible(t, "data, empty");
    await t.press(page.getByRole("button", { name: boyle }));
    assert.match(await settled(page), /^Plot, x from .* 25 points\.$/);
    assert.equal(await line(page).locator(".claim").count(), 0, "points alone claim nothing");
    await picture(t, "41-data-points");
    const tops = await page.locator(".first button").evaluateAll((all) => all.map((e) => Math.round(e.getBoundingClientRect().top)));
    assert.ok(tops.length === 3 && new Set(tops).size === 1, `table, file and search stand in one row: ${tops}`);
    await findLaw(t);
    assert.match(await answered(t), /25 points\. Curve: y = 1406\.9\/x\.$/);
    assert.equal(await words(page), "Measured rms 0.235, σ unknown");
    const first = laws(page).first();
    assert.equal(await first.getByRole("button").first().getAttribute("aria-label"), "Law 1, formula: y = 1406.9/x, R² 0.9999");
    assert.match(await first.innerText(), /R² 0\.9999/);
    // Without uncertainties even noise can come back as a law, so the row carries the sign and the limits as well.
    assert.equal(await first.getByRole("img").getAttribute("aria-label"), "Measured, rms 0.235, σ unknown");
    assert.equal(await laws(page).count(), 1, "the others stand behind one line");
    const at = await seen(page);
    const data = pairsOf(stored("boyle"));
    const places = data.map(([x, y]) => placeOf(at, x, y));
    let alone = 0;
    for (const [i, [x, y]] of data.entries()) {
      const [px, py] = places[i];
      assert.ok(px > 0 && py > 0 && px < at.size.width && py < at.size.height, `${x}, ${y} is in the picture`);
      // The rings lie on the curve. Where they touch each other, as on small screens, nothing of it is seen between them.
      if (places.some(([a, b], k) => k !== i && Math.hypot(a - px, b - py) < 13)) continue;
      alone++;
      assert.ok(at.full.some(([a, b]) => Math.hypot(a - px, b - py) < 6), `the curve passes the point ${x}, ${y}`);
    }
    assert.ok(alone >= 8, `${alone} points beside which the curve is seen`);
    // In its full strength between the points only.
    const [left, right] = [placeOf(at, 12, 0)[0], placeOf(at, 48, 0)[0]];
    assert.ok(at.full.every(([a]) => a > left - 1.5 && a < right + 1.5));
    assert.ok(at.pale.some(([a]) => a < left - 2) && at.pale.some(([a]) => a > right + 2), "paler outside");
    assert.ok(at.strip >= 50);
    await picture(t, "42-data-law");
    await accessible(t, "data, law");
    assert.equal(await overflow(page), 0);
    await t.press(page.getByRole("button", { name: /^\d+ more$/ }));
    assert.ok((await laws(page).count()) > 5);
    await picture(t, "43-data-laws");
    await t.press(laws(page).nth(1).getByRole("button").first());
    assert.match(await settled(page), /Curve: y = (?!1406\.9\/x)/);
    assert.match(await words(page), /another law fits better/);
    await t.press(laws(page).first().getByRole("button").first());
    await settled(page);

    await t.press(page.getByRole("button", { name: "Draw the law in the plane" }).first());
    assert.match(await settled(page), /Equation 1: y = a\/x/);
    await until("the slider", async () => (await page.getByRole("slider", { name: "Parameter a" }).count()) === 1);
    assert.equal(await page.getByRole("slider", { name: "Parameter a" }).getAttribute("aria-valuetext"), "1406.9040393239127");
    // The points are there as well, and a tool takes them away: a button on computers and tablets, an entry of More on phones.
    assert.match(await settled(page), /25 points of Boyle 1662\.$/);
    await command(t, "Points");
    assert.ok(!/points of/.test(await settled(page)));
    await command(t, "Points");
    await settled(page);
    await picture(t, "42-data-plane");
    // One step for each press of the tool, and one for the law and the plane together.
    for (let i = 0; i < 3; i++) await t.press(page.getByRole("button", { name: "Undo", exact: true }).first());
    assert.match(await settled(page), /25 points\. Curve: y = 1406\.9\/x\.$/);
  },

  async "data: points that no law describes"(t) {
    const { page } = t;
    await atData(t);
    await openFile(t, "peak.csv", stored("peak-not-in-list"));
    await settled(page);
    await findLaw(t);
    await answered(t);
    assert.equal(await words(page), "No law found");
    const text = () => page.evaluate(() => document.body.innerText + [...document.querySelectorAll("[aria-label], [title]")].map((e) => `${e.ariaLabel} ${e.title}`).join(" "));
    assert.ok(!/Measured|Enclosed/.test(await text()));
    assert.equal(await laws(page).count(), 0);
    assert.ok(!(await plot(page).getAttribute("aria-label")).includes("y ="));
    assert.deepEqual([(await seen(page)).full.length, (await seen(page)).pale.length], [0, 0]);
    await picture(t, "44-data-no-law");
    await t.press(page.getByRole("button", { name: "Closest", exact: true }));
    assert.ok((await laws(page).count()) >= 1);
    assert.match(await words(page), /^No law found these do not describe the data$/);
    assert.ok(!(await settled(page)).includes("y ="), "nothing is drawn before somebody chooses it");
    await t.press(laws(page).first().getByRole("button").first());
    assert.match(await settled(page), /Dotted: y = .*, which does not describe the data\.$/);
    assert.deepEqual([(await seen(page)).full.length, (await seen(page)).pale.length], [0, 0], "only dots");
    assert.ok(!/Measured/.test(await text()));
    await picture(t, "45-data-closest");
    await accessible(t, "data, closest");
    assert.equal(await overflow(page), 0);
  },

  async "data: which columns, and what a comma means"(t) {
    const { page } = t;
    await atData(t);
    await openFile(t, "run 7.txt", "Run 7\nn\tV\tP\ts\n\tml\tkPa\tkPa\n1\t1,048\t29,125\t2\n2\t1,046\t30,562\t2\n3\t1,044\t\t2\n4\t1,042\t33,500\t1\n");
    const dialog = page.getByRole("dialog", { name: "run 7.txt" });
    await dialog.waitFor();
    const use = (n) => dialog.getByRole("radiogroup", { name: new RegExp(`^Use of column ${n}`) });
    const roles = async () => Promise.all([1, 2, 3, 4].map(async (n) => (await use(n).locator("[aria-checked=true]").evaluateAll((all) => all.map((e) => e.ariaLabel))).join("")));
    assert.deepEqual(await roles(), ["x", "y", "", ""]);
    await t.press(use(2).getByRole("radio", { name: "x" }));
    assert.deepEqual(await roles(), ["y", "x", "", ""], "x and y are always there");
    await t.press(use(3).getByRole("radio", { name: "y" }));
    await t.press(use(4).getByRole("radio", { name: "σ" }));
    assert.deepEqual(await roles(), ["", "x", "y", "σ"]);
    assert.equal(await dialog.getByTestId("taken").innerText(), "3 points, 1 row left out");
    await picture(t, "46-data-columns");
    await accessible(t, "data, columns");
    assert.equal(await overflow(page), 0);
    await t.press(dialog.getByRole("radio", { name: "1048" }));
    assert.match(await dialog.getByRole("row").nth(1).innerText(), /1048\s+29125\s+2$/);
    await t.press(dialog.getByRole("radio", { name: "1.048" }));
    await t.press(dialog.getByRole("button", { name: "Use", exact: true }));
    await settled(page);
    await points(page).waitFor();
    assert.match(await plot(page).getAttribute("aria-label"), /x from 1\.04\S* to 1\.0\S*, y from \S+ to \S+\. 3 points\.$/);
    await picture(t, "47-data-uncertainties");
    await findLaw(t);
    await answered(t);
    assert.equal(await words(page), "No result At least 5 points are needed.");
  },

  async "data: a table typed by hand"(t) {
    const { page } = t;
    const small = isPhone(t.name);
    await atData(t);
    if (small) await t.press(page.getByRole("button", { name: "Table", exact: true }));
    await cell(page, "x", 1).fill("0");
    await cell(page, "x", 1).press("Tab");
    for (const [i, y] of ["1,5", "2.5", "3.5", "abc", "5.5", "6.5"].entries()) {
      await cell(page, "x", i + 1).fill(String(i));
      await cell(page, "y", i + 1).fill(y);
      await cell(page, "y", i + 1).press("Enter");
      await until("the next row", () => page.evaluate((n) => document.activeElement.getAttribute("aria-label") === `y, row ${n}`, i + 2));
    }
    assert.equal(await cell(page, "y", 4).getAttribute("aria-invalid"), "true");
    await until("five points", async () => /\b5 points/.test(await page.evaluate(() => document.body.innerText)));
    await picture(t, "48-data-typed");
    await accessible(t, "data, table");
    await cell(page, "y", 4).fill("4.5");
    await t.press(page.getByRole("button", { name: "Add uncertainties σ" }));
    await until("the first uncertainty", () => page.evaluate(() => document.activeElement.getAttribute("aria-label") === "σ, row 1"));
    await cell(page, "σ", 1).fill("0.1");
    await cell(page, "σ", 1).press("Enter");
    // Uncertainties of some points only are no uncertainties of the data.
    await t.press(page.getByRole("button", { name: "Give every empty row the uncertainty above it" }));
    assert.equal(await cell(page, "σ", 6).inputValue(), "0.1");
    await picture(t, "49-data-weighted");
    assert.equal(await overflow(page), 0);
    if (small) await t.press(page.getByRole("button", { name: "Done", exact: true }));
    assert.match(await settled(page), /6 points\.$/);
    await findLaw(t);
    assert.match(await answered(t), /Curve: y = 1x \+ 1\.5\.$/);
    assert.match(await words(page), /^Measured rms \S+.*, χ²\/ν /);
    assert.ok(!(await words(page)).includes("σ unknown"));
    assert.equal(await points(page).getAttribute("aria-pressed"), "false", "the laws take the place of the table");
  },
};

export const dataSingle = {};

/** Runs a test on a page of its own. */
const on = (size, options, step) => async () => {
  const t = await open(size, options.scheme ?? "light", options);
  await step(t);
  await finish(t);
};
const paste = (page, text) =>
  page.evaluate((text) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData("text/plain", text);
    (document.activeElement ?? document.body).dispatchEvent(new ClipboardEvent("paste", { clipboardData, bubbles: true, cancelable: true }));
  }, text);

dataSingle["data: a project with an equation offers no example, which would close it"] = on("computer", {}, async (t) => {
  const { page } = t;
  await field(page, 1).fill("y = x");
  await field(page, 1).press("Escape");
  await t.press(page.getByRole("radio", { name: "Data", exact: true }));
  await settled(page);
  assert.equal(await page.getByRole("button", { name: boyle }).count(), 0);
  await page.getByRole("button", { name: "Open data" }).waitFor();
  await t.press(page.getByRole("radio", { name: "Simulate", exact: true }));
  await settled(page);
  assert.equal(await page.getByRole("list", { name: "Examples" }).count(), 0);
});

dataSingle["data: pasted, dropped, refused, and back with Undo"] = on("computer", {}, async (t) => {
  const { page } = t;
  await atData(t);
  await plot(page).focus();
  await paste(page, "t\tv\n1\t2\n2\t4\n3\t7\n");
  assert.match(await settled(page), /3 points\.$/);
  const names = ["x", "y"].map((l) => page.getByRole("textbox", { name: `Name of ${l}` }));
  await points(page).click();
  assert.deepEqual(await Promise.all(names.map((n) => n.inputValue())), ["t", "v"]);
  await names[1].fill("speed");
  await names[1].press("Enter");
  const drop = (name, text) =>
    page.evaluate(([name, text]) => {
      const dataTransfer = new DataTransfer();
      dataTransfer.items.add(new File([text], name));
      const frame = document.querySelector("[role=application]");
      const over = new DragEvent("dragover", { dataTransfer, bubbles: true, cancelable: true });
      frame.dispatchEvent(over);
      frame.dispatchEvent(new DragEvent("drop", { dataTransfer, bubbles: true, cancelable: true }));
      return over.defaultPrevented;
    }, [name, text]);
  assert.ok(await drop("other.csv", "1;2,5\n2;3,5\n"), "the page takes files");
  await until("the other table", async () => /2 points\.$/.test(await settled(page)));
  assert.match(await line(page).innerText(), /other\.csv replaced Data\./);
  await line(page).getByRole("button", { name: "Undo" }).click();
  assert.match(await settled(page), /3 points\.$/);
  await points(page).click();
  assert.equal(await names[1].inputValue(), "speed");
  await drop("wrong.csv", "1,2\n3,4\n5,x\n");
  await until("the reason", async () => (await line(page).innerText()).includes('wrong.csv: Line 3: "x" is not a number.'));
  assert.match(await settled(page), /3 points\.$/, "nothing was lost");
  // A column alone, and a block, go into the table from the cell on.
  await cell(page, "x", 4).focus();
  await paste(page, "4\n5\n6\n");
  await cell(page, "y", 4).focus();
  await paste(page, "11\n16\n22\n");
  assert.match(await settled(page), /6 points\.$/);
  await page.keyboard.press("Control+z");
  assert.match(await settled(page), /3 points\.$/);
  // A project opens as a project.
  await drop("p.cartesian", "cartesian-project 1\ntitle = Dropped\n[equation 1]\nformula = y = x\n");
  await until("the project", async () => /Equation 1: y = x/.test(await settled(page)));
});

dataSingle["data: moved, enlarged and asked by hand and by keys"] = on("computer", {}, async (t) => {
  const { page } = t;
  await atData(t);
  await page.getByRole("button", { name: boyle }).click();
  await settled(page);
  await findLaw(t);
  await answered(t);
  const box = await plot(page).boundingBox();
  const first = await seen(page);
  const [px, py] = placeOf(first, 28, 50.3125);
  await page.mouse.click(box.x + px, box.y + py);
  assert.equal(await words(page), "Point 11 x 28, y 50.3125, y − f 0.0659");
  await plot(page).focus();
  await page.keyboard.press("ArrowRight");
  assert.match(await words(page), /^Point 10 x 30,/);
  await page.keyboard.press("Escape");
  assert.match(await words(page), /^Measured/);
  // The point under the pointer stays, on both axes.
  await page.mouse.move(box.x + px, box.y + py);
  await page.mouse.wheel(0, -300);
  await until("the view", async () => (await seen(page)).view.xMax < first.view.xMax);
  await settled(page);
  const near = await seen(page);
  placeOf(near, 28, 50.3125).forEach((v, i) => assert.ok(Math.abs(v - [px, py][i]) < 1.5));
  assert.ok(near.full.length > 100);
  await page.mouse.move(box.x + 300, box.y + 300);
  await page.mouse.down();
  await page.mouse.move(box.x + 340, box.y + 320, { steps: 4 });
  await page.mouse.up();
  await settled(page);
  const moved = await seen(page);
  assert.ok(Math.abs(placeOf(moved, 28, 50.3125)[0] - px - 40) < 1.5 && Math.abs(placeOf(moved, 28, 50.3125)[1] - py - 20) < 1.5);
  await plot(page).focus();
  await page.keyboard.press("f");
  await settled(page);
  assert.deepEqual((await seen(page)).view, first.view);
  // A rectangle fills the picture, each axis with a scale of its own.
  await page.keyboard.press("z");
  assert.equal(await words(page), "Zoom box");
  const [a, b] = [placeOf(first, 20, 80), placeOf(first, 40, 30)];
  await page.mouse.move(box.x + a[0], box.y + a[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + b[0], box.y + b[1], { steps: 5 });
  await page.mouse.up();
  await settled(page);
  const { view } = await seen(page);
  for (const [value, wanted] of [[view.xMin, 20], [view.xMax, 40], [view.yMin, 30], [view.yMax, 80]]) assert.ok(Math.abs(value - wanted) < 0.3, `${value}, ${wanted}`);
  assert.match(await words(page), /^Measured/);
  await plot(page).focus();
  await page.keyboard.press("r");
  await until("no strip", async () => (await seen(page)).strip === 0);
  await page.keyboard.press("0");
  await settled(page);
  // Undo leads back through the views like everywhere.
  await page.keyboard.press("Control+z");
  await settled(page);
  assert.ok(Math.abs((await seen(page)).view.xMin - 20) < 0.3);
});

dataSingle["data: a search is stopped, and a changed number takes the laws away"] = on("computer", {}, async (t) => {
  const { page } = t;
  await atData(t);
  await page.getByRole("button", { name: boyle }).click();
  await plot(page).focus();
  await page.keyboard.press("Control+Enter");
  assert.equal(await line(page).getByRole("button", { name: "Stop" }).count(), 0, "one button for one search");
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  // The keyboard goes with the buttons: to Stop, to the first law, and into the plane.
  const focused = () => page.evaluate(() => document.activeElement?.getAttribute("aria-label") ?? document.activeElement?.textContent.trim());
  await page.getByRole("button", { name: "Find law", exact: true }).focus();
  await page.keyboard.press("Enter");
  await until("Stop to have the focus", async () => (await focused()) === "Stop" || /^Law 1/.test(await focused()));
  await answered(t);
  await until("the law to have the focus", async () => /^Law 1, formula: y = 1406\.9\/x/.test(await focused()));
  assert.equal(await page.getByTestId("said").innerText(), "Measured, rms 0.235, σ unknown");
  await points(page).click();
  await cell(page, "y", 3).fill("32");
  await cell(page, "y", 3).press("Enter");
  await settled(page);
  assert.equal(await line(page).locator(".claim").count(), 0);
  assert.ok(!(await plot(page).getAttribute("aria-label")).includes("Curve"));
  assert.ok((await seen(page)).full.length === 0);
  await page.getByRole("button", { name: "Undo", exact: true }).first().click();
  assert.match(await settled(page), /Curve: y = 1406\.9\/x\.$/, "the result belongs to its table and comes back with it");
});

dataSingle["data: the point that decides is named and never removed by itself"] = on("computer", {}, async (t) => {
  const { page } = t;
  await atData(t);
  await openFile(t, "line.csv", stored("one-wrong-point"));
  await settled(page);
  await findLaw(t);
  await answered(t);
  assert.match(await words(page), /^Measured rms 3\.04, σ unknown, little explained: R² 0\.5533, point 13 far off$/);
  await picture(t, "50-data-suspect");
  const inspector = await openDetails(t);
  await inspector.getByRole("heading", { name: "Without point 13" }).waitFor();
  await inspector.getByRole("button", { name: "Point 13" }).click();
  await until("its row", () => page.evaluate(() => document.activeElement.getAttribute("aria-label") === "y, row 13"));
  assert.equal(await points(page).innerText(), "25 points");
  await page.getByRole("button", { name: "Delete row 13" }).click();
  await until("24 points", async () => (await points(page).innerText()) === "24 points");
  await findLaw(t);
  assert.match(await answered(t), /Curve: y = 2\.00\d+x \+ 0\.97\d+\.$/);
  assert.equal(await words(page), "Measured rms 0.0454, σ unknown");
});

dataSingle["data: the details on a phone lead to the point in the table"] = on("phone", {}, async (t) => {
  const { page } = t;
  await atData(t);
  await openFile(t, "line.csv", stored("one-wrong-point"));
  await settled(page);
  await findLaw(t);
  await answered(t);
  await t.press(line(page).getByRole("button", { name: "Details", exact: true }));
  const dialog = page.getByRole("dialog", { name: "Law" });
  // The letters are formulas, whose text on the screen has other characters.
  const rowsOf = (id) => dialog.getByTestId(id).evaluate((list) => [...list.children].map((e) => e.textContent.replace(/\s+/g, "")).join(" ").replace(/(\d)to(?=[\d\u2212])/g, "$1 to "));
  assert.match(await rowsOf("law"), /R²\s+0\.5533\s+rms\s+3\.03905\s+Constant\s+2\.39264\d+/);
  assert.match(await rowsOf("data"), /Points\s+25\s+x\s+0\.2 to 5\.96\s+y\s+1\.406 to 22\.147\s+σ\s+unknown/);
  await picture(t, "55-data-details");
  await accessible(t, "data, details");
  await t.press(dialog.getByRole("button", { name: "Point 13" }));
  await until("its row", () => page.evaluate(() => document.activeElement.getAttribute("aria-label") === "y, row 13"));
  assert.equal(await cell(page, "y", 13).inputValue(), "22.147");
  await picture(t, "56-data-point");
});

dataSingle["data: figure and table as files, and a project that brings everything back"] = on("computer", {}, async (t) => {
  const { page } = t;
  await atData(t);
  await page.getByRole("button", { name: boyle }).click();
  await settled(page);
  await findLaw(t);
  await answered(t);
  await page.keyboard.press("Control+e");
  const dialog = page.getByRole("dialog", { name: "Export figure" });
  await dialog.waitFor();
  await page.waitForTimeout(200);
  await picture(t, "51-data-export");
  await accessible(t, "data, export");
  assert.equal(await dialog.getByTestId("figure-size").innerText().then((s) => s.startsWith("86 mm × ")), true);
  const caption = await (await captionOf(t, dialog)).inputValue();
  assert.match(caption, /^Boyle 1662, 25 points\. Curve: y = 1406\.9\/x \(Measured: rms 0\.235, σ unknown\); paler outside the points\. Below: y − f\(x\)\. View: /);
  const files = [];
  page.on("download", (d) => files.push(d));
  await dialog.getByRole("button", { name: "Save SVG" }).click();
  await until("three files", () => files.length === 3);
  const svg = readFileSync(await saved(files, "svg").path(), "utf8");
  const shape = await page.evaluate((svg) => {
    const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
    return { wrong: doc.querySelector("parsererror") !== null, rings: doc.querySelectorAll("circle").length, pale: doc.querySelectorAll('[opacity="0.4"] use').length, texts: [...doc.querySelectorAll("text")].map((e) => e.textContent) };
  }, svg);
  assert.deepEqual([shape.wrong, shape.rings, shape.pale], [false, 50, 2]);
  for (const text of ["(volume)", "pressure (inHg)", "y − f"]) assert.ok(shape.texts.includes(text), text);
  assert.equal(readFileSync(await saved(files, "txt").path(), "utf8"), `${caption}\n`);

  await page.keyboard.press("Control+e");
  await dialog.getByRole("radio", { name: "PNG" }).click();
  await dialog.getByRole("checkbox", { name: "Project file, to repeat the figure" }).uncheck();
  await dialog.getByRole("checkbox", { name: "Caption as a text file" }).uncheck();
  const png = await download(t, () => dialog.getByRole("button", { name: "Save PNG" }).click());
  assert.equal(png.bytes.readUInt32BE(16), Math.round((86 / 25.4) * 300));
  await page.keyboard.press("Control+e");
  await dialog.getByRole("radio", { name: "CSV" }).click();
  await dialog.getByRole("checkbox", { name: "Project file, to repeat the figure" }).uncheck();
  const csv = await download(t, () => dialog.getByRole("button", { name: "Save CSV" }).click());
  const rows = csv.bytes.toString("utf8").trim().split("\n");
  assert.deepEqual(rows.slice(0, 3), ["# Boyle 1662", "# f(x) is the right side of y = 1406.9/x", "volume,pressure (inHg),y - f"]);
  assert.ok(rows.length === 28 && rows[3].startsWith("48,29.125,-0.1"));

  // The view of the data, and no laws: results are never saved.
  const text = readFileSync(await saved(files, "cartesian").path(), "utf8");
  const again = await open("computer", "light", { store: { project: text.replace("shown = yes", "shown = yes\nx = 20 to 30\ny = 40 to 80") } });
  await settled(again.page);
  const { view } = await seen(again.page);
  assert.deepEqual(view, { xMin: 20, xMax: 30, yMin: 40, yMax: 80 });
  assert.equal(await line(again.page).locator(".claim").count(), 0);
  await finish(again);
});

dataSingle["data: 10,000 rows, and one more"] = on("computer", {}, async (t) => {
  const { page } = t;
  await atData(t);
  const many = (n) => Array.from({ length: n }, (_, i) => `${i},${(i % 97) - (i % 13)}`).join("\n");
  await openFile(t, "many.csv", many(10_001));
  await until("the reason", async () => (await line(page).innerText()).includes("At most 10,000 points fit. The table has 10,001."));
  await openFile(t, "many.csv", many(10_000));
  await until("the points", async () => /10,000 points\.$/.test(await settled(page)));
  await points(page).click();
  assert.ok((await page.locator("[data-cell]").count()) < 120, "only the rows in sight are in the page");
  await cell(page, "x", 1).focus();
  await page.locator("[role=group][aria-label=Table] .around").evaluate((e) => (e.scrollTop = e.scrollHeight));
  await cell(page, "x", 10_000).waitFor();
  assert.equal(await cell(page, "x", 10_000).inputValue(), "9999");
});

dataSingle["data: Tab goes from number to number, what was typed is seen as it was read, and a half row survives a reload"] = on("computer", {}, async (t) => {
  const { page } = t;
  await atData(t);
  await cell(page, "x", 1).click();
  for (const n of ["1", "2", "3", "4", "5", "1,234"]) {
    await page.keyboard.type(n);
    await page.keyboard.press("Tab");
  }
  const values = async () => page.locator("[data-cell]").evaluateAll((all) => all.map((e) => e.value).filter((v) => v !== ""));
  assert.deepEqual(await values(), ["1", "2", "3", "4", "5", "1.234"]);
  assert.match(await page.getByTestId("notice").innerText(), /1,234 was read as 1\.234\./);
  await settled(page);
  assert.match(await plot(page).getAttribute("aria-label"), /3 points\./);
  // A key deletes the row in which one is.
  await cell(page, "y", 2).focus();
  await page.keyboard.press("Alt+Delete");
  await until("the row to go", async () => (await values()).join() === "1,2,5,1.234");
  await cell(page, "x", 3).fill("7");
  await cell(page, "x", 3).press("Enter");
  // A number in the cell that is still open is typed as well, and a second window that only looks on takes nothing away.
  await page.keyboard.type("8");
  const second = await t.context.newPage();
  await second.goto(page.url());
  await page.reload();
  await second.close({ runBeforeUnload: true });
  await settled(page);
  assert.deepEqual(await values(), ["1", "2", "5", "1.234", "7", "8"]);
  await page.reload();
  await settled(page);
  assert.deepEqual(await values(), ["1", "2", "5", "1.234", "7", "8"]);
});

dataSingle["data: a table is pasted into the empty one, and the keyboard goes on with Find law and the other laws"] = on("computer", {}, async (t) => {
  const { page } = t;
  await atData(t);
  const focused = () => page.evaluate(() => document.activeElement?.ariaLabel || document.activeElement?.innerText || "nothing");
  await cell(page, "x", 1).focus();
  await paste(page, Array.from({ length: 12 }, (_, i) => `${i + 1}\t${(3 * (i + 1) ** 1.5 + 0.05 * (-1) ** i).toFixed(3)}`).join("\n"));
  await until("the focus at Find law", async () => (await focused()) === "Find law");
  await page.keyboard.press("Enter");
  await answered(t);
  const shown = await laws(page).count();
  await page.getByRole("button", { name: /^\d+ more$/ }).press("Enter");
  await until("the focus at the next law", async () => new RegExp(`^Law ${shown + 1}, formula`).test(await focused()));
});

dataSingle["data: in upright windows nothing lies on the example, and in none is the scale lost"] = async () => {
  for (const [width, height] of [[768, 1024], [700, 900], [820, 1180], [899, 1000], [1024, 768], [1440, 900]]) {
    const t = await open({ width, height }, "light");
    const { page } = t;
    await atData(t);
    const card = page.getByRole("button", { name: boyle });
    const parts = await page.evaluate(() => [".examples button", "[role=group][aria-label=Table] .all"].map((s) => [document.querySelector(s).getBoundingClientRect()].map((r) => ({ left: r.left, right: r.right, top: r.top, bottom: r.bottom }))[0]));
    const [a, b] = parts;
    assert.ok(a.bottom <= b.top || a.top >= b.bottom, `${width} x ${height}: ${JSON.stringify(parts)}`);
    if (width < 900) assert.ok(a.bottom <= height, `seen without scrolling at ${width} x ${height}: ${a.bottom}`);
    await card.click();
    assert.match(await settled(page), /25 points\.$/);
    await finish(t);
  }
  // 40/x from 1 to 20: the pole lies between the border and the points.
  const t = await open({ width: 1440, height: 860 }, "light");
  const { page } = t;
  await atData(t);
  await page.evaluate(() => {
    window.texts = [];
    const { fillText } = CanvasRenderingContext2D.prototype;
    CanvasRenderingContext2D.prototype.fillText = function (...a) {
      if (this.canvas.isConnected) window.texts.push([a[0], a[1], a[2], this.measureText(a[0]).width]);
      return fillText.apply(this, a);
    };
  });
  await paste(page, `time\tcurrent\n${Array.from({ length: 20 }, (_, i) => `${i + 1}\t${(40 / (i + 1)).toFixed(3)}`).join("\n")}`);
  await settled(page);
  await findLaw(t);
  await answered(t);
  for (const details of [false, true]) {
    if (details) await openDetails(t);
    for (const width of [1440, 1366, 1280, 1200]) {
      await page.setViewportSize({ width, height: 860 });
      await settled(page);
      await page.evaluate(() => (window.texts.length = 0));
      await plot(page).press("g");
      await settled(page);
      await plot(page).press("g");
      await settled(page);
      const { size, view } = await seen(page);
      const zero = (-view.xMin / (view.xMax - view.xMin)) * size.width;
      const upright = (await page.evaluate(() => window.texts)).filter(([text, x, y]) => /^\d+$/.test(text) && y < size.height - 30 && x < 60);
      assert.ok(new Set(upright.filter(([, , y]) => y < size.height / 2).map(([text]) => text)).size >= 2, `${width}, details ${details}: ${JSON.stringify(upright)}`);
      for (const [text, x, , wide] of upright) assert.ok(x + wide < zero - 2, `${text} keeps clear of the axis at ${width}`);
    }
  }
  await finish(t);
};

dataSingle["data: small, low and upright windows, and large text"] = async () => {
  for (const [name, size, options] of [["320", { width: 320, height: 640 }, { isMobile: true, hasTouch: true }], ["flat", { width: 844, height: 390 }, { isMobile: true, hasTouch: true }], ["upright", { width: 820, height: 1180 }, {}], ["large", { width: 1440, height: 900 }, { store: { settings: JSON.stringify({ textSize: 2 }) } }]]) {
    const t = await open(size, "light", options);
    const { page } = t;
    await atData(t);
    await picture({ ...t, name }, "52-data-empty");
    await page.getByRole("button", { name: boyle }).click();
    await settled(page);
    await findLaw(t);
    await answered(t);
    assert.equal(await overflow(page), 0, name);
    await accessible(t, `data, ${name}`);
    const area = await plot(page).boundingBox();
    assert.ok(area.height >= 98, `${name}: the picture is ${area.height} high`);
    await picture({ ...t, name }, "53-data-law");
    await points(page).click();
    await cell(page, "x", 1).waitFor();
    await picture({ ...t, name }, "54-data-table");
    await finish(t);
  }
};
