// The picture in space in the browser: every flow at every size, and tests that need one size only.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import {
  accessible, add, ANDROID, caption, command, download, edit, example, field, finish, isPhone, line, open, openApplication, openDetails, overflow, picture, pictures, pixelsOf, plot, settled, sign, statement, until,
} from "./browser-tools.mjs";

const five = /Cut open by a plane/;
const summits = /A surface that you turn/;
const cube = /Its projection and its slices/;

/** What the page says about its picture: the camera, the box, and the places on the screen. */
const seen = (page) =>
  page.evaluate(async () => {
    for (let i = 0; i < 2; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
    return JSON.parse([...document.querySelectorAll("[role=application] canvas")].at(-1).dataset.seen);
  });

/** Opens the details and closes them again after the action, so that the picture has its usual size. */
async function details(t, action) {
  const panel = await openDetails(t);
  const result = await action(panel);
  await t.press(panel.getByRole("button", { name: /^Close/ }));
  await panel.waitFor({ state: "detached" });
  return result;
}
/** One of the standard views: a tool beside the picture, and a part of the menu More on phones. */
async function standardView(t, name) {
  const tool = t.page.getByRole("button", { name: "Standard views" });
  await t.press((await tool.count()) ? tool : t.page.getByRole("button", { name: "More", exact: true }));
  await t.press(t.page.getByRole("menuitemcheckbox", { name: new RegExp(`^${name}`) }));
}
async function type(page, label, value) {
  const input = page.getByRole("textbox", { name: label, exact: true });
  await input.fill(String(value));
  await input.press("Enter");
}
const undo = (t) => t.press(t.page.getByRole("button", { name: "Undo", exact: true }).first());

/** Drags from one place of the picture to another, with a finger where there is a touch screen. */
async function drag(t, from, to, { steps = 8, button = "left" } = {}) {
  const box = await plot(t.page).boundingBox();
  const at = (s) => ({ x: box.x + from[0] + s * (to[0] - from[0]), y: box.y + from[1] + s * (to[1] - from[1]) });
  const way = Array.from({ length: steps }, (_, i) => at((i + 1) / steps));
  if (t.touch && button === "left") {
    const devtools = await t.context.newCDPSession(t.page);
    const send = (kind, touchPoints) => devtools.send("Input.dispatchTouchEvent", { type: kind, touchPoints });
    await send("touchStart", [at(0)]);
    for (const p of way) await send("touchMove", [p]);
    await send("touchEnd", []);
    await devtools.detach();
    // The browser takes a tap that follows at once for the second half of a double one.
    await t.page.waitForTimeout(400);
    return;
  }
  await t.page.mouse.move(at(0).x, at(0).y);
  await t.page.mouse.down({ button });
  for (const p of way) await t.page.mouse.move(p.x, p.y);
  await t.page.mouse.up({ button });
}

/** The picture as pixels, from what the browser shows and not from the canvases. Functions of the test work on it. */
async function pixels(page, work, argument) {
  const image = await plot(page).screenshot();
  return page.evaluate(
    async ([data, body, value]) => {
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      const bitmap = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
      const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
      const context = canvas.getContext("2d", { willReadFrequently: true });
      context.drawImage(bitmap, 0, 0);
      const { data: colours } = context.getImageData(0, 0, bitmap.width, bitmap.height);
      return window.tests[body]({ colours, width: bitmap.width, height: bitmap.height }, value);
    },
    [image.toString("base64"), work, argument],
  );
}
/** Functions that run in the page. The policy of the page forbids making them from text there. */
const pixelTests = () => {
  const hex = (name) => {
    const text = document.documentElement.style.getPropertyValue(`--${name}`).trim();
    return [1, 3, 5].map((i) => Number.parseInt(text.slice(i, i + 2), 16));
  };
  window.tests = {
    /** Pixels that are neither the ground nor near it. */
    drawn({ colours }) {
      const paper = hex("paper");
      let n = 0;
      for (let i = 0; i < colours.length; i += 4) n += [0, 1, 2].some((k) => Math.abs(colours[i + k] - paper[k]) > 30);
      return n;
    },
    /** Pixels close to one colour. */
    near({ colours }, name) {
      const wanted = hex(name);
      let n = 0;
      for (let i = 0; i < colours.length; i += 4) n += [0, 1, 2].every((k) => Math.abs(colours[i + k] - wanted[k]) < 12);
      return n;
    },
    /** Compares the drawn pixels with triangles that the test projected. Edges may differ by about a pixel. */
    mesh({ colours, width, height }, { triangles, ratio, skip }) {
      // With thin lines along the triangles, which close the seams between them, and without. The lines also fill the
      // narrow end of a gap between two edges; only what is covered without them as well must be drawn.
      const [context, plain] = [1, 2].map(() => new OffscreenCanvas(width, height).getContext("2d", { willReadFrequently: true }));
      for (const c of [context, plain]) c.scale(ratio, ratio);
      context.lineWidth = 0.35 / ratio;
      let path = new Path2D();
      const put = () => {
        context.fill(path);
        context.stroke(path);
        plain.fill(path);
        path = new Path2D();
      };
      for (let i = 0; i < triangles.length; i += 6) {
        const [ax, ay, bx, by, cx, cy] = triangles.slice(i, i + 6);
        // All the same way round, or a front and a back of one path would cancel each other.
        const turned = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax) < 0;
        path.moveTo(ax, ay);
        path.lineTo(turned ? cx : bx, turned ? cy : by);
        path.lineTo(turned ? bx : cx, turned ? by : cy);
        path.closePath();
        if (i % 6000 === 0) put();
      }
      put();
      const { data } = context.getImageData(0, 0, width, height);
      const sure = plain.getImageData(0, 0, width, height).data.filter((_, i) => i % 4 === 3).map((v) => Number(v > 127));
      const paper = hex("paper");
      const wanted = new Uint8Array(width * height);
      const drawn = new Uint8Array(width * height);
      for (let i = 0; i < wanted.length; i++) {
        wanted[i] = data[4 * i + 3] > 127;
        drawn[i] = [0, 1, 2].some((k) => Math.abs(colours[4 * i + k] - paper[k]) > 24);
      }
      const around = (list, i, value) => {
        const reach = Math.ceil(ratio);
        for (let dy = -reach; dy <= reach; dy++) for (let dx = -reach; dx <= reach; dx++) if (list[i + dy * width + dx] === value) return true;
        return false;
      };
      let [missing, extra, size, open] = [0, 0, 0, 0];
      for (let y = 8; y < height - 8; y++) {
        for (let x = 8; x < width - 8; x++) {
          // The cross of the axes lies over the picture in the corner.
          if (x > width - skip * ratio && y < skip * ratio) continue;
          const i = y * width + x;
          size += wanted[i];
          if (wanted[i] && !drawn[i] && !around(wanted, i, 0) && !around(sure, i, 0)) missing++;
          if (!wanted[i] && drawn[i] && !around(wanted, i, 1)) extra++;
          if (wanted[i] && !sure[i] && !around(wanted, i, 0)) open++;
        }
      }
      return { missing, extra, size, open };
    },
    /** How many places have a pixel of this colour within a distance. */
    places({ colours, width, height }, { points, name, ratio, reach }) {
      const wanted = hex(name);
      let far = 0;
      for (const [px, py] of points) {
        const [x, y] = [Math.floor(px * ratio), Math.floor(py * ratio)];
        let found = false;
        for (let dy = -reach; dy <= reach && !found; dy++) {
          for (let dx = -reach; dx <= reach && !found; dx++) {
            const i = 4 * ((y + dy) * width + x + dx);
            found = x + dx >= 0 && x + dx < width && y + dy >= 0 && y + dy < height && [0, 1, 2].every((k) => Math.abs(colours[i + k] - wanted[k]) < 40);
          }
        }
        far += !found;
      }
      return far;
    },
  };
};
const prepare = async (context) => context.addInitScript(pixelTests);

/**
 * A point of space on the screen, from the two angles alone: turn about z, tilt, divide by the distance to the eye. This
 * is a second way beside src/space/camera.ts.
 */
function projector({ box, stretch, scale, centre, camera }) {
  const [a, e] = [(camera.direction * Math.PI) / 180, (camera.elevation * Math.PI) / 180];
  const middle = [(box.xMin + box.xMax) / 2, (box.yMin + box.yMax) / 2, (box.zMin + box.zMax) / 2];
  return (p) => {
    const [x, y, z] = p.map((v, d) => (v - middle[d]) * stretch[d]);
    const across = x * Math.cos(a) + y * Math.sin(a);
    const away = y * Math.cos(a) - x * Math.sin(a);
    const up = z * Math.cos(e) + away * Math.sin(e);
    const towards = z * Math.sin(e) - away * Math.cos(e);
    const near = camera.perspective ? 1 / (1 - towards / 3.4) : 1;
    return [centre[0] + scale * across * near, centre[1] - scale * up * near];
  };
}

/** Corners and triangles of an OBJ file. */
function readObj(text) {
  const corners = [];
  const faces = [];
  for (const line of text.split("\n")) {
    const [kind, ...rest] = line.split(" ");
    if (kind === "v") corners.push(rest.map(Number));
    if (kind === "f") faces.push(rest.map((c) => Number(c.split("//")[0]) - 1));
  }
  return { corners, faces };
}

