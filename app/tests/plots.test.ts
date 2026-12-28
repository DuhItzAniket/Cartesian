// The same plots from WebAssembly, from native code and from the stored set.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { plotCall } from "../src/engine/packed.ts";
import { WasmModule } from "../src/engine/wasm-module.ts";
import { readStoredPlots } from "../src/stored-plots.ts";
import { plotDirectly, storedText, wasmModule } from "./helpers.ts";

const stored = readStoredPlots(storedText);

test("WebAssembly reproduces the stored plots", () => {
  assert.ok(stored.length >= 30);
  const module = new WasmModule(wasmModule);
  for (const entry of stored) {
    const { equation, depth } = entry.request;
    const { fingerprint, markedCells, excludedTiles, evaluations } = plotDirectly(module, entry.request);
    assert.deepEqual(
      { fingerprint, markedCells, excludedTiles, evaluations },
      {
        fingerprint: entry.fingerprint,
        markedCells: entry.markedCells,
        excludedTiles: entry.excludedTiles,
        evaluations: entry.evaluations,
      },
      `${equation}, depth ${depth}`,
    );
  }
});

test("native code and WebAssembly give the same bytes", () => {
  const folder = mkdtempSync(join(tmpdir(), "cartesian-plots-"));
  try {
    const run = ["run", "--release", "--locked", "--quiet", "-p", "cartesian-bridge", "--bin", "check-plots"];
    execFileSync("cargo", [...run, "--", "--dump", folder], {
      cwd: fileURLToPath(new URL("..", import.meta.url)),
      stdio: "inherit",
    });
    const module = new WasmModule(wasmModule);
    stored.forEach(({ request }, i) => {
      const native = readFileSync(join(folder, `${i}.bin`));
      const { answer } = module.run(plotCall(request).request);
      assert.ok(native.length > 88 && native.equals(answer), `${request.equation}, depth ${request.depth}`);
    });
  } finally {
    rmSync(folder, { recursive: true });
  }
});
