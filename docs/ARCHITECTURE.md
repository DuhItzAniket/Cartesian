# Architecture

This document describes how the parts of Project Cartesian fit together: components, interfaces between the languages, file formats, build and test system, and what has to be trusted for each guarantee. The algorithms and their assumptions are in [METHODS.md](METHODS.md). Commands for rebuilding and checking everything are in [REPRODUCIBILITY.md](REPRODUCIBILITY.md). Design decisions are in [ADRS/](ADRS/).

## 1. Components

| Name | Language | Directory | Task |
|---|---|---|---|
| Abscissa | Rust | [`engines/abscissa`](../engines/abscissa) | Expressions, parsing, differentiation, equality saturation with certificates, instruction tapes, interval, affine and complex arithmetic, shader source, data export |
| Ordinate | Rust | [`engines/ordinate`](../engines/ordinate) | Plotting of implicit curves by subdivision, complex plots, fitting of curve parameters to dragged points, multiple-precision reference arithmetic for tests |
| Applicate | C++23 | [`engines/applicate`](../engines/applicate) | Tape interpreter, integrators for Hamiltonian and general systems, special and general solvers for partial differential equations, triangle meshes |
| Spissitude | C++23 | [`engines/spissitude`](../engines/spissitude) | Rotations and polytopes in four dimensions, regular polytopes in any dimension, special relativity, geodesics in curved spacetimes, Lyapunov exponents |
| Axioma | Lean 4.37.1 | [`engines/axioma`](../engines/axioma) | Proofs about rewrite rules, intervals, integrators and symmetries; the certificate checker `axioma-check`; the proof server and the proof audit of the inductive prover |
| Implicate | Python (PyTorch) | [`research-ai`](../research-ai) | Neural symbolic regression: synthetic data, model, training, evaluation, baselines; the prover for inductive theorems |
| Implicate runtime | C++23 | [`engines/implicate-rt`](../engines/implicate-rt) | Inference for trained Implicate models without Python |
| Implicate laws | C++23 | [`engines/implicate-laws`](../engines/implicate-laws) | Ranked list of laws for trajectories, fields, curves and measured pairs, from trained statistics and with proposals of a network; C interface, no threads, also compiled to WebAssembly |
| Driver | Rust | [`engines/cartesian-cli`](../engines/cartesian-cli) | Command-line program that links Rust and C++ and calls Lean; benchmarks |
| Studio | JavaScript, Python | [`studio`](../studio) | Browser page with six laboratories and a local server |
| Application | Rust, TypeScript, Svelte | [`app`](../app) | One page for browsers, computers and phones. Pictures in the plane and in space. Simplified and derived equations, runs of differential equations and laws from measured pairs are complete below the page, which does not show them yet |

The Rust workspace has no external crates. The C++ code has no external libraries. The Lean library does not use Mathlib. Python code uses the standard library, with NumPy and PyTorch where a table in [REPRODUCIBILITY.md](REPRODUCIBILITY.md) says so.

## 2. Data flow

```mermaid
flowchart TD
    E["Expression text"] --> AB["Abscissa (Rust)"]
    AB -->|"tape, C ABI, same process"| AP["Applicate (C++)"]
    AB -->|"tape, C ABI, same process"| SP["Spissitude (C++)"]
    AB -->|"tape, Rust call"| OR["Ordinate (Rust)"]
    AB -->|"certificate, text on stdin"| AX["axioma-check (Lean)"]
    AB -->|"JSON lines"| DS["Data sets"]
    PY["Python generators"] -->|"JSON lines"| DS
    DS --> TR["Training (PyTorch)"]
    TR -->|".ctsn file"| RT["Implicate runtime (C++)"]
    ST["Studio server (Python)"] -->|"child process"| CLI["cartesian-cli eval"]
    ST -->|"child process"| AX
    ST -->|"child process"| INF["implicate_infer"]
    INF --> RT
    PV["Inductive prover (Python)"] -->|"JSON lines on pipes"| LS["axioma-prover (Lean)"]
    PV -->|"complete proof scripts, files"| FC["Final check: lean, leanchecker, ProofAudit.lean"]
```

There are five kinds of boundary.