export const spaceFlows = {
  async "space: the first formula with z opens the picture in space by itself, later ones are offered it"(t) {
    const { page, press } = t;
    await press(page.getByRole("textbox", { name: "Equation" }));
    await page.keyboard.type("z = sin(x) cos(y)");
    await page.keyboard.press("Enter");
    await until("the picture in space", async () => /^Picture in space/.test((await plot(page).getAttribute("aria-label")) ?? ""));
    // Equal lengths on all axes, and nothing beside the picture says otherwise.
    assert.match(await settled(page), /z from \u22121 to 1\. Surface 1: z = sin\(x\) cos\(y\), .*Measured\./);
    assert.equal(await page.getByTestId("scale").count(), 0);
    // The next line is open, as after every Enter.
    assert.equal(await page.evaluate(() => document.activeElement.ariaLabel), "Equation 2");
    const notice = page.getByTestId("notice");
    await notice.getByText("z is the third coordinate").waitFor();
    await accessible(t, "space opened by itself");
    await picture(t, "19-opened-by-itself");
    // Undo leads back, and then the page only offers the other picture, also when the line is no longer chosen.
    await press(notice.getByRole("button", { name: "Undo" }));
    assert.match(await settled(page), /^Plot, /);
    await edit(t, 1, "z = x y");
    await field(page, 1).press("Enter");
    await page.waitForTimeout(300);
    assert.match(await settled(page), /^Plot, /);
    await page.keyboard.press("Escape");
    await page.getByTestId("other-picture").getByRole("button", { name: "Draw the surface in space" }).waitFor();
    // An empty picture in space offers it as well.
    await press(page.getByRole("radio", { name: "Space", exact: true }));
    const here = page.getByRole("button", { name: "Draw z = xy here" });
    await here.waitFor();
    await accessible(t, "empty picture in space");
    await picture(t, "19-empty-space");
    await press(here);
    assert.match(await settled(page), /^Picture in space, .*, z drawn at 1\/6 of its height\. Surface 1: z = xy/);
    // What is not drawn in equal lengths is said, and one press changes it.
    const scale = page.getByTestId("scale");
    await scale.getByText("1/6", { exact: true }).waitFor();
    await press(scale.getByRole("button", { name: "Z drawn at 1/6 of its height" }));
    await page.getByRole("menu").getByText("z drawn at 1/6 of its height").waitFor();
    await accessible(t, "note about the scale");
    await press(page.getByRole("menuitem", { name: "Equal scales" }));
    await scale.waitFor({ state: "detached" });
    assert.doesNotMatch(await settled(page), /drawn at/);
    assert.equal(await overflow(page), 0);
  },

  async "space: a formula with z is offered the other picture, and one without z the way back"(t) {
    const { page, press } = t;
    await press(page.getByRole("textbox", { name: "Equation" }));
    await page.keyboard.type("z = a sin(x) cos(y)");
    await settled(page);
    const offer = page.getByTestId("other-picture");
    assert.match(await offer.getByRole("button").getAttribute("title"), /^Draw the surface in space\. .*In space it is the third coordinate\.$/);
    await accessible(t, "offer of the other picture");
    await picture(t, "20-offer");
    await press(offer.getByRole("button", { name: "Draw the surface in space" }));
    assert.match(await settled(page), /^Picture in space, x from −5 to 5, y from −5 to 5, z from −1 to 1\. Surface 1: z = a sin\(x\) cos\(y\), .*Measured\. At most 0\.\d+ from the formula at the test points\. Whatever is narrower than a cell of 0\.083 can be missing\./);
    assert.match(await page.evaluate(() => document.activeElement.ariaLabel), /^Picture in space/, "the keys act on the picture next");
    assert.equal(await page.getByRole("radio", { name: "Space", exact: true }).getAttribute("aria-checked"), "true");
    assert.deepEqual(await page.getByRole("slider", { name: /^Parameter/ }).evaluateAll((all) => all.map((e) => e.ariaLabel)), ["Parameter a"], "z has no slider in space");
    // The same reading and the same errors as in the plane.
    await edit(t, 1, "z = 2x +");
    await page.getByRole("alert").waitFor();
    assert.equal(await field(page, 1).getAttribute("aria-invalid"), "true");
    await line(page).getByText("No result", { exact: true }).waitFor();
    await edit(t, 1, "x^2 + y^2 = 4");
    await settled(page);
    assert.match(await offer.getByRole("button").getAttribute("title"), /Without z this is a wall that stands on its curve/);
    await press(offer.getByRole("button", { name: "Draw the curve in the plane" }));
    assert.match(await settled(page), /^Plot, x from .* Equation 1: x² \+ y² = 4/);
    // Undo leads back into space.
    await undo(t);
    assert.match(await settled(page), /^Picture in space/);
    assert.equal(await overflow(page), 0);
  },

  async "space: turning, moving, enlarging, standard views, and undo for them"(t) {
    const { page, press } = t;
    assert.match(await example(t, summits), /z from 0 to 3\. .*Seen from −37\.5°, 30° above\./);
    await picture(t, "21-surface");
    await accessible(t, "surface");
    assert.equal(await overflow(page), 0);
    const { width, height } = await plot(page).boundingBox();
    await drag(t, [width * 0.4, height * 0.5], [width * 0.4 + 50, height * 0.5 - 25]);
    await settled(page);
    const turned = (await seen(page)).camera;
    assert.ok(Math.abs(turned.direction - (-37.5 - 20)) < 0.5 && Math.abs(turned.elevation - 20) < 0.5, JSON.stringify(turned));
    // The whole movement is one step.
    await undo(t);
    await settled(page);
    assert.deepEqual([(await seen(page)).camera.direction, (await seen(page)).camera.elevation], [-37.5, 30]);
    await command(t, "Zoom in");
    assert.equal((await seen(page)).camera.zoom, 1.5);
    await press(page.getByRole("button", { name: "Show everything" }));
    assert.equal((await seen(page)).camera.zoom, 1);
    const view = async (name) => {
      await standardView(t, name);
      await settled(page);
      return (await seen(page)).camera;
    };
    assert.deepEqual([(await view("Along z")).elevation, (await view("Along z")).elevation], [90, -90]);
    assert.equal((await view("Perspective")).perspective, false);
    // Together these views are one step, so that looking around does not bury the last change.
    const first = await view("Standard view");
    assert.deepEqual([first.direction, first.elevation, first.perspective], [-37.5, 30, false]);
    await plot(page).focus();
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowDown");
    await settled(page);
    assert.deepEqual([(await seen(page)).camera.direction, (await seen(page)).camera.elevation], [-42.5, 25]);
    await undo(t);
    await settled(page);
    assert.deepEqual([(await seen(page)).camera.direction, (await seen(page)).camera.elevation, (await seen(page)).camera.perspective], [-37.5, 30, true]);
    assert.ok(await page.getByRole("button", { name: "Undo", exact: true }).first().isEnabled(), "the example itself can be undone");
  },

  async "space: several surfaces, colour, opacity, lines, box and cells"(t) {
    const { page, press } = t;
    await example(t, summits);
    await press(page.getByRole("button", { name: "Type an equation" }));
    await field(page, 2).fill("x^2 + y^2 + z^2 = 4");
    await field(page, 2).press("Escape");
    assert.match(await settled(page), /Surface 1: .* Surface 2: x² \+ y² \+ z² = 4/);
    await details(t, async (panel) => {
      assert.match(await panel.getByTestId("facts").innerText(), /Mesh\s+closed\s+Holes \(genus\)\s+0\s+Area\s+about 50\.\d+\s+Volume\s+about 33\.\d+/);
      await panel.getByLabel("Opacity").selectOption("40");
      await press(panel.getByRole("radio", { name: "Contours" }));
      await type(page, "Distance of the contours", 0.5);
      await press(panel.getByRole("button", { name: /^Colour 3/ }));
      await accessible(t, "properties of a surface");
      await picture(t, "22-properties");
      await type(page, "Cells along the longest side, 8 to 500", 40);
      await until("the coarser grid", async () => /36 × 36 × 40 cells, /.test(await panel.innerText()));
      await type(page, "Greatest x", 1);
      await until("the smaller box", async () => /open/.test(await panel.getByTestId("facts").innerText()));
      await press(panel.getByRole("radio", { name: "Cross" }));
    });
    assert.match(await settled(page), /x from −2\.5 to 1,/);
    await picture(t, "23-two-surfaces");
    await accessible(t, "two surfaces");
    for (let i = 0; i < 2; i++) await undo(t);
    assert.match(await settled(page), /x from −2\.5 to 2\.5,/);
    await press(page.getByRole("button", { name: "Hide surface 2" }));
    assert.ok(!/Surface 2/.test(await settled(page)));
  },

  async "space: a section by number, slider and hand, enclosed when it is at rest"(t) {
    const { page, press } = t;
    assert.match(await example(t, five), /Section z = 1\.5\./);
    // The word of the curve is not taken for one of the surface.
    await line(page).getByText("surface Measured").waitFor();
    assert.match((await line(page).innerText()).replace(/\s+/g, " "), /^Section: Enclosed section, surface Measured/);
    assert.ok((await pixels(page, "near", "curve2")) > 300);
    await picture(t, "24-section");
    await accessible(t, "section");
    const position = page.getByRole("textbox", { name: "z of the section" });
    assert.equal(await position.inputValue(), "1.50");
    // The handle follows the finger or the pointer.
    const { handle } = await seen(page);
    await drag(t, handle, [handle[0], handle[1] + 20]);
    await settled(page);
    const lower = Number((await position.inputValue()).replace("\u2212", "-"));
    assert.ok(lower < 1.4 && lower > -0.5, String(lower));
    const moved = (await seen(page)).handle;
    assert.ok(Math.abs(moved[1] - handle[1] - 20) < 3, `${handle} to ${moved}`);
    await undo(t);
    await until("the place before", async () => (await position.inputValue()) === "1.50");
    await page.getByRole("slider", { name: "Position of the section" }).focus();
    await page.keyboard.press("PageDown");
    await until("the slider", async () => Number(await position.inputValue()) < 1.5);
    await type(page, "z of the section", "-0,5");
    assert.match(await settled(page), /Section z = −0\.5\./);
    await details(t, async (panel) => {
      const flat = panel.getByTestId("flat-section");
      await until("the flat picture", async () => (await flat.getAttribute("data-ready")) === "true");
      await flat.getByRole("img", { name: /^Section z = −0\.5 as a flat picture, x and y/ }).waitFor();
      // The numbers stand beside the picture, on their ticks and apart from each other.
      const places = await flat.evaluate((figure) => {
        const inside = figure.querySelector("canvas").getBoundingClientRect();
        const boxes = [...figure.querySelectorAll("text")].map((e) => e.getBoundingClientRect());
        const touch = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
        return { count: boxes.length, over: boxes.filter((b) => touch(b, inside) || b.right > figure.getBoundingClientRect().right + 0.5).length, pairs: boxes.filter((a, i) => boxes.some((b, k) => k > i && touch(a, b))).length };
      });
      assert.ok(places.count >= 6 && places.over === 0 && places.pairs === 0, JSON.stringify(places));
      await panel.getByText("Every point of the section in the box lies inside the solid line.", { exact: true }).waitFor();
      const fold = panel.locator("summary", { hasText: "What does this rest on?" }).first();
      await press(fold);
      await panel.getByText("With z fixed, the equation has only x and y.").waitFor();
      await panel.getByText("The plotter excludes every tinted tile. The solid line in space shows the cells that are left.").waitFor();
      await accessible(t, "details of a section");
      await picture(t, "25-section-details");
    });
    await press(page.getByRole("radio", { name: "Free" }));
    await type(page, "Factor of x", 0.5);
    assert.match(await settled(page), /Section 0\.5x \+ y \+ z = 0\./);
    await press(page.getByRole("radio", { name: "Below" }));
    await settled(page);
    await picture(t, "26-free-section");
    await press(page.getByRole("button", { name: "Remove the section" }).first());
    assert.ok(!/Section/.test(await settled(page)));
    // The plane is still known, so that the whole and the cut surface can be shown in turn.
    await press(page.getByRole("button", { name: "Section plane" }));
    assert.match(await settled(page), /Section 0\.5x \+ y \+ z = 0\./);
  },

  async "space: a shape in four and more dimensions, turned, sliced and played"(t) {
    const { page, press } = t;
    assert.match(await example(t, cube), /Cube in four dimensions\. Slice at 0\.4: 12 corners, 18 edges, 8 faces\./);
    await picture(t, "27-cube");
    await accessible(t, "cube");
    if (!(await page.getByRole("heading", { name: "Slice" }).nth(1).isVisible())) {
      await press(page.getByRole("radio", { name: "Slice", exact: true }));
      await picture(t, "28-cube-slice");
      await press(page.getByRole("radio", { name: "Projection", exact: true }));
    }
    /** From the slice to the first angle. */
    const between = async () => {
      const [from, to] = await Promise.all(["Position s of the slice", "Angle xw in degrees"].map((name) => page.getByRole("textbox", { name }).boundingBox()));
      return Math.round(to.y - from.y);
    };
    const marks = page.locator(".marks span");
    assert.ok((await marks.count()) > 0);
    const room = await between();
    // At the marks of the slider the slice passes corners, although the angles are rounded.
    for (const [s, parts] of [[0, "6 corners, 12 edges, 8 faces"], [1, "4 corners, 6 edges, 4 faces"], [-1, "4 corners, 6 edges, 4 faces"]]) {
      await type(page, "Position s of the slice", s);
      assert.ok((await settled(page)).includes(`: ${parts}.`), `${s}: ${await settled(page)}`);
    }
    await press(page.getByRole("radio", { name: "Cell" }));
    assert.match(await settled(page), /8 corners, 12 edges, 6 faces/);
    // The slice at the end is the cell itself.
    await type(page, "Position s of the slice", 1);
    assert.match(await settled(page), /Slice at 1: 8 corners, 12 edges, 6 faces/);
    assert.ok((await pixels(page, "drawn")) > 3000);
    await type(page, "Position s of the slice", 1.5);
    assert.match(await settled(page), /no solid/);
    await type(page, "Position s of the slice", 0.25);
    await type(page, "Angle xw in degrees", 20);
    await settled(page);
    const angle = page.getByRole("textbox", { name: "Angle xw in degrees" });
    // Near a cell two corners pass almost together, and their numbers would lie on each other.
    for (const a of [0, 5, 12, 26.6, 20]) {
      await type(page, "Angle xw in degrees", a);
      await settled(page);
      const boxes = await marks.evaluateAll((all) =>
        all.flatMap((e) => {
          const range = document.createRange();
          range.selectNodeContents(e);
          return e.textContent ? [range.getBoundingClientRect()].map((r) => [r.left, r.right]) : [];
        }),
      );
      assert.equal(await marks.count(), a ? 4 : 2);
      assert.ok(boxes.length === 0 || boxes.length === (a ? 4 : 2), `${a}: ${boxes.length} numbers`);
      for (let i = 1; i < boxes.length; i++) assert.ok(boxes[i][0] - boxes[i - 1][1] > 2, `${a}: ${boxes}`);
      if (a === 0 || (a === 26.6 && isPhone(t.name))) assert.ok(boxes.length > 0, "where there is room they stand");
    }
    // The tool says by its description which way turns in which plane, and the arrows beside the planes do as well.
    const tool = page.getByRole("button", { name: "Dragging turns the shape" });
    assert.match(await tool.getAttribute("title"), /^Dragging turns the shape: sideways in xw/);
    const arrows = page.getByTestId("way").first();
    const slider = page.getByRole("slider", { name: "Angle in the plane xw" });
    const place = await slider.boundingBox();
    assert.equal(await arrows.evaluate((e) => getComputedStyle(e).visibility), "hidden");
    await page.keyboard.down("Control");
    await until("the arrows while Ctrl is held", () => arrows.evaluate((e) => getComputedStyle(e).visibility === "visible"));
    await page.keyboard.up("Control");
    await until("no arrows after Ctrl", () => arrows.evaluate((e) => getComputedStyle(e).visibility === "hidden"));
    await press(tool);
    assert.equal(await tool.getAttribute("aria-pressed"), "true");
    await until("the arrows with the tool", () => arrows.evaluate((e) => getComputedStyle(e).visibility === "visible"));
    assert.deepEqual(await slider.boundingBox(), place, "nothing moves when they come");
    const { width, height } = await plot(page).boundingBox();
    await drag(t, [width * 0.3, height * 0.6], [width * 0.3 + 50, height * 0.6]);
    await settled(page);
    assert.equal(await angle.inputValue(), "40.0", "a way of 50 pixels turns by 20 degrees");
    await type(page, "Angle yw in degrees", 9);
    await type(page, "Angle zw in degrees", 17);
    await until("no marks, because there would be too many", async () => (await marks.count()) === 0);
    assert.equal(await between(), room, "nothing moves when the marks go");
    await undo(t);
    await undo(t);
    // Somebody asks for this movement, so it is smooth with reduced motion too, which every page of these tests has.
    assert.ok(await page.evaluate(() => matchMedia("(prefers-reduced-motion: reduce)").matches));
    await press(page.getByRole("button", { name: "Play", exact: true }));
    const played = new Set();
    await until("many angles", async () => played.add(await angle.inputValue()).size > 5);
    const steps = [...played].map(Number).map((a, i, all) => (i ? Math.abs(a - all[i - 1]) : 0));
    assert.ok(steps.filter((d) => d > 0 && d < 14).length >= 3, `small steps: ${[...played]}`);
    await press(page.getByRole("button", { name: "Pause" }));
    await undo(t);
    await until("the angle before playing", async () => (await angle.inputValue()) === "40.0");
    await press(page.getByRole("button", { name: "Add a shape" }));
    await press(page.getByRole("menuitem", { name: /^600-cell/ }));
    assert.match(await settled(page), /600-cell\. Slice at 0: \d+ corners/);
    await picture(t, "29-600-cell");
    await details(t, async (panel) => {
      assert.match(await panel.getByTestId("whole").innerText(), /Corners\s+120\s+Edges\s+720\s+Faces\s+1,200\s+Cells\s+600/);
      await accessible(t, "properties of a shape");
    });
    await press(page.getByRole("button", { name: "Add a shape" }));
    await press(page.getByRole("menuitem", { name: /^Simplex/ }));
    await details(t, async (panel) => {
      await type(page, "Dimensions, 4 to 10", 6);
      await until("six dimensions", async () => /Faces of dimension 5\s+7/.test(await panel.getByTestId("whole").innerText()));
    });
    assert.match(await settled(page), /Simplex in six dimensions\. Slice at 0, 0, 0: /);
    await page.getByRole("textbox", { name: "Position x5 of the slice" }).waitFor();
    await accessible(t, "shape in six dimensions");
  },

  async "space: project, figure, shape and table as files"(t) {
    const { page, press } = t;
    const before = await example(t, five);
    const file = await download(t, () => command(t, "Save project"));
    const text = file.bytes.toString("utf8");
    assert.match(text, /^cartesian-project 2\n[^]*\npicture = space\n[^]*\[section\]\nnormal = 0 0 1\noffset = 1\.5\n/);
    const dialog = page.getByRole("dialog", { name: "Export" });
    const exported = async (what, format, more = async () => {}) => {
      await command(t, "Export figure");
      await press(dialog.getByRole("radio", { name: what }));
      if (format) await press(dialog.getByRole("radio", { name: format, exact: true }));
      await more();
      for (const other of ["Caption as a text file", "Project file, to repeat it"]) {
        const box = dialog.getByLabel(other);
        if (await box.count()) await box.uncheck();
      }
      return download(t, () => press(dialog.getByRole("button", { name: /^Save (SVG|PNG|STL|OBJ|CSV)$/ })));
    };
    const svg = await exported("Figure", "SVG", async () => {
      await page.waitForTimeout(300);
      await picture(t, "30-export");
      await accessible(t, "export");
      assert.match(await (await caption(t, dialog)).inputValue(), /^Surface x⁴ .* Box: x −2\.5 to 2\.5.* Section z = 1\.5, curve enclosed by interval subdivision\. Mesh from 72 × 72 × 72 cells, at most 0\.00\d+ from the formula at [\d,]+ test points\. Parts can be missing only in cells of 0\.069 with triangles and in those that touch them\. Seen from −37\.5°, 30° above, in perspective\. Applicate \d/);
      await dialog.getByLabel("Resolution").selectOption("150");
    });
    assert.equal(svg.name, "Surface with five holes.svg");
    const drawing = svg.bytes.toString("utf8");
    assert.match(drawing, /^<svg [^>]*width="86mm"[^]*<image [^>]*href="data:image\/png;base64,[^]*<text /);
    assert.ok(await page.evaluate((s) => new DOMParser().parseFromString(s, "image/svg+xml").querySelector("parsererror") === null, drawing));
    const png = (await exported("Figure", "PNG", () => dialog.getByLabel("Resolution").selectOption("150"))).bytes;
    assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(41)], [508, 5906], "86 mm at 150 pixels per inch");
    const stl = (await exported("3D shape", "STL")).bytes;
    assert.equal(stl.length, 84 + 50 * stl.readUInt32LE(80));
    assert.ok(stl.readUInt32LE(80) > 100_000);
    const table = (await exported("Data", null)).bytes.toString("utf8").split("\n");
    assert.ok(table.includes("surface,line,x,y,z"));
    const points = table.filter((l) => /^\d/.test(l)).map((l) => l.split(",").map(Number));
    // Every point of the table satisfies the equation, as well as the mesh does.
    for (const [, , x, y, z] of points) assert.ok(Math.abs(x ** 4 + y ** 4 + z ** 4 - 5 * (x * x + y * y + z * z) + 11.8) < 0.15 && Math.abs(z - 1.5) < 1e-6);
    assert.ok(points.length > 300);
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), command(t, "Open file")]);
    await chooser.setFiles({ name: "other.cartesian", mimeType: "text/plain", buffer: Buffer.from(text.replace("offset = 1.5", "offset = 0.5").replace("Surface with five holes", "Other")) });
    await until("the opened file", async () => (await page.getByRole("heading", { level: 1 }).innerText()) === "Cartesian: Other");
    assert.equal(await settled(page), before.replace("z = 1.5", "z = 0.5"));
    // After a new start everything is there again.
    await page.waitForTimeout(500);
    await page.reload();
    assert.equal(await settled(page), before.replace("z = 1.5", "z = 0.5"));
  },

  async "space: palettes, and text at 150 and 200 percent"(t) {
    const { page, press } = t;
    await example(t, five);
    const dialog = page.getByRole("dialog", { name: "Settings" });
    for (const [name, file] of [["High contrast", "contrast"], ["Greyscale", "grey"]]) {
      await command(t, "Settings");
      await dialog.getByRole("radio", { name: new RegExp(name) }).check();
      await press(dialog.getByRole("button", { name: "Close" }));
      await settled(page);
      // The new colours are in the picture.
      assert.ok((await pixels(page, "near", "curve2")) > 200, name);
      await picture(t, `31-${file}`);
      await accessible(t, `space in ${name}`);
    }
    for (const size of ["150 %", "200 %"]) {
      await command(t, "Settings");
      await press(dialog.getByRole("radio", { name: size }));
      await press(dialog.getByRole("button", { name: "Close" }));
      await settled(page);
      assert.equal(await overflow(page), 0);
      await accessible(t, `space at ${size}`);
      const { height, width } = await plot(page).boundingBox();
      assert.ok(height > 120 && width > 200, `picture of ${width} x ${height}`);
      const hidden = await page.evaluate(() => {
        const bad = [];
        for (const e of document.querySelectorAll("header button, .below button, .tools button, .places button")) {
          if (!e.checkVisibility()) continue;
          const { left, right, top, bottom } = e.getBoundingClientRect();
          const hit = document.elementFromPoint((left + right) / 2, (top + bottom) / 2);
          if (left < 0 || right > innerWidth || !e.contains(hit)) bad.push(e.ariaLabel ?? e.textContent);
        }
        return bad;
      });
      assert.deepEqual(hidden, [], size);
      // What the picture says can be read from its first word on.
      const cut = await line(page).evaluate((box) => {
        const outer = box.getBoundingClientRect();
        return [...box.querySelectorAll(".claim *")].filter((e) => !e.closest(".hidden-text") && e.getBoundingClientRect().width > 0).some((e) => {
          const { left, right, top, bottom } = e.getBoundingClientRect();
          return left < outer.left - 0.5 || right > outer.right + 0.5 || top < outer.top - 0.5 || bottom > outer.bottom + 0.5;
        });
      });
      assert.ok(!cut, size);
      assert.match(await line(page).innerText(), /Enclosed[^]*section,\s+surface Measured/);
    }
    await picture(t, "32-large-text");
    await details(t, async (panel) => {
      await panel.getByTestId("section-statement").getByText("Enclosed", { exact: true }).waitFor();
      assert.equal(await overflow(page), 0);
      await picture(t, "33-large-text-details");
    });
  },
};

