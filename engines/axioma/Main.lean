import Axioma

/-!
  Main entrypoint for `axioma-check`:
  Reads a `RewriteCertificate` emitted by Rust `Abscissa` from stdin and verifies it
  using `Axioma.verifyChain` (whose soundness theorem `verifyChain_sound` is proven in Lean 4!).
-/

open Axioma

private def trimStr (s : String) : String :=
  let cs := s.toList.dropWhile Char.isWhitespace
  let csRev := cs.reverse.dropWhile Char.isWhitespace
  String.ofList csRev.reverse

private def parsePath (s : String) : Option (List Bool) :=
  if s == "-" then
    some []
  else
    s.toList.mapM fun c =>
      if c == 'L' then some false
      else if c == 'R' then some true
      else none

private def parseStepLine (line : String) : Option CertStep := do
  let parts := line.splitOn " | "
  if parts.length != 3 then none
  let header := parts[0]!.splitOn " "
  if header.length != 4 || header[0]! != "STEP" then none
  let rule ← RuleId.ofName? header[1]!
  let fwd ←
    if header[2]! == "fwd" then some true
    else if header[2]! == "bwd" then some false
    else none
  let path ← parsePath header[3]!
  let before ← parseSExpr (trimStr parts[1]!)
  let after ← parseSExpr (trimStr parts[2]!)
  some { rule, fwd, path, before, after }

def main : IO UInt32 := do
  let stdin ← IO.getStdin
  let content ← stdin.readToEnd
  let lines := content.splitOn "\n" |>.map trimStr |>.filter (fun l => !l.isEmpty)

  let mut origOpt : Option AExpr := none
  let mut optOpt : Option AExpr := none
  let mut stepsRev : List CertStep := []

  for line in lines do
    if line.startsWith "ORIG " then
      origOpt := parseSExpr (trimStr (String.ofList (line.toList.drop 5)))
    else if line.startsWith "OPT " then
      optOpt := parseSExpr (trimStr (String.ofList (line.toList.drop 4)))
    else if line.startsWith "STEPS " then
      pure ()
    else if line.startsWith "STEP " then
      match parseStepLine line with
      | some st => stepsRev := st :: stepsRev
      | none =>
          IO.eprintln s!"AXIOMA_PARSE_ERROR: invalid step line: {line}"
          return 2

  match origOpt, optOpt with
  | some orig, some opt =>
      let steps := stepsRev.reverse
      if verifyChain orig opt steps then
        IO.println s!"AXIOMA_VERIFIED ({steps.length} formally checked rewrite steps)"
        return 0
      else
        IO.eprintln "AXIOMA_REJECTED: certificate failed kernel-sound rewrite validation"
        return 1
  | _, _ =>
      IO.eprintln "AXIOMA_PARSE_ERROR: missing ORIG or OPT expression"
      return 2
