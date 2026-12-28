// Compiles the WebAssembly module once more together with the engine for simulations, which the application does not
// use yet, and runs it. It shows that the way of ADR-010 carries that engine too. The result is not kept.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { environment, isInstalled } from "./emscripten.mjs";

const app = join(dirname(fileURLToPath(import.meta.url)), "..");
const env = { ...process.env, ...(isInstalled() && !process.env.EMSCRIPTEN ? environment() : {}) };
const metadata = JSON.parse(
  execFileSync("cargo", ["metadata", "--format-version", "1", "--no-deps", "--offline"], { cwd: app, env, encoding: "utf8" }),
);
const folder = join(metadata.target_directory, "with-simulation");
const target = "wasm32-unknown-unknown";
const build = ["build", "--release", "--locked", "--target", target, "-p", "cartesian-wasm", "--features", "simulation"];
execFileSync("cargo", [...build, "--target-dir", folder], { cwd: app, env, stdio: "inherit" });
const bytes = readFileSync(join(folder, target, "release", "cartesian_wasm.wasm"));
const { exports } = new WebAssembly.Instance(new WebAssembly.Module(bytes), {});
const error = exports.simulation_error();
console.log(`simulation in WebAssembly: error ${error.toExponential(1)}, module of ${bytes.length} bytes without imports`);
if (!(error < 1e-8)) process.exit(1);
