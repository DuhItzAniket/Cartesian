//! Tests that cross a language boundary: the Lean checker and the Python dataset reader.

use std::path::{Path, PathBuf};
use std::process::{Command, Output};

use abscissa::{AxiomaChecker, CostModel, RuleId, parse_expr, simplify_certified};

const CLI: &str = env!("CARGO_BIN_EXE_cartesian-cli");

fn scratch(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("cartesian_{}_{}", name, std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

fn text(out: &Output) -> String {
    format!("{}{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr))
}

/// The compiled Lean checker. Its absence fails the test on CI, where it is built beforehand, and
/// skips it elsewhere.
fn lean_checker() -> Option<AxiomaChecker> {
    match AxiomaChecker::locate() {
        Ok(c) => Some(c),
        Err(e) => {
            assert!(std::env::var_os("CI").is_none(), "{}", e);
            eprintln!("skipped: {}", e);
            None
        }
    }
}

/// Whether the Lean sources of this tree define the strict format with `rat` and `rpow`. The
/// decision is taken from the sources, so an outdated executable fails instead of being excused.
fn strict_format_expected() -> bool {
    let sources = Path::new(env!("CARGO_MANIFEST_DIR")).join("../axioma/Axioma/Expr.lean");
    std::env::var_os(AxiomaChecker::ENV_VAR).is_some_and(|p| AxiomaChecker::at(p).rules().is_ok())
        || std::fs::read_to_string(sources).is_ok_and(|s| s.contains("rpow"))
}

#[test]
fn lean_accepts_valid_certificates_and_refuses_mutants() {
    if lean_checker().is_none() {
        return;
    }
    let mut args = vec!["fuzz-certificates", "--count", "600", "--jobs", "2"];
    if !strict_format_expected() {
        args.extend([
            "--one-process-each",
            "--integer-polynomials-only",
            "--no-structural-mutations",
        ]);
        args[2] = "150";
    }
    let out = Command::new(CLI).args(&args).output().unwrap();
    assert!(out.status.success(), "{}", text(&out));
    assert!(text(&out).contains("\"rules_used\": 28"), "{}", text(&out));
}

#[test]
fn lean_verifies_expressions_outside_the_polynomial_fragment() {
    let Some(checker) = lean_checker() else { return };
    if !strict_format_expected() {
        return;
    }
    assert_eq!(checker.rules().unwrap(), RuleId::ALL.map(|r| r.lean_name()));
    for src in [
        "sin(x) + 0",
        "0.5 * x + 0.5 * y",
        "0.75 * x + 0.5 * x - 0.25 * x",
        "x * 1e-13 + 0",
        "5e-324 * x + 5e-324 * y",
        "9007199254740994 * (x + 0) + 9007199254740992",
        "sqrt(x) * 0 + y",
        "x^(1 + 1) - x^(3 - 1)",
        "min(x + 0, y) * 1",
        "exp(x * 1 - 0) / (y - y + 1.7976931348623157e308)",
    ] {
        let cert = simplify_certified(&parse_expr(src).unwrap(), CostModel::AstSize, 256);
        assert!(!cert.steps.is_empty(), "{}", src);
        let checked = checker.verify(&cert).unwrap_or_else(|e| panic!("{}: {}", src, e));
        assert!(checked.is_lean_verified());
    }
    let mut wrong = simplify_certified(&parse_expr("x + 0").unwrap(), CostModel::AstSize, 64);
    wrong.optimized = parse_expr("y").unwrap();
    assert!(checker.verify(&wrong).is_err());
}

/// The packaged program must find the checker beside itself, then through the environment. The
/// stand-in checkers accept or refuse everything, which also shows that the fuzz command reports
/// both kinds of failure.
#[cfg(unix)]
#[test]
fn checker_is_found_beside_the_executable_then_in_the_environment() {
    let dir = scratch("bundle");
    // Files to be executed are written by child processes: a descriptor open for writing here could
    // leak into a concurrently forked child of another test and make `exec` fail with ETXTBSY.
    let stub = |path: &Path, body: &str| {
        let written = Command::new("sh")
            .args(["-c", "printf '#!/bin/sh\\ncat >/dev/null\\n%s\\n' \"$1\" > \"$0\" && chmod +x \"$0\""])
            .arg(path)
            .arg(body)
            .status();
        assert!(written.unwrap().success());
    };
    let cli = dir.join("cartesian-cli");
    assert!(Command::new("cp").arg(CLI).arg(&cli).status().unwrap().success());
    let elsewhere = dir.join("elsewhere");
    stub(&elsewhere, "echo 'AXIOMA_REJECTED: stub' >&2; exit 1");
    let beside = dir.join("axioma-check");
    stub(&beside, "echo AXIOMA_VERIFIED");
    let run = || {
        Command::new(&cli)
            .args(["fuzz-certificates", "--count", "4", "--jobs", "1", "--one-process-each"])
            .env(AxiomaChecker::ENV_VAR, &elsewhere)
            .output()
            .unwrap()
    };
    let out = run();
    assert_eq!(out.status.code(), Some(1));
    assert!(text(&out).contains(&format!("\"checker\": {:?}", beside)), "{}", text(&out));
    assert!(text(&out).contains("\"mutated_accepted\": 4"), "{}", text(&out));
    std::fs::remove_file(&beside).unwrap();
    let out = run();
    assert_eq!(out.status.code(), Some(1));
    assert!(text(&out).contains(&format!("\"checker\": {:?}", elsewhere)), "{}", text(&out));
    assert!(text(&out).contains("\"valid_accepted\": 0"), "{}", text(&out));
    // A checker that crashes is an error, not a refusal.
    stub(&beside, "exit 139");
    assert_eq!(run().status.code(), Some(2));
    std::fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn python_reads_exported_shards_and_confirms_the_targets() {
    if Command::new("python3").arg("--version").output().is_err() {
        assert!(std::env::var_os("CI").is_none(), "python3 is required on CI");
        eprintln!("skipped: python3 not found");
        return;
    }
    let dir = scratch("shards");
    let export = |out: &Path, threads: &str| {
        let run = Command::new(CLI)
            .args(["export-dataset", "--num-samples", "150", "--shards", "2", "--threads", threads])
            .arg("--out-dir")
            .arg(out)
            .output()
            .unwrap();
        assert!(run.status.success(), "{}", text(&run));
    };
    let (one, two) = (dir.join("one"), dir.join("two"));
    export(&one, "1");
    export(&two, "2");
    for name in ["manifest.json", "shard_00000.jsonl.gz", "shard_00001.jsonl.gz"] {
        assert_eq!(std::fs::read(one.join(name)).unwrap(), std::fs::read(two.join(name)).unwrap());
    }
    const SCRIPT: &str = r#"
import base64, hashlib, sys
from pathlib import Path
from cartesian_ai.data_factory import iter_dataset_records, parse_prefix_ids, verify_grammar_sequence
from cartesian_ai.tokenizer import CartesianMathTokenizer
tok = CartesianMathTokenizer()
targets, ids, kinds = set(), set(), {}
for r in iter_dataset_records(Path(sys.argv[1]), verify_checksums=True):
    kind = r["sample_type"]
    kinds[kind] = kinds.get(kind, 0) + 1
    ids.add(r["id"])
    targets.add((kind, r["canonical_sha256"]))
    assert tok.encode_prefix(r["prefix_tokens"], task=r["task"]) == r["token_ids"]
    assert verify_grammar_sequence(r["token_ids"], tok)
    assert len(base64.b64decode(r["raster_u8_b64"])) == 64 * 64 and len(r["points"]) == 64
    bucket = int.from_bytes(bytes.fromhex(r["canonical_sha256"])[:8], "big") % 10
    assert r["split"] == ("train" if bucket < 8 else "val" if bucket == 8 else "test")
    target = parse_prefix_ids(r["token_ids"], tok)
    if kind == "implicit_2d":
        assert max(abs(target.eval_scalar(x, y)) for x, y in r["points"]) < 1e-5
    elif kind == "explicit_1d":
        assert max(abs(target.eval_scalar(x) - y) for x, y in r["points"]) < 1e-8
    else:
        source = parse_prefix_ids(r["source_token_ids"][:2] + r["source_token_ids"][3:], tok)
        assert max(abs(source.eval_scalar(x) - y) for x, y in r["points"]) < 1e-8
        for x, _ in r["points"]:
            slope = (source.eval_scalar(x + 1e-5) - source.eval_scalar(x - 1e-5)) / 2e-5
            assert abs(target.eval_scalar(x) - slope) < 1e-4
assert len(ids) == len(targets) == 150 and set(kinds.values()) == {50}, (len(ids), kinds)
print("python ok")
"#;
    let python_path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../research-ai");
    let run = Command::new("python3")
        .args(["-c", SCRIPT])
        .arg(&one)
        .env("PYTHONPATH", python_path)
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .output()
        .unwrap();
    assert!(run.status.success() && text(&run).contains("python ok"), "{}", text(&run));
    std::fs::remove_dir_all(&dir).unwrap();
}
