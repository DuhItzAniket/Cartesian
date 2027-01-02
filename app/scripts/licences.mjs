// Lists all third-party parts and collects the licence texts of those that are shipped.
//
//   node scripts/licences.mjs          writes public/licences.txt; fails if THIRD_PARTY.md is outdated
//   node scripts/licences.mjs --write  also writes THIRD_PARTY.md
//
// Fails if a part has no licence of the lists below.
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const app = join(dirname(fileURLToPath(import.meta.url)), "..");

const permissive = new Set([
  "0BSD", "Apache-2.0", "Apache-2.0 WITH LLVM-exception", "BSD-3-Clause", "CC0-1.0", "ISC", "MIT", "MIT-0",
  "Unicode-3.0", "Unlicense", "Zlib",
]);
// Applies to the files of the part itself, which are used unchanged. Their source is public.
const perFile = new Set(["MPL-2.0"]);

/** True if one alternative of the expression consists of accepted licences only. */
function accepted(expression) {
  const alternatives = expression.replace(/[()]/g, "").replaceAll("/", " OR ").split(/\s+OR\s+/);
  const known = (name) => permissive.has(name.trim()) || perFile.has(name.trim());
  return alternatives.some((alternative) => alternative.split(/\s+AND\s+/).every(known));
}

function crates() {
  const text = execFileSync("cargo", ["metadata", "--format-version", "1", "--locked"], {
    cwd: app,
    encoding: "utf8",
    maxBuffer: 1 << 28,
  });
  const { packages, resolve } = JSON.parse(text);
  const byId = new Map(packages.map((p) => [p.id, p]));
  const nodes = new Map(resolve.nodes.map((n) => [n.id, n]));
  const isMacro = (p) => p.targets.some((t) => t.kind.includes("proc-macro"));
  // Shipped is what the application links: normal dependencies, without macros and their own needs.
  const linked = new Set();
  const visit = (id) => {
    if (linked.has(id) || isMacro(byId.get(id))) return;
    linked.add(id);
    for (const dep of nodes.get(id).deps) if (dep.dep_kinds.some((k) => k.kind === null)) visit(dep.pkg);
  };
  visit(packages.find((p) => p.name === "cartesian-app").id);
  return packages
    .filter((p) => p.source !== null)
    .map((p) => ({
      name: p.name,
      version: p.version,
      licence: p.license ?? "",
      shipped: linked.has(p.id),
      folder: dirname(p.manifest_path),
      authors: p.authors.map((a) => a.replace(/\s*<.*>/, "")).join(", "),
    }));
}

function npmPackages() {
  const { packages } = JSON.parse(readFileSync(join(app, "package-lock.json"), "utf8"));
  // Svelte is a tool for the lockfile, but its runtime becomes part of the page.
  const shipped = new Set(["@tauri-apps/api", "svelte"]);
  return Object.entries(packages)
    .filter(([path]) => path !== "")
    .map(([path, p]) => {
      const name = path.slice(path.lastIndexOf("node_modules/") + "node_modules/".length);
      return {
        name,
        version: p.version,
        licence: p.license ?? "",
        shipped: shipped.has(name),
        folder: join(app, path),
      };
    });
}

function licenceTexts(folder) {
  if (!existsSync(folder)) return [];
  return readdirSync(folder)
    .filter((file) => /^(licen[cs]e|copying|notice|unlicense)/i.test(file) && !file.endsWith(".toml"))
    .sort()
    .flatMap((file) => {
      try {
        return [readFileSync(join(folder, file), "utf8").replaceAll("\r\n", "\n").trim()];
      } catch {
        return []; // a folder
      }
    });
}

const compare = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
const sorted = (parts) => {
  const unique = new Map(parts.map((p) => [`${p.name} ${p.version}`, p]));
  return [...unique.values()].sort((a, b) => compare(a.name, b.name) || compare(a.version, b.version));
};
const parts = { crates: sorted(crates()), npm: sorted(npmPackages()) };
const all = [...parts.crates, ...parts.npm];
const refused = all.filter((p) => !accepted(p.licence));
if (refused.length > 0) {
  console.error("No accepted licence:", refused.map((p) => `${p.name} ${p.version} (${p.licence || "none"})`));
  process.exit(1);
}

