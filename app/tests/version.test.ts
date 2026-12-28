import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

test("page, crates and installers have the same version", () => {
  const read = (path: string) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
  const { version } = JSON.parse(read("package.json"));
  assert.equal(JSON.parse(read("src-tauri/tauri.conf.json")).version, version);
  assert.equal(JSON.parse(read("package-lock.json")).version, version);
  assert.match(read("Cargo.toml"), new RegExp(`^version = "${version.replaceAll(".", "\\.")}"$`, "m"));
});
