export type Ending = "cartesian" | "palette" | "svg" | "png" | "csv" | "txt" | "tex" | "stl" | "obj";

export interface Opened {
  readonly name: string;
  readonly text: string;
}

/** Saving and opening: by download and upload in a browser, by the dialogs of the system in the application. */
export interface Files {
  /** True if saving again can go into the same file without a question. */
  readonly keepsFile: boolean;
  /** Returns the name of the file, or null if the user changed his mind. */
  save(name: string, ending: Ending, content: string | Uint8Array<ArrayBuffer>, again?: boolean): Promise<string | null>;
  open(ending: Ending): Promise<Opened | null>;
  /** The project that was opened last could be read: saving again goes into its file. */
  accept(): Promise<void>;
  /** The next project is not the one that was saved or opened last. */
  forget(): void;
  /** Picture of the window, where the system lets an application change it. */
  setLogo(colour: "ink" | "light"): void;
}
