/**
 * The letters as mathematical italic characters, for canvases and drawings. The font for formulas has no italic face, so
 * `font-style: italic` would only slant its upright letters, which look different from those of the formulas. In the page
 * the same is done by `<math><mi>x</mi></math>`, which is read out as the plain letter.
 */
export const italics = (text: string): string =>
  text.replace(/[A-Za-z\u03b1-\u03c9]/g, (c) => {
    // The place of h is empty in this block; the character is the constant of Planck, which is older.
    if (c === "h") return "\u210e";
    return String.fromCodePoint((c > "z" ? 0x1d6fc - 0x3b1 : c < "a" ? 0x1d434 - 65 : 0x1d44e - 97) + c.charCodeAt(0));
  });

/**
 * A name as in formulas: one letter is slanted, with its primes as well, which a browser would print upright because the
 * name has several characters. Longer names are upright everywhere.
 */
export const nameInPicture = (name: string): string => name.replace(/^(\p{L})([\u2032-\u2034\u2057]*)$/u, (_, letter: string, primes: string) => italics(letter) + primes);
