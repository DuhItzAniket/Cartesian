// What a picture with a view of its own gives to the page. The page has the places, the line, the tools and the details;
// a view fills them and knows nothing about the arrangement but its name.
//
//   place      who draws it                 what it gets
//   ---------  ---------------------------  ------------------------------------------------------------
//   sheet      `Sheet`                      left, on phones below; scrolls by itself (class `scroll`)
//   picture    `View`                       fills its parent, which has `position: relative`
//   tools      `tools`, `few`               ids of `commands`, drawn by parts/Tools.svelte
//   line       `line(session)`, `Controls`  sign, word, limits and work; then whatever moves the time
//   details    `Details`                    sections (class `sec`) without a frame; `ClaimText` comes first
//   export     `Export`                     a dialog of its own, opened by `session.dialog = "export"`
//   examples   `Examples`                   its pictures (parts/ExampleCard.svelte) for the dialog of all examples
import type { Component } from "svelte";
import type { Command } from "./commands.ts";
import type { LineContent } from "./line.ts";
import type { Session } from "./session.svelte.ts";

export interface ViewProps {
  session: Session;
  /** "wide", "tablet", "upright", "phone" or "flat". */
  layout: string;
  /** The tools that lie over the picture on phones, so that no number of an axis is put below them. */
  over?: HTMLElement;
}
export interface SheetProps extends ViewProps {
  /** The formula keys lie below, so a field does not call the keyboard of the system (`inputmode="none"`). */
  keys: boolean;
}

export interface PictureView {
  readonly Sheet: Component<SheetProps>;
  readonly View: Component<ViewProps>;
  /** To the right of the claim in the line. */
  readonly Controls: Component<ViewProps> | null;
  readonly Details: Component<{ session: Session }>;
  readonly Export: Component<ViewProps> | null;
  /** Below the name of the picture in the dialog of the examples. A press shows the example, after `onopen` has closed the dialog. */
  readonly Examples?: Component<{ session: Session; heading?: string; onopen?: () => void }>;
  /** Nothing is in it, so there is no line between the picture and the empty sheet where both lie below each other. */
  isEmpty(session: Session): boolean;
  /** For screen readers: names of the sheet, of the details, and of the picture. */
  readonly names: { readonly sheet: string; readonly details: string; readonly picture: string };
  line(session: Session): LineContent;
  commands(session: Session): Command[];
  readonly tools: readonly (string | null)[];
  readonly few: readonly string[];
}
