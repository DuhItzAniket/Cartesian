/**
 * The letters as mathematical italic characters, for canvases and drawings. The font for formulas has no italic face, so
 * `font-style: italic` would only slant its upright letters, which look different from those of the formulas. In the page
 * the same is done by `<math><mi>x</mi></math>`, which is read out as the plain letter.
 */
export const italics = (text: string): string =>
  // The place of h is empty in this block; the character is the constant of Planck, which is older.
  text.replace(/[A-Za-z]/g, (c) => (c === "h" ? "\u210e" : String.fromCodePoint((c < "a" ? 0x1d434 - 65 : 0x1d44e - 97) + c.charCodeAt(0))));
