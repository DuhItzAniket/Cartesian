// Formulas of steps as they are shown. Nothing is computed here: the parts of a formula are put into another order.
import type { FormulaNode } from "../engine/types.ts";
import { setOf } from "../formula/setting.ts";
import { isHigh } from "../formula/text.ts";

const sign = (text: string): FormulaNode => ["sign", text];
/** Nothing to see. Beside it a plus or minus is one between two terms and has the space for that. */
const nothing: FormulaNode = ["name", "", null];

/** The sum or difference needs brackets behind a minus, and so does a number with a sign of its own. */
const isSum = (node: FormulaNode): boolean => node[0] === "row" && node.slice(1).some((n) => n[0] === "sign");

/** What is simplified of an equation that is no function: F = left − right, as the certificate begins. Null for another formula. */
export function differenceOf(tree: FormulaNode): FormulaNode | null {
  if (tree[0] !== "row" || tree.length !== 4) return null;
  const [, left, , right] = tree as unknown as readonly FormulaNode[];
  return ["row", ["name", "F", null], sign("="), ["row", left, sign("\u2212"), isSum(right) ? ["brackets", right] : right]];
}

type Atom = "(" | ")" | FormulaNode;
/** The formula as one row, in which brackets that are no higher than the letters are signs of their own. */
function atoms(node: FormulaNode): Atom[] {
  if (node[0] === "row") return (node.slice(1) as FormulaNode[]).flatMap(atoms);
  return node[0] === "brackets" && !isHigh(node[1]) ? ["(", ...atoms(node[1]), ")"] : [node];
}

const isSign = (atom: Atom | undefined): boolean => Array.isArray(atom) && atom[0] === "sign";

/**
 * The pieces between which a formula may go on in the next line: before every sign between two terms, also in brackets.
 * The steps of a proof have long ones inside each other. A bracket stands alone in its piece, and formulas around it.
 */
export function piecesOf(tree: FormulaNode): (string | FormulaNode)[][] {
  const all = atoms(setOf(tree));
  const pieces: (string | FormulaNode[])[][] = [[]];
  all.forEach((atom, i) => {
    const [former, next] = [all[i - 1], all[i + 1]];
    const between = isSign(atom) && former !== undefined && former !== "(" && !isSign(former);
    // A line with nothing but y would be lost.
    if (between && i > 1) pieces.push([]);
    const piece = pieces.at(-1)!;
    if (typeof atom === "string") return void piece.push(atom);
    let row = piece.at(-1);
    if (!Array.isArray(row)) piece.push((row = []));
    if (between && row.length === 0) row.push(nothing);
    row.push(atom);
    if (isSign(atom) && next === "(") row.push(nothing);
  });
  return pieces.map((piece) => piece.map((part) => (Array.isArray(part) ? (["row", ...part] as unknown as FormulaNode) : part)));
}

/** Letters, numbers, operations and pairs of brackets. Their width on paper says less: x x is as wide as x². */
function partsIn(node: FormulaNode): number {
  const inside = node.slice(1).filter((part) => Array.isArray(part)) as unknown as FormulaNode[];
  return inside.reduce((sum, part) => sum + partsIn(part), node[0] === "row" ? 0 : 1);
}

/**
 * Whether the result is no longer to somebody who reads it. The engine counts the parts of its graph, in which equal ones
 * count once and functions such as cosh are written with others, so a form with fewer parts can be longer on paper.
 */
export const isShorter = (result: FormulaNode, before: FormulaNode): boolean => partsIn(result) <= partsIn(before);

/** Steps that are seen at first: all of a few, or the first two and the last two. */
const MOST = 6;
export const hiddenSteps = (count: number): number => (count > MOST ? count - 4 : 0);
