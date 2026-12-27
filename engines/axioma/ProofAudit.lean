import Lean

/-!
  Audit of compiled proofs, run by `research-ai/cartesian_ai/prover/prover_check.py` with

      lean --run ProofAudit.lean REQUEST.json

  where `LEAN_PATH` contains the compiled modules. The request is

      {"prelude": "Prelude",
       "batches": [{"solution": "Solution_0", "challenge": "Challenge_0",
                    "claims": [{"name": "T12.s3_1", "stmt": "T12.Stmt3"}]}]}

  The answer is one JSON array with one object per batch, `{"solution": M, "faults": [...],
  "axioms": {NAME: [...]}}`. A batch without faults satisfies:

  - it imports only `Init`, the prelude and its challenge;
  - every claimed theorem is a theorem of the solution module whose type is exactly the claimed
    `Stmt` constant, and that constant is a definition of the challenge module;
  - every claimed theorem depends on `propext`, `Classical.choice` and `Quot.sound` only;
  - the prelude, the challenge and the solution declare no axiom and no opaque or unsafe constant,
    and replace no compiled code by `implemented_by` or `extern`;
  - the solution declares nothing but the claimed theorems and constants whose names lie below a
    claimed theorem or below a constant of the challenge, as Lean names what it derives from them.

  The modules are read as data. No environment extension is loaded, so no code of the audited
  modules runs, and the axioms are collected here instead of taken from what the modules say about
  themselves. The kernel has to accept the modules separately (`leanchecker`).
-/

open Lean

structure Claim where
  name : String
  stmt : String
  deriving FromJson

structure Batch where
  solution : String
  challenge : String
  claims : Array Claim
  deriving FromJson

structure Request where
  prelude : String
  batches : Array Batch
  deriving FromJson

def allowed : List Name := [``propext, ``Classical.choice, ``Quot.sound]

/-- Axioms on which each constant reached so far depends. -/
abbrev AxiomsM := StateM (Std.HashSet Name × NameSet)

/-- Adds the constants reachable from `name` to the visited set, and the axioms among them to the
    result. -/
partial def visit (env : Environment) (name : Name) : AxiomsM Unit := do
  if (← get).1.contains name then return
  modify fun (seen, axioms) => (seen.insert name, axioms)
  let some info := env.constants.find? name
    | modify fun (seen, axioms) => (seen, axioms.insert name)  -- unknown constants are not allowed
  if info matches .axiomInfo _ then
    modify fun (seen, axioms) => (seen, axioms.insert name)
  let visitAll (e : Expr) : AxiomsM Unit := e.getUsedConstants.forM (visit env)
  visitAll info.type
  match info with
  | .defnInfo v => visitAll v.value
  | .thmInfo v => visitAll v.value
  | .opaqueInfo v => visitAll v.value
  | .inductInfo v => v.ctors.forM (visit env)
  | _ => pure ()

def axiomsOf (env : Environment) (name : Name) : Array Name :=
  ((visit env name).run ({}, {})).2.2.toArray

/-- Names of the declarations of a module that carry an attribute stored under `ext`. -/
unsafe def attributed (data : ModuleData) (ext : Name) : Array Name :=
  (data.entries.filter (·.1 == ext)).flatMap fun (_, entries) =>
    entries.map fun e => (unsafeCast e : Name × NonScalar).1

/-- For each inductive type `T` the compiler generates `T.ctorIdx._impl` and lets it implement
    `T.ctorIdx`. -/
def isGenerated (name : Name) : Bool :=
  (name matches .str _ "ctorIdx") || (name matches .str (.str _ "ctorIdx") "_impl")

