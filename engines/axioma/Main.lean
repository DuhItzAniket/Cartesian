import Axioma

/-!
  `axioma-check`: command-line front end of `Axioma.checkCertificate`, whose soundness theorem is
  `Axioma.checkCertificate_sound`.

      axioma-check              one certificate on standard input
      axioma-check --batch      any number of certificates, each terminated by a line `END`
      axioma-check --rules      print the names of the supported rules, one per line

  Exit status: 0 if every certificate is verified, 1 if one is rejected, 2 on malformed input or
  usage error (2 takes precedence over 1).

  Trust: the soundness theorem is checked by the Lean kernel. The executable additionally relies
  on the Lean compiler and runtime, and on this file for input and output.
-/

open Axioma

private def checkOne : IO UInt32 := do
  let bytes ← (← IO.getStdin).readBinToEnd
  let some content := String.fromUTF8? bytes
    | IO.eprintln "AXIOMA_PARSE_ERROR: input is not valid UTF-8"
      return 2
  match checkCertificate (content.splitOn "\n") with
  | .verified c =>
      IO.println s!"AXIOMA_VERIFIED ({c.steps.length} formally checked rewrite steps)"
      IO.println s!"VERIFIED_ORIG {c.orig.render}"
      IO.println s!"VERIFIED_OPT {c.opt.render}"
      return 0
  | .rejected why =>
      IO.eprintln s!"AXIOMA_REJECTED: {why}"
      return 1
  | .malformed why =>
      IO.eprintln s!"AXIOMA_PARSE_ERROR: {why}"
      return 2

/-- Answers `<index> AXIOMA_VERIFIED <steps>`, `<index> AXIOMA_REJECTED <reason>` or
    `<index> AXIOMA_PARSE_ERROR <reason>` for each certificate, indices from 0, flushing after
    each answer so that a client may keep the process open. A summary line follows at the end of
    input. A certificate contains no line `END` of its own; a client that forwards text it did not
    produce has to check this, since such a line would shift the numbering of the answers.

    `getLine` replaces bytes that are not UTF-8 by U+FFFD, which `validName` refuses, so a
    certificate that contains such bytes is malformed here as in single mode. -/
private partial def checkBatch : IO UInt32 := do
  let stdin ← IO.getStdin
  let stdout ← IO.getStdout
  let answer (i : Nat) (text : String) : IO Unit := do
    stdout.putStrLn s!"{i} {text.replace "\n" " "}"
    stdout.flush
  let rec loop (linesRev : List String) (good rejected malformed : Nat) : IO UInt32 := do
    let i := good + rejected + malformed
    let raw ← stdin.getLine
    let line := if raw.endsWith "\n" then (raw.dropEnd 1).toString else raw
    if raw.isEmpty then
      let mut malformed := malformed
      if linesRev.any (!·.isEmpty) then
        answer i "AXIOMA_PARSE_ERROR input ends before END"
        malformed := malformed + 1
      stdout.putStrLn <| s!"AXIOMA_BATCH total={good + rejected + malformed} verified={good} " ++
        s!"rejected={rejected} malformed={malformed}"
      return if malformed > 0 then 2 else if rejected > 0 then 1 else 0
    else if line = "END" then
      match checkCertificate linesRev.reverse with
      | .verified c =>
          answer i s!"AXIOMA_VERIFIED {c.steps.length}"
          loop [] (good + 1) rejected malformed
      | .rejected why =>
          answer i s!"AXIOMA_REJECTED {why}"
          loop [] good (rejected + 1) malformed
      | .malformed why =>
          answer i s!"AXIOMA_PARSE_ERROR {why}"
          loop [] good rejected (malformed + 1)
    else
      loop (line :: linesRev) good rejected malformed
  loop [] 0 0 0

def main (args : List String) : IO UInt32 := do
  match args with
  | [] => checkOne
  | ["--batch"] => checkBatch
  | ["--rules"] =>
      for r in RuleId.all do IO.println r.name
      return 0
  | _ =>
      IO.eprintln "usage: axioma-check [--batch | --rules]"
      return 2
