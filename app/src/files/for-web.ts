import { decodeTable } from "../data/table.ts";
import type { Ending, Files, Part } from "./types.ts";

const types: Record<Ending, string> = {
  cartesian: "text/plain;charset=utf-8",
  palette: "text/plain;charset=utf-8",
  svg: "image/svg+xml;charset=utf-8",
  png: "image/png",
  csv: "text/csv;charset=utf-8",
  txt: "text/plain;charset=utf-8",
  tex: "text/plain;charset=utf-8",
  stl: "model/stl",
  obj: "model/obj",
};

/** Names that every system accepts; the application does the same in src-tauri/src/files.rs. */
export function plainName(name: string, ending: Ending): string {
  const stem = name.endsWith(`.${ending}`) ? name.slice(0, -ending.length - 1) : name;
  const clean = [...stem.replace(/[\u0000-\u001f\u007f/\\:*?"<>|]/g, " ")].slice(0, 80).join("").replace(/^[ .]+|[ .]+$/g, "");
  return `${clean || "Untitled"}.${ending}`;
}

const LARGEST = 4 * 2 ** 20;

function download(name: string, { ending, content }: Part): string {
  const file = plainName(name, ending);
  const address = URL.createObjectURL(new Blob([content], { type: types[ending] }));
  const link = document.createElement("a");
  link.href = address;
  link.download = file;
  link.click();
  // The browser reads the content after the click.
  setTimeout(() => URL.revokeObjectURL(address), 60_000);
  return file;
}

export const files: Files = {
  keepsFile: false,
  asksOnce: true,
  async save(name, files) {
    return { written: files.map((f) => download(name, f)), left: [] };
  },
  saveProject: async (_, name, content) => download(name, { ending: "cartesian", content }),
  open(ending) {
    const input = document.createElement("input");
    input.type = "file";
    // Phones do not know the ending and would offer no file.
    if (!matchMedia("(pointer: coarse)").matches) input.accept = ending === "csv" ? ".csv,.tsv,.txt,.dat,text/csv,text/plain" : `.${ending},text/plain`;
    return new Promise((resolve, reject) => {
      input.addEventListener("cancel", () => resolve(null));
      input.addEventListener("change", () => {
        const file = input.files?.[0];
        if (!file) resolve(null);
        else if (file.size > LARGEST) reject(new Error("The file is larger than 4 MB."));
        else {
          const text = ending === "csv" ? file.arrayBuffer().then((b) => decodeTable(new Uint8Array(b))) : file.text();
          text.then((text) => resolve({ name: file.name, text }), reject);
        }
      });
      input.click();
    });
  },
  accept: async () => {},
  forget() {},
};
