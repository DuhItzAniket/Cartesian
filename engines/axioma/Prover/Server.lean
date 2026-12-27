import Lean

/-!
  Proof server of the Python prover (`research-ai/cartesian_ai/prover`).

  The process reads one JSON object per line and answers each with one line. It elaborates theories
  and proof scripts in memory, so that a script is checked without starting Lean and importing
  `Init` again.

      hello   {"prelude": TEXT}                      elaborates the text that every theory may use
      load    {"thy": T, "src": TEXT}                elaborates a theory on top of the prelude
      check   {"thy": T, "name": N, "stmt": S, "src": TEXT}
      auto    {"thy": T, "stmt": S, "method": M, "ms": LIMIT}
      drop    {"thy": T}
      quit

  Trust: none. A bug here can count a wrong proof as accepted or the reverse during a run. The
  final acceptance (`prover_check.py`, `ProofAudit.lean`) uses stock Lean and does not depend on
  this file.
-/

open Lean Elab

namespace Prover

/-- Theories kept in memory. The oldest is dropped when another one is loaded. -/
def maxTheories : Nat := 16

def allowedAxioms : List Name := [``propext, ``Classical.choice, ``Quot.sound]

structure Theory where
  env : Environment
  /-- Names of the defining equations and lemmas, relative to the namespace of the theory. -/
  equations : Array String
  lemmas : Array String
  /-- Arguments for `simp` and for `grind`, computed at the first use of `auto`. -/
  arguments? : Option (String × String) := none

structure State where
  base : Environment
  ready : Bool := false
  /-- Loaded theories, the oldest first. -/
  theories : Array (String × Theory) := #[]

def options : Options :=
  Elab.async.set {} false

/-! ### Elaboration -/

private def describe (messages : MessageLog) : IO (Option String) := do
  for m in messages.toList do
    unless m.severity matches .information do
      let text ← m.data.toString
      let kind := if m.severity matches .error then "error" else "warning"
      return some s!"{m.pos.line}:{m.pos.column}: {kind}: {text}"
  return none

/-- Elaborates a file without header. Returns the new environment, or the first error or warning. -/
def elaborate (env : Environment) (src : String) : IO (Except String Environment) := do
  let (env, messages) ← Lean.Elab.process src env options
  match ← describe messages with
  | some why => return .error why
  | none => return .ok env

private def runCore (env : Environment) (x : CoreM α) : IO α :=
  Prod.fst <$> x.toIO { fileName := "<server>", fileMap := default, options } { env }

/-- Why `name` is not an accepted proof of `stmt`, or its axioms. `stmt` is not compared if it is
    anonymous. -/
def judge (old env : Environment) (name stmt : Name) : IO (Except String (Array Name)) := do
  if old.contains name then return .error s!"{name} existed before"
  let some info := env.checked.get.find? name | return .error s!"{name} is not declared"
  let .thmInfo info := info | return .error s!"{name} is not a theorem"
  unless stmt.isAnonymous || info.type == .const stmt [] do
    return .error s!"the type of {name} is not {stmt}"
  let axioms ← runCore env (collectAxioms name)
  if let some bad := axioms.find? (!allowedAxioms.contains ·) then
    return .error s!"{name} depends on the axiom {bad}"
  return .ok axioms

/-! ### Theories -/

private def isNumbered (stem : String) (s : String) : Bool :=
  s.startsWith stem && s.length > stem.length && (s.drop stem.length).all fun c => c.isDigit || c == '_'

