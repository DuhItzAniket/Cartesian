//! Compiles the C++ engines for the target of the build. See docs/ADRS/ADR-010.
//!
//! Every native target uses the compiler of its system through the crate `cc`: MSVC on Windows, Clang on
//! the Apple systems and Android, GCC or Clang on Linux. WebAssembly uses Emscripten in exactly the
//! version below, because no other compiler comes with a C++ library whose exceptions run in the oldest
//! supported browsers. Its object files and libraries are linked by Rust like any others, so the result
//! stays one module without imports and without generated JavaScript.

use std::env;
use std::path::{Path, PathBuf};
use std::process::Command;

/// `scripts/emscripten.mjs` has the same number.
const EMSCRIPTEN: &str = "7.0.5";
/// The C++ library with exceptions in the older encoding, which Safari 16 and Chrome 109 know.
const EMSCRIPTEN_LIBRARIES: [&str; 6] = [
    "c++-legacyexcept",
    "c++abi-legacyexcept",
    "unwind-legacyexcept",
    "c",
    "dlmalloc",
    "clang_rt.builtins",
];

fn main() {
    let here = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let engines = here.join("../../engines");
    let include = [
        engines.join("applicate/include"),
        engines.join("spissitude/include"),
        engines.join("implicate-laws/include"),
    ];
    let mut sources = vec![
        engines.join("applicate/src/surface_capi.cpp"),
        engines.join("applicate/src/simulation_capi.cpp"),
        engines.join("spissitude/src/spissitude_capi.cpp"),
        engines.join("implicate-laws/src/laws.cpp"),
    ];
    let state = engines.join("implicate-laws/data/hybrid_state.txt");
    for path in sources.iter().chain(&include).chain([&state]) {
        println!("cargo:rerun-if-changed={}", path.display());
    }
    write_state(&state, &["measured"]);
    if env::var("CARGO_CFG_TARGET_ARCH").unwrap() == "wasm32" {
        let system = here.join("wasm/system.cpp");
        println!("cargo:rerun-if-changed={}", system.display());
        sources.push(system);
        emscripten(&sources, &include);
    } else {
        native(&sources, &include);
    }
}

/// Copies the wanted kinds of data from the trained statistics for laws, which hold all six. `src/laws.rs`
/// makes the copy a part of the program.
fn write_state(from: &Path, wanted: &[&str]) {
    let text = std::fs::read_to_string(from).expect("the statistics for laws are missing");
    let mut parts: Vec<Vec<&str>> = vec![Vec::new()];
    for line in text.lines() {
        if line.starts_with("kind ") || line == "end" {
            parts.push(Vec::new());
        }
        parts.last_mut().unwrap().push(line);
    }
    let head = &parts[0];
    assert!(
        head.len() == 3 && head[2].starts_with("kinds ") && parts.last().unwrap() == &["end"],
        "{} has an unknown form",
        from.display()
    );
    let count = format!("kinds {}", wanted.len());
    let mut lines = vec![head[0], head[1], &count];
    for kind in wanted {
        let start = format!("kind {kind} ");
        let part = parts.iter().find(|p| p[0].starts_with(&start));
        lines.extend(part.unwrap_or_else(|| panic!("no statistics for {kind}")));
    }
    lines.push("end");
    let out = PathBuf::from(env::var("OUT_DIR").unwrap()).join("laws_state.txt");
    std::fs::write(out, lines.join("\n") + "\n").expect("the statistics could not be written");
}