1. **Shared memory between Rust and C++.** A tape is passed as a view of two arrays (section 3). Nothing is copied or converted.
2. **Text to Lean.** Certificates go to the standard input of `axioma-check` (section 5). The prover sends one JSON object per line to its own Lean process, and proof files to the final check (section 8).
3. **Files between Python and C++.** Trained weights are stored in `.ctsn` files (section 6).
4. **HTTP between browser and server**, on the loopback interface only (section 7).
5. **Packed requests in the application.** The page sends one block of bytes to the bridge ([`app/bridge`](../app/bridge)), which answers with another, as WebAssembly in a worker or as a command of the native window. The number of the job chooses the engine: 1 to 8 plots and shapes, 9 laws, 10 and 11 simplification and derivative, 20 to 26 systems and runs. The layouts are in [`packed.rs`](../app/bridge/src/packed.rs) and [`packed_run.rs`](../app/bridge/src/packed_run.rs).

Two limits of this picture:

- The published Schwarzschild, Kerr and Hénon-Heiles results use right-hand sides written in C++. Spissitude can also take a metric or an implicit hypersurface as tapes; that path is tested (`engines/cartesian-cli/tests/spacetime_tapes.rs`), but it did not produce those results.
- The laboratories of the Studio page compute in JavaScript. They are previews and do not run the native engines.

## 3. The C ABI

The layout is defined twice, in [`ffi_abi.rs`](../engines/abscissa/src/ffi_abi.rs) and [`abi.hpp`](../engines/applicate/include/cartesian/abi.hpp). Both sides assert at compile time that an instruction has 16 bytes.

**`CartesianInstr`**, 16 bytes, alignment 4:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | `uint8_t` | `op` | Operation code, table below |
| 1 | `uint8_t` | `_pad0` | 0 |
| 2 | `uint16_t` | `dst` | Register written |
| 4 | `uint16_t` | `src_a` | First operand register |
| 6 | `uint16_t` | `src_b` | Second operand register |
| 8 | `uint32_t` | `imm_idx` | Index of the input or constant, for `LoadInput` and `LoadConst` |
| 12 | `uint32_t` | `_reserved` | 0 |

**`CartesianTapeView`**, 40 bytes on a 64-bit platform: `instrs` (pointer), `num_instrs` (`size_t`), `consts` (pointer to `double`), `num_consts` (`size_t`), `num_regs` (`uint32_t`), `output_reg` (`uint32_t`). The view owns nothing; the Rust `Tape` must outlive it.

| Code | Operation | Code | Operation | Code | Operation |
|---|---|---|---|---|---|
| 0 | LoadInput | 6 | Pow | 12 | Exp |
| 1 | LoadConst | 7 | Min | 13 | Ln |
| 2 | Add | 8 | Max | 14 | Sqrt |
| 3 | Sub | 9 | Neg | 15 | Abs |
| 4 | Mul | 10 | Sin | 16 | Square |
| 5 | Div | 11 | Cos | | |

`abi.hpp` declares the small set of functions that the driver and its tests call. [`applicate_capi.hpp`](../engines/applicate/include/cartesian/applicate_capi.hpp) adds integration with several degrees of freedom, ensembles, implicit integration, Lyapunov spectra and time-step validators. [`spissitude_capi.hpp`](../engines/spissitude/include/cartesian/spissitude_capi.hpp) computes Christoffel symbols from ten tapes, and [`polytope_capi.hpp`](../engines/spissitude/include/cartesian/polytope_capi.hpp) handles polytopes in any dimension. [`simulation_capi.hpp`](../engines/applicate/include/cartesian/simulation_capi.hpp) creates and runs simulations defined by tapes; it copies the tapes, so they may be released after the call ([SIMULATION.md](SIMULATION.md)). [`surface_capi.hpp`](../engines/applicate/include/cartesian/surface_capi.hpp) computes surfaces from a tape in steps, with a limit on memory, progress and facts about the mesh, and cuts them with planes. No function throws across the boundary. Functions with an integer result return a status; the evaluation functions return NaN for a malformed tape.

A tape that arrives in C++ is validated before use (`validate_tape` in [`tape_vm.hpp`](../engines/applicate/include/cartesian/tape_vm.hpp)): known operation codes, all indices in range, every register written before it is read. An accepted tape cannot make the interpreter access memory out of bounds, provided the pointers and lengths of the view are true.

## 4. Meaning of a tape

A tape is a list of instructions in static single assignment form: instruction *i* writes register *i*, and each register is written once. Equal subterms are computed once. Registers are not reused, so an expression with *n* distinct subterms needs *n* registers. The limit is 65,536; `Tape::try_compile` returns an error above it.