def load (base : Environment) (thy src : String) : IO (Except String Theory) := do
  match ← elaborate base src with
  | .error why => return .error why
  | .ok env =>
    let names := env.constants.map₂.foldl (init := #[]) fun names name info =>
      match info, name with
      | .thmInfo _, .str parent s => if parent == thy.toName then names.push s else names
      | _, _ => names
    let sorted (stem : String) := (names.filter (isNumbered stem)).qsort fun a b =>
      a.length < b.length || a.length == b.length && a < b
    return .ok { env, equations := sorted "f", lemmas := sorted "lem" }

/-! ### Automation -/

/-- Elaborates one command and returns the environment if it caused no error. The token interrupts
    the elaboration. -/
private def tryCommand (env : Environment) (src : String) (token : IO.CancelToken) :
    IO (Option Environment) := do
  let ictx := Parser.mkInputContext src "<auto>"
  let state := Command.mkState env {} options
  let pmctx := { env, options, currNamespace := .anonymous, openDecls := [] }
  let (stx, _, messages) := Parser.parseCommand ictx pmctx {} {}
  if messages.hasErrors then throw <| IO.userError s!"automation script does not parse: {src}"
  let ctx : Command.Context :=
    { fileName := ictx.fileName, fileMap := ictx.fileMap, snap? := none, cancelTk? := some token }
  match ← (Command.elabCommandTopLevel stx ctx |>.run state).toIO' with
  | .error _ => return none
  | .ok (_, state) =>
    if state.messages.hasErrors || (← token.isSet) then return none
    return some state.env

/-- Runs `act` with a token that is set after `ms` milliseconds. -/
private def withLimit (ms : Nat) (act : IO.CancelToken → IO α) : IO α := do
  let token ← IO.CancelToken.new
  let finished ← IO.mkRef false
  let start ← IO.monoMsNow
  let watch : IO Unit := do
    repeat
      if ← finished.get then break
      let used := (← IO.monoMsNow) - start
      if used ≥ ms then
        token.set
        break
      IO.sleep (min 5 (ms - used)).toUInt32
  discard <| IO.asTask watch .dedicated
  try act token finally finished.set true

/-- Variables, number of side conditions, and calls `f v w` with distinct variables, of a statement
    `∀ vars, conditions → equation`. -/
private partial def shape (thy : Name) (e : Expr) (vars : List String := []) (hyps : Nat := 0) :
    List String × Nat × List String :=
  match e with
  | .forallE name type body _ =>
    if type.isAppOf ``Eq then shape thy body ("" :: vars) (hyps + 1)
    else shape thy body (toString name :: vars) hyps
  | e => (vars.reverse.filter (· != ""), hyps, (calls vars e []).reverse)
where
  calls (vars : List String) (e : Expr) (acc : List String) : List String :=
    let acc := e.getAppArgs.foldl (fun acc a => calls vars a acc) acc
    match e.getAppFn with
    | .const (.str parent f) _ =>
      let args := e.getAppArgs.toList.filterMap fun
        | .bvar i => vars[i]?
        | _ => none
      let call := " ".intercalate (f :: args)
      if parent == thy && args.length == e.getAppNumArgs && args.eraseDups.length == args.length
          && !args.isEmpty && !acc.contains call then call :: acc else acc
    | _ => acc

/-- Tactic blocks that a method tries, in order. -/
def attempts (method : String) (vars calls : List String) (simpArguments grindArguments : String) :
    Option (List String) :=
  let simpAll := s!"simp_all [{simpArguments}]"
  let grind := s!"grind [{grindArguments}]"
  let close := s!"first | rfl | ({simpAll}; done) | {grind}"
  let others (x : String) := " ".intercalate (vars.filter (· != x))
  match method with
  | "simp" => some [s!"simp [{simpArguments}]"]
  | "simp_all" => some [simpAll]
  | "grind" => some [grind]
  | "omega" => some ["omega"]
  | "decide" => some ["decide +revert"]
  | "ind_grind" =>
    let single := vars.flatMap fun x =>
      s!"induction {x} <;> {close}" ::
        if vars.length > 1 then [s!"induction {x} generalizing {others x} <;> {close}"] else []
    let functional := calls.map fun c => s!"fun_induction {c} <;> {close}"
    let cases := vars.map fun x => s!"cases {x} <;> {close}"
    let nested := vars.flatMap fun x => (vars.filter (· != x)).map fun y =>
      s!"induction {x} <;> induction {y} <;> {close}"
    some ([grind] ++ single ++ functional ++ cases ++ nested)
  | _ => none

/-- Those of the arguments that `tactic` accepts. A single refused argument, such as an equation from
    which `grind` derives no pattern, would make every call fail. -/
private def accepted (env : Environment) (thy tactic : String) (arguments : List String) :
    IO String := do
  let ok ← arguments.filterM fun a => do
    let script := s!"theorem {thy}.s0_1 : True := by {tactic} [{a}]"
    return (← tryCommand env script (← IO.CancelToken.new)).isSome
  return ", ".intercalate ok

/-- Fills `arguments?`. `grind` knows `cond` and refuses patterns with it, so `sel_1` and `sel_2` are
    for `simp` only. -/
def prepare (t : Theory) (thy : String) : IO Theory := do
  if t.arguments?.isSome then return t
  let equations := t.equations.toList
  let lemmas := t.lemmas.toList
  let simp ← accepted t.env thy "simp" (equations ++ lemmas ++ ["sel_1", "sel_2"])
  let grind ← accepted t.env thy "grind" (equations.map ("= " ++ ·) ++ lemmas)
  return { t with arguments? := some (simp, grind) }

/-- Tries a method. Returns the accepted script, and the number of attempts that were started. -/
def auto (t : Theory) (thy stmt method : String) (ms : Nat) :
    IO (Except String (Option String × Nat)) := do
  let some (.defnInfo info) := t.env.find? stmt.toName
    | return .error s!"{stmt} is not a definition"
  let some number := (stmt.dropPrefix? s!"{thy}.Stmt").map (·.toString)
    | return .error s!"{stmt} is not a statement of {thy}"
  let (vars, hyps, calls) := shape thy.toName info.value
  let (simpArguments, grindArguments) := t.arguments?.getD ("", "")
  let some tactics := attempts method vars calls simpArguments grindArguments
    | return .error s!"unknown method {method}"
  let names := vars ++ (List.range hyps).map (s!"h{·}")
  let start ← IO.monoMsNow
  let mut tried := 0
  for tactic in tactics do
    let used := (← IO.monoMsNow) - start
    if used ≥ ms then break
    tried := tried + 1
    let intro := if names.isEmpty then "" else s!"  intro {" ".intercalate names}\n"
    -- Every method receives all equations. The linter would report those that a proof does not use.
    let script := "set_option linter.all false in\n" ++
      s!"theorem {thy}.s{number}_1 : {stmt} := by\n{intro}  {tactic}\n"
    if (← withLimit (ms - used) (tryCommand t.env script)).isSome then
      return .ok (some script, tried)
  return .ok (none, tried)

/-! ### Protocol -/

private def refuse (why : String) : List (String × Json) := [("ok", false), ("why", why)]

private def answer (state : State) (request : Json) :
    ExceptT String IO (List (String × Json) × State) := do
  let text (key : String) : ExceptT String IO String :=
    ExceptT.mk (pure (request.getObjValAs? String key))
  let theory (thy : String) : ExceptT String IO Theory := do
    let some (_, t) := state.theories.find? (·.1 == thy) | throw s!"theory {thy} is not loaded"
    return t
  let since (start : Nat) : IO (String × Json) := do
    return ("ms", toJson ((← IO.monoMsNow) - start))
  let start ← IO.monoMsNow
  let command ← text "cmd"
  unless state.ready || command == "hello" do throw "the first command must be hello"
  match command with
  | "hello" =>
    if state.ready then throw "hello was sent before"
    let base ← ExceptT.mk (elaborate state.base (← text "prelude"))
    return ([("ok", true), ("lean", Lean.versionString)], { state with base, ready := true })
  | "load" =>
    let thy ← text "thy"
    let t ← ExceptT.mk (load state.base thy (← text "src"))
    let kept := state.theories.filter (·.1 != thy)
    let kept := kept.extract (kept.size + 1 - maxTheories) kept.size
    return ([("ok", true), ← since start], { state with theories := kept.push (thy, t) })
  | "check" =>
    let t ← theory (← text "thy")
    let stmt ← text "stmt"
    let name ← text "name"
    let env ← ExceptT.mk (elaborate t.env (← text "src"))
    let axioms ← ExceptT.mk
      (judge t.env env name.toName (if stmt.isEmpty then .anonymous else stmt.toName))
    return ([("ok", true), ("axioms", toJson (axioms.map toString)), ← since start], state)
  | "auto" =>
    let thy ← text "thy"
    let t ← prepare (← theory thy) thy
    let theories := state.theories.map fun (name, old) => (name, if name == thy then t else old)
    let state := { state with theories }
    let ms ← ExceptT.mk (pure (request.getObjValAs? Nat "ms"))
    -- The preparation of a theory happens once and does not count for the method that comes first.
    let start ← IO.monoMsNow
    let (script, tried) ← ExceptT.mk (auto t thy (← text "stmt") (← text "method") ms)
    return ([("ok", true), ("closed", script.isSome), ("script", script.getD ""), ("tried", tried),
      ← since start], state)
  | "drop" =>
    let thy ← text "thy"
    return ([("ok", true)], { state with theories := state.theories.filter (·.1 != thy) })
  | other => throw s!"unknown command {other}"

/-- Answers requests until `quit` or the end of the input. -/
partial def serve (base : Environment) : IO Unit := do
  let stdin ← IO.getStdin
  let stdout ← IO.getStdout
  -- Commands inside a script could print. Only answers may reach the client.
  discard <| IO.setStdout (← IO.getStderr)
  let rec loop (state : State) : IO Unit := do
    let line ← stdin.getLine
    if line.isEmpty then return
    let (id, reply, state) ← match Json.parse line with
      | .error why => pure (Json.null, refuse s!"not a JSON object: {why}", state)
      | .ok request => do
        let id := request.getObjValD "id"
        if request.getObjValD "cmd" == "quit" then return
        let result ← try (answer state request).run catch e => pure (.error (toString e))
        match result with
        | .error why => pure (id, refuse why, state)
        | .ok (reply, state) => pure (id, reply, state)
    stdout.putStrLn (Json.mkObj (("id", id) :: reply)).compress
    stdout.flush
    loop state
  loop { base }

end Prover
