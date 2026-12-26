import Axioma.CertChecker

/-!
  Axioma.CertFormat — Concrete syntax of rewrite certificates.

  Expression grammar (one space between tokens is canonical, further spaces are tolerated):

      E ::= (int N)            integer with |N| <= 2^53
          | (rat P Q)          any other finite f64, exact value in lowest terms, Q > 0
          | (var NAME)
          | (neg E) | (sq E)
          | (add E E) | (sub E E) | (mul E E)
          | (pow E (int N))    literal N >= 0 only
          | (rpow E E)         every other power
          | (sin E) | (cos E) | (exp E) | (ln E) | (sqrt E) | (abs E)
          | (div E E) | (min E E) | (max E E)

  Certificate grammar, with this line order and nothing else:

      ORIG E
      OPT E
      STEPS n
      STEP rule fwd|bwd path | E | E        exactly n times

  `path` is `-` for the root, otherwise a word over `L` (unary argument or left operand) and `R`
  (right operand).

  Every number has exactly one spelling. The parser enforces this, and more generally that the
  text is the canonical rendering of the tree it returns (`parseSExpr_faithful`), so a parsing
  mistake cannot silently change what is being verified.
-/

namespace Axioma

/-- Largest magnitude written with `int`. -/
def maxInt : Nat := 2 ^ 53

/-- `q` is the value of a finite IEEE 754 binary64 number. -/
def isFiniteF64 (q : Rat) : Bool :=
  let m := q.num.natAbs
  if q.den = 1 then
    m < 2 ^ 1024 && m % 2 ^ (m.log2 - 52) == 0
  else
    let k := q.den.log2
    q.den == 2 ^ k && k ≤ 1074 && m < 2 ^ 53

def UnFn.name : UnFn → String
  | .sin => "sin" | .cos => "cos" | .exp => "exp" | .ln => "ln" | .sqrt => "sqrt" | .abs => "abs"

def UnFn.ofName? : String → Option UnFn
  | "sin" => some .sin | "cos" => some .cos | "exp" => some .exp
  | "ln" => some .ln | "sqrt" => some .sqrt | "abs" => some .abs
  | _ => none

def BinFn.name : BinFn → String
  | .div => "div" | .min => "min" | .max => "max" | .rpow => "rpow"

def BinFn.ofName? : String → Option BinFn
  | "div" => some .div | "min" => some .min | "max" => some .max | "rpow" => some .rpow
  | _ => none

/-- Canonical token sequence of an expression, prepended to `rest`. -/
def AExpr.tokensThen (rest : List String) : AExpr → List String
  | .int n     => "(" :: "int" :: toString n :: ")" :: rest
  | .rat q     => "(" :: "rat" :: toString q.num :: toString q.den :: ")" :: rest
  | .var s     => "(" :: "var" :: s :: ")" :: rest
  | .neg a     => "(" :: "neg" :: a.tokensThen (")" :: rest)
  | .sq a      => "(" :: "sq" :: a.tokensThen (")" :: rest)
  | .add a b   => "(" :: "add" :: a.tokensThen (b.tokensThen (")" :: rest))
  | .sub a b   => "(" :: "sub" :: a.tokensThen (b.tokensThen (")" :: rest))
  | .mul a b   => "(" :: "mul" :: a.tokensThen (b.tokensThen (")" :: rest))
  | .pow a n   =>
      "(" :: "pow" :: a.tokensThen ("(" :: "int" :: toString n :: ")" :: ")" :: rest)
  | .un f a    => "(" :: f.name :: a.tokensThen (")" :: rest)
  | .bin f a b => "(" :: f.name :: a.tokensThen (b.tokensThen (")" :: rest))

def AExpr.tokens (e : AExpr) : List String :=
  e.tokensThen []

/-- Canonical text of an expression. -/
def AExpr.render (e : AExpr) : String :=
  let rec go : List String → String → String
    | [], acc => acc
    | t :: ts, acc =>
        go ts (if t == ")" || acc.isEmpty || acc.endsWith "(" then acc ++ t else acc ++ " " ++ t)
  go e.tokens ""

/-- Variable names may not contain separators, parentheses or control characters. The replacement
    character U+FFFD is refused as well: `IO.FS.Stream.getLine` substitutes it for bytes that are
    not UTF-8, so names that differ in the input could otherwise become equal. -/
