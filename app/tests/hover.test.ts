// On a touch screen the browser keeps the last tapped place "under the pointer". A colour for the pointer would stay there.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";

test("colours for the pointer apply only where there is one", () => {
  const folder = join(import.meta.dirname, "../src");
  let seen = 0;
  for (const name of readdirSync(folder, { recursive: true, encoding: "utf8" })) {
    if (!/\.(css|svelte)$/.test(name)) continue;
    const text = readFileSync(join(folder, name), "utf8");
    for (const { index } of text.matchAll(/:hover/g)) {
      const before = text.slice(0, index);
      const media = before.lastIndexOf("@media (hover: hover) {");
      const inside = media >= 0 ? before.slice(media) : "";
      assert.ok(inside.split("{").length > inside.split("}").length, `${name}: ${text.slice(index - 30, index + 6)}`);
      seen++;
    }
  }
  assert.ok(seen >= 8);
});
