//! Usage text of `cartesian-cli` and its subcommands.

use std::process::Command;

fn run(args: &[&str]) -> (Option<i32>, String, String) {
    let out = Command::new(env!("CARGO_BIN_EXE_cartesian-cli")).args(args).output().unwrap();
    (out.status.code(), String::from_utf8(out.stdout).unwrap(), String::from_utf8(out.stderr).unwrap())
}

#[test]
fn help_prints_usage_and_exits_with_status_0() {
    let commands = ["eval", "export-dataset", "fuzz-certificates", "compare-search"];
    for help in ["--help", "-h", "help"] {
        let (code, stdout, stderr) = run(&[help]);
        assert_eq!((code, stderr.as_str()), (Some(0), ""), "{}", help);
        assert!(stdout.starts_with("usage: cartesian-cli "), "{}", stdout);
        for command in commands {
            assert!(stdout.contains(command), "{} is missing in {}", command, stdout);
            let (code, stdout, stderr) = run(&[command, help]);
            assert_eq!((code, stderr.as_str()), (Some(0), ""), "{} {}", command, help);
            assert!(stdout.starts_with(&format!("usage: cartesian-cli {}", command)), "{}", stdout);
        }
    }
    assert_eq!(run(&["export-dataset", "--shards", "2", "--help"]).0, Some(0));
}

#[test]
fn unknown_commands_and_options_exit_with_status_2() {
    let cases: [&[&str]; 5] =
        [&["plot"], &["--version"], &["export-dataset", "--shard"], &["fuzz-certificates", "--jsn"], &["compare-search", "help me"]];
    for args in cases {
        let (code, stdout, stderr) = run(args);
        assert_eq!((code, stdout.as_str()), (Some(2), ""), "{:?}", args);
        assert!(stderr.contains("usage: cartesian-cli"), "{:?}: {}", args, stderr);
    }
}
