// Names of unknowns as in formulas. A browser slants a name of one letter by itself, and prints "x′" upright.

const greek = (letter: string) => String.fromCodePoint(0x1d6fc + letter.codePointAt(0)! - 0x3b1);

/** One letter in the slanted form that the font for formulas has. Everything else stays. */
export function slanted(letter: string): string {
  if (letter === "h") return "\u210e";
  if (/^[a-z]$/.test(letter)) return String.fromCodePoint(0x1d44e + letter.charCodeAt(0) - 97);
  if (/^[A-Z]$/.test(letter)) return String.fromCodePoint(0x1d434 + letter.charCodeAt(0) - 65);
  return /^[\u03b1-\u03c9]$/.test(letter) ? greek(letter) : letter;
}

/** A name of one letter with its primes, for pictures. Longer names are upright in formulas as well. */
export const nameInPicture = (name: string) => name.replace(/^(.)([\u2032-\u2034\u2057]*)$/u, (_, letter: string, primes: string) => slanted(letter) + primes);
