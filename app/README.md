# Application (trial)

The Graph view: up to six equations in x and y, typed as people write them and drawn by the Rust engine Ordinate. The page only draws the cells that the engine marks. The same page runs as a web version (engine as WebAssembly) and as an application for Windows, Linux, macOS, Android and iOS (engine as native code, window by [Tauri](https://tauri.app) 2).

Version `0.8.0-trial.1` is a test version. The plan is in [docs/APPLICATION_PLAN.md](../docs/APPLICATION_PLAN.md); the Graph view is its phase 3. Finding formulas, import of data, pages with explanations, checked simplification and a server do not exist yet and are not shown.

**What was tested so far:** this version as web version in Chromium on Ubuntu 24.04, x86-64. An earlier state of the Graph view was installed on a laptop with Windows 11 and a phone with Android 15 on 28 December 2026 ([research log, entry 047](../docs/RESEARCH_LOG.md)). The corrections after that test and after a review of them have not been on a device yet; those for Android are checked by the emulator of the workflow. The builds for all systems are described in [`.github/workflows/app.yml`](../.github/workflows/app.yml).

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
4. Back closes what was opened last: a menu, a dialog, the range of a slider, the keys, a tool. With nothing open it puts the application into the background, where the work stays with all steps for Undo.

### iOS

The `.ipa` file cannot be installed as it is, because it has no signature. [SIGNING_APPLE.md](SIGNING_APPLE.md) describes the later steps. The simulator build needs a Mac with Xcode: unpack it, drag it onto a running simulator. The name of the file says for which processor of the Mac it was built (`x86_64` or `aarch64`). On an iPhone, use the web version.

### Web version

Unpack the zip file into a folder and serve the folder; a double click on `index.html` is not enough, because browsers do not start workers from files.

```bash
python3 -m http.server 8000        # in the folder; then open http://localhost:8000
```

A phone in the same network opens `http://ADDRESS-OF-THE-COMPUTER:8000`. The page loads nothing from other servers.

## What it does

- **Formulas.** Type `y = 2x sin 3x`, `x^2 + y^2 = 4`, `y = x²/2` or LaTeX such as `y = \frac{x}{2}`. "Read as" shows how the formula was understood, with every multiplication. If a formula can mean two things, a note says which one was taken. If it cannot be read, the place is marked, the reason is given, and up to two complete equations are offered. The rules are in [METHODS, section 1.1](../docs/METHODS.md#11-reading-formulas-as-people-write-them).
- **Letters** other than x and y become sliders. A press on the letter opens the range.
- **Six equations** with number and colour. The menu of an equation hides, duplicates, moves and deletes it, or copies it as LaTeX.
- **Tiles.** The tinted tiles contain no point of one equation: the selected one, or another one that is shown if the selected one is hidden. On large screens another choice can be made above the plot. Its number stands there, and on phones in the button and in the line below the plot. + and − give the sign of left minus right side. A click on a tile shows its bounds and the range of the function on it. Hatched tiles are those on which the formula has no value, such as the left half of `y = ln x`.
- **Poles.** Undecided cells in which the formula may have no value, for example at the poles of `y = tan x`, are drawn as thin lines, and their number is stated.
- **Tools.** Select, move, zoom to a rectangle, trace a curve; zoom in and out, show the whole curve. The wheel, two fingers and the arrow keys work as well.
- **Depth.** By itself the plotter goes so deep that a cell is narrower than a pixel of the screen, one step less while something moves; a slow equation gets a quick coarse picture first. A fixed depth from 4 to 12 can be chosen.
- **Undo** for every change, also of the view, after deleting, and after another project has taken the place of one with unsaved changes; a message says so then, and the former project comes back with its file.
- **Settings.** Light, dark or as the system; palettes for high contrast, colour blindness and grey print; own colours with a check of their contrast; size of the text, density, width of the curves, logo in ink black or light.
- **Files.** Projects as text ([format](../docs/PROJECT_FORMAT.md)), figures as SVG and PNG with a width in millimetres, undecided cells as CSV, equations as LaTeX. The browser saves by download, the application through the dialog of the system. On computers a figure, its caption, a copy of the project, the table and LaTeX need one dialog: the further files get the name of the figure and lie beside it, and one question asks about files that are already there; the key Return keeps them, and Escape saves nothing. On phones the system gives an application access to single files only, so every file has a dialog of its own.
- **Keyboard.** Ctrl K (on Apple systems ⌘ K) lists all commands, F1 opens the help.

The page keeps settings, the present project with its last 50 steps for Undo, and copies of the last eight projects on the device, nowhere else.

## What to try

1. Replace the equation of the first page by your own.
2. Open the example "Two curves, two sliders", move the sliders, click a tile, trace the curve.
3. Open Settings, "Device check", and start the check. It compares 34 plots with the stored ones and measures `sin(x*y) = 0` at depth 8. Please note the text for the report, together with the model of the device. The limit in the plan is about 100 ms on the phone.
4. On the phone: rotate it, type with the formula keys and with the letters ("abc"), switch between light and dark, press Back with a menu open and with nothing open, come back, and set a larger font in the settings of the system.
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
npm run test:browser                 # in Chromium, also the page of the application with stand-ins for its commands: npx playwright install chromium, or CHROMIUM_PATH=…
npm run test:browser -- FOLDER keyboard   # with pictures, only tests with "keyboard" in the name; "a|b" for several, "single" for those of one size
node scripts/android-check.mjs io.github.duhitzaniket.cartesian.trial FOLDER   # installed application on a connected phone or emulator: Back, work in memory, clock and symbols
cargo run --release -p cartesian-bridge --bin check-plots   # stored plots on this system, with times
```

The browser tests run every flow at 1440 × 900, 1024 × 768, 390 × 844 and 360 × 640 in light and dark, with the rules of [axe](https://github.com/dequelabs/axe-core) for accessibility, with text at 200 %, and once with the keyboard alone. One rule is relaxed for one element: the name of a printed formula is the formula in words, not its letters.

`testdata/plots.txt` holds 34 plots with the number of cells and a fingerprint of all cells. Native code and WebAssembly must reproduce them on every system. 17 of them use only operations that IEEE 754 fixes. The others use sin, cos, exp, ln or general powers from the library of the system, so equality there is an observation. It is not a proof that the libraries agree: moving the results of these functions by one unit in the last place changed none of the 32 plots that the set had then.

Two browser tests drag the plot and move a slider with the processor slowed down four times and print how many pictures came late. The numbers depend on the machine and on what else runs on it; the tests fail if in three runs more than a third is late, or more than a third of the new curves hold up the screen for longer than 16 ms. A third test looks after every refresh whether the page says something about values or equations that the pixels do not show.

What only a device shows is checked by `scripts/android-check.mjs` in the emulator of the workflow. It changes settings of the device: animations off, no turning by itself, light system. Its answers are played in `tests/android-check.test.ts`, and the changes to the generated Android project are tested in `tests/android.test.ts`.

## How it is built

| Folder | Content |
|---|---|
| `bridge/` | Rust, no external crates: unpacks a request, checks it, calls reader and plotter, packs the answer; proposals for equations that cannot be read; the sign test of the first page; the stored plots |
| `wasm/` | the bridge as a WebAssembly module without imports |
| `src-tauri/` | the application: a window, the engine behind two commands (`engine.rs`), files behind the dialogs of the system (`files.rs`), title bar and symbols of the system (`look.rs`) |
| `android/` | the activity of the Android application. `scripts/android-prepare.mjs` puts it into the generated project and changes the manifest |
| `src/system/`, `src/back.svelte.ts` | what a window of the system needs from the page; what is open and closed by Back |
| `src/engine/` | the interface `Engine` and its implementations for WebAssembly and native code; a server can be a third one |
| `src/session.svelte.ts` | the state: project, undo, readings, results, files |
| `src/project/`, `src/files/` | project, history, file formats, saving and opening |
| `src/plot/` | view, drawing on the screen, places of numbers and signs, figures as SVG |
| `src/appearance/` | palettes, contrast, settings. All colours are in `palettes.ts` |
| `src/parts/` | the parts of the page; `icons.ts` holds the drawn signs |
| `icon/` | the logo in all forms. `scripts/logo.mjs` is its only source: `npm run logo` draws everything again, with a drawing of its own for every small size. `npm run icons`, which needs no browser, makes the files of the systems from it |

- **Results.** Every result carries the kind of evidence (Enclosed, Measured or Preview), method, settings, version of the engine, place and time. Plots are "Enclosed". The sign test of the first page is a "Preview" and is labelled "Sign test only". No JavaScript computes a curve.
- **Domain.** The engine excludes a tile if the formula is defined at no point of it; this is a sound statement and part of "Enclosed". It also says for every undecided cell whether the formula is certainly defined on all of it ([METHODS, section 4](../docs/METHODS.md)).
- **The drawing hides no marked cell.** Every pixel that a marked cell touches gets the full colour of a curve that marks it, whatever the width of the lines. Where several curves mark the same pixels, their colours alternate in stripes. Axes, numbers, tiles and the lines of the trace lie below the curves; the numbers of the curves and the boxes with explanations are put where no curve is. Three exceptions can lie over a curve: the buttons over the plot on phones, a box that the user opened if the whole plot is full of curves, and short messages. Tests compare the pixels with the cells, in Node.js for six curves and in the browser for four.
- **While something moves.** As soon as the view or a value changes, the page says so and states nothing about "this view" until the picture on the screen belongs to it and has been at rest for a moment. That is asked of the canvas and not of the results, so a picture that is still being made is not described. The finished picture follows the finger at once and is replaced when a new result is there; parts without a result are grey. If a slider moves, the curve lags behind by about a tenth of a second on ordinary computers, and longer on slow ones or beside other work. A picture that takes long is made in parts over several refreshes, while the former one stays, and what is left after 60 ms at once. With a window of 1600 × 1000 at two pixels per unit and the processor slowed down four times the longest delay was 216 to 365 ms in three runs. A curve that is older, or whose equation can no longer be read, is dotted in grey and loses the word "Enclosed", its number and its tiles, and a line says what it is. At most one picture is drawn per refresh of the screen, and on a device that cannot keep up the moving picture has one pixel per unit.
- **Slow plots.** A plot that takes longer than about 60 ms starts with a quick picture of depth 8. This picture always runs to its end, so the page follows a movement also with slow equations; the deep plot begins at rest and is given up if something changes.
- **Limits.** 1,000 characters, 100 nested levels, depth 12. They do not make every plot fast: the slowest equation found so far, with 99 general powers, took about 50 seconds at depth 11 on a computer. Ordinary equations take milliseconds. A depth chosen by the application ends earlier where most of the view stays undecided. A table of cells has at most a million lines.
- **Several plots at once.** Up to three, one less than the device has processors, and never two for the same equation. Formulas are read beside them and never wait. "Stop" ends all running plots, also in the application: the plotter asks before every tile whether its result is still wanted.
- **Files.** The page of the application has no access to files. It hands content and a proposed name to `save_files` or `save_project` and gets text from `open_file`; the user chooses the place in the dialog of the system, which belongs to the window. Without a dialog of their own are written only a project into the file that was chosen for it, and, on computers, files that belong to a chosen one, with the same name beside it. An opened file counts as chosen only after the page could read it. On computers a file is written beside the old one and then takes its place, so that a failure leaves the old one. The dialogs come from `tauri-plugin-dialog`; its commands and those of `tauri-plugin-fs` are not open to the page and are removed from the build.
- **Closed to the network.** The content security policy allows only parts of the application itself, the window cannot leave its page, and the page may call only the ten commands of `build.rs`; on Android it may also listen to the Back button. There is no update check and no telemetry. On Android the network permission is removed.
- **Android.** The page answers Back all the time: it closes what was opened last, or asks `MainActivity.kt` to put the application into the background. It once listened only while something was open, so that the system could show its preview of the home screen; in the emulator Back then sometimes left the application although something was open. The preview is therefore missing. Before the page is there, the system handles Back; Android would then finish an application that was not started from the home screen, and `MainActivity.kt` puts it into the background instead. If Android ends it there to free memory, the steps for Undo come back from the device, the name of the file does not. The page gets the part of the window that bars, cutout and keyboard leave free, whatever the version of the web view. With a keyboard attached to the phone by cable or radio, the first letter typed there can open the keyboard of the system beside the keys for formulas; Back then closes one after the other. Seen in the emulator; the page does not ask for that keyboard.
- **Bars of the system.** The page says which mode was chosen, which colour stands at the bars and whether white or black is readable on it. Android colours clock, symbols and navigation bar after that colour. On iOS the clock follows the mode, so with own colours that are dark in the light mode it is hard to read. Windows and macOS colour the title bar after the mode; under Linux it depends on the desktop. Checked by a test so far: what the page says, and, in the emulator, what Android shows.
- **Lines that are too short.** The status line leaves out, in this order: number of tiles and time (they are in the inspector or of little use), the equation, the words "This device" (the symbol stays and keeps its name), the signs of the tiles, the view. The arrangement of the page follows the width of the window in relation to the text, including the standard font of the browser. The numbers of the axes stand at their ticks or are left out. If an axis would have fewer than two that way, all of its numbers stand at the opposite border, and if that is full of curves as well, inside the plot, each at the end of a tick that reaches from the border to it. In a view that is so full that this fails too, the line below the plot names the view in place of the empty share; on large screens the status line names it always.
- **Fonts.** Source Sans 3 for text and STIX Two Math for formulas, both under the SIL Open Font License 1.1, are part of the application. Formulas are MathML; a web view without it shows them in one line.
- **Separate from the engines.** `app/Cargo.toml` is a workspace of its own. The workspace at the root keeps its zero external crates. The third-party parts are listed with versions and licences in [THIRD_PARTY.md](THIRD_PARTY.md); `npm run licences` refuses unknown licences and an outdated list. The tools that make the packages add further parts, named in the last section of that file. The AppImage has the most, about 170 files of the Linux distribution on which it was built. A list of them lies beside it, and one of the Android libraries beside the APK.

## Differences from the approved design

- The number of a curve stands beside it and not on it, and the explanation of the tiles moves to a free corner or to the status line. Both would otherwise cover marked cells.
- The views Explore and Checks, import of data, the tools Point and Measure, PDF and copying the figure are not shown, because they do not exist.
- A sixth curve colour was added: plum in light, lime in dark mode.
- The range of a slider opens with its letter. On tablets and phones the slider has a line of its own, because a finger needs a longer way than a mouse.
- Hatched tiles, thin lines at poles and the choice "As fine as the screen" are new; the design had no function with a limited domain.
- On phones the plot takes the room that the list leaves, instead of two fifths of the window.
- A pale border of two pixels stays around the plot for the frame of the keyboard focus, which would otherwise cover marked cells.
- The logo is the letter alone on ink black; the design showed an earlier one.
