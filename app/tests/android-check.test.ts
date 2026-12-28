// The parts of the check of the emulator that need no page. The whole check runs against the real page, with a phone that
// is played, in browser.mjs.
import assert from "node:assert/strict";
import test from "node:test";
import { inflateSync } from "node:zlib";
// @ts-expect-error The script has no types.
import { brightness, difference, readNodes, smallPicture, wantsDarkSymbols } from "../scripts/android-check.mjs";

const APP = "io.github.example.app";

test("answers of Android are read", () => {
  const nodes = readNodes(`<hierarchy><node text="a &amp; &#8722;" content-desc="" enabled="false" bounds="[0,10][20,30]" /><node text="" content-desc="" bounds="[0,0][9,9]"/><node text="gone" bounds="[0,0][0,0]"/></hierarchy>`);
  assert.deepEqual(nodes, [{ names: ["a & \u2212"], x: 10, y: 20, enabled: false }]);
  assert.equal(wantsDarkSymbols("  Window #1 Window{1 u0 other/x}:\n apr=LIGHT_STATUS_BARS", APP), null);
  assert.throws(() => brightness(Buffer.alloc(40), 0), /too small/);
  assert.throws(() => brightness(Buffer.alloc(400), 0), /another form/);
});

test("the picture in the log can be read again", () => {
  const [width, height] = [7, 6];
  const screen = Buffer.alloc(16 + 4 * width * height, 255);
  screen.writeUInt32LE(width, 0);
  screen.writeUInt32LE(height, 4);
  screen.fill(0, 16, 16 + 4 * width * 3);
  const [size, ...text] = smallPicture(screen) as string[];
  assert.equal(size, "2 x 2");
  assert.deepEqual([...inflateSync(Buffer.from(text.join(""), "base64"))], [0, 0, 240, 240]);
});

test("pictures are compared below the status bar", () => {
  const picture = (width: number, height: number, from = height) => {
    const screen = Buffer.alloc(16 + 4 * width * height, 200);
    screen.writeUInt32LE(width, 0);
    screen.writeUInt32LE(height, 4);
    screen.fill(20, 16 + 4 * width * from);
    return screen;
  };
  assert.equal(difference(picture(20, 40), picture(20, 40)), 0);
  assert.equal(difference(picture(20, 40), picture(20, 40, 20)), 0.5);
  assert.equal(difference(picture(20, 40), picture(20, 40, 20), 20), 1);
  assert.equal(difference(picture(20, 40), picture(40, 20)), 1, "turned");
});
