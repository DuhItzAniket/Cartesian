# Security and soundness policy

## Supported versions

Project Cartesian is a research project before version 1.0. Corrections are made on `main` and appear in the next alpha release. Earlier releases are not maintained; the archive of version 0.7.0 contains faults that have been corrected since.

## Scope

Two kinds of faults are treated as serious.

**Soundness**

- `axioma-check` accepts a certificate whose two expressions are not equal in the sense of [docs/METHODS.md, section 2.4](docs/METHODS.md#24-statement).
- The plotter labels a tile as free of zeros that contains one, or an interval does not contain a value it must contain, although the stated assumptions hold.
- A `sorry`, an additional axiom, or a replaced implementation passes `scripts/verify_lean.sh`.
- The final check of the inductive prover accepts a proof of a wrong or changed statement.
- The evaluation scores records that were used in training, or a check of published numbers passes although a number is wrong.

**Memory and access**

- A tape, a `.ctsn` file, a certificate or an expression leads to memory access out of bounds, undefined behaviour, or unbounded use of time or memory.
- The Studio server accepts requests from another host or another web page, or serves files other than the three of its page (`index.html`, `app.js`, `styles.css`).
- A checkpoint (`.pt`) executes code when a program of this repository reads it.
- Credentials in the repository, in notebooks or in published files.

What has to be trusted for each guarantee is listed in [docs/ARCHITECTURE.md, section 11](docs/ARCHITECTURE.md#11-what-has-to-be-trusted).

## Known limits

- **Tape views** passed from Rust or C to C++ contain raw pointers. The contents are validated, but the pointers and lengths must be true.
- **`.ctsn` files** are checked completely when loaded. A mapped file must not be changed or truncated while in use. The checks were tested with altered files under the address and undefined-behaviour sanitizers. Load files only from sources you trust all the same.
- **PyTorch checkpoints** (`.pt`) are pickle files, which can hold any program. `train.py`, `evaluate.py`, `reranking.py`, `export_native.py`, `eval_neural_plus_lm.py` and the trainer of the prover read them only through `research-ai/cartesian_ai/checkpoint_io.py`. It uses `torch.load(..., weights_only=True)`, which accepts tensors and plain data and refuses everything else, and it allows in addition the types of a NumPy array. This was tested with a prepared file for each of these programs. The protection is that of PyTorch. Versions before 2.6 are refused, because a prepared file could run code there all the same (CVE-2025-32434). Keep PyTorch up to date, and load files from strangers in a separate environment all the same. Never use `weights_only=False` on a file that is not your own.
- **Studio server.** It has no authentication and is made for one user on the local machine. It binds to a loopback address, checks `Host`, `Origin` and `Sec-Fetch-Site`, and limits request size, number of jobs and computing time. The number of open connections is not limited. Do not make it reachable from a network.
- **Lean code.** Compiling a Lean file can execute code. The final check of the prover therefore refuses, before Lean sees it, every script that contains anything but the words of its own renderer, and compares its trusted files again after compiling. The proof server has no such filter. Neither is a sandbox, so do not feed them scripts from strangers.

## Reporting

Please do not describe an exploitable memory or access fault in a public issue.

1. Use private vulnerability reporting in the **Security** tab of the repository. If it is not available, open an issue that only asks for a private contact.
2. Soundness faults without a security risk can be reported in a public issue.
3. Include the affected file, a minimal input, and the expected and observed behaviour.

Reports are acknowledged within 72 hours and reproduced within 7 days. A confirmed fault is corrected together with a test that fails without the correction.
