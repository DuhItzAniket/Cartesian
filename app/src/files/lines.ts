// The common form of project files and palettes: a first line with kind and version, then `key = value`
// under headings in square brackets. docs/PROJECT_FORMAT.md describes both.

export interface Section {
  readonly heading: string;
  readonly line: number;
  readonly entries: { readonly key: string; readonly value: string; readonly line: number }[];
}

export class FileError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "FileError";
  }
}

/** In characters. `MAX_OPENED` in src-tauri/src/files.rs is the same number of bytes. */
export const LONGEST = 4_194_304;

/**
 * Splits a file into sections; the first one has no heading. Lines that belong to neither form are
 * reported in `notes`. Throws a `FileError` if the file is of another kind or of a newer version.
 */
export function readSections(text: string, kind: string, version: number, notes: string[]): Section[] {
  if (text.length > LONGEST) throw new FileError("The file is too large.");
  const lines = text.replace(/^\ufeff/, "").split(/\r\n|\r|\n/);
  const first = /^(cartesian-[a-z]+) +(\d{1,6})\s*$/.exec(lines[0] ?? "");
  if (!first || first[1] !== kind) {
    throw new FileError(`This is no ${kind === "cartesian-project" ? "project" : "palette"} of Cartesian. Its first line would be "${kind} ${version}".`);
  }
  if (Number(first[2]) === 0) throw new FileError("The file names version 0 of the format, which does not exist.");
  if (Number(first[2]) > version) {
    throw new FileError(`The file has version ${first[2]} of the format. This application reads versions up to ${version}.`);
  }
  const sections: Section[] = [{ heading: "", line: 1, entries: [] }];
  lines.slice(1).forEach((raw, i) => {
    const line = i + 2;
    const content = raw.trim();
    if (content === "" || content.startsWith("#")) return;
    const heading = /^\[([^[\]]{1,80})\]$/.exec(content);
    if (heading) {
      sections.push({ heading: heading[1].trim(), line, entries: [] });
      return;
    }
    const at = content.indexOf("=");
    if (at < 1) {
      notes.push(`Line ${line} was skipped: it is neither a heading nor "key = value".`);
      return;
    }
    const section = sections[sections.length - 1];
    section.entries.push({ key: content.slice(0, at).trim().toLowerCase(), value: content.slice(at + 1).trim(), line });
  });
  return sections;
}

/** A value on one line. */
export const oneLine = (text: string) => text.replace(/[\r\n\u2028\u2029]+/g, " ").trim();