All evaluators follow the rules in `ffi_abi.rs`.

**Values**

- Every instruction propagates NaN. A tape is therefore undefined (NaN) wherever one of its subterms is.
- `Min` and `Max` return NaN if either operand is NaN, unlike C `fmin`. If the operands compare equal, the left one is selected.
- `Pow` returns NaN if either operand is NaN, unlike C `pow`. Otherwise it is C `pow`; `Pow(0, 0)` is 1.

**Derivatives** are computed in forward mode. With `chain(p, d) = p * d`, and 0 if `d` is exactly 0:

| Operation | Tangent |
|---|---|
| `Mul` | `chain(b, da) + chain(a, db)` |
| `Div` with value `v` | `(da - chain(v, db)) / b`; 0 if `da` and `db` are both 0; the denominator is not squared |
| `Sin`, `Cos`, `Exp`, `Square` | `chain(cos a, da)`, `chain(-sin a, da)`, `chain(v, da)`, `chain(2a, da)` |
| `Abs` | `da` if `a >= 0`, otherwise `-da` |
| `Ln`, `Sqrt` with value `v` | `da / a`, `da / (2v)`; 0 if `da` is 0; a zero operand counts as +0 |
| `Pow` with value `v` | `b pow(a, b-1) da` (omitted if `da` or `b` is 0) plus `v ln(a) db` (omitted if `db` is 0, or if `a` is 0 and `b` > 0) |
| `Min`, `Max` | tangent of the selected operand |

- The derivative is NaN wherever the value is NaN.
- A tangent of 0 where the function has no derivative is a subgradient. Example: `sqrt(x^2 + y^2)` reports 0 at the origin.

**Agreement of the two interpreters.** `engines/cartesian-cli/tests/parity.rs` compares values and derivatives of the Rust and C++ evaluators bit for bit on hand-worked cases and on 20,000 random expressions at 6 points each. The agreement assumes the same mathematical library and no fused multiply-add; the driver compiles the C++ code with `-ffp-contract=off`. It is a test result for these builds, not a statement about others.

**Exception.** Emitted shader source (WGSL) cannot follow the NaN rules, because the language does not guarantee NaN. Its value at undefined points is unspecified.

## 5. Certificates and `axioma-check`

A certificate lists single rule applications that lead from an original expression to a simplified one. It is plain text:

```
ORIG (add (mul (var x) (var y)) (mul (var x) (var z)))
OPT (mul (var x) (add (var y) (var z)))
STEPS 1
STEP distrib_l bwd - | (add (mul (var x) (var y)) (mul (var x) (var z))) | (mul (var x) (add (var y) (var z)))
```

A step holds the rule name, the direction (`fwd` or `bwd`), the position (`-` for the root, otherwise a word over `L` and `R`), and the whole expression before and after the step. The full grammar is in [`CertFormat.lean`](../engines/axioma/Axioma/CertFormat.lean):

- `(int N)` for integers with |N| at most 2^53; `(rat P Q)` for the exact value of any other finite double, in lowest terms. Each number has one spelling.
- Ring operations `neg`, `sq`, `add`, `sub`, `mul`, and `pow` with a literal exponent of at least 0.
- Heads without rules: `sin`, `cos`, `exp`, `ln`, `sqrt`, `abs`, `div`, `min`, `max`, and `rpow` for every other power.
- Variable names contain no white space, control character, `|`, parenthesis or U+FFFD.

The program checks that

1. the text has this form; only additional spaces inside an expression and empty lines at the end are tolerated;
2. the first step starts at `ORIG`, each step starts where the previous one ended, and the last ends at `OPT`;
3. each step changes only the named position, and the change is an instance of the named rule in the named direction.

It knows <!--claim chains.rules-->28<!--/claim--> rules (`axioma-check --rules`). The rule `const_fold` compares exact rational numbers, so a fold that rounds, such as 0.1 + 0.2, is refused.

| Mode | Input | Answer | Exit status |
|---|---|---|---|
| no argument | one certificate | `AXIOMA_VERIFIED (n formally checked rewrite steps)`, then the two expressions as `VERIFIED_ORIG` and `VERIFIED_OPT` | 0 verified, 1 rejected, 2 malformed |
| `--batch` | certificates, each followed by a line `END` | one numbered line per certificate, then a summary | 0 all verified, 1 some rejected, 2 some malformed |
| `--rules` | none | names of the rules | 0 |