export const spacePhone = {
  async "space: two fingers move and enlarge, the keys have a z, and the targets are large"(t) {
    const { page, context } = t;
    await example(t, summits);
    const box = await plot(page).boundingBox();
    const devtools = await context.newCDPSession(page);
    const send = (type, touchPoints) => devtools.send("Input.dispatchTouchEvent", { type, touchPoints });
    const [cx, cy] = [box.x + box.width / 2, box.y + box.height * 0.6];
    const fingers = (d, by) => [{ x: cx - d, y: cy + by, id: 0 }, { x: cx + d, y: cy + by, id: 1 }];
    await send("touchStart", fingers(40, 0));
    for (let i = 1; i <= 8; i++) await send("touchMove", fingers(40 + 5 * i, 2 * i));
    await send("touchEnd", []);
    await settled(page);
    const { camera } = await seen(page);
    assert.ok(Math.abs(camera.zoom - 2) < 0.05 && camera.direction === -37.5, JSON.stringify(camera));
    for (const control of await page.locator("button:visible, input:visible, select:visible").all()) {
      const { width, height } = await control.boundingBox();
      const checkbox = (await control.getAttribute("type")) === "checkbox";
      assert.ok(checkbox || (width >= 24 && height >= 43.5), `${await control.evaluate((e) => e.outerHTML.slice(0, 120))}: ${width} x ${height}`);
    }
    await page.getByRole("button", { name: "Type an equation" }).tap();
    const key = (name) => page.getByRole("button", { name, exact: true }).tap();
    for (const name of ["z", "equals", "sin", "x", "closing bracket", "cos", "y", "closing bracket", "minus", "opening bracket", "x", "closing bracket"]) await key(name);
    // The key steps over a bracket that is there, and puts one where it is missing.
    assert.equal(await field(page, 2).inputValue(), "z=sin(x)cos(y)-(x)");
    await field(page, 2).fill("");
    for (const name of ["z", "equals", "x", "times", "y"]) await key(name);
    assert.equal(await field(page, 2).inputValue(), "z=x*y");
    await accessible(t, "formula keys in space");
    await picture(t, "34-keys");
    await key("Done");
    assert.match(await settled(page), /Surface 2: z = x·y|Surface 2: z = xy/);
    // The section has a colour of its own beside two surfaces.
    await page.getByRole("button", { name: "Section plane" }).tap();
    await settled(page);
    assert.equal(await page.locator("li.cut .nb").getAttribute("data-curve"), "3");
    assert.ok((await pixels(page, "near", "curve3")) > 30);
    await page.getByRole("button", { name: "Section plane" }).tap();
    await page.setViewportSize({ width: 844, height: 390 });
    await settled(page);
    assert.equal(await overflow(page), 0);
    assert.ok((await plot(page).boundingBox()).height > 220);
    await accessible(t, "space on its side");
    await picture(t, "35-on-its-side");
  },
};

