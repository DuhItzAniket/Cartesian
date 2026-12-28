# Application (trial)

A window with an equation field and one plot. The plot comes from the Rust engine `ordinate::certified_plot_2d`; the page only draws the cells that the engine marks. The same page runs as a web version (engine as WebAssembly) and as an application for Windows, Linux, macOS, Android and iOS (engine as native code, window by [Tauri](https://tauri.app) 2).

Version `0.8.0-trial.1` is a test of building, installing and computing on real devices. The interface is plain on purpose; the final design follows later. The plan is in [docs/APPLICATION_PLAN.md](../docs/APPLICATION_PLAN.md), section 5.1.

**What was tested so far:** the web version in Chromium, and the Linux packages under a virtual display, on Ubuntu 24.04, x86-64. The builds for Windows, macOS, Android and iOS are described in [`.github/workflows/app.yml`](../.github/workflows/app.yml); no result of them is recorded yet. Nothing was tested on a phone.

## Get a finished build

1. Open the page "Actions" of the repository on GitHub and choose "Application".
2. Open the newest run. A pull request to `main` that changes `app/`, the engines `abscissa` or `ordinate`, or the workflow starts one; a push without a pull request does not. The button "Run workflow" appears only after the workflow has been merged into `main`. A run with a red mark can still hold files: each job keeps its files before it compares plots and starts the program.
3. Download the artifact for your system at the bottom of the page. GitHub keeps it for 30 days. A login to GitHub is needed.
4. Unpack the zip file. `SHA256SUMS.txt` holds the checksums. To compare: `sha256sum -c SHA256SUMS.txt` (Linux), `shasum -a 256 -c SHA256SUMS.txt` (macOS), `Get-FileHash FILE` (Windows, PowerShell).

| System | File | Needs | Signature |
|---|---|---|---|
| Windows, x64 | `…-setup.exe` (for one user, no administrator) or `….msi` (all users) | Windows 10 or 11 with WebView2, which Windows 11 contains | none |
| Linux, x86-64 | `….deb` or `….AppImage` | a system as new as Ubuntu 24.04 (glibc 2.39) | none |
| macOS, Intel and Apple | `….dmg` | macOS 12 | ad hoc, which names no author |
| Android, arm64 and x86-64 | `cartesian-trial-android-debug-key.apk` | Android 8 (SDK 26), Android System WebView 107 or later | debug key, new in every run |
| iOS | `…-simulator.zip` for the simulator, `…-unsigned.ipa` for devices | iOS 16 | none |
| Web | `cartesian-trial-web.zip` | Chrome or Edge 107, Firefox 113, Safari 16 | none |

The trial has its own name, "Cartesian Trial", and its own identifier, `io.github.duhitzaniket.cartesian.trial`. A later release will install beside it and not replace it.

### Windows

1. Start the `-setup.exe` file.
2. Windows shows "Windows protected your PC", because the file is not signed. "More info" and then "Run anyway" continue. If Smart App Control is on, Windows blocks the program completely; use the web version then.
3. If WebView2 is missing, the installer downloads it from Microsoft. This is the only step that uses the network.

### Linux

```bash
sudo apt install "./Cartesian_Trial_0.8.0-trial.1_amd64.deb"   # Debian, Ubuntu
cartesian-trial

chmod +x Cartesian_Trial_0.8.0-trial.1_amd64.AppImage           # other systems
./Cartesian_Trial_0.8.0-trial.1_amd64.AppImage                  # without FUSE: APPIMAGE_EXTRACT_AND_RUN=1 before it
```

### macOS

1. Open the `.dmg` file and drag "Cartesian Trial" into "Applications".
2. macOS refuses the first start, because the author is not verified by Apple. Open "System Settings", "Privacy & Security", and choose "Open Anyway" beside the message.

### Android

1. Remove an older trial first. Every run uses a new key, and Android accepts an update only with the same key.
2. With a cable: switch on "USB debugging" in the developer options of the phone, connect it, and run `adb install cartesian-trial-android-debug-key.apk`. Without a cable: copy the file to the phone, open it, and allow the installation from this source.
3. The application asks for no permission, not even for the network.

### iOS

The `.ipa` file cannot be installed as it is, because it has no signature. [SIGNING_APPLE.md](SIGNING_APPLE.md) describes the later steps. The simulator build needs a Mac with Xcode: unpack it, drag it onto a running simulator. The name of the file says for which processor of the Mac it was built (`x86_64` or `aarch64`). On an iPhone, use the web version.

### Web version

Unpack the zip file into a folder and serve the folder; a double click on `index.html` is not enough, because browsers do not start workers from files.

```bash
python3 -m http.server 8000        # in the folder; then open http://localhost:8000
```

A phone in the same network opens `http://ADDRESS-OF-THE-COMPUTER:8000`. The page loads nothing from other servers.

## What to try

1. Type an equation, for example `y = sin(x)` or `x^2 + y^2 = 4`. Products need a star: `2*x`, `x*y`. An error names the character where the equation stops making sense. The more natural notation is being worked on separately.
2. Move the plot with the mouse or a finger; zoom with the wheel, two fingers or the buttons. Keyboard: arrows, `+`, `-`, `0`.
3. Open "Check this device" and start the check. It compares 32 plots with the stored ones and measures `sin(x*y) = 0` at depth 8. Please note the text for the report, together with the model of the device. The limit in the plan is about 100 ms on the phone.
4. On the phone: rotate it, type with the touch keyboard, switch between light and dark.

## Build it yourself

Needed everywhere: [Rust](https://rustup.rs) 1.100.1, [Node.js](https://nodejs.org) 22.18 or later, and Git 2.29 or later, because the repository uses SHA-256 object names. All commands run in the folder `app`.

```bash
npm ci                     # exact versions of the lockfile; installation scripts are off (.npmrc)
```

| Goal | Also needed | Command |
|---|---|---|
| Web version in `dist/web` | `rustup target add wasm32-unknown-unknown` | `npm run build:web` |
| Windows installers | Microsoft C++ Build Tools | `npm run tauri build -- --bundles nsis,msi` |
| Linux packages | `libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev patchelf file xdg-utils` | `npm run tauri build -- --bundles deb,appimage` |
| macOS disk image | Xcode, `rustup target add x86_64-apple-darwin aarch64-apple-darwin` | `npm run tauri build -- --target universal-apple-darwin --bundles app,dmg` |
| Android package | Java 17, Android SDK and NDK, `ANDROID_HOME`, `NDK_HOME` | steps of the job `android` in the workflow |
| iOS builds | Mac, Xcode, `brew install xcodegen` | steps of the job `ios` in the workflow |

The results are in `target/release/bundle`. While building for Windows and Linux, the Tauri program downloads the tools of the installers (NSIS, WiX, linuxdeploy) from GitHub. The Android and Xcode projects are generated into `src-tauri/gen` and not stored in git.

`npm run tauri dev` starts the application with the page from a local server, for development.

## Tests

```bash
cargo test --locked                  # limits, packing, stored plots with native code
npm run check                        # types and accessibility rules
npm run build:web && npm test        # both engine implementations, drawing, native code against WebAssembly
npm run test:browser                 # in Chromium: npx playwright install chromium, or CHROMIUM_PATH=…
cargo run --release -p cartesian-bridge --bin check-plots   # stored plots on this system, with times
```

`testdata/plots.txt` holds 32 plots with the number of cells and a fingerprint of all cells. Native code and WebAssembly must reproduce them on every system. 16 of them use only operations that IEEE 754 fixes. The others use sin, cos, exp, ln or general powers from the library of the system, so equality there is an observation. It is not a proof that the libraries agree: moving the results of these functions by one unit in the last place changed none of the 32 plots.

## How it is built

| Folder | Content |
|---|---|
| `bridge/` | Rust, no external crates: checks a request, calls the plotter, packs the answer, holds the stored plots |
| `wasm/` | the bridge as a WebAssembly module without imports |
| `src-tauri/` | the application: a window and the two commands `plot` and `cancel` |
| `src/engine/` | the interface `Engine` and its implementations for WebAssembly and native code; a server can be a third one |
| `src/plot/` | view, drawing, order of requests |
| `icon/` | logo as SVG, `mark-*.svg` for one colour, `desktop/` with hand-drawn small sizes; `npm run icons` makes the files in `src-tauri/icons` |

- **Results.** Every result carries the kind of evidence (Enclosed, Measured or Preview), method, settings, version of the engine, place and time. This trial has only plots, and they are "Enclosed". The cells are drawn last and rounded outward; a test checks that every marked cell is coloured. Only the three buttons lie over the plot; the frame of the keyboard focus has room outside it.
- **Limits.** 1,000 characters, 64 nested brackets, signs or powers, depth 10. The Rust bridge checks them before the reader of the engine is called, because deep nesting would exhaust the stack. They do not make every plot fast: an admitted equation of 886 characters took about 20 seconds at depth 10 on a computer, and a phone will need longer. Ordinary equations take milliseconds.
- **While a plot runs.** The window stays usable. If an answer takes longer than a tenth of a second, the page says "Plotting" and removes the curve, the word "Enclosed" and the numbers of the former equation or depth. If only the view has changed, the former picture stays, the text says so, and parts that are not computed are grey.
- **Outdated requests.** A new equation or depth aborts the running plot, and so does a new view after one second. The web version ends the worker and goes on at once. The application cannot interrupt a plot that is already running: it drops the answer, skips plots that have not started, and the newest one waits until the running one has ended.
- **Closed to the network.** The content security policy allows only parts of the application itself, the window cannot leave its page, and the page may call only the two commands. There is no update check and no telemetry. On Android the network permission is removed.
- **Separate from the engines.** `app/Cargo.toml` is a workspace of its own. The workspace at the root keeps its zero external crates. The third-party parts from the lockfiles are listed with versions and licences in [THIRD_PARTY.md](THIRD_PARTY.md); `npm run licences` refuses unknown licences and an outdated list. The tools that make the packages add further parts, named in the last section of that file. The AppImage has the most, about 170 files of the Linux distribution on which it was built. A list of them lies beside it, and one of the Android libraries beside the APK.