fn native(sources: &[PathBuf], include: &[PathBuf]) {
    let mut build = cc::Build::new();
    // Always optimised: without it the engine is many times slower, also in tests.
    build.cpp(true).std("c++20").opt_level(3).debug(false);
    build.includes(include).files(sources);
    if env::var("CARGO_CFG_TARGET_ENV").as_deref() == Ok("msvc") {
        // Exceptions as in the standard, source text in UTF-8, and the strict rules of the language. The
        // option for the C runtime follows `crt-static` of `.cargo/config.toml`, so that no DLL of the
        // C++ library has to be installed. MSVC does not fuse a * b + c with /fp:precise.
        for flag in ["/EHsc", "/utf-8", "/permissive-", "/fp:precise", "/bigobj"] {
            build.flag(flag);
        }
    } else {
        // Compilers may otherwise fuse a * b + c on processors that have such an instruction, and results
        // would depend on them. An unknown option would be an error, hence no `flag_if_supported`.
        build.flag("-ffp-contract=off");
    }
    if env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("android") {
        // The application has one library with C++, so the static form is allowed and nothing is shipped
        // beside it.
        build.cpp_link_stdlib(None);
    }
    build.compile("cartesian_shapes");
    if env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("android") {
        println!("cargo:rustc-link-lib=c++_static");
        println!("cargo:rustc-link-lib=c++abi");
    }
}

fn emscripten(sources: &[PathBuf], include: &[PathBuf]) {
    println!("cargo:rerun-if-env-changed=EMSCRIPTEN");
    let folder = env::var_os("EMSCRIPTEN").map(PathBuf::from);
    let tool = |name: &str| {
        let file = if cfg!(windows) {
            format!("{name}.exe")
        } else {
            name.to_string()
        };
        Command::new(
            folder
                .as_deref()
                .map_or(file.clone().into(), |f| f.join(&file)),
        )
    };
    let missing = format!(
        "The C++ engines need Emscripten {EMSCRIPTEN} for WebAssembly. `npm run emscripten` in the folder `app` \
         fetches it; `npm run wasm` then finds it. For cargo alone, set EMSCRIPTEN to the folder that holds em++."
    );
    let version = run(tool("em++").arg("--version"), &missing);
    let first = version.lines().next().unwrap_or_default();
    assert!(
        first
            .split_whitespace()
            .any(|word| word == EMSCRIPTEN || word.starts_with(&format!("{EMSCRIPTEN}-"))),
        "{missing}\nFound: {first}"
    );

    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    let mut objects = Vec::new();
    for source in sources {
        let object = out.join(source.with_extension("o").file_name().unwrap());
        let mut compile = tool("em++");
        compile.args([
            "-std=c++20",
            "-O3",
            "-ffp-contract=off",
            "-fwasm-exceptions",
        ]);
        // Neither the place of the sources nor that of the compiler may change the module.
        compile.arg("-c").arg(source).arg("-o").arg(&object);
        for path in include {
            compile.arg("-I").arg(path);
        }
        run(&mut compile, "The C++ engines could not be compiled.");
        objects.push(object);
    }
    let library = out.join("libcartesian_shapes.a");
    let _ = std::fs::remove_file(&library);
    run(
        tool("emar").arg("rcs").arg(&library).args(&objects),
        "The archive could not be written.",
    );
    // Emscripten compiles its libraries when they are asked for the first time and keeps them.
    run(
        tool("embuilder")
            .arg("build")
            .args(EMSCRIPTEN_LIBRARIES.map(|l| format!("lib{l}"))),
        "The C++ library could not be built.",
    );
    let cache = run(tool("em-config").arg("CACHE"), "em-config does not answer.");
    let libraries = Path::new(cache.trim()).join("sysroot/lib/wasm32-emscripten");
    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-search=native={}", libraries.display());
    println!("cargo:rustc-link-lib=static=cartesian_shapes");
    for library in EMSCRIPTEN_LIBRARIES {
        println!("cargo:rustc-link-lib=static:-bundle={library}");
    }
}

fn run(command: &mut Command, failure: &str) -> String {
    let output = command
        .output()
        .unwrap_or_else(|e| panic!("{failure}\n{command:?}: {e}"));
    assert!(
        output.status.success(),
        "{failure}\n{command:?}\n{}",
        String::from_utf8_lossy(&output.stderr)
    );
    String::from_utf8_lossy(&output.stdout).into_owned()
}
