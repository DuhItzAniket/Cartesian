// Compiles the engines, Rust and C++, to one WebAssembly module and puts it where the page expects it.
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { environment, isInstalled } from "./emscripten.mjs";

const app = join(dirname(fileURLToPath(import.meta.url)), "..");
const target = "wasm32-unknown-unknown";
// An Emscripten that is already set up is used, if it has the right version; shapes/build.rs checks that.
const env = { ...process.env, ...(isInstalled() && !process.env.EMSCRIPTEN ? environment() : {}) };
// Messages of Rust contain the place of the source. Without the folder of this copy, every computer makes the same bytes.
const flags = [process.env.RUSTFLAGS ?? "", `--remap-path-prefix=${join(app, "..")}=.`].filter(Boolean);
env.CARGO_ENCODED_RUSTFLAGS = flags.flatMap((f) => (f.startsWith("--remap") ? [f] : f.split(/\s+/))).join("\x1f");
const cargo = (args, options) => execFileSync("cargo", args, { cwd: app, env, ...options });

cargo(["build", "--release", "--locked", "--target", target, "-p", "cartesian-wasm"], { stdio: "inherit" });
const metadata = JSON.parse(
  cargo(["metadata", "--format-version", "1", "--no-deps", "--offline"], { encoding: "utf8" }),
);
const built = join(metadata.target_directory, target, "release", "cartesian_wasm.wasm");
const module = new WebAssembly.Module(readFileSync(built));
const imports = WebAssembly.Module.imports(module).map((i) => `${i.module}.${i.name}`);
if (imports.length > 0) throw new Error(`The module must not have imports, but asks for ${imports.join(", ")}.`);
const goal = join(app, "src", "generated", "engine.wasm");
mkdirSync(dirname(goal), { recursive: true });
copyFileSync(built, goal);
const print = createHash("sha256").update(readFileSync(goal)).digest("hex");
console.log(`src/generated/engine.wasm, ${statSync(goal).size} bytes, SHA-256 ${print}`);
