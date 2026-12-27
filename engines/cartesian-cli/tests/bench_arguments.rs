//! `cartesian_bench` rejects a wrong command line before it measures anything.

use std::process::Command;

#[test]
fn wrong_arguments_exit_with_status_2_before_measuring() {
    let dir = std::path::Path::new(env!("CARGO_TARGET_TMPDIR"));
    let below_a_file = dir.join("not_a_directory");
    std::fs::write(&below_a_file, "").unwrap();
    let below_a_file = below_a_file.join("out.json");
    let cases: [(&[&str], &str); 4] = [
        (&["a.json", "b.json"], "at most one output path"),
        (&["--help"], "unknown option --help"),
        (&[dir.to_str().unwrap()], "cannot write"),
        (&[below_a_file.to_str().unwrap()], "cannot write"),
    ];
    for (args, message) in cases {
        let out = Command::new(env!("CARGO_BIN_EXE_cartesian_bench")).args(args).current_dir(dir).output().unwrap();
        let stderr = String::from_utf8(out.stderr).unwrap();
        assert_eq!((out.status.code(), out.stdout.len()), (Some(2), 0), "{:?}: {}", args, stderr);
        assert!(stderr.contains(message) && stderr.contains("usage: cartesian_bench [OUTPUT.json]"), "{:?}: {}", args, stderr);
    }
    assert!(!dir.join("a.json").exists());
}
