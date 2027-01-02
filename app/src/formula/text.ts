import type { FormulaNode } from "../engine/types.ts";

const raised: Record<string, string> = { 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };

/** A formula in one line for captions, such as `(x² + y² − 9)² = 0`. */
export function lineOf(node: FormulaNode): string {
  switch (node[0]) {
    case "number":
      return node[1];
    case "scientific":
      return `${node[1]}·10^${node[2].replace("-", "\u2212")}`;
    case "name":
      // θ_1″ and not θ″_1: the index belongs to the letter.
      return node[2] === null ? node[1] : node[1].replace(/([\u2032-\u2034\u2057]*)$/u, `_${node[2]}$1`);
    case "sign":
      return node[1] === "," ? ", " : ` ${node[1]} `;
    case "times":
      return node[1] ? "·" : "";
    case "row": {
      const parts = node.slice(1) as FormulaNode[];
      // A sign at the start is part of the number or name after it.
      return parts.map((p, i) => (i === 0 && p[0] === "sign" ? p[1] : spaced(parts, i))).join("");
    }
    case "fraction":
      return `${grouped(node[1])}/${grouped(node[2])}`;
    case "power": {
      const exponent = lineOf(node[2]);
      const base = lineOf(node[1]);
      return /^\d+$/.test(exponent) ? base + [...exponent].map((d) => raised[d]).join("") : `${base}^${grouped(node[2])}`;
    }
    case "root":
      return `${rootSign(node[1])}(${lineOf(node[2])})`;
    case "brackets":
      return `(${lineOf(node[1])})`;
    case "bars":
      return `|${lineOf(node[1])}|`;
    case "call": {
      const power = node[2] ? lineOf(["power", ["name", node[1], null], node[2]]) : node[1];
      return `${power}(${lineOf(node[3])})`;
    }
  }
}

/**
 * The parts between which a formula may go on in the next line: before every sign of the outermost sum and relation. The
 * sign begins the new line, as in books. A product is divided only beside brackets, before another pair of them or before a
 * power with a long exponent, and nothing inside them is.
 */
export function partsOf(node: FormulaNode): FormulaNode[][] {
  const flat = (n: FormulaNode): FormulaNode[] => (n[0] === "row" ? (n.slice(1) as FormulaNode[]).flatMap(flat) : [n]);
  const bracket = (n: FormulaNode | undefined): boolean => n?.[0] === "brackets" || n?.[0] === "call" || (n?.[0] === "power" && bracket(n[1]));
  const long = (n: FormulaNode | undefined): boolean => n?.[0] === "power" && n[2][0] === "row";
  const parts: FormulaNode[][] = [[]];
  const all = flat(node);
  all.forEach((n, i) => {
    const [before, next] = [all[i - 1], all[i + 1]] as (FormulaNode | undefined)[];
    // A minus at the start or behind a relation belongs to the term that follows.
    // "z =" stays with what follows; a line with a single letter would be lost.
    const alone = parts.length === 1 && parts[0].length === 1 && parts[0][0][0] === "name";
    if (n[0] === "sign" && n[1] !== "," && before && before[0] !== "sign" && !alone) parts.push([n]);
    else if (n[0] === "times" && !n[1] && bracket(before) && (bracket(next) || long(next))) {
      // Beside a function the product stays at the end of its piece, where it becomes a thin space.
      if (before![0] === "call" || next![0] === "call") parts.at(-1)!.push(n);
      parts.push([]);
    } else parts.at(-1)!.push(n);
  });
  return parts;
}

/**
 * Whether a thin space stands before the part `i` of a row: around functions in a product without a sign, as in books.
 * Without it a sin(x) would read as the arcsine. A piece that ends with such a product goes on in the next one, see `partsOf`.
 */
export function isApart(row: readonly FormulaNode[], i: number): boolean {
  const [before, sign, after] = [row[i - 2], row[i - 1], row[i]] as (FormulaNode | undefined)[];
  if (sign?.[0] !== "times" || sign[1]) return false;
  return !after || after[0] === "call" || before?.[0] === "call";
}

/**
 * The content is higher than a line of letters with their powers, so brackets around it grow. Elsewhere they keep the size
 * of the letters: the larger forms have wide margins and would stand far from what they enclose.
 */
export function isHigh(node: FormulaNode): boolean {
  if (node[0] === "fraction" || node[0] === "root") return true;
  if (node[0] === "power" && (node[2][0] === "power" || node[2][0] === "call")) return true;
  return node.some((part) => Array.isArray(part) && isHigh(part as unknown as FormulaNode));
}

function rootSign(index: FormulaNode | null): string {
  const n = index ? lineOf(index) : "";
  if (n === "3") return "∛";
  return /^\d*$/.test(n) ? `${[...n].map((d) => raised[d]).join("")}√` : `root_${n}`;
}

/** Words such as `sin` or names with an index need a space after the factor before them. */
function spaced(parts: readonly FormulaNode[], i: number): string {
  const text = lineOf(parts[i]);
  const before = parts[i - 1];
  // A minus behind a relation belongs to what follows, as at the start.
  if (parts[i][0] === "sign" && before?.[0] === "sign" && before[1] !== ",") return parts[i][1] as string;
  if (!before || before[0] !== "times" || before[1]) return text;
  const left = parts[i - 2];
  const apart = left && (left[0] === "fraction" || (left[0] === "name" && left[2] !== null) || left[0] === "power");
  return apart || /^\p{L}{2}/u.test(text) ? ` ${text}` : text;
}

const grouped = (node: FormulaNode) => {
  const single = ["number", "name", "brackets", "bars", "call"].includes(node[0]);
  return single ? lineOf(node) : `(${lineOf(node)})`;
};

/** Without support for MathML, exponents would stand on the line and change the meaning. */
export const hasMath = () => typeof globalThis.MathMLElement === "function";