// What the tools that make the packages add. It is in no lockfile. Taken from the source of
// tauri-cli 2.13.1 and, for Linux, from built packages; to be compared again with every new version. The C and C++
// libraries come with the compilers of the shapes (shapes/build.rs).
const libraries = "libraries.txt";
const added = [
  ["Web version", "parts of the C and C++ libraries that come with [Emscripten](https://emscripten.org) 7.0.5: musl; libc++, libc++abi, libunwind and compiler-rt of LLVM; dlmalloc", "MIT; Apache-2.0 WITH LLVM-exception; CC0-1.0"],
  ["Android", "the C++ library of the NDK (libc++, libc++abi, libunwind of LLVM), linked into the application", "Apache-2.0 WITH LLVM-exception"],
  ["Windows", "the C and C++ runtime of Microsoft Visual C++, linked into the application", "terms of Visual Studio, which permit it"],
  ["Linux, deb", "`libgsttauriasset.so`: prebuilt [tauri-gstreamer-plugin](https://github.com/tauri-apps/tauri-gstreamer-plugin) 0.0.2 with its Rust crates. Tauri adds it to every package; this application does not use it", "MIT OR Apache-2.0"],
  ["Linux, AppImage", `about 170 files of the Ubuntu system on which it was built, among them WebKitGTK, GTK, GLib, GnuTLS and cURL. \`…AppImage-${libraries}\` beside the AppImage names every file with package and version, and holds the notices that are not inside`, "their own, several LGPL-2.1-or-later"],
  ["Linux, AppImage", "the programs that start it: [AppRun](https://github.com/tauri-apps/binary-releases) and the [AppImage runtime](https://github.com/AppImage/type2-runtime)", "MIT, with parts under other licences"],
  ["Android", `androidx webkit 1.14.0, appcompat 1.7.1, activity-ktx 1.10.1, lifecycle-process 2.10.0 and core-ktx, Material 1.12.0, Jackson databind and datatype-json-org 2.15.3, the Kotlin standard library, and what these need. \`android-${libraries}\` beside the APK is the list of the build`, "Apache-2.0"],
  ["Windows", "WebView2 loader by Microsoft, linked from the crate webview2-com-sys", "BSD-3-Clause"],
  ["Windows, setup program", "[NSIS](https://nsis.sourceforge.io) 3.13 and [nsis_tauri_utils](https://github.com/tauri-apps/nsis-tauri-utils) 0.6.1", "Zlib, its LZMA module CPL-1.0; MIT OR Apache-2.0"],
  ["Windows, MSI", "dialogs and helper library of the [WiX Toolset](https://github.com/wixtoolset/wix3) 3.14.1", "MS-RL"],
];

// Copied into src/fonts from the packages of Fontsource, which take them from Google Fonts.
const fonts = [
  ["Source Sans 3", "Adobe, 2010-2020", "text, eight files with parts of the characters", "LICENSE-Source-Sans-3.txt"],
  ["STIX Two Math", "The STIX Fonts Project Authors, 2001-2021", "formulas", "LICENSE-STIX-Two-Math.txt"],
];

const table = (list) =>
  ["| Name | Version | Licence |", "|---|---|---|", ...list.map((p) => `| ${p.name} | ${p.version} | ${p.licence} |`)].join("\n");
const shipped = (list) => list.filter((p) => p.shipped);
const tools = (list) => list.filter((p) => !p.shipped);
const markdown = `# Third-party parts of the application

Generated by \`npm run licences -- --write\` from \`Cargo.lock\` and \`package-lock.json\`. Do not edit.

The engines of Project Cartesian contain no third-party code. The application adds the parts below. The tools that make the packages add more, see [the last section](#added-by-the-tools-that-make-the-packages). The licence texts of the shipped parts are collected in \`public/licences.txt\` during the build and shown in the application under "Licences".

A part under MPL-2.0 is used unchanged; its source is at \`https://crates.io/crates/NAME/VERSION\`. The conditions of this licence concern its own files, not the rest of the application.

The web version contains only the engines, the standard libraries of Rust, C and C++, Svelte and the fonts.

The tools that compile the C++ engines are not shipped: the compiler of each system, and for the web version Emscripten 7.0.5 (MIT), which \`npm run emscripten\` fetches with a fixed checksum.

## Shipped: fonts

The icons, the logo and the pictures of curves were made for this project.

| Font | Authors | Used for | Licence |
|---|---|---|---|
${fonts.map(([name, authors, use]) => `| ${name} | ${authors} | ${use} | OFL-1.1 |`).join("\n")}

## Shipped: packages of the page

${table(shipped(parts.npm))}

## Shipped: Rust crates

Union over all systems. The builds for single systems contain fewer.

${table(shipped(parts.crates))}

## Only for building: Rust crates

${table(tools(parts.crates))}

## Only for building and testing: npm packages

${table(tools(parts.npm))}

## Added by the tools that make the packages

Not in the lockfiles. The rows for Windows and Android come from the source of Tauri 2.13.1 and were not yet compared with a built package.

| Package | Part | Licence |
|---|---|---|
${added.map((row) => `| ${row.join(" | ")} |`).join("\n")}
`;