def validName (s : String) : Bool :=
  !s.isEmpty && s.all fun c =>
    !c.isWhitespace && c.toNat ≥ 32 && c.toNat ≠ 127 && c.toNat ≠ 0xFFFD &&
      c ≠ '|' && c ≠ '(' && c ≠ ')'

/-- Side conditions of the format that the tree structure does not express. -/
def AExpr.wellFormed : AExpr → Bool
  | .int n => n.natAbs ≤ maxInt
  | .rat q => (q.den > 1 || q.num.natAbs > maxInt) && isFiniteF64 q
  | .var s => validName s
  | .neg a | .sq a | .un _ a => a.wellFormed
  | .add a b | .sub a b | .mul a b => a.wellFormed && b.wellFormed
  | .pow a n => a.wellFormed && n ≤ maxInt
  | .bin .rpow a b =>
      a.wellFormed && b.wellFormed &&
        match b with
        | .int n => n < 0
        | _ => true
  | .bin _ a b => a.wellFormed && b.wellFormed

/-- Split at spaces and parentheses, keeping the parentheses as tokens. -/
def tokenizeSExpr (s : String) : List String :=
  let flush (cur : List Char) (out : List String) : List String :=
    if cur.isEmpty then out else String.ofList cur :: out
  -- Scans from the right, so that both the word and the token list are built by consing.
  let (cur, out) := s.toList.foldr (init := (([] : List Char), ([] : List String)))
    fun c (cur, out) =>
      if c = ' ' then ([], flush cur out)
      else if c = '(' then ([], "(" :: flush cur out)
      else if c = ')' then ([], ")" :: flush cur out)
      else (c :: cur, out)
  flush cur out

/-- Longest number that is read. The longest numeral of the format, the denominator `2 ^ 1074`, has
    324 digits. The bound keeps the time to refuse an oversized number small. -/
private def maxDigits : Nat := 400

private def readInt? (s : String) : Option Int :=
  if s.utf8ByteSize ≤ maxDigits then s.toInt? else none

private def readNat? (s : String) : Option Nat :=
  if s.utf8ByteSize ≤ maxDigits then s.toNat? else none

private partial def parseTokens : List String → Option (AExpr × List String)
  | "(" :: "int" :: n :: ")" :: rest => do
      return (.int (← readInt? n), rest)
  | "(" :: "rat" :: p :: q :: ")" :: rest => do
      return (.rat (mkRat (← readInt? p) (← readNat? q)), rest)
  | "(" :: "var" :: name :: ")" :: rest => some (.var name, rest)
  | "(" :: head :: rest => do
      let (a, rest) ← parseTokens rest
      let unary (mk : AExpr → AExpr) : Option (AExpr × List String) :=
        match rest with
        | ")" :: rest => some (mk a, rest)
        | _ => none
      let binary (mk : AExpr → AExpr → AExpr) : Option (AExpr × List String) := do
        let (b, rest) ← parseTokens rest
        match rest with
        | ")" :: rest => some (mk a b, rest)
        | _ => none
      match head with
      | "neg" => unary .neg
      | "sq"  => unary .sq
      | "add" => binary .add
      | "sub" => binary .sub
      | "mul" => binary .mul
      | "pow" =>
          match rest with
          | "(" :: "int" :: n :: ")" :: ")" :: rest => return (.pow a (← readNat? n), rest)
          | _ => none
      | _ =>
          match UnFn.ofName? head, BinFn.ofName? head with
          | some f, _ => unary (.un f)
          | _, some f => binary (.bin f)
          | _, _ => none
  | _ => none

/-- Parse one expression. Text that is not the canonical spelling of the result is refused. -/
def parseSExpr (s : String) : Option AExpr :=
  let ts := tokenizeSExpr s
  match parseTokens ts with
  | some (e, []) => if e.wellFormed ∧ e.tokens = ts then some e else none
  | _ => none

/-- A parsed expression renders back to the token sequence it was read from. -/
theorem parseSExpr_faithful {s : String} {e : AExpr} (h : parseSExpr s = some e) :
    e.wellFormed ∧ tokenizeSExpr s = e.tokens := by
  simp only [parseSExpr] at h
  split at h
  · split at h
    · next hc =>
        simp only [Option.some.injEq] at h
        subst h
        exact ⟨hc.1, hc.2.symm⟩
    · simp at h
  · simp at h

