/-!
  Axioma.Expr — Formal Algebraic Expression AST & Denotational Semantics for Axis 5 (`Axioma`).
  Mirrors `engines/abscissa/src/ast.rs` and parses its canonical S-expression format.
-/

namespace Axioma

inductive AExpr where
  | int : Int → AExpr
  | var : String → AExpr
  | neg : AExpr → AExpr
  | sq  : AExpr → AExpr
  | add : AExpr → AExpr → AExpr
  | sub : AExpr → AExpr → AExpr
  | mul : AExpr → AExpr → AExpr
  | pow : AExpr → AExpr → AExpr
  deriving DecidableEq, Repr

/-- Exact denotational semantics over integers (ring + non-negative integer power). -/
def AExpr.eval (env : String → Int) : AExpr → Int
  | .int n     => n
  | .var s     => env s
  | .neg a     => -(a.eval env)
  | .sq a      => (a.eval env) * (a.eval env)
  | .add a b   => a.eval env + b.eval env
  | .sub a b   => a.eval env - b.eval env
  | .mul a b   => a.eval env * b.eval env
  | .pow a b   =>
      let eb := b.eval env
      if eb ≥ 0 then (a.eval env) ^ eb.toNat else 0

/-- Tokenizer for canonical S-expressions emitted by Rust `Abscissa`. -/
private def tokenizeSExpr (s : String) : List String :=
  let spaced := s.replace "(" " ( " |>.replace ")" " ) "
  spaced.splitOn " " |>.filter (fun t => !t.isEmpty)

private partial def parseTokens : List String → Option (AExpr × List String)
  | "(" :: "int" :: nStr :: ")" :: rest =>
      match nStr.toInt? with
      | some n => some (.int n, rest)
      | none   => none
  | "(" :: "var" :: name :: ")" :: rest =>
      some (.var name, rest)
  | "(" :: "neg" :: rest => do
      let (a, rest1) ← parseTokens rest
      match rest1 with
      | ")" :: rest2 => some (.neg a, rest2)
      | _ => none
  | "(" :: "sq" :: rest => do
      let (a, rest1) ← parseTokens rest
      match rest1 with
      | ")" :: rest2 => some (.sq a, rest2)
      | _ => none
  | "(" :: op :: rest => do
      let (l, rest1) ← parseTokens rest
      let (r, rest2) ← parseTokens rest1
      match rest2 with
      | ")" :: rest3 =>
          match op with
          | "add" => some (.add l r, rest3)
          | "sub" => some (.sub l r, rest3)
          | "mul" => some (.mul l r, rest3)
          | "pow" => some (.pow l r, rest3)
          | _ => none
      | _ => none
  | _ => none

def parseSExpr (s : String) : Option AExpr :=
  match parseTokens (tokenizeSExpr s) with
  | some (e, []) => some e
  | _ => none

end Axioma
