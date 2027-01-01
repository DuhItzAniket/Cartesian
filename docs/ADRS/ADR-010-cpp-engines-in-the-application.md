# ADR-010: The C++ engines in the application, natively and as WebAssembly

- **Status:** Accepted. Tested on Linux (x86-64, and ARM64 in an emulator) and as WebAssembly. Windows, macOS, Android and iOS have not been built yet; section 5 lists what can go wrong there.
- **Date:** 2026-12-28
- **Axes:** Applicate, Spissitude, Abscissa
- **Key files:** `app/shapes/`, `app/wasm/src/lib.rs`, `app/scripts/emscripten.mjs`, `engines/applicate/include/cartesian/surface_capi.hpp`, `engines/spissitude/include/cartesian/polytope_capi.hpp`, `.github/workflows/app.yml`

---

## 1. Context

The application contained Rust engines only. The Space view needs surfaces and polytopes, which are computed in C++, and the later Simulate view needs the general solvers, also in C++. They must run on Windows, Linux, macOS, Android, iOS and in the browser.

Three conditions limit the choice:

- The WebAssembly module of the application has no imports: it can compute and nothing else. This should stay so.
- The engines report errors by exceptions, which the C interface turns into a status. A build without exceptions would turn every refusal into the end of the module.
- The web version supports Chrome 109, Firefox 113 and Safari 16. WebAssembly has two encodings for exceptions. The older one runs in all of these; the newer one needs Chrome 137, Firefox 131 or Safari 18.4.

## 2. Decision

1. **One crate, `app/shapes`,** compiles the C++ files of the engines in its build script and wraps their C interfaces. The bridge calls it like the Rust engines, so all systems and the browser run the same code behind the same packed format.
2. **Native systems:** the compiler of the system, found by the crate `cc` (1.16.0, a tool of the build that the lockfile already contained). The language is C++20 there, because the option of Visual Studio 2022 for C++23 is a preview; the engines need nothing newer. `-ffp-contract=off`, or `/fp:precise` with MSVC, forbids fused operations.
3. **The C++ library is linked into the program** on Windows (`+crt-static` in `app/.cargo/config.toml`) and Android (`c++_static`), where it would otherwise have to be shipped or installed. Linux and the Apple systems contain it.
4. **WebAssembly:** Emscripten 7.0.5 compiles the C++ files and supplies the C and C++ libraries; the linker of Rust joins them with the Rust code. No JavaScript of Emscripten is used. Two functions that its C library expects, one to stop and one to grow the memory, are in `app/shapes/wasm/system.cpp`.
5. **One allocator.** In WebAssembly Rust takes its memory from the C library. Both allocators would otherwise regard the memory after the last page as their own.
6. **Emscripten is fetched by `npm run emscripten`** as the archive that its own installer uses, with a SHA-256 for every system in the script. The installer does not check one. The build script refuses any other version.

## 3. Trials for WebAssembly

The same C++ program was compiled in every way: a mesh of 72³ cells, the same with exp, a cube in ten dimensions with a slice, a Lorenz run to t = 100 with the simulation engine, and an exception that is thrown and caught. Times are the best of seven, in Node.js 22 on a shared machine with four cores.

| Way | Size, compressed | Mesh | Mesh with exp | Polytope | Solver | Exceptions |
|---|---|---|---|---|---|---|
| Native, GCC 13 | | 73 ms | 39 ms | 6.5 ms | 20 ms | yes |
| Emscripten 7.0.5, older encoding | 196 kB, 81 kB | 89 ms | 48 ms | 9.4 ms | 28 ms | in all supported browsers |
| Emscripten 7.0.5, newer encoding | 198 kB, 81 kB | 88 ms | 47 ms | 9.3 ms | 28 ms | newer browsers only |
| Emscripten 7.0.5, exceptions through JavaScript | 208 kB, 82 kB, and 13 kB of JavaScript | 97 ms | 51 ms | 9.9 ms | 28 ms | yes, with imports |
| Clang of wasi-sdk 35 | 245 kB, 92 kB | 91 ms | 47 ms | 9.2 ms | 27 ms | see below |
| Clang 18 with the libraries of Ubuntu 24.04 | | | | | | none: the C++ library is built without them, and the program cannot be linked |
| Linked by Rust, with the libraries of Emscripten (chosen) | 222 kB, 78 kB | 92 ms | 63 ms | 9.3 ms | 30 ms | in all supported browsers, no imports |