structure Certificate where
  orig  : AExpr
  opt   : AExpr
  steps : List CertStep
  deriving Repr

private def parsePath (s : String) : Option (List Bool) :=
  if s = "-" then some []
  else if s.isEmpty then none
  else s.toList.mapM fun c =>
    if c = 'L' then some false else if c = 'R' then some true else none

private def parseExprField (label : String) (s : String) : Except String AExpr :=
  match parseSExpr s with
  | some e => .ok e
  | none => .error s!"invalid {label} expression: {s}"

private def parseStepLine (line : String) : Except String CertStep := do
  let bad {α} : Except String α := .error s!"invalid step line: {line}"
  let [header, before, after] := line.splitOn " | " | bad
  let ["STEP", rule, dir, path] := header.splitOn " " | bad
  let some rule := RuleId.ofName? rule | .error s!"unknown rule in step line: {line}"
  let fwd ← match dir with
    | "fwd" => pure true
    | "bwd" => pure false
    | _ => bad
  let some path := parsePath path | bad
  return { rule, fwd, path, before := ← parseExprField "step" before,
           after := ← parseExprField "step" after }

private def field (key : String) (line : String) : Except String String :=
  if line.startsWith (key ++ " ") then .ok (line.drop (key.length + 1)).toString
  else .error s!"expected a line `{key} ...`, found: {line}"

/-- Parse a certificate from its lines. Missing, duplicate, reordered, unknown and trailing lines
    are errors, as is a step count that differs from the declared one. Empty lines are accepted
    at the end only. -/
def parseCertificate (lines : List String) : Except String Certificate := do
  let lines := (lines.reverse.dropWhile String.isEmpty).reverse
  let origLine :: optLine :: countLine :: stepLines := lines
    | .error "a certificate needs the lines ORIG, OPT and STEPS"
  let orig ← parseExprField "ORIG" (← field "ORIG" origLine)
  let opt ← parseExprField "OPT" (← field "OPT" optLine)
  let countText ← field "STEPS" countLine
  let some count := readNat? countText | .error s!"invalid step count: {countText}"
  if toString count ≠ countText then .error s!"invalid step count: {countText}"
  if stepLines.length ≠ count then
    .error s!"STEPS declares {count} step lines but {stepLines.length} lines follow"
  return { orig, opt, steps := ← stepLines.mapM parseStepLine }

inductive Verdict where
  | verified (c : Certificate)
  | rejected (reason : String)
  | malformed (reason : String)

/-- Position (from 1) of the first step that does not check. Diagnostic only. -/
def firstBadStep : AExpr → List CertStep → Nat → Option (Nat × String)
  | _, [], _ => none
  | cur, s :: rest, i =>
      if cur ≠ s.before then some (i, "does not start from the current expression")
      else if !checkStepAtPath s.rule s.fwd s.path s.before s.after then
        some (i, "is not an instance of its rule")
      else firstBadStep s.after rest (i + 1)

/-- The function run by `axioma-check`. -/
def checkCertificate (lines : List String) : Verdict :=
  match parseCertificate lines with
  | .error msg => .malformed msg
  | .ok c =>
      if verifyChain c.orig c.opt c.steps then .verified c
      else match firstBadStep c.orig c.steps 1 with
        | some (i, why) => .rejected s!"step {i} {why}"
        | none => .rejected "the last step does not end at OPT"

/-- Soundness of the complete checker, from certificate text to denotation. -/
theorem checkCertificate_sound {K : Type u} [Lean.Grind.Field K] [Lean.Grind.IsCharP K 0]
    {lines : List String} {c : Certificate} (h : checkCertificate lines = .verified c)
    (v : Valuation K) : c.orig.evalIn v = c.opt.evalIn v := by
  simp only [checkCertificate] at h
  split at h
  · simp at h
  · split at h
    · next hv =>
        simp only [Verdict.verified.injEq] at h
        subst h
        exact verifyChain_sound _ _ _ hv v
    · split at h <;> simp at h

end Axioma
