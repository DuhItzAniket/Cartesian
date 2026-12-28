//! Compiles C++23 physics engines (`Applicate` and `Spissitude`) into static libraries
//! and links them zero-copy into the Rust binary with zero external crate dependencies.

use std::env;
use std::path::PathBuf;
use std::process::Command;

fn main() {
    let manifest_dir = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let root = manifest_dir.parent().unwrap().parent().unwrap();
    let out_dir = PathBuf::from(env::var("OUT_DIR").unwrap());

    let applicate_inc = root.join("engines/applicate/include");
    let spissitude_inc = root.join("engines/spissitude/include");
    let applicate_src = root.join("engines/applicate/src/applicate_capi.cpp");
    let simulation_src = root.join("engines/applicate/src/simulation_capi.cpp");
    let spissitude_src = root.join("engines/spissitude/src/spissitude_capi.cpp");

    println!("cargo:rerun-if-changed={}", applicate_src.display());
    println!("cargo:rerun-if-changed={}", simulation_src.display());
    println!("cargo:rerun-if-changed={}", spissitude_src.display());
    println!("cargo:rerun-if-changed={}", applicate_inc.display());
    println!("cargo:rerun-if-changed={}", spissitude_inc.display());

    println!("cargo:rerun-if-env-changed=CXX");
    let cxx = env::var("CXX").unwrap_or_else(|_| "g++".to_string());
    let obj_app = out_dir.join("applicate_capi.o");
    let obj_sim = out_dir.join("simulation_capi.o");
    let obj_spi = out_dir.join("spissitude_capi.o");
    let lib_path = out_dir.join("libcartesian_cpp_engines.a");

    for (src, obj) in [(&applicate_src, &obj_app), (&simulation_src, &obj_sim), (&spissitude_src, &obj_spi)] {
        let status = Command::new(&cxx)
            .args([
                "-std=c++23",
                "-O3",
                // Rust never fuses a * b + c, so both tape evaluators round alike on every target.
                "-ffp-contract=off",
                "-fPIC",
                "-c",
                src.to_str().unwrap(),
                "-I",
                applicate_inc.to_str().unwrap(),
                "-I",
                spissitude_inc.to_str().unwrap(),
                "-o",
                obj.to_str().unwrap(),
            ])
            .status()
            .expect("failed to invoke C++23 compiler (g++)");
        assert!(status.success(), "C++23 compilation failed for {}", src.display());
    }

    let ar_status = Command::new("ar")
        .args([
            "rcs",
            lib_path.to_str().unwrap(),
            obj_app.to_str().unwrap(),
            obj_sim.to_str().unwrap(),
            obj_spi.to_str().unwrap(),
        ])
        .status()
        .expect("failed to invoke ar");
    assert!(ar_status.success(), "failed to archive C++23 static library");

    println!("cargo:rustc-link-search=native={}", out_dir.display());
    println!("cargo:rustc-link-lib=static=cartesian_cpp_engines");
    println!("cargo:rustc-link-lib=stdc++");
}
