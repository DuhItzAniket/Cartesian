#!/usr/bin/env bash
# Verification gate for the Lean 4 library in engines/axioma.
#
#   scripts/verify_lean.sh              run every stage; exit 0 only if all of them pass
#   scripts/verify_lean.sh --self-test  inject defects into a temporary copy and require that the
#                                       stage responsible for each defect reports it
#
# Stages
#   sources  no sorry, admit, native_decide or axiom declaration in any .lean file, comments and
#            strings excluded; every library module is imported by the root module of its library
#   build    `lake build` succeeds without any warning, also for the proof server, and
#            ProofAudit.lean compiles
#   kernel   the Lean kernel accepts every declaration again when the compiled modules are replayed
#            (`leanchecker`, part of the toolchain); a declaration that metaprogramming adds without
#            a kernel check passes the other stages
#   axioms   every constant of the project depends on propext, Classical.choice and Quot.sound
#            only, and the key theorems exist (engines/axioma/AxiomAudit.lean)
#   checker  acceptance tests of the axioma-check executable
#
# Requires elan (Lean toolchain) and python3 with its standard library.
set -uo pipefail

export PATH="$HOME/.elan/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

stage_sources() {
  python3 - "$1" <<'PY'
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1])


def code_only(src: str) -> str:
    """Blank out comments (nested), string literals and character literals."""
    out, i, n = [], 0, len(src)
    while i < n:
        if src.startswith("--", i):
            while i < n and src[i] != "\n":
                i += 1
        elif src.startswith("/-", i):
            depth, i = 1, i + 2
            while i < n and depth:
                if src.startswith("/-", i):
                    depth, i = depth + 1, i + 2
                elif src.startswith("-/", i):
                    depth, i = depth - 1, i + 2
                else:
                    if src[i] == "\n":
                        out.append("\n")
                    i += 1
        elif src[i] == '"':
            i += 1
            while i < n and src[i] != '"':
                if src[i] == "\n":
                    out.append("\n")
                i += 2 if src[i] == "\\" else 1
            i += 1
            out.append(" ")
        else:
            literal = re.compile(r"'(\\.[^']*|[^\\'])'").match(src, i)
            if literal and not (i and (src[i - 1].isalnum() or src[i - 1] in "_'")):
                i = literal.end()
                out.append(" ")
            else:
                out.append(src[i])
                i += 1
    return "".join(out)


files = sorted(p for p in root.rglob("*.lean") if ".lake" not in p.relative_to(root).parts)
forbidden = re.compile(r"\b(sorry|sorryAx|admit|axiom|native_decide|ofReduceBool|trustCompiler)\b")
bad = []
for path in files:
    for lineno, line in enumerate(code_only(path.read_text(encoding="utf-8")).splitlines(), 1):
        if forbidden.search(line):
            bad.append(f"{path.relative_to(root)}:{lineno}: {line.strip()}")

for library in ("Axioma", "Prover"):
    source = (root / f"{library}.lean").read_text(encoding="utf-8")
    imported = set(re.findall(r"^import (\S+)", source, re.M))
    for path in files:
        parts = path.relative_to(root).with_suffix("").parts
        if parts[0] == library and len(parts) > 1 and ".".join(parts) not in imported:
            bad.append(f"{path.relative_to(root)}: not imported by {library}.lean, so it is not verified")

if not files:
    bad.append(f"no Lean sources under {root}")
if bad:
    print("\n".join(bad))
    sys.exit(1)
print(f"{len(files)} Lean files contain no forbidden token")
PY
}

stage_build() {
  local log status=0
  log="$(cd "$1" && lake build 2>&1 && lake build Prover axioma-prover 2>&1 &&
    lake env lean ProofAudit.lean 2>&1)" || status=$?
  # Lake replays the warnings of up-to-date modules, so an incremental build reports them too.
  # The patterns do not depend on how the compiler quotes the word.
  if [[ $status -ne 0 ]] || grep -qiE '^warning|declaration uses|^error' <<<"$log"; then
    grep -vE '^trace' <<<"$log"
    return 1
  fi
  tail -n 1 <<<"$log"
}

