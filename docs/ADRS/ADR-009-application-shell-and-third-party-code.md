# ADR-009: Application with Tauri and Svelte, and the place of third-party code

- **Status:** Accepted for the trial (phase 1 of the [plan](../APPLICATION_PLAN.md)). To be confirmed after the test on a laptop and a phone.
- **Date:** 2026-12-28
- **Axes:** Ordinate, Abscissa
- **Key files:** `app/`, `.github/workflows/app.yml`

---

## 1. Context

The engines are to be used in an application for Windows, Linux, macOS, Android and iOS and in a browser. The project has so far no third-party code in its engines. A window, a touch interface and installers for five systems cannot be written by one person without it.

## 2. Decision

1. **Tauri 2** opens a window with the web view of each system and links the Rust engines directly. **Svelte 5 with TypeScript and Vite** makes the page.
2. **Third-party code stays under `app/`**, in a Cargo workspace and an npm lockfile of its own. The workspace at the root keeps its zero external crates.
3. **Two Rust crates without external crates**, `cartesian-bridge` and `cartesian-wasm`, connect the engines with the page. The WebAssembly module has a plain C interface and no imports.
4. **One TypeScript interface, `Engine`.** The page may obtain results only through it. No result with the word "Enclosed" is computed in TypeScript.
5. Versions are pinned, installation scripts of npm packages are off, and a script refuses licences outside a fixed list. MPL-2.0 is accepted for unchanged crates.

## 3. Alternatives considered

1. **Electron.** Same page on every desktop, but a browser in every installer and no phones. It remains the fallback for Linux if the web view there fails.
2. **Native interfaces for each system.** Best integration, five programs to maintain.
3. **React or SolidJS.** Both possible. React ships more code for the same view; the tools for the present version of SolidJS were not finished on the date of this decision.
4. **wasm-bindgen.** Not needed for a handful of functions, and it would be an external crate beside the engines.

## 4. Consequences

- The statement "no third-party code" holds for the engines only. `app/THIRD_PARTY.md` lists the parts of the application.
- The web view differs between systems. Every system needs its own test.
- Security updates of the listed parts must be followed.
- The application needs its own release and signing process.
