import Prover

/-!
  `axioma-prover`: runs `Prover.serve` on standard input and output. `Prover/Server.lean` describes
  the protocol.
-/

open Lean

unsafe def main : IO UInt32 := do
  initSearchPath (← findSysroot)
  enableInitializersExecution
  -- The environment lives until the end of the process.
  let env ← importModules #[{ module := `Init }] Prover.options (leakEnv := true) (loadExts := true)
  Prover.serve env
  return 0