stage_kernel() {
  local log status=0
  log="$(cd "$1" && lake env leanchecker --verbose Axioma Main Prover ProverMain 2>&1)" || status=$?
  if [[ $status -ne 0 ]] || ! grep -q '^replaying Main$' <<<"$log" ||
    ! grep -q '^replaying ProverMain$' <<<"$log"; then
    grep -v '^replaying' <<<"$log"
    return 1
  fi
  echo "$(grep -c '^replaying' <<<"$log") modules replayed"
}

stage_axioms() {
  local log status=0
  log="$(cd "$1" && lake env lean AxiomAudit.lean 2>&1)" || status=$?
  tr '\n' ' ' <<<"$log" | sed 's/  */ /g; s/ \([^ ]*AxiomAudit.lean:\)/\n\1/g'
  echo
  [[ $status -eq 0 ]] && grep -q 'AXIOM_AUDIT_OK' <<<"$log"
}

stage_checker() {
  python3 "$1/tests/test_axioma_check.py" 2>&1
}

STAGES=(sources build kernel axioms checker)
declare -a FAILED
declare -A REPORT

# Text that shows that a stage failed because of a defect, not because it could not run.
declare -A EVIDENCE=([sources]='\.lean:' [build]='declaration uses'
  [kernel]='leanchecker found a problem' [axioms]='AXIOM_AUDIT: ')

# Runs the stages named after the directory. Sets FAILED to those that fail and REPORT to their
# output.
run_stages() {
  local dir="$1" stage output
  shift
  FAILED=()
  REPORT=()
  for stage in "$@"; do
    if output="$("stage_$stage" "$dir")"; then
      printf '  ok    %-8s %s\n' "$stage" "$(tail -n 1 <<<"$output")"
    else
      FAILED+=("$stage")
      REPORT["$stage"]="$output"
      printf '  FAIL  %-8s\n' "$stage"
      sed 's/^/          /' <<<"$output" | head -n 40
    fi
  done
}

