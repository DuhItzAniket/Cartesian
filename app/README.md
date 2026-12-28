# Application (trial)

The Graph view: up to six equations in x and y, typed as people write them and drawn by the Rust engine Ordinate. The page only draws the cells that the engine marks. The same page runs as a web version (engine as WebAssembly) and as an application for Windows, Linux, macOS, Android and iOS (engine as native code, window by [Tauri](https://tauri.app) 2).

Version `0.8.0-trial.1` is a test version. The plan is in [docs/APPLICATION_PLAN.md](../docs/APPLICATION_PLAN.md); the Graph view is its phase 3. Finding formulas, import of data, pages with explanations, checked simplification and a server do not exist yet and are not shown.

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
| Android, arm64 and x86-64 | `cartesian-trial-android-debug-key.apk` | Android 8 (SDK 26), Android System WebView 109 or later | debug key, new in every run |
| iOS | `…-simulator.zip` for the simulator, `…-unsigned.ipa` for devices | iOS 16 | none |
| Web | `cartesian-trial-web.zip` | Chrome or Edge 109, Firefox 113, Safari 16 | none |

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

The `.ipa` file cannot be installed as it is, because it has no signature. [SIGNING_APPLE.md](SIGNING_APPLE.md) describes the later steps. The simulator build needs a Mac with Xcode: unpack it, drag it onto a running simulator. On an iPhone, use the web version.

### Web version

Unpack the zip file into a folder and serve the folder; a double click on `index.html` is not enough, because browsers do not start workers from files.

```bash
python3 -m http.server 8000        # in the folder; then open http://localhost:8000
```

A phone in the same network opens `http://ADDRESS-OF-THE-COMPUTER:8000`. The page loads nothing from other servers.

## What it does

- **Formulas.** Type `y = 2x sin 3x`, `x^2 + y^2 = 4`, `y = x²/2` or LaTeX such as `y = \frac{x}{2}`. "Read as" shows how the formula was understood, with every multiplication. If a formula can mean two things, a note says which one was taken. If it cannot be read, the place is marked, the reason is given, and up to two complete equations are offered. The rules are in [METHODS, section 1.1](../docs/METHODS.md#11-reading-formulas-as-people-write-them).
- **Letters** other than x and y become sliders. The button beside the value changes the range.
- **Six equations** with number and colour. The menu of an equation hides, duplicates, moves and deletes it, or copies it as LaTeX.
- **Tiles.** The tinted tiles contain no point of one chosen equation. + and − give the sign of left minus right side. A click on a tile shows its bounds and the range of the function on it.
- **Tools.** Select, move, zoom to a rectangle, trace a curve; zoom in and out, show the whole curve. The wheel, two fingers and the arrow keys work as well.
- **Undo** for every change, also of the view and after deleting.
- **Settings.** Light, dark or as the system; palettes for high contrast, colour blindness and grey print; own colours with a check of their contrast; size of the text, density, width of the curves, logo.
- **Files.** Projects as text ([format](../docs/PROJECT_FORMAT.md)), figures as SVG and PNG with a width in millimetres, undecided cells as CSV, equations as LaTeX. The browser saves by download, the application through the dialog of the system.
- **Keyboard.** Ctrl K (on Apple systems ⌘ K) lists all commands, F1 opens the help.

The page keeps settings, the present project and copies of the last eight projects on the device, nowhere else.

## What to try

1. Replace the equation of the first page by your own.
2. Open the example "Two curves, two sliders", move the sliders, click a tile, trace the curve.
3. Open Settings, "Device check", and start the check. It compares 32 plots with the stored ones and measures `sin(x*y) = 0` at depth 8. Please note the text for the report, together with the model of the device. The limit in the plan is about 100 ms on the phone.
4. On the phone: rotate it, type with the formula keys and with the letters ("abc"), switch between light and dark.
5. Save a project and open it again; export a figure.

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
npm run test:browser -- FOLDER keyboard   # with pictures, only tests with "keyboard" in the name
cargo run --release -p cartesian-bridge --bin check-plots   # stored plots on this system, with times
```

The browser tests run every flow at 1440 × 900, 1024 × 768, 390 × 844 and 360 × 640 in light and dark, with the rules of [axe](https://github.com/dequelabs/axe-core) for accessibility, with text at 200 %, and once with the keyboard alone. One rule is relaxed for one element: the name of a printed formula is the formula in words, not its letters.

`testdata/plots.txt` holds 32 plots with the number of cells and a fingerprint of all cells. Native code and WebAssembly must reproduce them on every system. 16 of them use only operations that IEEE 754 fixes. The others use sin, cos, exp, ln or general powers from the library of the system, so equality there is an observation. It is not a proof that the libraries agree: moving the results of these functions by one unit in the last place changed none of the 32 plots.

## How it is built

| Folder | Content |
|---|---|
| `bridge/` | Rust, no external crates: unpacks a request, checks it, calls reader and plotter, packs the answer; proposals for equations that cannot be read; the sign test of the first page; the stored plots |
| `wasm/` | the bridge as a WebAssembly module without imports |
| `src-tauri/` | the application: a window, the engine behind two commands (`engine.rs`), files behind the dialogs of the system (`files.rs`) |
| `src/engine/` | the interface `Engine` and its implementations for WebAssembly and native code; a server can be a third one |
| `src/session.svelte.ts` | the state: project, undo, readings, results, files |
| `src/project/`, `src/files/` | project, history, file formats, saving and opening |
| `src/plot/` | view, drawing on the screen, places of numbers and signs, figures as SVG |
| `src/appearance/` | palettes, contrast, settings. All colours are in `palettes.ts` |
| `src/parts/` | the parts of the page; `icons.ts` holds the drawn signs |
| `icon/` | logo as SVG, `mark-*.svg` for one colour, `desktop/` with hand-drawn small sizes; `npm run icons` makes the files in `src-tauri/icons`. `window-ink.png` there is `icon-ink.svg` at 128 pixels |

- **Results.** Every result carries the kind of evidence (Enclosed, Measured or Preview), method, settings, version of the engine, place and time. Plots are "Enclosed". The sign test of the first page is a "Preview" and is labelled "Sign test only". No JavaScript computes a curve.
- **The drawing hides no marked cell.** Every pixel that a marked cell touches gets the full colour of a curve that marks it, whatever the width of the lines. Where several curves mark the same pixels, their colours alternate in stripes. Axes, numbers, tiles and the lines of the trace lie below the curves; the numbers of the curves and the boxes with explanations are put where no curve is. Three exceptions can lie over a curve: the buttons over the plot on phones, a box that the user opened if the whole plot is full of curves, and short messages. Tests compare the pixels with the cells, in Node.js for six curves and in the browser for four.
- **Former results.** While a plot takes longer than a tenth of a second, or if an equation can no longer be read, its former curve is dotted in grey, loses the word "Enclosed" and its numbers, and a line says what it is. If only the view has changed, the former picture stays, the text says so, and parts that are not computed are grey.
- **Limits.** 1,000 characters, 100 nested levels, depth 11. They do not make every plot fast: the slowest equation found so far, with 99 general powers, took about 50 seconds at depth 11 on a computer. Ordinary equations take milliseconds.
- **Several plots at once.** Up to three, one less than the device has processors. Formulas are read beside them and never wait. "Stop" ends all running plots. The web version ends the worker; the application drops the answer, but the plot runs to its end and takes one of the three places.
- **Files.** The page of the application has no access to files. It hands content and a proposed name to `save_file` and gets text from `open_file`; the user chooses the place in the dialog of the system. Only the project that was chosen last is written again without a dialog. The dialogs come from `tauri-plugin-dialog`; its commands and those of `tauri-plugin-fs` are not open to the page and are removed from the build.
- **Closed to the network.** The content security policy allows only parts of the application itself, the window cannot leave its page, and the page may call only the six commands of `build.rs`. There is no update check and no telemetry. On Android the network permission is removed.
- **Fonts.** Source Sans 3 for text and STIX Two Math for formulas, both under the SIL Open Font License 1.1, are part of the application. Formulas are MathML; a web view without it shows them in one line.
- **Separate from the engines.** `app/Cargo.toml` is a workspace of its own. The workspace at the root keeps its zero external crates. The third-party parts are listed with versions and licences in [THIRD_PARTY.md](THIRD_PARTY.md); `npm run licences` refuses unknown licences and an outdated list. The tools that make the packages add further parts, named in the last section of that file. The AppImage has the most, about 170 files of the Linux distribution on which it was built. A list of them lies beside it, and one of the Android libraries beside the APK.

## Differences from the approved design

- The number of a curve stands beside it and not on it, and the explanation of the tiles moves to a free corner or to the status line. Both would otherwise cover marked cells.
- The views Explore and Checks, import of data, the tools Point and Measure, PDF and copying the figure are not shown, because they do not exist.
- A sixth curve colour was added: plum in light, lime in dark mode.
- A button beside every slider opens its range.