/** Times between the pictures of the browser while a finger or the mouse turns the picture. */
async function turningTimes(t, rounds) {
  const { page, context } = t;
  const box = await plot(page).boundingBox();
  const devtools = await context.newCDPSession(page);
  await page.evaluate(() => {
    window.times = [];
    let last = 0;
    const next = (now) => {
      if (last) window.times.push(now - last);
      last = now;
      window.looking = requestAnimationFrame(next);
    };
    requestAnimationFrame(next);
  });
  let [x, y] = [box.x + box.width / 2, box.y + box.height * 0.6];
  const send = (type, touchPoints) => devtools.send("Input.dispatchTouchEvent", { type, touchPoints });
  if (t.touch) await send("touchStart", [{ x, y }]);
  else {
    await page.mouse.move(x, y);
    await page.mouse.down();
  }
  for (let i = 0; i < rounds; i++) {
    x += 5 * Math.sin(i / 12);
    y += 2 * Math.cos(i / 15);
    if (t.touch) await send("touchMove", [{ x, y }]);
    else await page.mouse.move(x, y);
    await page.waitForTimeout(12);
  }
  if (t.touch) await send("touchEnd", []);
  else await page.mouse.up();
  return page.evaluate(() => (cancelAnimationFrame(window.looking), window.times));
}

/** Saves the mesh of the chosen surface and reads it. */
async function savedMesh(t) {
  await command(t, "Export figure");
  const dialog = t.page.getByRole("dialog", { name: "Export" });
  await t.press(dialog.getByRole("radio", { name: "3D shape" }));
  await t.press(dialog.getByRole("radio", { name: "OBJ" }));
  await dialog.getByLabel("Project file, to repeat it").uncheck();
  return readObj((await download(t, () => t.press(dialog.getByRole("button", { name: "Save OBJ" })))).bytes.toString("utf8"));
}

