export type Ending = "cartesian" | "palette" | "svg" | "png" | "csv" | "txt" | "tex" | "stl" | "obj";

export type Content = string | Uint8Array<ArrayBuffer>;

export interface Part {
  readonly ending: Ending;
  readonly content: Content;
}

/** Names of the files after saving. */
export interface Saved {
  readonly written: readonly string[];
  /** Files that were there before and were kept, or for which the user chose no place. */
  readonly left: readonly string[];
}

export interface Opened {
  readonly name: string;
  readonly text: string;
}

/** Saving and opening: by download and upload in a browser, by the dialogs of the system in the application. */
export interface Files {
  /** True if saving again can go into the same file without a question. */
  readonly keepsFile: boolean;
  /** True if files that are saved together ask for a place once, or not at all; phones ask for every file. */
  readonly asksOnce: boolean;
  /**
   * Saves files that belong together. They get one name: the one that the user chooses for the first. Returns null if
   * the user changed his mind.
   */
  save(name: string, files: readonly Part[]): Promise<Saved | null>;
  /** Saves the project with the number `document` and returns the name of the file, or null as above. With `again` it goes into the file that was chosen for it. */
  saveProject(document: number, name: string, content: string, again: boolean): Promise<string | null>;
  /** For `csv` the user can also choose other tables: tsv, txt and dat, in any of the usual encodings. */
  open(ending: Ending): Promise<Opened | null>;
  /** The file that was opened last holds the project with this number: saving it again goes into the file. */
  accept(document: number): Promise<void>;
  /** The page starts, and its numbers start again. */
  forget(): void;
}