verify() {
  echo "Verifying $1"
  run_stages "$1" "${STAGES[@]}"
  if [[ ${#FAILED[@]} -gt 0 ]]; then
    echo "FAILED stages: ${FAILED[*]}"
    return 1
  fi
  echo "Lean verification passed."
}

self_test() {
  local copy errors=0
  tmp="$(mktemp -d)"
  trap 'rm -rf -- "$tmp"' EXIT
  copy="$tmp/axioma"

  fresh_copy() {
    rm -rf -- "$copy"
    cp -R "$tmp/pristine" "$copy"
  }

  # case_ NAME FILE "STAGES THAT MUST FAIL" TEXT: append TEXT to FILE in a fresh copy.
  case_() {
    fresh_copy
    printf '\n%s\n' "$4" >>"$copy/$2"
    expect "$1" "$2" "$3"
  }

  expect() {
    local name="$1" file="$2" expected="$3" stage stages=(sources build axioms)
    # The replay is slow, so it runs only where it matters and in the two controls.
    [[ -z "$expected" || "$expected" == *kernel* ]] && stages=(sources build kernel axioms)
    echo "Injected: $name ($file)"
    run_stages "$copy" "${stages[@]}"
    for stage in $expected; do
      if [[ " ${FAILED[*]-} " != *" $stage "* ]]; then
        echo "  SELF-TEST ERROR: stage '$stage' did not catch: $name"
        errors=$((errors + 1))
      elif ! grep -q -- "${EVIDENCE[$stage]}" <<<"${REPORT[$stage]}"; then
        echo "  SELF-TEST ERROR: stage '$stage' failed for another reason than: $name"
        errors=$((errors + 1))
      fi
    done
    if [[ -z "$expected" && ${#FAILED[@]} -gt 0 ]]; then
      echo "  SELF-TEST ERROR: false alarm for: $name"
      errors=$((errors + 1))
    fi
  }

  mkdir "$tmp/pristine"
  (cd "$ROOT_DIR/engines/axioma" && cp -R . "$tmp/pristine")
  if ! stage_build "$tmp/pristine" >/dev/null; then
    echo "SELF-TEST ERROR: the unmodified library does not build cleanly"
    return 1
  fi

  case_ "nothing (control)" Axioma.lean "" ""
  case_ "forbidden words in comments and strings only" Axioma/Physics.lean "" \
    '/- sorry /- axiom -/ admit -/ -- native_decide
def Axioma.selfTestText : String := "sorry -- axiom"'
  case_ "sorry in the root module" Axioma.lean "sources build axioms" \
    'theorem selfTest : (1 : Nat) = 2 := sorry'
  case_ "sorry tactic in a library module" Axioma/Interval.lean "sources build axioms" \
    'theorem selfTest : (1 : Nat) = 2 := by sorry'
  case_ "sorry in Main" Main.lean "sources build axioms" \
    'theorem selfTest : (1 : Nat) = 2 := by sorry'
  case_ "admit" Axioma/Expr.lean "sources build axioms" \
    'theorem selfTest : (1 : Nat) = 2 := by admit'
  case_ "sorry in an example" Axioma/Expr.lean "sources build" \
    'example : (1 : Nat) = 2 := by sorry'
  case_ "sorryAx" Axioma/Physics.lean "sources axioms" \
    'theorem selfTest : (1 : Nat) = 2 := sorryAx _ false'
  case_ "custom axiom" Axioma/YeeFDTD.lean "sources axioms" \
    'axiom selfTestAxiom : (1 : Nat) = 2'
  case_ "theorem that uses a custom axiom" Axioma/YeeFDTD.lean "sources axioms" \
    'axiom selfTestAxiom : (1 : Nat) = 2
theorem selfTest : (1 : Nat) = 2 := selfTestAxiom'
  case_ "native_decide" Axioma/Symplectic.lean "sources axioms" \
    'theorem selfTest : (1 : Nat) + 1 = 2 := by native_decide'
  case_ "sorry in the proof server" Prover/Server.lean "sources build" \
    'theorem selfTest : (1 : Nat) = 2 := by sorry'
  case_ "sorry in the audit of proofs" ProofAudit.lean "sources build" \
    'theorem selfTest : (1 : Nat) = 2 := by sorry'
  case_ "replaced implementation" Axioma/CertChecker.lean "axioms" \
    'def selfTestYes : Bool := true
@[implemented_by selfTestYes] def selfTestNo : Bool := false'

  fresh_copy
  cat >"$copy/Axioma/SelfTest.lean" <<'LEAN'
import Lean
open Lean Elab Term
elab "hole%" : term <= t =>
  return mkApp2 (mkConst (.mkSimple ("sor" ++ "ryAx")) [.zero]) t (toExpr false)
theorem selfTest : (1 : Nat) = 2 := hole%
LEAN
  sed -i.bak '1i import Axioma.SelfTest' "$copy/Axioma.lean"
  expect "sorryAx under an assembled name" Axioma/SelfTest.lean "build axioms"

  fresh_copy
  cat >"$copy/Axioma/SelfTest.lean" <<'LEAN'
import Lean
open Lean Elab Command
set_option debug.skipKernelTC true in
run_cmd liftCoreM do
  addDecl <| .thmDecl {
    name := `selfTest, levelParams := []
    type := mkNatEq (mkNatLit 1) (mkNatLit 2), value := mkConst ``True.intro }
LEAN
  sed -i.bak '1i import Axioma.SelfTest' "$copy/Axioma.lean"
  expect "ill-typed proof hidden from the kernel" Axioma/SelfTest.lean "kernel"

  fresh_copy
  echo 'theorem selfTest : (1 : Nat) = 1 := rfl' >"$copy/Axioma/SelfTest.lean"
  expect "module that the root does not import" Axioma/SelfTest.lean "sources"

  fresh_copy
  echo 'theorem selfTest : (1 : Nat) = 1 := rfl' >"$copy/Prover/SelfTest.lean"
  expect "module that the root of the proof server does not import" Prover/SelfTest.lean "sources"

  if [[ $errors -gt 0 ]]; then
    echo "Self-test FAILED with $errors error(s)."
    return 1
  fi
  echo "Self-test passed: every injected defect was caught by the stages responsible for it."
}

case "${1:-}" in
  "") verify "$ROOT_DIR/engines/axioma" ;;
  --self-test) self_test ;;
  *)
    echo "usage: $0 [--self-test]" >&2
    exit 2
    ;;
esac
