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
      return node[2] === null ? node[1] : `${node[1]}_${node[2]}`;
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
      return node[1] ? `root_${lineOf(node[1])}(${lineOf(node[2])})` : `√(${lineOf(node[2])})`;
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
 * sign begins the new line, as in books. A product is divided only between two brackets, and nothing inside brackets.
 */
export function partsOf(node: FormulaNode): FormulaNode[][] {
  const flat = (n: FormulaNode): FormulaNode[] => {
    const children = n[0] === "row" ? (n.slice(1) as FormulaNode[]) : [];
    return children.some((c) => c[0] === "sign" && c[1] !== ",") ? children.flatMap(flat) : [n];
  };
  const bracket = (n: FormulaNode): boolean => n[0] === "brackets" || (n[0] === "power" && n[1][0] === "brackets");
  /** The factors of a product, with a new piece before a bracket that follows another one. */
  const factors = (n: FormulaNode): FormulaNode[] => {
    const children = n[0] === "row" ? (n.slice(1) as FormulaNode[]) : [];
    const cuts = children.flatMap((c, i) => (c[0] === "times" && !c[1] && i > 0 && bracket(children[i - 1]) && children[i + 1] && bracket(children[i + 1]) ? [i] : []));
    if (cuts.length === 0) return [n];
    return [...cuts, children.length].map((end, k) => ["row", ...children.slice(k === 0 ? 0 : cuts[k - 1] + 1, end)] as const);
  };
  const parts: FormulaNode[][] = [[]];
  let after = false;
  for (const n of flat(node)) {
    // A minus at the start or behind a relation belongs to the term that follows.
    // "z =" stays with what follows; a line with a single letter would be lost.
    const alone = parts.length === 1 && parts[0].length === 1 && parts[0][0][0] === "name";
    if (n[0] === "sign" && after && !alone) parts.push([n]);
    else {
      const [first, ...more] = factors(n);
      parts.at(-1)!.push(first);
      parts.push(...more.map((m) => [m]));
    }
    after = n[0] !== "sign";
  }
  return parts;
}

/** Words such as `sin` or names with an index need a space after the factor before them. */
function spaced(parts: readonly FormulaNode[], i: number): string {
  const text = lineOf(parts[i]);
  const before = parts[i - 1];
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