/-- Faults that do not concern a particular claim. -/
unsafe def moduleFaults (module : Name) (data : ModuleData) : Array String := Id.run do
  let mut faults := #[]
  for name in data.constNames, info in data.constants do
    match info with
    | .axiomInfo _ => faults := faults.push s!"{module} declares the axiom {name}"
    | .opaqueInfo _ => faults := faults.push s!"{module} declares the opaque constant {name}"
    | _ =>
      if info.isUnsafe && !isGenerated name then
        faults := faults.push s!"{module} declares the unsafe constant {name}"
  for ext in [``Compiler.implementedByAttr, ``externAttr] do
    for name in attributed data ext do
      unless isGenerated name do
        faults := faults.push s!"{module} replaces the compiled code of {name}"
  return faults

unsafe def auditIn (request : Request) (batch : Batch) (env : Environment) : IO Json := do
  let solution := batch.solution.toName
  let challenge := batch.challenge.toName
  let ours := [request.prelude.toName, challenge, solution]
  let mut faults : Array String := #[]
  let mut axioms : List (String × Json) := []
  let mut extensions := 0
  for module in env.header.moduleNames, data in env.header.moduleData do
    extensions := extensions + (data.entries.filter (·.1 == ``Compiler.implementedByAttr)).size
    if ours.contains module then faults := faults ++ moduleFaults module data
    else unless module.getRoot == `Init do faults := faults.push s!"unexpected import {module}"
  -- `Init` uses the attribute, so its absence means that entries are stored under another name now.
  if extensions == 0 then faults := faults.push "no module has entries of implementedByAttr"
  let homeOf (name : Name) : Option Name :=
    (env.getModuleIdxFor? name).bind fun i => env.header.moduleNames[i.toNat]?
  let claimed := batch.claims.map (·.name.toName)
  for claim in batch.claims do
    let name := claim.name.toName
    let stmt := claim.stmt.toName
    match env.constants.find? name with
    | some (.thmInfo info) =>
      unless homeOf name == some solution do
        faults := faults.push s!"{name} is not declared in {solution}"
      unless info.type == .const stmt [] do
        faults := faults.push s!"the type of {name} is not {stmt}"
      let isDefinition := env.constants.find? stmt matches some (.defnInfo _)
      unless isDefinition && homeOf stmt == some challenge do
        faults := faults.push s!"{stmt} is not a definition of {challenge}"
      let used := axiomsOf env name
      axioms := (claim.name, toJson (used.map toString)) :: axioms
      for a in used do
        unless allowed.contains a do faults := faults.push s!"{name} depends on the axiom {a}"
    | some _ => faults := faults.push s!"{name} is not a theorem"
    | none => faults := faults.push s!"{name} is missing"
  -- Lean derives constants on demand, such as `T12.s3_1._proof_1` or `T12.f0.induct`.
  let ofChallenge (name : Name) : Bool :=
    (homeOf name).any fun m => m != solution && ours.contains m
  let rec derived (name : Name) : Bool :=
    claimed.contains name || ofChallenge name || match name with
      | .str parent _ | .num parent _ => derived parent
      | .anonymous => false
  let some index := env.header.moduleNames.idxOf? solution
    | throw <| .userError "no solution module"
  let some data := env.header.moduleData[index]? | throw <| .userError "no solution data"
  for name in data.constNames do
    unless derived ((privateToUserName? name).getD name) do
      faults := faults.push s!"{solution} declares {name}, which is not claimed"
  return Json.mkObj
    [("solution", batch.solution), ("faults", toJson faults), ("axioms", Json.mkObj axioms)]

unsafe def main (args : List String) : IO UInt32 := do
  let [path] := args
    | IO.eprintln "usage: lean --run ProofAudit.lean REQUEST.json"
      return 2
  initSearchPath (← findSysroot)
  let request : Request ←
    IO.ofExcept (Json.parse (← IO.FS.readFile path) >>= FromJson.fromJson?)
  let mut results := #[]
  for batch in request.batches do
    -- The result holds no reference to the environment, which is freed after each batch.
    let text ← withImportModules #[{ module := batch.solution.toName }] {} fun env =>
      return (← auditIn request batch env).compress
    results := results.push text
  IO.println s!"[{",".intercalate results.toList}]"
  return 0