export const spaceSingle = {
  async "space: the drawn picture is the mesh, whatever the view: its triangles projected by the test against the pixels"() {
    // This browser draws without a graphics card. Once it is made to behave as if there were one.
    const asWithCard = async (context) => {
      await prepare(context);
      await context.addInitScript(() => {
        const { getContext } = HTMLCanvasElement.prototype;
        HTMLCanvasElement.prototype.getContext = function (kind, wanted) {
          return getContext.call(this, kind, wanted && { ...wanted, failIfMajorPerformanceCaveat: false });
        };
      });
    };
    for (const [size, scale, given] of [["computer", 1, asWithCard], ["phone", 2, prepare]]) {
      const t = await open(size, "light", { scale, prepare: given });
      const { page, press } = t;
      await example(t, five);
      await press(page.getByRole("button", { name: "Remove the section" }).first());
      await details(t, async (panel) => {
        await press(panel.getByRole("radio", { name: "None" }).first());
        await press(panel.getByRole("group", { name: /^Properties/ }).getByRole("radiogroup", { name: "Axes" }).getByRole("radio", { name: "None" }));
        await press(panel.getByRole("button", { name: /^Colour 2/ }));
      });
      await settled(page);
      const { corners, faces } = await savedMesh(t);
      assert.ok(faces.length > 100_000);
      // The message about the saved file has the place of the line with the button for the details.
      await press(page.getByRole("button", { name: "Close the message" }));
      for (const [direction, elevation, parallel, zoom] of [[-37.5, 30, false, 1], [110, -20, false, 1], [0, 90, true, 1], [-150, 5, true, 1.5]]) {
        await details(t, async (panel) => {
          await type(page, "Direction in degrees", direction);
          await type(page, "Elevation in degrees", elevation);
          await press(panel.getByRole("radio", { name: parallel ? "Parallel" : "Perspective" }));
        });
        for (let z = 1; z < zoom; z *= 1.5) await command(t, "Zoom in");
        await settled(page);
        const what = await seen(page);
        assert.deepEqual([what.camera.direction, what.camera.elevation, what.camera.perspective], [direction, elevation, !parallel]);
        const project = projector(what);
        const flat = corners.map(project);
        const triangles = faces.flatMap((f) => f.flatMap((v) => flat[v].map((c) => Math.round(c * 100) / 100)));
        await page.evaluate(() => document.querySelectorAll(".floating").forEach((e) => (e.style.visibility = "hidden")));
        const { missing, extra, size: area, open: gaps } = await pixels(page, "mesh", { triangles, ratio: scale, skip: isPhone(size) ? 0 : 112 });
        await page.evaluate(() => document.querySelectorAll(".floating").forEach((e) => (e.style.visibility = "")));
        assert.ok(area > 10_000);
        assert.ok(gaps < area / 1000, `${gaps} of ${area} pixels are covered by the lines of the test only`);
        // Nothing is missing. At a grazing edge the card may touch a pixel more than the canvas of the test.
        assert.ok(missing === 0 && extra <= 10, `${missing} missing and ${extra} too many at ${size}, direction ${direction}, elevation ${elevation}: of ${area} pixels`);
      }
      await finish(t);
    }
  },

  async "space: every undecided cell of a section is under the line that is drawn in space"() {
    const t = await open("computer", "light", { prepare });
    const { page, press } = t;
    await example(t, five);
    await openDetails(t);
    const table = async () => {
      await command(t, "Export figure");
      const dialog = page.getByRole("dialog", { name: "Export" });
      await press(dialog.getByRole("radio", { name: "Data" }));
      await dialog.getByLabel("Undecided cells of the plotter").check();
      await dialog.getByLabel("Project file, to repeat it").uncheck();
      const text = (await download(t, () => press(dialog.getByRole("button", { name: "Save CSV" })))).bytes.toString("utf8").split("\n");
      const [head] = text.filter((l) => l.startsWith("equation"));
      return [head, text.filter((l) => /^\d/.test(l)).map((l) => l.split(",").slice(1).map(Number))];
    };
    // From above nothing lies before a section that hides what is above it.
    for (const [axis, offset, direction, elevation, place] of [["z", 1.5, 20, 50, (u, v) => [u, v, 1.5]], ["x", 1, 60, 10, (u, v) => [1, u, v]]]) {
      if (axis === "x") await press(page.getByRole("radio", { name: "x", exact: true }).first());
      await type(page, `${axis} of the section`, offset);
      await type(page, "Direction in degrees", direction);
      await type(page, "Elevation in degrees", elevation);
      await settled(page);
      const [head, cells] = await table();
      assert.equal(head, axis === "z" ? "equation,x_min,x_max,y_min,y_max" : "equation,y_min,y_max,z_min,z_max");
      assert.ok(cells.length > 2000);
      const project = projector(await seen(page));
      const points = cells.map(([a, b, c, d]) => project(place((a + b) / 2, (c + d) / 2)));
      const far = await pixels(page, "places", { points, name: "curve2", ratio: 1, reach: 1 });
      // The handle with its name lies over a few of them.
      const { handle } = await seen(page);
      const covered = points.filter(([x, y]) => x > handle[0] - 20 && x < handle[0] + 80 && Math.abs(y - handle[1]) < 45).length;
      assert.ok(far <= covered, `${far} of ${points.length} cells are not under the line, ${covered} may be covered`);
    }
    await finish(t);
  },

  async "space: how many pictures are late while the surface with 187,656 triangles turns"() {
    for (const [size, rate, most] of [["computer", 1, 0.5], ["phone", 1, 0.5], ["phone", 4, 0.6]]) {
      const t = await open(size, "light", { scale: isPhone(size) ? 2 : 1 });
      await example(t, five);
      const devtools = await t.context.newCDPSession(t.page);
      if (rate > 1) await devtools.send("Emulation.setCPUThrottlingRate", { rate });
      const times = await turningTimes(t, 150);
      const late = times.filter((v) => v > 25).length;
      const longest = Math.max(...times);
      console.log(`        ${size}, processor slowed down ${rate} times: ${late} of ${times.length} pictures later than 25 ms, the longest ${longest.toFixed(0)} ms`);
      // Without a graphics card, the browser of this test draws with the processor. The limits only notice that the work has grown.
      assert.ok(late < most * times.length, `${late} of ${times.length}`);
      await devtools.send("Emulation.setCPUThrottlingRate", { rate: 1 });
      await settled(t.page);
      await finish(t);
    }
  },

  async "space: a coarser picture while it moves on a slow device is named in the line, and nothing else is stated then"() {
    const t = await open("phone", "light", { scale: 2 });
    const { page } = t;
    await example(t, five);
    await settled(page);
    await page.evaluate(() => {
      const canvas = [...document.querySelectorAll("[role=application] canvas")].at(-1);
      const cells = () => JSON.stringify(JSON.parse(canvas.dataset.seen).solid.map((s) => s.cells));
      const fine = cells();
      const seen = (window.seen = { light: 0, wrong: [] });
      const channel = new MessageChannel();
      channel.port1.onmessage = () => {
        if (cells() === fine) return;
        seen.light++;
        const words = [document.querySelector("[data-test=line] .claim")?.innerText ?? "", ...[...document.querySelectorAll("[data-test=evidence] [role=img], [data-test=section-evidence] [role=img]")].map((e) => e.ariaLabel)];
        if (!/Preview\s+fewer triangles/.test(words[0]) || words.some((w) => /Measured|Enclosed/.test(w))) seen.wrong.push(words.join(" | "));
      };
      const next = () => (channel.port2.postMessage(0), requestAnimationFrame(next));
      next();
    });
    const devtools = await t.context.newCDPSession(page);
    await devtools.send("Emulation.setCPUThrottlingRate", { rate: 6 });
    for (let i = 0; i < 4 && (await page.evaluate(() => window.seen.light)) < 5; i++) await turningTimes(t, 120);
    await devtools.send("Emulation.setCPUThrottlingRate", { rate: 1 });
    const { light, wrong } = await page.evaluate(() => window.seen);
    console.log(`        ${light} pictures with fewer triangles`);
    assert.ok(light >= 5);
    assert.deepEqual(wrong, []);
    await settled(page);
    await line(page).getByText("Enclosed", { exact: true }).waitFor();
    await finish(t);
  },

  async "space: turning computes nothing again"() {
    const t = await open("computer");
    const { page } = t;
    await page.addInitScript(() => {
      window.jobs = 0;
      const { postMessage } = Worker.prototype;
      Worker.prototype.postMessage = function (...all) {
        window.jobs += "request" in all[0] ? 1 : 0;
        return postMessage.apply(this, all);
      };
    });
    await page.reload();
    await example(t, five);
    await page.waitForTimeout(400);
    const before = await page.evaluate(() => window.jobs);
    assert.ok(before > 3);
    await drag(t, [200, 600], [420, 500], { steps: 30 });
    await drag(t, [200, 600], [260, 640], { button: "right" });
    await page.mouse.wheel(0, -300);
    await settled(page);
    assert.notEqual((await seen(page)).camera.zoom, 1);
    assert.ok(Math.abs((await seen(page)).camera.right) > 0.01);
    assert.equal(await page.evaluate(() => window.jobs), before);
    await finish(t);
  },

  async "space: the wheel enlarges towards the pointer, a rectangle fills the picture, the cross of the axes turns the view"() {
    const t = await open("computer");
    const { page } = t;
    await example(t, summits);
    const box = await plot(page).boundingBox();
    const summit = [0, 1, 3];
    const before = projector(await seen(page))(summit);
    await page.mouse.move(box.x + before[0], box.y + before[1]);
    await page.mouse.wheel(0, -500);
    await settled(page);
    const after = await seen(page);
    const place = projector(after)(summit);
    assert.ok(after.camera.zoom > 1.8 && Math.hypot(place[0] - before[0], place[1] - before[1]) < 1.5, `${before} to ${place}`);
    await plot(page).press("0");
    await page.getByRole("button", { name: "Zoom to a rectangle" }).click();
    await drag(t, [before[0] - 50, before[1] - 40], [before[0] + 50, before[1] + 40]);
    await settled(page);
    const large = await seen(page);
    const centre = projector(large)(summit);
    assert.ok(large.camera.zoom > 7 && Math.abs(centre[0] - box.width / 2) < 12 && Math.abs(centre[1] - box.height / 2) < 12, `${centre}, ${large.camera.zoom}`);
    // Enlarged, the picture turns about the place where it was taken hold of.
    await drag(t, [centre[0], centre[1]], [centre[0] + 100, centre[1] + 20]);
    await settled(page);
    const turned = await seen(page);
    const kept = projector(turned)(summit);
    assert.ok(Math.abs(turned.camera.direction - large.camera.direction) > 35 && Math.hypot(kept[0] - centre[0], kept[1] - centre[1]) < 12, `${centre} to ${kept}`);
    await page.keyboard.press("ArrowRight");
    // A letter looks along its axis, and a second time from behind.
    for (const [axis, first, second] of [["z", [0, 90], [0, -90]], ["x", [90, 0], [-90, 0]], ["y", [180, 0], [0, 0]]]) {
      for (const view of [first, second]) {
        await page.getByTestId("gizmo").getByText({ x: "\u{1d465}", y: "\u{1d466}", z: "\u{1d467}" }[axis], { exact: true }).click();
        await settled(page);
        const { direction, elevation } = (await seen(page)).camera;
        assert.deepEqual([direction, elevation], view, axis);
      }
    }
    await finish(t);
  },

  async "space: without WebGL2 the surface is still drawn, and the page says how"() {
    const without = async (context) => {
      await prepare(context);
      await context.addInitScript(() => {
        const { getContext } = HTMLCanvasElement.prototype;
        HTMLCanvasElement.prototype.getContext = function (kind, ...more) {
          return kind === "webgl2" ? null : getContext.call(this, kind, ...more);
        };
      });
    };
    for (const size of ["computer", "phone"]) {
      const t = await open(size, "light", { prepare: without });
      const { page, press } = t;
      await example(t, five);
      const message = page.getByTestId("graphics");
      await message.getByText("No WebGL2 on this device.").waitFor();
      await until("the simpler picture", async () => (await pixels(page, "drawn")) > 20_000);
      // The evidence and the section do not depend on the drawing.
      await line(page).getByText("Enclosed", { exact: true }).waitFor();
      await accessible(t, "without WebGL2");
      if (pictures) await page.screenshot({ path: join(pictures, `36-no-webgl2-${size}.png`) });
      await command(t, "Export figure");
      const dialog = page.getByRole("dialog", { name: "Export" });
      await dialog.getByText("This device offers no WebGL2").waitFor();
      await press(dialog.getByRole("radio", { name: "3D shape" }));
      await press(dialog.getByRole("radio", { name: "STL" }));
      await dialog.getByLabel("Project file, to repeat it").uncheck();
      const [file] = await Promise.all([page.waitForEvent("download"), press(dialog.getByRole("button", { name: "Save STL" }))]);
      const { length } = readFileSync(await file.path());
      assert.ok(length > 1_000_000, `${file.suggestedFilename()} has ${length} bytes`);
      await finish(t);
    }
  },

  async "space: a lost graphics card is explained, replaced by a simpler drawing, and comes back"() {
    const t = await open("computer", "light", {
      async prepare(context) {
        await prepare(context);
        await context.addInitScript(() => {
          const { getContext } = HTMLCanvasElement.prototype;
          HTMLCanvasElement.prototype.getContext = function (kind, ...more) {
            const made = getContext.call(this, kind, ...more);
            if (kind === "webgl2") window.card = made;
            return made;
          };
        });
      },
    });
    const { page } = t;
    await example(t, five);
    const before = await pixels(page, "drawn");
    await page.evaluate(() => {
      window.lose = window.card.getExtension("WEBGL_lose_context");
      window.lose.loseContext();
    });
    const message = page.getByTestId("graphics");
    await message.getByText("The graphics card was reset.").waitFor();
    await until("the simpler picture", async () => (await pixels(page, "drawn")) > 0.6 * before);
    if (pictures) await page.screenshot({ path: join(pictures, "37-lost-card.png") });
    // It can still be turned meanwhile.
    await drag(t, [200, 600], [240, 600]);
    await settled(page);
    await undo(t);
    await page.evaluate(() => window.lose.restoreContext());
    await message.waitFor({ state: "detached" });
    await until("the same picture", async () => Math.abs((await pixels(page, "drawn")) - before) < 0.002 * before);
    // If the browser never gives it back, a new canvas is tried.
    await page.evaluate(() => {
      window.card.canvas.addEventListener("webglcontextrestored", (e) => e.stopImmediatePropagation(), { capture: true });
      window.card.getExtension("WEBGL_lose_context").loseContext();
    });
    await message.waitFor();
    await message.waitFor({ state: "detached", timeout: 12_000 });
    await until("a new canvas", async () => Math.abs((await pixels(page, "drawn")) - before) < 0.002 * before);
    // The browser itself reports that a context was lost.
    t.faults.splice(0, t.faults.length, ...t.faults.filter((f) => !/CONTEXT_LOST|context.*lost/i.test(f)));
    await finish(t);
  },

  async "space: with the keyboard alone, from a formula to a section and a saved table"() {
    const t = await open("computer");
    const { page } = t;
    const key = (k) => page.keyboard.press(k);
    const focused = () => page.evaluate(() => document.activeElement.ariaLabel || document.activeElement.textContent.trim());
    const tabTo = async (name, back = false) => {
      for (let i = 0; i < 90; i++) {
        if (name.test(await focused())) return;
        await key(back ? "Shift+Tab" : "Tab");
      }
      throw new Error(`the focus never came to ${name}`);
    };
    await page.keyboard.type("x^2 + y^2 + z^2 = 9");
    await settled(page);
    await page.waitForTimeout(800);
    await tabTo(/^Draw the surface in space$/);
    await key("Enter");
    await settled(page);
    assert.match(await focused(), /^Picture in space/);
    const frame = await page.evaluate(() => getComputedStyle(document.activeElement).outlineStyle);
    assert.equal(frame, "solid");
    for (const k of ["ArrowLeft", "ArrowUp", "Shift+ArrowRight", "+", "p"]) await key(k);
    await settled(page);
    const { camera } = await seen(page);
    assert.deepEqual([camera.direction, camera.elevation, camera.zoom, camera.perspective], [-32.5, 35, 1.25, false]);
    assert.ok(camera.right > 0.04);
    await key("x");
    assert.equal((await seen(page)).camera.direction, 90);
    await key("0");
    await key("s");
    assert.match(await settled(page), /Section z = 0\./);
    await key("PageUp");
    assert.match(await settled(page), /Section z = 0\.\d+\./);
    await tabTo(/^Position of the section$/, true);
    await key("Home").catch(() => {});
    await key("ArrowRight");
    await key("Control+k");
    await page.keyboard.type("export");
    await key("Enter");
    await page.getByRole("dialog", { name: "Export" }).waitFor();
    await tabTo(/^Figure$/);
    await key("ArrowRight");
    await key("ArrowRight");
    const files = [];
    page.on("download", (d) => files.push(d));
    await tabTo(/^Save CSV$/);
    await key("Enter");
    await until("table and project", () => files.length === 2);
    await key("Control+k");
    await page.keyboard.type("120-cell");
    await key("Enter");
    assert.match(await settled(page), /120-cell\. Slice at 0/);
    await tabTo(/^Picture in space/);
    await key("Control+ArrowRight");
    assert.equal(await page.getByRole("textbox", { name: "Angle xw in degrees" }).inputValue(), "5.0");
    await key("Space");
    await page.getByRole("button", { name: "Pause" }).waitFor();
    await key("Escape");
    await page.getByRole("button", { name: "Play", exact: true }).waitFor();
    await finish(t);
  },

  async "space: a fine surface shows its progress, can be stopped, and the coarse one stays"() {
    const t = await open("computer");
    const { page } = t;
    await example(t, five);
    await openDetails(t);
    await sign(page, 1).click();
    await type(page, "Cells along the longest side, 8 to 500", 400);
    await line(page).getByRole("img", { name: "Computing" }).waitFor();
    await line(page).getByText(/^\d+ %$/).waitFor();
    // The measured surface of before stays, and stays Measured, until the quick one of the new request replaces it.
    await until("the quick surface", async () => /Preview[^]*A finer surface is being computed\./.test(await statement(page).innerText()));
    if (pictures) await page.screenshot({ path: join(pictures, "38-computing.png") });
    await line(page).getByRole("button", { name: "Stop" }).click();
    await statement(page).getByText("The finer surface was stopped.").waitFor();
    await line(page).getByRole("button", { name: "Go on" }).waitFor();
    assert.match(await plot(page).getAttribute("aria-label"), /Surface 1/);
    await type(page, "Cells along the longest side, 8 to 500", 60);
    await settled(page);
    assert.match(await statement(page).innerText(), /^Measured/);
    await finish(t);
  },

  async "space: a surface that needs much memory is asked for, and nothing is lost"() {
    const t = await open("computer");
    const { page } = t;
    await example(t, five);
    await openDetails(t);
    await sign(page, 1).click();
    await type(page, "Cells along the longest side, 8 to 500", 500);
    // At once, before seconds of work, and with the coarser surface still in the picture.
    const asked = line(page).getByTestId("memory");
    await asked.getByText(/^1,\d\d\d MB$/).waitFor({ timeout: 3000 });
    await statement(page).getByText(/^With 500 cells along the longest side, the surface needs about 1,\d\d\d MB of memory\. It is not computed before you agree\./).waitFor();
    const words = await settled(page);
    assert.match(words, /Surface 1: .* Measured\./);
    await accessible(t, "question about the memory");
    if (pictures) await page.screenshot({ path: join(pictures, "39-memory.png") });
    await asked.getByRole("button", { name: "Compute" }).click();
    await line(page).getByRole("img", { name: "Computing" }).waitFor();
    assert.equal(await asked.count(), 0);
    await line(page).getByRole("button", { name: "Stop" }).click();
    await statement(page).getByText("The finer surface was stopped.").waitFor();
    await finish(t);
  },

  async "space: large parts that the mesh misses are announced beside the picture"() {
    const t = await open("computer");
    const { page } = t;
    await page.keyboard.type("(x^2+y^2+z^2-9)^2*(x^2+y^2+z^2-1) = 0");
    await page.keyboard.press("Enter");
    await until("the picture in space", async () => /^Picture in space/.test((await plot(page).getAttribute("aria-label")) ?? ""));
    await openDetails(t);
    assert.match(await settled(page), /Parts of any size can be missing: [\d,]+ cells without triangles are not excluded\./);
    await statement(page).getByText(/Parts of any size can be missing: in [\d,]+ cells without triangles, for example at x = .*, interval arithmetic cannot exclude the equation\./).waitFor();
    await page.getByRole("button", { name: "Close the message" }).click();
    await line(page).getByText("may miss any size").waitFor();
    if (pictures) await page.screenshot({ path: join(pictures, "40-missed.png") });
    await finish(t);
  },

  async "space: a jump to another view shows the way between, and a pressed button keeps its mark under the pointer"() {
    const t = await open("computer", "light", { reducedMotion: "no-preference" });
    const { page } = t;
    await example(t, summits);
    const directions = await page.evaluate(async () => {
      const canvas = [...document.querySelectorAll("[role=application] canvas")].at(-1);
      document.querySelector("[role=application]").dispatchEvent(new KeyboardEvent("keydown", { key: "x", bubbles: true }));
      const list = [];
      for (let i = 0; i < 60; i++) {
        await new Promise((resolve) => requestAnimationFrame(resolve));
        list.push(JSON.parse(canvas.dataset.seen).camera.direction);
      }
      return list;
    });
    const between = directions.filter((d) => d > -37 && d < 89.5);
    assert.ok(between.length > 1 && directions.at(-1) === 90 && directions.every((d, i) => i === 0 || d >= directions[i - 1]), directions.join());
    const button = page.getByRole("button", { name: "Section plane" });
    await button.click();
    await page.waitForTimeout(200);
    const mark = () => button.evaluate((e) => {
      const bar = getComputedStyle(e, "::before");
      const colour = (name) => `rgb(${[1, 3, 5].map((i) => Number.parseInt(document.documentElement.style.getPropertyValue(name).slice(i, i + 2), 16)).join(", ")})`;
      return [getComputedStyle(e).backgroundColor === colour("--mark"), getComputedStyle(e).color === colour("--ink"), bar.width === "2px" && bar.backgroundColor === colour("--ink")];
    });
    assert.deepEqual(await mark(), [true, true, true], "under the pointer");
    await page.mouse.move(600, 400);
    await page.waitForTimeout(200);
    assert.deepEqual(await mark(), [true, true, true], "without it");
    await finish(t);
  },

  async "space: the list comes to rest with formulas of every length on narrow phones"() {
    for (const width of [320, 360, 390]) {
      const t = await open({ width, height: 700 }, "light", { hasTouch: true, isMobile: true });
      const { page } = t;
      await page.getByRole("textbox", { name: "Equation" }).fill("x = 1");
      await page.keyboard.press("Escape");
      for (let n = 1; n < 12; n++) {
        await edit(t, 1, `y = x^2${" + x".repeat(n)}`);
        await page.keyboard.press("Escape");
        await page.waitForTimeout(120);
        const heights = await page.evaluate(async () => {
          const row = document.querySelector("li.eq");
          const all = new Set();
          for (let i = 0; i < 10; i++) {
            await new Promise((resolve) => requestAnimationFrame(resolve));
            all.add(row.getBoundingClientRect().height);
          }
          return [...all];
        });
        assert.equal(heights.length, 1, `${width} pixels, ${n} terms: heights ${heights}`);
      }
      await finish(t);
    }
  },

  async "space: moving a slider keeps the old surface for a moment, never as a result, and the box stays"() {
    const t = await open("computer");
    const { page } = t;
    await page.keyboard.type("z = a sin(x + y)");
    await page.getByRole("button", { name: "Draw the surface in space" }).click();
    await page.keyboard.press("Escape");
    await openDetails(t);
    const first = await settled(page);
    const slider = page.getByRole("slider", { name: "Parameter a" });
    await slider.focus();
    for (let i = 0; i < 12; i++) await page.keyboard.press("PageDown");
    const words = await settled(page);
    assert.match(words, /At most 0\.\d+ from the formula at the test points/);
    assert.equal(words.split("Surface")[0], first.split("Surface")[0], "the box is as before");
    // The heights are above and below the box now, and the page says that it cuts them off.
    assert.match(await statement(page).innerText(), /The surface goes on outside the box\./);
    await page.getByRole("button", { name: "Fit to the surface" }).click();
    assert.match(await settled(page), /x from −5 to 5, y from −5 to 5, z from −6 to 6\./);
    await finish(t);
  },

  async "space: a typed cube in four dimensions becomes a shape, and playing without reduced motion is smooth and one step of undo"() {
    const t = await open("computer", "light", { reducedMotion: "no-preference" });
    const { page } = t;
    await page.keyboard.type("max(|x|, |y|, |z|, |w|) = 1");
    await page.getByRole("button", { name: "Draw the surface in space" }).click();
    await settled(page);
    const offer = page.getByTestId("other-picture");
    await until("the offer of the shape", async () => /With w this is the cube in four dimensions\.$/.test(await offer.getByRole("button").getAttribute("title")));
    await offer.getByRole("button", { name: "Draw the shape" }).click();
    assert.match(await settled(page), /Cube in four dimensions\. Slice at 0: 8 corners/);
    const angle = page.getByRole("textbox", { name: "Angle xw in degrees" });
    await page.getByRole("button", { name: "Play", exact: true }).click();
    const seenAngles = new Set();
    for (let i = 0; i < 20; i++) {
      seenAngles.add(await angle.inputValue());
      await page.waitForTimeout(50);
    }
    assert.ok(seenAngles.size > 12, `${seenAngles.size} different angles in a second`);
    await page.getByRole("button", { name: "Pause" }).click();
    await undo(t);
    assert.equal(await angle.inputValue(), "0.0");
    await finish(t);
  },

  async "space: everything stays inside the window at the scales of common laptops"() {
    for (const [width, height, scale] of [[1280, 890, 1.5], [1536, 864, 1.25], [1097, 617, 1.75], [1280, 720, 1.5], [960, 700, 2], [768, 1024, 2], [700, 500, 1.5], [360, 480, 3]]) {
      for (const name of [five, cube]) {
        const t = await open({ width, height }, "dark", { scale });
        const { page } = t;
        await example(t, name);
        assert.equal(await overflow(page), 0);
        const outside = await page.evaluate(() =>
          [...document.querySelectorAll("button, input, canvas")].filter((e) => e.checkVisibility() && !e.closest(".scroll")).flatMap((e) => {
            const { left, right, top, bottom } = e.getBoundingClientRect();
            return left < 0 || top < 0 || right > innerWidth || bottom > innerHeight + 0.5 ? [e.ariaLabel ?? e.textContent ?? e.tagName] : [];
          }),
        );
        assert.deepEqual(outside, [], `${width} x ${height}`);
        await line(page).getByText(name === five ? "Enclosed" : "Measured", { exact: true }).waitFor();
        await finish(t);
      }
    }
  },

  async "space: a curve of a section goes into the plane, and both pictures keep their lists"() {
    const t = await open("computer");
    const { page } = t;
    await example(t, five);
    await openDetails(t);
    await page.getByRole("button", { name: "Open in the plane" }).click();
    const words = await settled(page);
    assert.match(words, /^Plot, x from .* Equation 1: x⁴/);
    assert.equal(await page.getByRole("textbox", { name: "Value of z" }).inputValue(), "1.50");
    assert.ok((await pixelsOf(page, "curve1")) > 300);
    // The tab of the other picture says that there is something in it.
    const tab = (name) => page.getByRole("radiogroup", { name: "Picture", exact: true }).getByRole("radio", { name, exact: true });
    assert.deepEqual([await tab("Space").getAttribute("title"), await tab("Plane").getAttribute("title")], ["1 entry", null]);
    await tab("Space").click();
    assert.match(await settled(page), /^Picture in space.*Section z = 1\.5/);
    assert.deepEqual([await tab("Space").getAttribute("title"), await tab("Plane").getAttribute("title")], [null, "1 entry"]);
    await finish(t);
  },

  async "space, application on Android: Back closes what was opened last, and what a file contains stays"() {
    const t = await openApplication("phone", { userAgent: ANDROID });
    const { page, press } = t;
    const [left, closed] = [{ left: true }, { left: false }];
    const menu = page.getByRole("menu");
    const dialog = page.getByRole("dialog");
    const section = page.locator("ul[aria-label=Equations]").getByRole("heading", { name: "Section" });
    const button = page.getByRole("button", { name: "Section plane" });
    const undo = page.getByRole("button", { name: "Undo", exact: true });
    // The section of this example came with the project.
    await example(t, five);
    await section.waitFor();
    assert.deepEqual(await t.back(), left);
    await section.waitFor();
    await command(t, "Examples");
    await page.getByRole("dialog", { name: "Examples" }).waitFor();
    assert.deepEqual(await t.back(), closed, "the examples over a project");
    await page.getByRole("dialog").waitFor({ state: "detached" });

    await command(t, "Examples");
    await example(t, summits);
    for (const name of ["Add a shape", /^Project /, "More", /^More for equation 1/]) {
      await press(page.getByRole("button", { name, exact: typeof name === "string" }).first());
      await menu.waitFor();
      assert.deepEqual(await t.back(), closed, String(name));
      await menu.waitFor({ state: "detached" });
    }
    for (const name of ["Settings", "Export figure"]) {
      await command(t, name);
      await dialog.waitFor();
      assert.deepEqual(await t.back(), closed, name);
      await dialog.waitFor({ state: "detached" });
    }
    // One over the other: the section, its properties, a menu in them.
    await press(button);
    await section.waitFor();
    await settled(page);
    await press(page.getByRole("button", { name: "Details", exact: true }));
    await dialog.getByRole("heading", { name: /^Section z =/ }).waitFor();
    assert.deepEqual(await t.back(), closed);
    await dialog.waitFor({ state: "detached" });
    await section.waitFor();
    // In the plane nothing of it is open.
    await press(page.getByRole("radio", { name: "Plane", exact: true }));
    await page.waitForTimeout(100);
    assert.deepEqual(await t.back(), left);
    await press(page.getByRole("radio", { name: "Space", exact: true }));
    await section.waitFor();
    assert.deepEqual(await t.back(), closed);
    await section.waitFor({ state: "detached" });
    assert.equal(await button.getAttribute("aria-pressed"), "false");
    assert.deepEqual(await t.back(), left);
    await undo.tap();
    await section.waitFor();
    assert.deepEqual(await t.back(), left, "a section that Undo has brought back");

    // An open line with the keys, over a section.
    await press(button);
    await press(button);
    await press(page.getByRole("button", { name: "Type an equation" }));
    const keys = page.getByRole("group", { name: "Formula keys" });
    await keys.waitFor();
    assert.deepEqual(await t.back(), closed);
    await keys.waitFor({ state: "detached" });
    await section.waitFor();
    assert.deepEqual(await t.back(), closed);
    await section.waitFor({ state: "detached" });

    await command(t, "Examples");
    await example(t, cube);
    // The message about the project before stands in the line, where Play is, until it is closed.
    const message = page.getByRole("button", { name: "Close the message" });
    if (await message.count()) await press(message);
    await press(page.getByRole("button", { name: "Play", exact: true }));
    await page.getByRole("button", { name: "Pause", exact: true }).waitFor();
    await press(page.getByRole("button", { name: "Details", exact: true }));
    await dialog.waitFor();
    assert.deepEqual(await t.back(), closed);
    await dialog.waitFor({ state: "detached" });
    await page.getByRole("button", { name: "Pause", exact: true }).waitFor();
    assert.deepEqual(await t.back(), closed);
    await page.getByRole("button", { name: "Play", exact: true }).waitFor();
    assert.deepEqual(await t.back(), left);
    assert.equal(t.listeners.size, 1);
    await finish(t);

    // Tablets have tools beside the picture.
    const tablet = await openApplication("tablet", { userAgent: ANDROID });
    await example(tablet, five);
    const views = tablet.page.getByRole("button", { name: "Standard views" });
    await tablet.press(views);
    await tablet.page.getByRole("menu").waitFor();
    assert.deepEqual(await tablet.back(), closed);
    await tablet.page.getByRole("menu").waitFor({ state: "detached" });
    await standardView(tablet, "Move the picture");
    // No button shows this tool, so the line does, with a way out.
    const moving = line(tablet.page).getByText("Move", { exact: true });
    await moving.waitFor();
    assert.deepEqual(await tablet.back(), closed);
    await moving.waitFor({ state: "detached" });
    await standardView(tablet, "Move the picture");
    await tablet.press(line(tablet.page).getByRole("button", { name: "End moving" }));
    await moving.waitFor({ state: "detached" });
    const rectangle = tablet.page.getByRole("button", { name: "Zoom to a rectangle" });
    await tablet.press(rectangle);
    assert.equal(await rectangle.getAttribute("aria-pressed"), "true");
    assert.deepEqual(await tablet.back(), closed);
    assert.equal(await rectangle.getAttribute("aria-pressed"), "false");
    assert.deepEqual(await tablet.back(), left);
    await finish(tablet);
  },

  async "space, application: figure, shape and tables with all their files get one name, with one dialog"() {
    const t = await openApplication();
    const { page, disk, user, press } = t;
    await example(t, five);
    const dialog = page.getByRole("dialog", { name: "Export" });
    const notice = page.getByTestId("notice");
    const exported = async (what, format) => {
      await command(t, "Export figure");
      await press(dialog.getByRole("radio", { name: what }));
      if (format?.length === 3) await press(dialog.getByRole("radio", { name: format, exact: true }));
      else if (format) await dialog.getByLabel(format).check();
      await press(dialog.getByRole("button", { name: /^Save (SVG|PNG|STL|OBJ|CSV)$/ }));
    };
    const ways = [
      ["Figure", "SVG", "svg", ["txt", "cartesian"]],
      ["Figure", "PNG", "png", ["txt", "cartesian"]],
      ["3D shape", "STL", "stl", ["cartesian"]],
      ["3D shape", "OBJ", "obj", ["cartesian"]],
      ["Data", "Points of the cut line, x, y and z", "csv", ["cartesian"]],
      ["Data", "Undecided cells of the plotter", "csv", ["cartesian"]],
    ];
    for (const [i, [what, format, ending, others]] of ways.entries()) {
      user.names = `Result ${i}.${ending}`;
      user.asked = 0;
      await exported(what, format);
      const names = [ending, ...others].map((e) => `Result ${i}.${e}`);
      await notice.getByText(`Saved: ${names.join(", ")}.`).waitFor();
      assert.equal(user.asked, 1, `${what}, ${format}`);
      for (const name of names) assert.ok(disk.has(name), name);
      assert.match(disk.get(`Result ${i}.cartesian`), /^cartesian-project 2\n[^]*offset = 1\.5/);
    }
    assert.match(disk.get("Result 3.obj"), /^#[^]*\nv [^]*\nf /);
    assert.match(disk.get("Result 5.csv"), /Undecided cells of the section z = 1\.5/);
    // The copies are not the file of the project.
    user.names = "";
    await page.keyboard.press("Control+s");
    await notice.getByText("Saved as Surface with five holes.cartesian.").waitFor();
    // Files that are there stay, if the user wants it, and closing the dialog of the system writes nothing.
    disk.set("Result 2.cartesian", "mine");
    [user.names, user.replaces] = ["Result 2.stl", false];
    await exported("3D shape", "STL");
    await notice.getByText("Not written: Result 2.cartesian.").waitFor();
    assert.equal(disk.get("Result 2.cartesian"), "mine");
    user.names = null;
    const before = disk.size;
    await exported("3D shape", "OBJ");
    await page.waitForTimeout(100);
    assert.ok(await dialog.isVisible());
    assert.equal(disk.size, before);
    await finish(t);

    // A phone asks for every file, so one is enough at first.
    const phone = await openApplication("phone", { userAgent: ANDROID });
    await example(phone, five);
    await command(phone, "Export figure");
    const small = phone.page.getByRole("dialog", { name: "Export" });
    assert.equal(await small.getByLabel("Project file, to repeat it").isChecked(), false);
    assert.equal(await small.getByTestId("dialogs").count(), 0);
    await small.getByLabel("Project file, to repeat it").check();
    await small.getByText("One dialog per file", { exact: true }).waitFor();
    assert.equal(await small.getByLabel("Caption as a text file").isChecked(), false);
    await finish(phone);
  },

  async "space: another project over work that is not saved, and a deleted shape: Undo restores everything"() {
    for (const size of ["computer", "phone"]) {
      const t = await open(size);
      const { page, press } = t;
      const notice = page.getByTestId("notice");
      await example(t, summits);
      await edit(t, 1, "z = a x y");
      await page.keyboard.press("Escape");
      await settled(page);
      // The box keeps its heights when the value changes, and it must have the same ones after Undo.
      await type(page, "Value of a", "3");
      await press(page.getByRole("button", { name: "Section plane" }));
      const before = await settled(page);
      assert.match(before, /z from −\d.* Section z = 0/);
      await command(t, "New project");
      await notice.getByText("The project \u201cTwo summits\u201d was closed. It has changes that are not saved.").waitFor();
      await field(page, 1).fill("y = 4");
      await press(notice.getByRole("button", { name: "Undo" }));
      assert.equal(await settled(page), before);
      await press(page.getByRole("button", { name: "Add a shape", exact: true }));
      await press(page.getByRole("menuitem", { name: /^24-cell/ }));
      const shaped = await settled(page);
      assert.match(shaped, /24-cell/);
      await press(page.getByRole("button", { name: "More for shape 2" }).first());
      await press(page.getByRole("menuitem", { name: "Delete" }));
      await notice.getByText("Shape 2 was deleted.").waitFor();
      assert.equal(await settled(page), before);
      await press(notice.getByRole("button", { name: "Undo" }));
      assert.equal(await page.locator("ul[aria-label=Equations] > li.eq").count(), 2);
      await finish(t);
    }
  },

  async "space: Undo is still there when the application was ended in the background"() {
    const t = await open("phone");
    const { page, press } = t;
    await example(t, five);
    await press(page.getByRole("button", { name: "Add a shape", exact: true }));
    await press(page.getByRole("menuitem", { name: /^Simplex/ }));
    const shaped = await settled(page);
    assert.match(shaped, /Simplex in four dimensions/);
    await press(page.getByRole("radio", { name: "Plane", exact: true }));
    await add(t, "y = x");
    await settled(page);
    await page.reload();
    assert.match(await settled(page), /^Plot, .*Equation 1: y = x/);
    const undo = page.getByRole("button", { name: "Undo", exact: true });
    // One step: the way into the plane was none. Undo stays where the equation was typed.
    await undo.tap();
    assert.match(await settled(page), /^Plot without a curve/);
    await press(page.getByRole("radio", { name: "Space", exact: true }));
    // The shape is there, but nothing is selected any more; the picture shows the first entry.
    assert.match(await settled(page), /^Picture in space, .*Section z = 1\.5/);
    await press(page.getByRole("button", { name: /^Shape 2: Simplex/ }));
    assert.equal(await settled(page), shaped);
    while (await undo.isEnabled()) await undo.tap();
    assert.equal(await field(page, 1).inputValue(), "", "the empty line, with the examples below it");
    assert.equal(await page.getByRole("list", { name: "Examples" }).getByRole("button").count(), 4);
    for (let i = 0; i < 2; i++) {
      await press(page.getByRole("button", { name: "More", exact: true }));
      await press(page.getByRole("menuitem", { name: "Redo" }));
    }
    assert.match(await settled(page), /^Picture in space/);
    await finish(t);
  },

  async "space: nothing is stated about a picture that is still the former one, on a slow computer with and without WebGL2"() {
    for (const card of [true, false]) {
      // Without it the picture comes later than the result, because a coarser mesh is computed for it first.
      const prepare = (context) =>
        context.addInitScript(() => {
          const get = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function (kind, ...more) {
            return kind.startsWith("webgl") ? null : get.call(this, kind, ...more);
          };
        });
      const t = await open({ width: 1600, height: 1000 }, "light", card ? { scale: 2 } : { prepare });
      const { page } = t;
      await page.keyboard.type("z = a sin(x + y) + b");
      await page.keyboard.press("Enter");
      await until("the picture in space", async () => /^Picture in space/.test((await plot(page).getAttribute("aria-label")) ?? ""));
      await page.keyboard.press("Escape");
      await openDetails(t);
      await settled(page);
      const devtools = await t.context.newCDPSession(page);
      await devtools.send("Emulation.setCPUThrottlingRate", { rate: 4 });
      await page.evaluate(() => {
        const seen = (window.seen = { claims: 0, silent: 0, wrong: [] });
        const frame = document.querySelector("[role=application]");
        const look = () => {
          const wanted = Object.fromEntries([...document.querySelectorAll("ul[aria-label=Equations] ~ * input[type=range], .params input[type=range]")].map((e) => [e.ariaLabel.replace("Parameter ", ""), e.valueAsNumber]));
          const words = [document.querySelector("[data-test=statement]").innerText, document.querySelector("[data-test=line]").innerText, document.querySelector("[data-test=evidence] [role=img]")?.ariaLabel ?? "", frame.ariaLabel].join(" ");
          const claims = /Measured|Preview|At most|triangles|max |may miss/.test(words);
          seen[claims ? "claims" : "silent"]++;
          const { solid } = JSON.parse([...frame.querySelectorAll("canvas")].at(-1).dataset.seen);
          if (!claims) return;
          const fits = solid.some(({ values }) => Object.entries(wanted).every(([name, value]) => Math.abs(values[name] - value) < 1e-9));
          // The grid that the words name is the one of the drawn mesh.
          const points = (solid[0]?.cells[0] + 1) * (solid[0]?.cells[1] + 1);
          const said = /computed at ([\d,]+) points/.exec(words)?.[1].replaceAll(",", "");
          if (!fits || (said && Number(said) !== points)) seen.wrong.push([words.slice(0, 90), JSON.stringify(solid), JSON.stringify(wanted)]);
        };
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
      for (let k = 0; k < 6; k++) {
        const x = slider.x + slider.width * (0.25 + 0.06 * k);
        await page.mouse.move(x, y);
        await page.mouse.down();
        for (let i = 1; i <= 12; i++) {
          await page.mouse.move(x + 4 * i, y);
          await page.waitForTimeout(14);
        }
        await page.mouse.up();
        await page.waitForTimeout(1500);
      }
      const seen = await page.evaluate(() => window.seen);
      console.log(`    ${seen.claims} refreshes with a statement, ${seen.silent} without${card ? "" : ", no WebGL2"}`);
      assert.deepEqual(seen.wrong.slice(0, 3), []);
      assert.ok(seen.claims > 50 && seen.silent > 10, "both states were seen");
      await devtools.send("Emulation.setCPUThrottlingRate", { rate: 1 });
      await settled(page);
      assert.match(await statement(page).innerText(), /^Measured/);
      await finish(t);
    }
  },

  async "space: nothing is cut off beside and below the picture at any width, and the line keeps its height"() {
    const t = await open({ width: 1280, height: 760 });
    const { page, context } = t;
    await example(t, five);
    await openDetails(t);
    await sign(page, 1).click();
    const devtools = await context.newCDPSession(page);
    const seen = new Set();
    for (const name of ["a surface", "a shape"]) {
      if (name === "a shape") {
        await page.getByRole("button", { name: "Add a shape", exact: true }).click();
        await page.getByRole("menuitem", { name: /^Cube/ }).click();
      }
      for (const scale of [1, 1.5]) {
        for (let width = 900; width <= 2000; width += scale === 1 ? 20 : 100) {
          await devtools.send("Emulation.setDeviceMetricsOverride", { width, height: 760, deviceScaleFactor: scale, mobile: false });
          await until(`the width ${width}`, () => page.evaluate((w) => innerWidth === w, width));
          await settled(page);
          const { out, height, wide, device } = await page.evaluate(() => {
            const out = [];
            for (const line of document.querySelectorAll(".below, .tools")) {
              if (line.scrollWidth > line.clientWidth || line.scrollHeight > line.clientHeight) out.push(`${line.className} is too full`);
              const { left, right } = line.getBoundingClientRect();
              for (const e of line.querySelectorAll("*")) {
                const box = e.getBoundingClientRect();
                if (e.checkVisibility() && !e.closest(".hidden-text") && box.width > 0 && (box.left < left - 0.5 || box.right > right + 0.5)) out.push(`${line.className}: ${e.textContent.trim() || e.tagName}`);
              }
            }
            return { out, height: document.querySelector(".below").getBoundingClientRect().height, wide: document.documentElement.dataset.layout === "wide", device: document.querySelector("[data-test=provenance]")?.textContent };
          });
          assert.deepEqual(out, [], `${name}, ${width} at ${scale}`);
          assert.equal(height, wide ? 44 : 52, `${name}, ${width} at ${scale}`);
          if (wide) assert.match(device, /this device/i, `the place of the computation at ${width}`);
          const words = (await line(page).innerText()).replace(/\s+/g, " ");
          assert.match(words, name === "a surface" ? /Measured max 0\.\d+, may miss only near triangles/ : /Measured shape; slice: 8 corners, 12 edges, 6 faces/);
          seen.add(`${name} ${wide}`);
        }
      }
    }
    assert.equal(seen.size, 4);
    await finish(t);
  },

  async "space: after a look into space the tiles still belong to the equation that was selected"() {
    const t = await open("phone");
    const { page, press } = t;
    await example(t, /Two curves/);
    await press(page.getByRole("button", { name: "Edit equation 2:" }));
    await page.keyboard.press("Escape");
    const tiles = page.getByRole("button", { name: "Hide the empty tiles of equation 2" });
    await tiles.waitFor();
    await press(page.getByRole("radio", { name: "Space", exact: true }));
    await add(t, "z = x y");
    await settled(page);
    await press(page.getByRole("radio", { name: "Plane", exact: true }));
    await settled(page);
    await tiles.waitFor();
    await press(line(page).locator("button.claim"));
    await line(page).getByText("The tinted tiles contain no point of equation 2. They say nothing about the others.").waitFor();
    await finish(t);
  },

  async "space: a surface from a file or a former start of the plane gets its heights"() {
    const t = await open("computer");
    const { page } = t;
    const file = "cartesian-project 1\ntitle = Flat\n[equation 1]\nformula = z = 10x\n[equation 2]\nformula = y = x\n";
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), page.keyboard.press("Control+o")]);
    await chooser.setFiles({ name: "flat.cartesian", mimeType: "text/plain", buffer: Buffer.from(file) });
    await settled(page);
    const draw = page.getByRole("button", { name: "Draw the surface in space" });
    await draw.click();
    assert.match(await settled(page), /z from −60 to 60, /);
    await undo(t);
    await settled(page);
    await page.waitForTimeout(500);
    await page.reload();
    await settled(page);
    await draw.click();
    assert.match(await settled(page), /z from −60 to 60, /);
    await finish(t);
  },

  async "space: the keyboard of the system and turning cover neither the open line nor the picture"() {
    const upright = { width: 390, height: 844 };
    for (const [name, small] of [["smaller window", { ...upright, height: 508 }], ["on its side", { width: 844, height: 390 }]]) {
      const t = await open("phone");
      const { page, press } = t;
      await example(t, five);
      await press(page.getByRole("button", { name: "Edit equation 1:" }));
      await press(page.getByRole("button", { name: "abc, letters" }));
      await page.setViewportSize(small);
      await page.waitForTimeout(100);
      const line = await field(page, 1).boundingBox();
      const area = await plot(page).boundingBox();
      assert.ok(await field(page, 1).evaluate((e) => e === document.activeElement), "the line is still open");
      assert.ok(line.y >= 48 && line.y + line.height <= small.height, `${name}: the line from ${line.y} to ${line.y + line.height}`);
      assert.ok(area.height > 100 && area.width > 150 && area.y + area.height <= small.height, `${name}: a picture of ${JSON.stringify(area)}`);
      assert.equal(await overflow(page), 0);
      if (pictures) await page.screenshot({ path: join(pictures, `41-keyboard-${name.split(" ")[0]}.png`) });
      await page.setViewportSize(upright);
      await field(page, 1).press("Escape");
      assert.match(await settled(page), /^Picture in space/);
      await finish(t);
    }
  },

  async "space: very small windows show the picture, its words and a part of the list"() {
    for (const [width, height] of [[320, 480], [360, 480], [480, 320], [412, 380], [640, 360], [899, 400], [360, 640]]) {
      for (const name of [five, cube]) {
        const t = await open({ width, height }, "light", { hasTouch: true });
        const { page } = t;
        await example(t, name);
        assert.equal(await overflow(page), 0);
        const outside = await page.evaluate(() =>
          [...document.querySelectorAll("button, input, canvas, h1, [data-test=line]")].flatMap((e) => {
            for (let up = e; up; up = up.parentElement) if (up.scrollHeight > up.clientHeight && /auto|scroll/.test(getComputedStyle(up).overflowY)) return [];
            const { left, right, top, bottom, width } = e.getBoundingClientRect();
            return e.checkVisibility() && width > 1 && (left < -0.5 || top < -0.5 || right > innerWidth + 0.5 || bottom > innerHeight + 0.5) ? [e.ariaLabel || e.textContent || e.tagName] : [];
          }),
        );
        assert.deepEqual(outside, [], `${width} x ${height}`);
        const box = await plot(page).boundingBox();
        assert.ok(box.height >= 95 && box.width >= 150, `a picture of ${box.width} x ${box.height} in ${width} x ${height}`);
        if (name === cube && width < 560) {
          const [choice, buttons] = await Promise.all([page.getByRole("radiogroup", { name: "Picture of the shape" }), page.locator(".floating")].map((e) => e.boundingBox()));
          const apart = choice.x + choice.width <= buttons.x || choice.y + choice.height <= buttons.y;
          assert.ok(apart, `${width} x ${height}: ${JSON.stringify([choice, buttons])}`);
        }
        const list = await page.locator("aside.list .scroll").boundingBox();
        assert.ok(Math.min(height, list.y + list.height) - list.y >= 20, `${JSON.stringify(list)} of the list in ${width} x ${height}`);
        if (pictures) await page.screenshot({ path: join(pictures, `42-window-${width}x${height}-${name === five ? "surface" : "shape"}.png`) });
        await finish(t);
      }
    }
  },

  async "space: the export window scrolls at one place, and buttons have no tooltip while something is open"() {
    for (const [width, height] of [[1280, 760], [1097, 617], [1024, 768], [820, 1180], [900, 500], [390, 844], [360, 640], [844, 390]]) {
      const t = await open({ width, height });
      const { page, press } = t;
      await example(t, five);
      const buttons = page.locator("button[aria-expanded]");
      for (let i = 0; i < (await buttons.count()); i++) {
        const button = buttons.nth(i);
        await press(button);
        assert.equal(await button.getAttribute("aria-expanded"), "true");
        assert.equal(await button.evaluate((e) => e.closest("[title]")?.title ?? null), null);
        await page.keyboard.press("Escape");
        if ((await button.getAttribute("aria-expanded")) === "true") await press(button);
      }
      await page.keyboard.press("Control+e");
      const dialog = page.getByRole("dialog", { name: "Export" });
      const words = await caption(t, dialog);
      for (const text of [null, "A caption of many words. ".repeat(12)]) {
        if (text) await words.fill(text);
        await page.waitForTimeout(80);
        const scrolling = await dialog.evaluate((d) =>
          [...d.querySelectorAll("*")].filter((e) => /auto|scroll/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight).map((e) => e.className || e.tagName),
        );
        assert.ok(scrolling.length <= 1, `${width} x ${height}: ${scrolling}`);
        assert.ok(await words.evaluate((e) => e.scrollHeight <= e.clientHeight));
      }
      await dialog.getByLabel("Project file, to repeat it").check();
      if (width === 1280 && pictures) await page.screenshot({ path: join(pictures, "43-export-end.png") });
      await finish(t);
    }
  },
};
for (const flows of [spaceFlows, spacePhone]) {
  for (const [name, step] of Object.entries(flows)) {
    flows[name] = async (t) => {
      // The pages of these tests are open already, so the functions for pixels come in through the browser.
      const devtools = await t.context.newCDPSession(t.page);
      const add = () => devtools.send("Runtime.evaluate", { expression: `(${pixelTests})()` });
      await add();
      t.page.on("load", () => void add().catch(() => {}));
      return step(t);
    };
  }
}