- **wasi-sdk** contains the C++ library with exceptions only in the newer encoding. Compiled in the older one for our own code, the module mixes both, and Chrome 159 refuses it: "module uses a mix of legacy and new exception handling instructions". Its library would have to be compiled again from the source of LLVM. Emscripten does that by itself.
- **Speed and results** hardly depend on the way. All builds of Clang gave the same bits for the mesh without exp. The chosen way takes exp from Rust, like the plotter, which is slower but gives one mathematical library in the module.
- **Reproducibility.** The module of the application was built twice, in two folders, with two installations of Emscripten that compiled their libraries separately: same bytes (SHA-256 `75f2d056…2886`, 627,924 bytes). This was done on one computer.
- **On the servers of GitHub** the archive has 308 MB. Here it was fetched and unpacked in 38 s, and the module including the libraries took 56 s. wasi-sdk is smaller (195 MB) and needs no Python.

The module of the application grew from 450 to 628 kB (compressed from 167 to about 240 kB). With the simulation engine it had 753 kB in a trial, and that engine reproduces an oscillation with an error of 2.4e-10.

Since 1 January 2027 the engine for simulations (`simulation_capi.cpp`) and the one for laws (`implicate-laws`, with its statistics for measured pairs) are compiled in every build. The linker leaves out what nothing calls, so the module has 651 kB until the bridge uses them. A trial on Windows with one call of each has 1,091 kB, compressed 391 kB, and no imports; it gives the same 2.4e-10 and the law of Boyle from his 25 pairs, and a refusal from an exception inside the engine for laws arrives as text. With the bridge for simulations, and without that for laws, the module has 978 kB, compressed 367 kB.

Since the bridge searches for laws, with the engine for simulations still unused, the module has 1,031,019 bytes, compressed 372 kB, and no imports. The engine reports its progress through a callback. In the module the callback stays inside, since nothing can reach the page during a call: a search is one long call in a worker of its own, and "Stop" ends the worker.

With all parts together (plots, shapes, algebra, runs and laws) the module has 1,486,384 bytes, compressed 539 kB, and no imports.

## 4. Alternatives considered

1. **Two modules,** one of Rust and one of C++, joined by JavaScript. The page would have to hand tapes from one memory to the other, and the native application would need a second way for the same thing.
2. **The Rust target `wasm32-unknown-emscripten`.** It links through Emscripten and brings its JavaScript and imports.
3. **Rewriting the engines in Rust.** Two implementations of the same mathematics, or the loss of tested code.
4. **Calling the compilers ourselves** instead of `cc`. This would repeat the search for MSVC, the options for Apple's SDKs and those of the NDK.

## 5. Consequences

- Building the web version needs Emscripten (1.5 GB on disk) and Python 3; building the application needs a C++ compiler, which Tauri mostly requires anyway.
- **Equal results.** Shapes that use only `+ - * /`, roots, absolute values, minimum and maximum are equal bit by bit on all systems tested, after two faults were removed: the numbers of the vertices followed the order in which a compiler evaluates arguments, and squares were computed with `pow`, whose last digit differs. Shapes with sin, cos, exp, ln and general powers agree up to 1e-11 (`app/bridge/src/stored_shapes.rs`).
- **Libraries.** Parts of musl, LLVM and dlmalloc are in the web version and are listed in `app/THIRD_PARTY.md`. The engines themselves contain no third-party code, as before.
- If the oldest supported browsers are raised to those with the newer encoding, wasi-sdk becomes possible.

**Not tested, and what could fail:**

| System | Risk |
|---|---|
| Windows, MSVC | The C++ files were compiled for Windows with MinGW (GCC) and in Clang's compatibility mode, never with MSVC. `+crt-static` together with the runtime settings of Tauri was never linked. The workflow checks that no DLL of Visual C++ is needed |
| macOS, iOS | Apple's Clang and its C++ library were not available; Clang 18 and 24 with LLVM's library accept the files without warnings. For iOS, Xcode links the C++ library because the project of Tauri contains Objective-C++; that was read from the template, not tried |
| Android | The NDK could not be downloaded here. That `c++_static` and `c++abi` suffice rests on its documentation |
| Safari and Firefox | The module was run in Node.js 22 and Chromium 159 only |
| ARM processors | 34 plots and 32 shapes agree on ARM64 Linux in the emulator QEMU; no real device |
