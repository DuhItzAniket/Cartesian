# ADR-006: Claims ledger and provenance of published results

- **Status:** Accepted and implemented. The published result files are replaced by the first recorded run before the release.
- **Date:** 2026-12-27
- **Axes:** all
- **Key files:** `benchmarks/claims.json`, `scripts/check_claims.py`, `scripts/compare_results.py`, `scripts/provenance.py`, `scripts/reproduce_paper.sh`

---

## 1. Context

Up to version 0.7.0, numbers were copied by hand from result files into the README, the roadmap, the changelog and the paper. A review found:

- numbers that no program in the repository produces;
- numbers that a later version of the code no longer produces, without anyone noticing;
- factors formed from times measured in different sessions with different programs;
- true numbers with a wrong description, such as an evaluation called held-out that scored training records;
- times without a record of the machine;
- a reproduction script that succeeded although nothing was compared.

A correct number with a wrong statement is as harmful as a wrong number. Checking files alone is therefore not enough.

## 2. Decision

1. **One entry per publishable quantity** in `benchmarks/claims.json`: identifier, statement, file and path, value, generating command, needs, and the caveat that belongs to it.
2. **Numbers in the text carry an invisible marker** with the identifier. A script checks that the quoted number is the ledger value, rounded to the digits shown.
3. **Every result file is regenerated and compared** by `scripts/reproduce_paper.sh`. Published values that cannot be regenerated are listed with the reason.
4. **Results, ledger and figures are replaced together** by the same script, only from a committed state and on an idle machine, and a provenance file with hashes records how they were made.
5. **Withdrawn statements are search patterns** in the ledger, so they cannot return unnoticed. `scripts/verify_all.sh` and continuous integration search all maintained texts for them.

## 3. Alternatives considered

1. **Generate the documents from the results.** Consistent by construction, but the text around a number has to change with its value, and templates are hard to read and review.
2. **A workflow or experiment-tracking system.** More features, but an external dependency for a check that needs a few hundred lines of standard Python.
3. **Compare only in continuous integration, without a ledger.** Finds changed files, but not a wrong quotation or a missing caveat.

## 4. Consequences

- Each published quantity can be traced to a command.
- Changing a program that affects a published value requires a new run and changes to the text. The job `reproduce-paper` fails until this is done. This is intended.
- A new result file needs an entry in `scripts/compare_results.py` and at least one claim.
- The ledger cannot judge whether a sentence is true. The caveats help the author, and the review of the text remains necessary.
- Times are published for one recorded machine only and are not compared.
- Values printed by test programs without a result file are not in the ledger. They are quoted with the name of the program.
- Results of the GPU runs of 2026-12-25 stay in the repository, marked as not reproducible here.
