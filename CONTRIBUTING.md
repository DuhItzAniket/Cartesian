# Contributing

Project Cartesian uses Rust, C++23, Lean 4 and Python. This page lists the rules and the checks for a change. The structure of the code is described in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 1. Rules

1. **Lean.** No `sorry`, `admit`, `native_decide` or new axiom in `engines/axioma`. Every module must be imported by its root module. `scripts/verify_lean.sh` checks this, replays all modules in the kernel, and audits the axioms. A change of the prover's statements, renderer or final check also needs `CARTESIAN_REQUIRE_LEAN=1 python3 -m unittest discover -s research-ai/tests -t research-ai -p 'test_prover_*.py'`.
2. **Tape interface.** The layout and the rules for undefined values and derivatives are defined in `engines/abscissa/src/ffi_abi.rs`. A change must be made there, in `engines/applicate/include/cartesian/abi.hpp` and in both interpreters. `engines/cartesian-cli/tests/parity.rs` compares them.
3. **Warnings.** C++ must compile without warnings with `-Wall -Wextra -Wpedantic`, Rust without compiler warnings.
4. **Tests that can fail.** A test must fail if the code it covers is broken. C++ tests use checks that stay active in release builds. A fault gets a test that fails on the old code.
5. **Diagnostics propagate NaN.** A maximum that ignores NaN can report a perfect result for a failed run.
6. **Models.** Training starts from random weights and uses generated data. Records are split by their target, baselines are reported, and gates are registered before training. The registered files in `benchmarks/prover_v1/` do not change, and their test is not run again. See [ADR-007](docs/ADRS/ADR-007-heldout-splits-preregistration-baselines.md).
7. **Numbers.** A published number comes from the ledger, carries a marker, and respects the caveat of its entry. See [docs/REPRODUCIBILITY.md, section 6](docs/REPRODUCIBILITY.md#6-the-claims-ledger). Do not quote times from a loaded machine, and do not form factors from separate measurements.
8. **Wording.** "Proved" needs the scope and the assumptions. A gate that is not met is written as not met.
9. **No large files.** Data, checkpoints and weights do not go into Git. See [docs/DRIVE_VAULT.md](docs/DRIVE_VAULT.md).
10. **Dependencies.** The engines have no external libraries. A new dependency needs a decision record.

## 2. Workflow

1. Branch from `main`: `feat/...`, `fix/...`, `proof/...` or `docs/...`.
2. Run the complete check before opening a pull request:

   ```bash
   scripts/verify_all.sh
   ```

3. While working, run the part you change:

   | Part | Command |
   |---|---|
   | C++ | `cmake -S . -B build -DCARTESIAN_WERROR=ON && cmake --build build -j && ctest --test-dir build --output-on-failure` |
   | Lean | `scripts/verify_lean.sh` |
   | Rust | `cargo test --workspace --locked` (build the Lean checker first with `lake build` in `engines/axioma`) |
   | Python | `python3 -m unittest discover -s research-ai/tests -t research-ai` |
   | Studio | `python3 -m unittest discover -s studio/tests` and `node --test studio/tests/test_app.cjs` |
   | Ledger, texts and figures | `python3 scripts/check_claims.py --strict-text` and `python3 scripts/test_generate_figures.py` |

4. If the change affects a published result, run `scripts/reproduce_paper.sh --skip-verify` and explain the differences. New values are published from an idle machine as described in [docs/REPRODUCIBILITY.md, section 7](docs/REPRODUCIBILITY.md#7-publish-a-new-set-of-results).
5. Open a pull request with one topic and use the template. The jobs of continuous integration are listed in [docs/ARCHITECTURE.md, section 10](docs/ARCHITECTURE.md#10-tests-and-continuous-integration).

## 3. Decision records

Write a short record in `docs/ADRS/` for a change that crosses component borders, for example new operation codes, a new weight format, a new Lean semantics, or a new kind of experiment. Use the next free number and the sections context, decision, alternatives and consequences. Do not rewrite an accepted record; add a dated section on what was built.