const listing = join(app, "THIRD_PARTY.md");
if (process.argv.includes("--write")) {
  writeFileSync(listing, markdown);
} else if (!existsSync(listing) || readFileSync(listing, "utf8").replaceAll("\r\n", "\n") !== markdown) {
  console.error("THIRD_PARTY.md does not agree with the lockfiles. Run: npm run licences -- --write");
  process.exit(1);
}

const byText = new Map();
const without = [];
for (const part of [...shipped(parts.npm), ...shipped(parts.crates)]) {
  const label = `${part.name} ${part.version} (${part.licence})`;
  const texts = licenceTexts(part.folder);
  if (texts.length === 0) without.push({ ...part, label });
  for (const text of texts) byText.set(text, [...(byText.get(text) ?? []), label]);
}
for (const [file, label] of [
  ["tauri-gstreamer-plugin.txt", "tauri-gstreamer-plugin 0.0.2 (MIT OR Apache-2.0), in the deb package"],
  ["webview2-loader.txt", "WebView2 loader (BSD-3-Clause), in the builds for Windows"],
  ["emscripten.txt", "Emscripten 7.0.5 (MIT), parts of its libraries in the web version"],
  ["musl.txt", "musl (MIT), the C library in the web version"],
  ["llvm-libraries.txt", "libc++, libc++abi, libunwind and compiler-rt of LLVM (Apache-2.0 WITH LLVM-exception), in the web version and in the builds for Android"],
]) {
  const text = readFileSync(join(app, "licences", file), "utf8").replaceAll("\r\n", "\n").trim();
  byText.set(text, [...(byText.get(text) ?? []), label]);
}
for (const [name, , , file] of fonts) {
  byText.set(readFileSync(join(app, "src", "fonts", file), "utf8").replaceAll("\r\n", "\n").trim(), [`${name} (OFL-1.1), font`]);
}
const line = "=".repeat(72);
const sections = [...byText].map(([text, labels]) => `${line}\n${labels.join("\n")}\n${line}\n\n${text}\n`);
const own = readFileSync(join(app, "..", "LICENSE"), "utf8").replaceAll("\r\n", "\n").trim();
const intro = `Cartesian\n\n${own}\n\nThird-party parts of the application and their licences follow.\nThe compiled code also contains parts of the standard library of Rust (MIT OR Apache-2.0, https://github.com/rust-lang/rust).

All Rust crates are used unchanged. Their source: https://crates.io/crates/NAME/VERSION
Under the Mozilla Public License 2.0:
${all
  .filter((p) => p.shipped && p.licence.includes("MPL-2.0"))
  .map((p) => `  ${p.name}, https://crates.io/crates/${p.name}/${p.version}`)
  .join("\n")}\n`;
const source = (p) => (parts.npm.includes(p) ? "https://www.npmjs.com/package/" : "https://crates.io/crates/") + `${p.name}/${p.version}`;
// A part without a text is named with its authors, and the text of its licence must be in the file.
const wordings = {
  MIT: own.slice(own.indexOf("Permission is hereby granted")),
  "BSD-3-Clause": "Redistribution and use in source and binary forms",
  "MPL-2.0": "Mozilla Public License Version 2.0",
};
const together = [own, ...byText.keys()].join("\n").replace(/\s+/g, " ").toLowerCase();
for (const { label, licence } of without) {
  const known = Object.keys(wordings).filter((name) => licence.split(/[ /]+/).includes(name));
  if (!known.some((name) => together.includes(wordings[name].replace(/\s+/g, " ").toLowerCase()))) {
    console.error(`The licence text for ${label} is missing.`);
    process.exit(1);
  }
}
const missing = without.length
  ? `${line}\nParts whose package contains no licence text. The licence is named in the package; where\nMIT is offered, they are used under MIT. The texts of MIT, BSD-3-Clause and MPL-2.0 stand above.\n${line}\n\n${without
      .map((p) => `${p.label}\n  ${p.authors ? `Authors: ${p.authors}` : "Authors: not named in the package"}\n  ${source(p)}`)
      .join("\n")}\n`
  : "";
const plain = (text) => text.replace(/\[([^\]]+)\]\(([^)]+)\)/g, "$1 ($2)").replaceAll("`", "");
const tooling = `${line}\nAdded by the tools that make the packages\n${line}\n\n${added
  .map(([where, what, licence]) => `${where}: ${plain(what)}.\n  Licence: ${licence}`)
  .join("\n")}\n`;
mkdirSync(join(app, "public"), { recursive: true });
writeFileSync(join(app, "public", "licences.txt"), [intro, tooling, ...sections, missing].join("\n"));
console.log(
  `${shipped(all).length} shipped parts, ${tools(all).length} for building; ${byText.size} licence texts, ${without.length} parts without one`,
);
