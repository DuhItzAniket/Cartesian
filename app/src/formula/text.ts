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
