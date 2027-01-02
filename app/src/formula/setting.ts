// How a formula is set where that differs from how it is read: signs and fractions as in books. Only the drawing changes. What
// is read out, copied and saved is the formula as the engine gives it.
import type { FormulaNode } from "../engine/types.ts";

const MINUS = "\u2212";
const isSign = (node: FormulaNode | undefined, text?: string) => node?.[0] === "sign" && (text === undefined || node[1] === text);
const partsOf = (node: FormulaNode): FormulaNode[] => (node[0] === "row" ? (node.slice(1) as FormulaNode[]) : [node]);
const rowOf = (parts: readonly FormulaNode[]): FormulaNode => (parts.length === 1 ? parts[0] : (["row", ...parts] as unknown as FormulaNode));
const isSum = (node: FormulaNode) => partsOf(node).some((n, i) => i > 0 && isSign(n));

/**
 * \u2212(x/2) in place of (\u2212x)/2, and a \u2212 x/2 in place of a + (\u2212x)/2. In an exponent a fraction is a line with a
 * slash, because its letters would be too small to be read.
 */
export const setOf = (tree: FormulaNode): FormulaNode => inside(tree, false);

function inside(node: FormulaNode, raised: boolean): FormulaNode {
  const set = (n: FormulaNode) => inside(n, raised);
  switch (node[0]) {
    case "row":
      return rowOf(joined(partsOf(node).map(set)));
    case "fraction": {
      const [above, below] = [set(node[1]), set(node[2])];
      const [sign, ...rest] = partsOf(above);
      // The minus of a sum belongs to its first term only.
      const leads = isSign(sign, MINUS) && rest.length > 0 && !rest.some((n) => isSign(n));
      const top = leads ? rowOf(rest) : above;
      const whole = raised ? sloped(top, below) : [["fraction", top, below] as FormulaNode];
      return rowOf(leads ? [sign, ...whole] : whole);
    }
    case "power":
      return ["power", set(node[1]), inside(node[2], true)];
    case "root":
      return ["root", node[1] && inside(node[1], true), set(node[2])];
    case "brackets":
    case "bars":
      return [node[0], set(node[1])];
    case "call":
      return ["call", node[1], node[2] && inside(node[2], true), set(node[3])];
    default:
      return node;
  }
}

function sloped(above: FormulaNode, below: FormulaNode): FormulaNode[] {
  const enclosed = (n: FormulaNode, apart: boolean): FormulaNode => (apart ? ["brackets", n] : n);
  // Behind the slash a product needs brackets as well: 1/(2x).
  return [...partsOf(enclosed(above, isSum(above))), ["name", "/", null], enclosed(below, below[0] === "row")];
}

/** A term with a minus of its own takes the plus in front of it. Behind a minus, or as a factor, it keeps its brackets. */
function joined(parts: readonly FormulaNode[]): FormulaNode[] {
  const out: FormulaNode[] = [];
  parts.forEach((part, i) => {
    const before = out.at(-1);
    // At the start and behind a relation the minus is the sign of its term, and stays in a row of its own: between two terms it
    // would have the space of a difference.
    if (part[0] !== "row" || !isSign(part[1], MINUS) || i === 0) return void out.push(part);
    const factor = before?.[0] === "times" || parts[i + 1]?.[0] === "times";
    if (factor || isSign(before, MINUS) || !isSign(before)) return void out.push(["brackets", part]);
    if (!isSign(before, "+")) return void out.push(part);
    out.pop();
    out.push(...partsOf(part));
  });
  return out;
}
