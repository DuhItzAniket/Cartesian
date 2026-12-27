//! Command line of the benchmark programs that take an output path.

use std::process::Command;

#[test]
fn an_unknown_option_is_refused_and_not_taken_as_a_path() {
    let dir = std::path::Path::new(env!("CARGO_TARGET_TMPDIR")).join("bench_options");
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    for program in [env!("CARGO_BIN_EXE_bench_affine"), env!("CARGO_BIN_EXE_bench_implicit1k")] {
        for args in [&["--help"][..], &["a.json", "b.json"]] {
            let out = Command::new(program).args(args).current_dir(&dir).output().unwrap();
            assert_eq!(out.status.code(), Some(2), "{} {:?}", program, args);
            assert!(String::from_utf8_lossy(&out.stderr).starts_with("usage: "));
        }
    }
    assert_eq!(std::fs::read_dir(&dir).unwrap().count(), 0, "a file was left behind");
}
