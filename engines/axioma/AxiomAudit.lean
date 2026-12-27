import Axioma
import Main
import Lean

/-!
  Axiom audit, run by `scripts/verify_lean.sh` with `lake env lean AxiomAudit.lean`.

  Every constant declared in a module of this project (`Axioma`, `Axioma.*`, `Main`) is examined,
  whatever its namespace. The audit fails if one of them is itself an axiom, if its proof or
  definition depends on an axiom outside the three standard ones, if its compiled code is replaced
  by an attribute, or if a key theorem is missing. It trusts that the kernel has accepted every
  constant; the `kernel` stage of the script checks that separately.

  `Prover` and `ProverMain` are not imported here. The proof server is a program without theorems and
  is not trusted: `ProofAudit.lean` audits the proofs that it accepted.
-/

open Lean Elab Command

private def allowed : List Name := [``propext, ``Classical.choice, ``Quot.sound]

/-- Theorems whose absence would make the audit vacuous. -/
private def required : List Name :=
  [``Axioma.checkRootRule_sound, ``Axioma.verifyChain_sound, ``Axioma.verifyChain_sound_partial,
   ``Axioma.checkCertificate_sound, ``Axioma.AExpr.ieval_sound, ``Axioma.certified_prune_sound,
   ``Axioma.NearestRounding.pred_rn_le, ``Axioma.dualEval_der_eq_diff_eval,
   ``Axioma.diff_is_derivative, ``Axioma.diff_is_limit, ``Axioma.yeeShadowH_nonneg_of_courant,
   ``Axioma.SymmetricWave.step_n_preserves_energy, ``Axioma.yoshida_n_steps_preserves_omega,
   ``Axioma.jacobianAlong_det_one, ``Axioma.applyStages_first_order,
   ``Axioma.applyStages_hasJacobianAt, ``Axioma.polynomial_hasDerivAt,
   ``Axioma.PlaneRotation.preserves_euclideanNormSq, ``Axioma.rotPlanes_preserve_euclideanNormSq,
   ``Axioma.lorentzBoost4X_preserves_minkowskiDot, ``Axioma.flat_killing_iff,
   ``Axioma.splittingStep_n_preserves_angularMomentum, ``Axioma.schwarzschild_norm_conserved]

private def isProjectModule (m : Name) : Bool :=
  m.getRoot == `Axioma || m == `Main

/-- `T.ctorIdx` is implemented by code that the compiler itself generates for each inductive
    type `T`. -/
private def isGeneratedImpl (name impl : Name) : Bool :=
  (name matches .str _ "ctorIdx") && impl == name ++ `_impl

run_cmd do
  let env ← getEnv
  let mut failures : Array MessageData := #[]
  let mut generated := 0
  let mut stated := 0
  let mut axiomFree := 0
  let mut usingChoice := 0
  for m in env.header.moduleNames, data in env.header.moduleData do
    unless isProjectModule m do continue
    for name in data.constNames, info in data.constants do
      if info matches ConstantInfo.axiomInfo _ then
        failures := failures.push m!"{name} is declared as an axiom"
      let used ← liftCoreM <| collectAxioms name
      for a in used do
        unless allowed.contains a do
          failures := failures.push m!"{name} depends on {a}"
      if let some impl := Compiler.getImplementedBy? env name then
        unless isGeneratedImpl name impl do
          failures := failures.push m!"{name} is implemented by {impl}"
      if isExtern env name then
        failures := failures.push m!"{name} is implemented by foreign code"
      if info matches ConstantInfo.thmInfo _ then
        generated := generated + 1
        -- Theorems written in the sources, as opposed to those the elaborator adds.
        if (← liftCoreM <| findDeclarationRanges? name).isSome && !name.isInternalDetail
            && !env.isProjectionFn name then
          stated := stated + 1
          if used.isEmpty then axiomFree := axiomFree + 1
          if used.contains ``Classical.choice then usingChoice := usingChoice + 1
  for name in required do
    unless (env.find? name).any (· matches ConstantInfo.thmInfo _) do
      failures := failures.push m!"required theorem {name} is missing"
  if failures.isEmpty then
    logInfo m!"AXIOM_AUDIT_OK: {stated} theorems in the sources ({generated} with generated \
      ones); {axiomFree} use no axiom, {usingChoice} use Classical.choice; nothing beyond {allowed}"
  else
    for f in failures do logError m!"AXIOM_AUDIT: {f}"