What acceptance means is stated in [METHODS.md, section 2](METHODS.md#2-rewriting-with-certificates): equality in exact arithmetic wherever both expressions are defined. It says nothing about rounding.

The Rust side separates two levels of evidence. `verify_locally` replays the steps in Rust and yields `Assurance::LocalCheckOnly`. Only `AxiomaChecker::verify`, which runs the Lean program, yields `Assurance::LeanVerified`. The checker is searched beside the running program, then at the path in `CARTESIAN_AXIOMA_CHECK`, then in the source tree. The application never starts it. It replays the steps in Rust, compares both ends with `fingerprint`, which does not know the rules, and hands out the certificate as a file ([app/README.md](../app/README.md#simplify-and-derivative)).

## 6. The `.ctsn` weight format

Little-endian, version 1, written by [`export_native.py`](../research-ai/cartesian_ai/export_native.py).

| Part | Content |
|---|---|
| Header, 44 bytes | 8 bytes ASCII `CTSNv001`; 9 `uint32`: version (1), vocabulary size, model width, attention heads, encoder layers, decoder layers, feed-forward width, largest sequence length, number of tensors |
| Each tensor | `uint32` name length, UTF-8 name, `uint32` number of axes, one `uint32` per axis, `uint32` type (0 = float32), `uint64` number of bytes, values |

The loader requires exactly the set of tensors and the shapes that the header implies and refuses missing, additional, duplicate and trailing data. A non-finite weight that affects a result makes decoding fail with an error. The number of image-encoder layers is not stored; it is `max(2, encoder_layers / 2)` on both sides. On POSIX systems the file is mapped into memory and used in place. A mapped file may be replaced by renaming but must not be edited or truncated while in use. The payloads are not aligned. The token embedding also serves as the output matrix and is stored twice, as `tok_emb.weight` and `lm_head.weight`.

There is no safetensors reader and no half-precision mode.

## 7. Studio

[`studio/index.html`](../studio/index.html) has six laboratories (implicit plots, parameter fitting, pendulum, black hole and chaos, complex functions, four-dimensional polytopes) and an Engines panel. The page works without a server. With `python3 studio/server.py`, some panels also call the endpoints below.

| Endpoint | Input | Computed by |
|---|---|---|
| `GET /api/health` | none | Python: which programs exist, whether `cartesian-cli eval` passes three probes |
| `POST /api/verify-rewrite` | `certificate` | Lean program `axioma-check` |
| `POST /api/eval-expr` | `expression` or `prefix_tokens`, optional `x` and `interval` | `cartesian-cli eval` (Rust) if present and the probes pass, otherwise the interval code in `studio/expr_engine.py` |
| `POST /api/infer-sketch` | `points`, optional `raster_u8_b64` | With `--ctsn MODEL`: the C++ program `implicate_infer`; options `--search structure` (default) or `token`, and `--model-task DATA_REG` (default) or `SKETCH_2D` for v0 and v1. Without a model: a least-squares fit of three fixed templates in Python, no neural network |

- Each answer of a POST endpoint names its engine in the field `engine`.
- `infer-sketch` returns `fit` only if R² on the sketch is at least 0.98, otherwise `no_fit`.
- With a model, `infer-sketch` returns all sequences of the search in `hypotheses`, each with log-probability, R² and RMSE on the sketch. The answer is the one with the largest R², the more probable one on a tie, and `hypothesis` is its position. Constants are not refitted. The token beam returns one sequence. The output of `implicate_infer` is described at the top of `studio/native/implicate_infer.cpp`.
- Decoding of sketches was tested with untrained weights only.
- The server binds to a loopback address, checks `Host`, `Origin` and `Sec-Fetch-Site`, accepts JSON bodies up to 1 MiB, runs at most four jobs at a time and limits their duration. It has no authentication and is not meant for a network. See [SECURITY.md](../SECURITY.md).

## 8. Inductive prover

The prover (`research-ai/cartesian_ai/prover/`) searches in Python and lets Lean decide. The method is described in [METHODS.md, section 17](METHODS.md#17-inductive-prover-phase-7).

| Part | File | Role | Trusted |
|---|---|---|---|
| Terms, actions, search | `terms.py`, `engine.py`, `search.py` | works on a first-order copy of the goal and proposes complete proofs | no |
| Guidance | `policy.py`, `encode.py`, `net.py` | simple policies, linear model, network | no |
| Proof script | `render.py` | writes theories and proofs as Lean text | no |
| Proof server `axioma-prover` | `engines/axioma/Prover/Server.lean`, `engines/axioma/ProverMain.lean`; client `lean_server.py` | checks scripts during a run without starting Lean each time; also runs Lean's own automation for comparison | no |
| Final check | `prover_check.py` | text filter, compilation with stock Lean against the registered statements, kernel replay with `leanchecker`, a sample with `lake check --paranoid` | yes |
| Audit of the compiled proofs | `engines/axioma/ProofAudit.lean` | exact statement, axioms, no foreign declaration; reads the modules as data | yes |
| Protocol and test theorems | `benchmarks/prover_v1/` | registered before training; hashes are compared before every test | the statements are |

The server answers one JSON object per line with one line. Its commands are `hello` (the text that every theory may use), `load` and `drop` (a theory), `check` (a script against a statement), `auto` (one method of Lean's automation with a time limit) and `quit`. It keeps at most 16 theories in memory. A client that gets no answer in time kills the process and starts another one; such a script counts as neither accepted nor refused.

`python3 -m cartesian_ai.prover.pipeline` runs the experiment in nine stages: build, calibrate, data, train, tune, freeze, test, check, report. It stops after `data` until a newly written protocol is committed.

`axioma-prover` is not a default target of `lake build`; `lake build Prover axioma-prover` builds it. Nothing in `Axioma` or `Main` imports it.

## 9. Build system

| Part | Tool | Command | Output |
|---|---|---|---|
| C++ | CMake 3.22 or later, compiler with C++23 | `cmake -S . -B build && cmake --build build` | `build/engines/...`, `build/studio/native/implicate_infer` |
| Rust | Cargo, edition 2024 | `cargo build --release --workspace --locked` | `target/release` |
| Lean | elan; version pinned in `engines/axioma/lean-toolchain` | `lake build` in `engines/axioma`; `lake build Prover axioma-prover` for the prover | `axioma-check` and `axioma-prover` in `engines/axioma/.lake/build/bin` |
| Python | none | | |

- `engines/cartesian-cli/build.rs` compiles the C interfaces of Applicate and Spissitude with `CXX` (default `g++`) and links them into the driver. CMake is not needed for this.
- `app/shapes/build.rs` does the same for the application, with the compiler of each system or, for WebAssembly, with Emscripten ([ADR-010](ADRS/ADR-010-cpp-engines-in-the-application.md)).
- CMake options: `CARTESIAN_BUILD_TESTS` (on by default), `CARTESIAN_WERROR`, `CARTESIAN_SANITIZE` (for example `address,undefined`), and `CARTESIAN_IMPLICATE_SANITIZE` for the runtime alone.
- `scripts/package_workstation.sh` builds an archive with the programs, the page and the server for Linux. It needs Python 3.10 or later and a C library at least as new as that of the build machine. `scripts/smoke_test_bundle.sh` runs the archive with the source tree hidden.

## 10. Tests and continuous integration

| What | Where | Command |
|---|---|---|
| C++ suites (16 programs) | `engines/*/src/test_*.cpp` | `ctest --test-dir build` |
| Rust unit and integration tests | `engines/*/src`, `engines/ordinate/tests`, `engines/cartesian-cli/tests` | `cargo test --workspace` |
| Lean: sources, build, kernel replay, axioms, checker | `engines/axioma`, `engines/axioma/tests` | `scripts/verify_lean.sh` |
| Prover: engine, rendering, server, final check, attempts to cheat, benchmark, leakage audit | `research-ai/tests/test_prover_*.py` | the Python command below; tests that need Lean are skipped without it; with `CARTESIAN_REQUIRE_LEAN=1` they fail instead |
| Python | `research-ai/tests` | `python3 -m unittest discover -s research-ai/tests -t research-ai` |
| Studio | `studio/tests` | `python3 -m unittest discover -s studio/tests`; `node --test studio/tests/test_app.cjs`; `node studio/tests/test_ui.cjs` (needs Playwright) |
| Programs that compare result files, check the ledger and the export, and draw the figures | `scripts/test_*.py` | `python3 scripts/test_check_claims.py`, likewise for `test_compare_results.py`, `test_check_export.py`, `test_reproduce_paper.py` and `test_generate_figures.py` |

**Scope of `scripts/verify_lean.sh`.** Five stages, all of which must pass:

| Stage | What it covers |
|---|---|
| sources | no `sorry`, `admit`, `native_decide` or axiom declaration in any of the 21 Lean files, including the proof server and both audit programs; every module of `Axioma` and `Prover` is imported by its root |
| build | `Axioma`, `axioma-check`, `Prover` and `axioma-prover` build without warnings, and `ProofAudit.lean` compiles |
| kernel | `leanchecker` replays the 19 compiled modules, those of the proof server included |
| axioms | `AxiomAudit.lean` examines every constant of `Axioma` and `Main`: 222 theorems, of which 23 use no axiom and none uses one beyond the three standard axioms. The proof server has no theorems and is left out |
| checker | acceptance tests of `axioma-check` |

The script does not check the proofs that the inductive prover finds. That is done by `prover_check.py` in each run.

[`ci.yml`](../.github/workflows/ci.yml) defines nine jobs; one of them runs twice, with different sanitizers, so GitHub shows ten. It runs on pushes and pull requests to `main` and on request.

| Job | Content |
|---|---|
| `cpp23-physics` | C++ build with warnings as errors, all C++ suites, loading of a `.ctsn` file written by Python |
| `cpp23-sanitizers` | All C++ suites with the address and undefined-behaviour sanitizers; the runtime and surface suites with the thread sanitizer |
| `lean4-axioma` | `scripts/verify_lean.sh` and its self-test, which injects defects and requires that they are found; the proof server; all prover tests with Lean, including proofs that try to cheat |
| `rust-polyglot` | Rust tests with C++ and Lean, the driver, validation of shader source with naga |
| `python-implicate` | Python tests with the standard library only; constant refinement compared with the published files; ledger, figures, and quoted numbers and withdrawn statements in all texts |
| `python-torch` | Python tests with PyTorch on the CPU; the whole prover pipeline with a tiny network and corpus of its own (`--profile ci`), which makes no claim and must pass G0 and G1 |
| `studio-and-bundle` | Archive built and run with the source tree hidden; Studio tests including a browser |
| `reproduce-paper` | Benchmarks run again and compared with the published result files |
| `reproduce-models` | The same with the programs that need PyTorch; only on request |

No job repeats the registered prover experiment.

## 11. What has to be trusted

A guarantee holds only if everything in its row is correct.

| Statement | Established by | Must be trusted |
|---|---|---|
| Theorems in `engines/axioma` | Lean kernel; every module replayed by `leanchecker`; axioms audited | Lean kernel, the three standard axioms `propext`, `Classical.choice`, `Quot.sound`, and that the definitions say what the text claims |
| An accepted certificate relates equal expressions (exact arithmetic) | Theorem `checkCertificate_sound` | The row above; Lean compiler and runtime; input and output code in `engines/axioma/Main.lean`; that the correct `axioma-check` program is run; that the Rust printer writes the intended expression |
| A tile marked positive or negative by the plotter contains no zero | Outward-rounded interval arithmetic in Rust; tests against multiple-precision arithmetic | The Rust code and compiler; IEEE 754 rounding of `+ - * /` and `sqrt`; library errors of at most 2 units in the last place for `sin`, `cos`, `exp`, `ln`, and with affine refinement also `asin` and `acos` (sampled, not proved). The Lean interval theorems describe a model of this method, not this code |
| Conservation and stability statements for integrators | Lean theorems for exact arithmetic; numerical tests for the C++ code | The theorems do not cover rounding, and the correspondence between model and code was checked by reading |
| Accuracy of the solvers | Comparison with analytic or manufactured solutions | The compared cases are representative of the use |
| Decoded expressions are syntactically valid | Grammar mask in the decoder | The mask code; holds for untrained models too and says nothing about correctness |
| Results of the neural models | Evaluation on withheld records. For the released models these are validation records of a random split whose target does not occur in training; the scores published earlier mostly describe training records | The synthetic generators, the split code and the reported commit |
| A theorem counted as proved by the inductive prover | Lean kernel on a complete proof script; statement compared with the registered one | Lean kernel and compiler, `leanchecker`, `prover_check.py`, `ProofAudit.lean`, and that the registered statements mean what is claimed. The Python search, the network and the proof server are not trusted |

Generated by untrusted search and then checked: rewrite certificates and proofs of the inductive prover. Everything else is ordinary tested code.
