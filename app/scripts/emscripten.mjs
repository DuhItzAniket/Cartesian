// Fetches the pinned Emscripten into `.tools/` for the WebAssembly module. Its archive is about 300 MB and
// takes 1.5 GB unpacked. Nothing is installed, and nothing outside this folder changes.
//
//   node scripts/emscripten.mjs          fetches it if it is missing
//
// The archives are those that the installer `emsdk` of Emscripten uses; it does not check them. Here every
// archive must have the SHA-256 below, which was computed from a download on 28 December 2026.
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { createReadStream, existsSync, mkdirSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

/** `shapes/build.rs` has the same number and refuses any other. */
export const version = "7.0.5";
const release = "0c579737e35d4ae5609d3984dbda51ac113f7dff";
const archives = {
  "linux-x64": ["linux", "wasm-binaries.tar.xz", "7f9040402eddaa48a673ba1d4268a83b3271222fe6534d7d579f8607e715ebd0"],
  "darwin-arm64": ["mac", "wasm-binaries-arm64.tar.xz", "a62346f3b926c82133d6ffea9c82b79532e6ba26de3c3a99bc61dbeb74e3dbbc"],
  "darwin-x64": ["mac", "wasm-binaries.tar.xz", "86b334291f557dfea7ad8f41cb58d9d8250e71f51c16159328721cf1a59b5e23"],
  "win32-x64": ["win", "wasm-binaries.zip", "cbd45c9ab1c1aed470d654d9c339c3e57f5e6190773f1a151c301225b6affe73"],
};

const app = join(dirname(fileURLToPath(import.meta.url)), "..");
export const root = join(app, ".tools", `emscripten-${version}`);

/** The folder with em++, and the settings that tie it to the compiler beside it. */
export function environment() {
  return {
    EMSCRIPTEN: join(root, "install", "emscripten"),
    EM_CONFIG: join(root, "config"),
    EM_CACHE: join(root, "cache"),
  };
}

export const isInstalled = () => existsSync(join(root, "config"));

async function sha256(file) {
  const hash = createHash("sha256");
  for await (const part of createReadStream(file)) hash.update(part);
  return hash.digest("hex");
}

async function install() {
  const entry = archives[`${process.platform}-${process.arch}`];
  if (!entry) throw new Error(`Emscripten has no archive for ${process.platform} ${process.arch}.`);
  const [system, name, expected] = entry;
  const url = `https://storage.googleapis.com/webassembly/emscripten-releases-builds/${system}/${release}/${name}`;
  rmSync(root, { recursive: true, force: true });
  mkdirSync(root, { recursive: true });
  const archive = join(root, name);
  console.log(`Emscripten ${version} from ${url}`);
  // curl belongs to Windows, macOS and the usual Linux systems, repeats failed downloads and knows proxies.
  execFileSync("curl", ["-sSfL", "--retry", "5", "--retry-all-errors", "-o", archive, url], { stdio: "inherit" });
  const found = await sha256(archive);
  if (found !== expected) {
    rmSync(archive);
    throw new Error(`The archive has the SHA-256 ${found}, expected ${expected}.`);
  }
  // The tar of Windows unpacks zip files. In a shell of Git another one comes first in the path, which cannot, and which
  // takes the letter of a drive for the name of a computer.
  const tar = process.platform === "win32" ? join(process.env.SystemRoot ?? "C:\\Windows", "System32", "tar.exe") : "tar";
  execFileSync(tar, ["-xf", archive, "-C", root], { stdio: "inherit" });
  rmSync(archive);
  const text = (path) => JSON.stringify(path.replaceAll("\\", "/"));
  // Written last: the file tells that everything before succeeded.
  const settings = [
    `LLVM_ROOT = ${text(join(root, "install", "bin"))}`,
    `BINARYEN_ROOT = ${text(join(root, "install"))}`,
    `NODE_JS = ${text(process.execPath)}`,
  ];
  writeFileSync(join(root, "config.new"), `${settings.join("\n")}\n`);
  renameSync(join(root, "config.new"), join(root, "config"));
  console.log(`installed in ${root}`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (isInstalled()) console.log(`Emscripten ${version} is present.`);
  else await install();
}
