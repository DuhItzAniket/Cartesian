// Compiles the engine to WebAssembly and puts it where the page expects it.
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const app = join(dirname(fileURLToPath(import.meta.url)), "..");
const target = "wasm32-unknown-unknown";
const cargo = (args, options) => execFileSync("cargo", args, { cwd: app, ...options });

cargo(["build", "--release", "--locked", "--target", target, "-p", "cartesian-wasm"], { stdio: "inherit" });
const metadata = JSON.parse(
  cargo(["metadata", "--format-version", "1", "--no-deps", "--offline"], { encoding: "utf8" }),
);
const built = join(metadata.target_directory, target, "release", "cartesian_wasm.wasm");
const goal = join(app, "src", "generated", "engine.wasm");
mkdirSync(dirname(goal), { recursive: true });
copyFileSync(built, goal);
console.log(`src/generated/engine.wasm, ${statSync(goal).size} bytes`);
