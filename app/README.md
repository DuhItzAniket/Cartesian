# Application (trial)

Equations, typed as people write them, in four pictures of one project. **Plane:** up to six equations in x and y, drawn by the Rust engine Ordinate; the page only draws the cells that the engine marks. **Space:** up to six surfaces in x, y and z, and shapes in four to ten dimensions, computed by the C++ engines Applicate and Spissitude, which can be turned, enlarged and cut. **Simulate:** systems of ordinary differential equations as text, run by Applicate and compared with a finer run. **Data:** measured pairs and the laws that Implicate finds for them. The same page runs as a web version (engine as WebAssembly) and as an application for Windows, Linux, macOS, Android and iOS (engine as native code, window by [Tauri](https://tauri.app) 2).

Version `0.8.0-trial.1` is a test version. The plan is in [docs/APPLICATION_PLAN.md](../docs/APPLICATION_PLAN.md); the picture in the plane is its phase 3, the one in space its phase 4b, runs and laws are first parts of its phases 4c and 5. Equations can be [simplified and derived](#simplify-and-derivative). Pages with explanations and a server do not exist.

**What was tested so far:** this version as web version in Chromium and as a Linux package under a virtual display, on Ubuntu 24.04, x86-64, both without a graphics card. An earlier state with the plane only was installed on a laptop with Windows 11 and a phone with Android 15 on 28 December 2026 ([research log, entry 047](../docs/RESEARCH_LOG.md)). The corrections after that test and after a review of them have not been on a device yet; those for Android are checked by the emulator of the workflow. The pictures in space, of runs and of data have been on no device: how smoothly they move there is not known. The builds for all systems are described in [`.github/workflows/app.yml`](../.github/workflows/app.yml).

## Get a finished build

1. Open the page "Actions" of the repository on GitHub and choose "Application".
2. Open the newest run. A pull request to `main` that changes `app/`, one of the engines `abscissa`, `ordinate`, `applicate`, `spissitude` or `implicate-laws`, or the workflow starts one; a push without a pull request does not. The button "Run workflow" appears only after the workflow has been merged into `main`. A run with a red mark can still hold files: each job keeps its files before it compares plots and starts the program.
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

- **Start.** The application opens with an empty plane, an open line and four examples as small pictures, computed on the device; Space has its own. Enter in the empty line takes the formula that it proposes. The first letter makes the examples go, and they come back when the project is empty again; an empty picture of a project that holds something elsewhere has none, because an example is a project of its own and would close this one. "Examples" in the menu of the project shows all of them over any project.
- **Formulas.** Type `y = 2x sin 3x`, `x^2 + y^2 = 4`, `y = x²/2` or LaTeX such as `y = \frac{x}{2}`. Below the open line stands how the formula was understood, with every multiplication. If a formula can mean two things, a note says which one was taken. If it cannot be read, the place is marked, the reason is given, and up to two complete equations are offered. The rules are in [METHODS, section 1.1](../docs/METHODS.md#11-reading-formulas-as-people-write-them).
- **Letters** other than x and y become sliders. A press on the letter with its arrow opens the range.
- **Six equations** with number and colour. A press on the number hides or shows the curve; a hidden one has a ring. The menu of the row opens the details, duplicates, moves and deletes the equation, sends it into space, or copies it as LaTeX.
- **Tiles.** The tinted tiles contain no point of one equation: the selected one, or another one that is shown if the selected one is hidden. "Always show its tiles" in the menu of a row keeps them at one equation. With several equations the button of the tiles carries the number. + and − give the sign of left minus right side; the tints are explained in the details and in the box of the line below the plot. A click on a tile shows its bounds and the range of the function on it, on computers beside the tile and elsewhere in the line, where it covers nothing. Hatched tiles are those on which the formula has no value, such as the left half of `y = ln x`.
- **Poles.** Undecided cells in which the formula may have no value, for example at the poles of `y = tan x`, are drawn as thin lines, and their number is stated.
- **The line below the picture** has one sign, one word and the limits of the word: "Enclosed 99.79 % empty", "Measured max 0.0048, may miss < 0.042", "Enclosed section, surface Measured". A press opens the whole sentences, which the details show as well. Work that takes time has its sign, its share and a button to stop it there, and messages take the place of the words for a moment: Stop stays beside them, the values of a tool and a question come before them, and a message about a fault goes with the next action. Its height does not follow the words, so that they do not change the size of the picture; where they need more rows, in narrow windows and with large text, the line keeps that height.
- **Arrangement.** Bar, sheet with everything that is a formula or a number, picture with its tools in a column beside it, and the line below it. The details are closed at first. On computers and tablets their button in the bar opens them beside the picture, which stays in sight, and the choice is remembered; elsewhere they lie over the page. On phones the tabs of the pictures stand at the lower border, two tools lie over the corner of the picture, and the menu More has all others. Whatever is chosen or pressed has one mark: a tinted ground and a bar.
- **Tools.** Whole curve, zoom in and out, zoom to a rectangle, trace, tiles. Without a pressed tool dragging moves the view. The wheel, two fingers and the arrow keys work as well.
- **Depth.** By itself the plotter goes so deep that a cell is narrower than a pixel of the screen, one step less while something moves; a slow equation gets a quick coarse picture first. A fixed depth from 4 to 12 can be chosen.
- **Four pictures.** The tabs "Plane", "Space", "Simulate" and "Data" change the picture. Each keeps what it has, its view and its moment while another one is open, and the sign of a tab is darker if there is something in it. Only the open picture computes, apart from a search for laws, which goes on.
- **Space.** If the first formula of a project has a z, Space opens by itself, with Undo; beside other equations, and for a formula without z in space, the row offers the other picture with a button. [More below](#space).
- **Simulate.** A system of equations, one per line, with its start values in fields below them. It runs at once; play, scrub, and drag the start or its speed in the picture. [More below](#simulate).
- **Data.** Pairs from a file, pasted, dropped or typed, and "Find law". [More below](#data).
- **Simplify and Derivative** in the menu of an equation or a surface: a shorter form with its steps and its certificate, or the derivative with what it was compared with, below the row, to replace the equation or to stand beside it. [More below](#simplify-and-derivative).
- **Undo** for every change, also of the view, but not for a look at another picture, after deleting, and after another project has taken the place of one with unsaved changes; a message says so then, and the former project comes back with its file. In space, views that follow each other are one step.
- **Settings.** Light, dark or as the system; palettes for high contrast, colour blindness and grey print; own colours with a check of their contrast; size of the text, density, width of the curves. The second page is the check of the device.
- **Help** says on one page what Enclosed, Measured and Preview mean and what each does not say, what the signs in the picture are, how the less usual notations are read, and the keys of the open picture, where there is a keyboard; those of the others are in a fold. "Enclosed and sampled" in it computes on the device how the plotter and a test of the sign draw the same circle. Version and licences stand at its end.
- **Files.** Projects as text ([format](../docs/PROJECT_FORMAT.md)), figures as SVG and PNG with a width in millimetres and an editable caption, undecided cells as CSV, equations as LaTeX, surfaces and slices as STL and OBJ, sections, runs and deviations from a law as CSV. The browser saves by download, the application through the dialog of the system. On computers a figure or a shape and what is saved with it (caption, copy of the project, table, LaTeX) need one dialog: the further files get the name of the first and lie beside it, and one question asks about files that are already there; the key Return keeps them, and Escape saves nothing. On phones the system gives an application access to single files only, so every file has a dialog of its own.
- **Keyboard.** Ctrl K (on Apple systems ⌘ K) lists all commands, F1 opens the help.

The page keeps settings, the present project with its last 50 steps for Undo, and copies of the last eight projects on the device, nowhere else.

## What to try

1. Type an equation of your own into the empty line.
2. Open the example "Elliptic", move the sliders, click a tile, trace the curve.
3. Open Settings, "Device check", and start the check. It compares 34 plots, 32 shapes and 11 runs with the stored ones and measures `sin(x*y) = 0` at depth 8 and a surface with 187,656 triangles. Please note the text for the report, together with the model of the device. The limit in the plan is about 100 ms on the phone.
4. On the phone: rotate it, type with the formula keys and with the letters ("abc"), switch between light and dark, press Back with a menu open and with nothing open, come back, and set a larger font in the settings of the system.
5. Save a project and open it again; export a figure.
6. Open the example "Holes". Turn it with a finger, enlarge it with two, drag the square handle of the section. Note whether it moves smoothly and whether the line says "Preview, fewer triangles" meanwhile.
7. Open the example "4-cube", press Play, and move the slider s.
8. Open the example "Pendulum" in Simulate, press Play, and drag the ring at the start. Open "Lorenz" and read until when both runs agree.
9. Open "Boyle 1662" in Data, press "Find law", then the plus at the law. Note how long the search takes on the phone.
10. Type `y = 1/x - 1/x`, choose "Simplify" in its menu and look at the step; then `y = tan(x)/4` and "Derivative".

## Build it yourself

Needed everywhere: [Rust](https://rustup.rs) 1.100.1, [Node.js](https://nodejs.org) 22.18 or later, and Git 2.29 or later, because the repository uses SHA-256 object names. All commands run in the folder `app`.

```bash
npm ci                     # exact versions of the lockfile; installation scripts are off (.npmrc)
```

| Goal | Also needed | Command |
|---|---|---|
| Web version in `dist/web` | `rustup target add wasm32-unknown-unknown`, Python 3.10 or later, and once `npm run emscripten` | `npm run build:web` |
| Windows installers | Microsoft C++ Build Tools | `npm run tauri build -- --bundles nsis,msi` |
| Linux packages | `libwebkit2gtk-4.1-dev libgtk-3-dev librsvg2-dev patchelf file xdg-utils` | `npm run tauri build -- --bundles deb,appimage` |
| macOS disk image | Xcode, `rustup target add x86_64-apple-darwin aarch64-apple-darwin` | `npm run tauri build -- --target universal-apple-darwin --bundles app,dmg` |
| Android package | Java 17, Android SDK and NDK, `ANDROID_HOME`, `NDK_HOME` | steps of the job `android` in the workflow |
| iOS builds | Mac, Xcode, `brew install xcodegen` | steps of the job `ios` in the workflow |

Every system also needs a compiler for C++20: the C++ Build Tools of Visual Studio 2022, Xcode, the NDK, or GCC 13 on Linux (`sudo apt install g++`). `npm run emscripten` fetches Emscripten 7.0.5 for the web version into `.tools/` (308 MB on Linux, 1.5 GB unpacked) and checks its SHA-256. Nothing outside this folder changes; deleting it removes everything.

The results are in `target/release/bundle`. While building for Windows and Linux, the Tauri program downloads the tools of the installers (NSIS, WiX, linuxdeploy) from GitHub. The Android and Xcode projects are generated into `src-tauri/gen` and not stored in git.

`npm run tauri dev` starts the application with the page from a local server, for development.

## Tests

```bash
cargo test --locked                  # limits, packing, stored plots, shapes and runs with native code
npm run check                        # types and accessibility rules
npm run build:web && npm test        # both engine implementations, drawing, native code against WebAssembly
npm run test:browser                 # in Chromium, also the page of the application with stand-ins for its commands: npx playwright install chromium, or CHROMIUM_PATH=…
npm run test:browser -- FOLDER keyboard   # with pictures, only tests with "keyboard" in the name; "a|b" for several, "single" for those of one size
PART=1/2 npm run test:browser        # the first half; a second process takes PART=2/2
node scripts/android-check.mjs io.github.duhitzaniket.cartesian.trial FOLDER   # installed application on a connected phone or emulator: Back, work in memory, clock and symbols
cargo run --release -p cartesian-bridge --bin check-plots   # stored plots, shapes, runs and searches for laws on this system, with times
```

The browser tests run every flow at 1440 × 900, 1024 × 768, 390 × 844 and 360 × 640 in light and dark, with the rules of [axe](https://github.com/dequelabs/axe-core) for accessibility, with text at 200 %, and with the keyboard alone. `tests/browser-form.mjs` holds the rules of the form for every screen: a greatest number of words, one word of evidence, nothing cut off, nothing over the curve, and a picture that keeps its size. One rule is relaxed for one element: the name of a printed formula is the formula in words, not its letters.

`testdata/plots.txt` holds 34 plots with the number of cells and a fingerprint of all cells. Native code and WebAssembly must reproduce them on every system. 17 of them use only operations that IEEE 754 fixes. The others use sin, cos, exp, ln or general powers from the library of the system, so equality there is an observation. It is not a proof that the libraries agree: moving the results of these functions by one unit in the last place changed none of the 32 plots that the set had then.

`testdata/shapes.txt` does the same for surfaces, sections and polytopes. 22 of the 32 lines use only operations that IEEE 754 fixes and must be equal bit by bit. The others must have the same numbers of vertices, edges and triangles, and lengths, areas and volumes within 1e-11; the reason for this number stands in `bridge/src/stored_shapes.rs`.

`testdata/runs.txt` holds the ends of eleven runs of differential equations. Equal bits cannot be asked for, because the control of the steps uses `pow` of the system. Every number of the last row must agree within 1e-9 of its size, or of 1 if it is smaller, and the steps within 1 percent.

`testdata/certificates.txt` holds the steps of 12 simplified equations. Native code and WebAssembly must make exactly this file, and the job `lean4-axioma` of the workflow `ci.yml` gives it to the Lean program `axioma-check`. Random equations are simplified and derived in `bridge/tests/algebra.rs` and compared with the original at random points: the values by enclosures, the slopes by difference quotients. `CARTESIAN_TEST_SCALE=20 cargo test --release -p cartesian-bridge --test algebra` takes 60,000 of them.

`testdata/laws.txt` holds eleven sets of measured pairs, Boyle's of 1662 and ten synthetic ones, with the answers of the reference in Python. Signs, number of equal laws and, where the data describe one, the first law must be the same on every system, its numbers within the differences that the head of the file names.

Two browser tests drag the plot and move a slider with the processor slowed down four times and print how many pictures came late. The numbers depend on the machine and on what else runs on it; the tests fail if in three runs more than a third is late, or more than a third of the new curves hold up the screen for longer than 16 ms. Two further tests look after every refresh whether the page says something about values or equations that the pixels do not show, one in the plane and one in space.

Another test turns a surface with 187,656 triangles. The machine of the tests has no graphics card, so the browser draws with the processor: about 33 to 45 % of the pictures were late, with and without slowing down. This says nothing about devices with a graphics card, except that the page itself needs little time.

**The picture in space is compared with the mesh.** The test saves the mesh as OBJ, projects all triangles by a calculation of its own from the two angles of the view, and compares them with the pixels of the screen, for four views on two sizes: no pixel of the mesh is missing, and at most ten lie more than a pixel outside it. Another test takes the table of the undecided cells of a section and finds the line of the section over every one of them.

What only a device shows is checked by `scripts/android-check.mjs` in the emulator of the workflow. It changes settings of the device: animations off, no turning by itself, light system. Its answers are played in `tests/android-check.test.ts`, and the changes to the generated Android project are tested in `tests/android.test.ts`.

## Simplify and derivative

Both stand in the menu of an equation and in the list of commands, in the plane and in space. The result opens below its equation: `y = 0   x ≠ 0`, with Replace and Add, and under it the steps as formulas and the certificate as a file, or what the derivative was compared with. It belongs to the text of the equation and goes with the first change of it; sliders do not change it. Nothing of it is in the project before it is taken over, which is one step of Undo. After ten seconds the page gives up a search, and Stop ends one at any time.

- **Simplify** gives a shorter form of `y = f(x)`, `z = f(x, y)` or, for any other equation, of left minus right side, with its steps. Every step is one of the 28 rules of [Abscissa](../engines/abscissa), and this application replays all of them before it returns a result. That is not a check by Lean, which does not run in the application. The steps can be saved as a certificate for the Lean program [`axioma-check`](../docs/ARCHITECTURE.md#5-certificates-and-axioma-check) in the source code.
- **Conditions.** `1/x - 1/x` becomes 0, which has a value at x = 0 where the original has none. The result then says x ≠ 0. For a power with a letter in its exponent, such as xᵃ, the condition is x > 0. That is enough, but for a = 2 not necessary.
- **Shorter on paper.** The engine counts parts of its graph. A form that is longer to read is not offered, and the page says "No shorter form found by ring rules". There are no rules for sin, ln or division.
- **"Shorter", never "simplest".** The rules are those of sums and products. `x/x` and `sin²x + cos²x` stay, and the search ends after 1,024 parts of its graph.
- **Derivative** gives dy/dx, or ∂z/∂x and ∂z/∂y. It has no certificate. It is compared with dual numbers at up to 64 fixed points, and the largest difference is part of the result; a difference above 1e-6 is an error and no result. Points at which rounding alone could change more than the ninth digit are left out, and so are values too small for the numbers of a computer; with fewer than 8 others the result is a Preview. Odd roots such as `cbrt x` are refused, because the rules give no usable formula.
- **Limits.** 400 parts of an equation, 2,000 of a derivative. They count work and not time, so every system gives the same formula and the same steps; only the largest difference of a derivative can depend a little on the system. The slowest request found, the derivative of 98 nested `min`, which is refused in the end, took 2 s natively and 1 s as WebAssembly in Node.js on a laptop with Windows; on a phone nothing was measured.

## How it is built

| Folder | Content |
|---|---|
| `shapes/` | the C++ engines for surfaces, polytopes, simulations and laws: compiled by its build script with the compiler of the system or with Emscripten, behind a safe interface in Rust |
| `bridge/` | Rust, no external crates: unpacks a request, checks it, calls reader and plotter, packs the answer; proposals for equations that cannot be read; the test of the sign in the help; surfaces, sections and polytopes (`space.rs`); simplified and derived equations (`algebra.rs`, [below](#simplify-and-derivative)); systems of differential equations as text (`system.rs`) and their runs (`run.rs`), described in [SIMULATION.md](../docs/SIMULATION.md#8-in-the-application); the search for laws in measured pairs (`laws.rs`, [METHODS, section 14.9](../docs/METHODS.md)); the stored plots, shapes, runs and searches |
| `wasm/` | the bridge as a WebAssembly module without imports |
| `src-tauri/` | the application: a window, the engine behind two commands (`engine.rs`), files behind the dialogs of the system (`files.rs`), title bar and symbols of the system (`look.rs`) |
| `android/` | the activity of the Android application. `scripts/android-prepare.mjs` puts it into the generated project and changes the manifest |
| `src/system/`, `src/back.svelte.ts` | what a window of the system needs from the page; what is open and closed by Back |
| `src/engine/` | the interface `Engine` and its implementations for WebAssembly and native code; a server can be a third one |
| `src/session.svelte.ts` | the state: project, undo, readings, results, files |
| `src/project/`, `src/files/` | project, history, file formats, saving and opening |
| `src/views.ts`, `src/pictures.ts` | what a picture with a view of its own gives to the page (sheet, picture, tools, line, details), and which pictures can be opened |
| `src/simulate/` | systems and runs: what a project file says about them (`system.ts`, `saved.ts`), `follower.ts`, which keeps one run going and hands over its rows, `work.svelte.ts`, the state for the page, `paint.ts`, which draws a path once and then only continues it, `camera.ts` and `columns.ts` for axes with scales of their own, figures, words for warnings and ends, examples |
| `src/data/` | measured pairs in a project (`data.ts`), reading tables from files and pasted text (`table.ts`), the table as it is typed (`rows.svelte.ts`), the state of a search for laws (`work.svelte.ts`), the picture as a list of marks for screen and file (`marks.ts`), its points in the plane (`underlay.ts`), and a law as an equation with sliders (`add-law.ts`) |
| `src/algebra/` | the shorter form and the derivative below an equation: one search at a time and what belongs to which text (`work.svelte.ts`), the block with its steps, F = left − right and the places at which a long formula goes on in the next line (`forms.ts`), entries of menu and commands |
| `src/space/` | the picture in space: `work.svelte.ts` asks the engine (a coarse surface first, then the wanted one, then its measured distance), `camera.ts` holds view and projection, `surface-gl.ts` draws surfaces with WebGL2, `scene.ts`, `axes.ts` and `polytope.ts` make lines and texts for screen, PNG and SVG |
| `src/plot/` | view, drawing on the screen, places of numbers and signs, figures as SVG |
| `src/appearance/` | palettes, contrast, settings. All colours are in `palettes.ts` |
| `src/claims.ts`, `src/line.ts` | what may be said about a result: sign, word, limits and sentences for plots, surfaces, shapes, sections, runs, laws and derivatives; and what of it stands in the line below the picture |
| `src/parts/` | the parts of the page; `icons.ts` holds the drawn signs |
| `icon/` | the logo in all forms. `scripts/logo.mjs` is its only source: `npm run logo` draws everything again, with a drawing of its own for every small size. `npm run icons`, which needs no browser, makes the files of the systems from it |

- **Results.** Every result carries the kind of evidence (Enclosed, Measured or Preview), method, settings, version of the engine, place and time. Plots are "Enclosed". The test of the sign in the help is labelled "Sampled". Runs, laws and derivatives are "Measured" or a "Preview". No JavaScript computes a curve.
- **Domain.** The engine excludes a tile if the formula is defined at no point of it; this is a sound statement and part of "Enclosed". It also says for every undecided cell whether the formula is certainly defined on all of it ([METHODS, section 4](../docs/METHODS.md)).
- **The drawing hides no marked cell.** Every pixel that a marked cell touches gets the full colour of a curve that marks it, whatever the width of the lines. Where several curves mark the same pixels, their colours alternate in stripes. Axes, numbers, tiles and the lines of the trace lie below the curves; the numbers of the curves and the box of a tile are put where no curve is, and without such a place the values stand in the line below. Two things can lie over a curve: the buttons over the plot on phones, and the box of the line while the user has it open. Tests compare the pixels with the cells, in Node.js for six curves and in the browser for four.
- **While something moves.** As soon as the view or a value changes, the line below the picture is empty and the page states nothing about "this view" until the picture on the screen belongs to it and has been at rest for a moment. That is asked of the canvas and not of the results, so a picture that is still being made is not described. The finished picture follows the finger at once and is replaced when a new result is there; parts for which a result is on its way have squares. If a slider moves, the curve lags behind by about a tenth of a second on ordinary computers, and longer on slow ones or beside other work. A picture that takes long is made in parts over several refreshes, while the former one stays, and what is left after 60 ms at once. With a window of 1600 × 1000 at two pixels per unit and the processor slowed down four times the longest delay was 216 to 365 ms in three runs. While somebody types, the picture and the sliders stay as they were until a pause of 600 ms; the line and the sign of the equation are empty at once. A curve that is older, or whose equation can no longer be read, is dotted in grey and loses the word "Enclosed", its number and its tiles, and the description of the picture says what it is. On a screen with one pixel per unit the curves are drawn twice as fine at rest and every pixel takes the mean, so a line has no steps and no cell is left out. The numbers of the axes stand at their ticks; one that a curve covers is left out, and which ones those are is decided at rest only. At most one picture is drawn per refresh of the screen, and on a device that cannot keep up the moving picture has one pixel per unit.
- **Slow plots.** A plot that takes longer than about 60 ms starts with a quick picture of depth 8. This picture always runs to its end, so the page follows a movement also with slow equations; the deep plot begins at rest and is given up if something changes.
- **Limits.** 1,000 characters, 100 nested levels, depth 12. They do not make every plot fast: the slowest equation found so far, with 99 general powers, took about 50 seconds at depth 11 on a computer. Ordinary equations take milliseconds. A depth chosen by the application ends earlier where most of the view stays undecided. A table of cells has at most a million lines.
- **Several plots at once.** Up to three, one less than the device has processors, and never two for the same equation. Formulas are read beside them and never wait. "Stop" ends all running plots, also in the application: the plotter asks before every tile whether its result is still wanted.
- **Files.** The page of the application has no access to files. It hands content and a proposed name to `save_files` or `save_project` and gets text from `open_file`; the user chooses the place in the dialog of the system, which belongs to the window. Without a dialog of their own are written only a project into the file that was chosen for it, and, on computers, files that belong to a chosen one, with the same name beside it. An opened file counts as chosen only after the page could read it. On computers a file is written beside the old one and then takes its place, so that a failure leaves the old one. The dialogs come from `tauri-plugin-dialog`; its commands and those of `tauri-plugin-fs` are not open to the page and are removed from the build.
- **Closed to the network.** The content security policy allows only parts of the application itself, the window cannot leave its page, and the page may call only the eleven commands of `build.rs`, one of them on Android only, where it may also listen to the Back button. There is no update check and no telemetry. On Android the network permission is removed.
- **Android.** The page answers Back all the time: it closes what was opened last, or asks `MainActivity.kt` to put the application into the background. It once listened only while something was open, so that the system could show its preview of the home screen; in the emulator Back then sometimes left the application although something was open. The preview is therefore missing. Before the page is there, the system handles Back; Android would then finish an application that was not started from the home screen, and `MainActivity.kt` puts it into the background instead. If Android ends it there to free memory, the steps for Undo come back from the device, the name of the file does not. The page gets the part of the window that bars, cutout and keyboard leave free, whatever the version of the web view. With a keyboard attached to the phone by cable or radio, the first letter typed there can open the keyboard of the system beside the keys for formulas; Back then closes one after the other. Seen in the emulator; the page does not ask for that keyboard.
- **What Back closes.** Whatever was opened last: a menu, a dialog, the range of a slider, the keys and the open line, a tool, the box of a tile, a section that the user has switched on (switching it on again brings back its plane), a shape that turns by itself, a run that plays, the numbers of a point. A section that came with a file or with Undo is part of the project and stays. Going from the plane into space is a choice and nothing that Back undoes.
- **Words and pixels in space.** The line, its sentences, signs in the list, numbers and description speak of the result whose picture is on the screen. While a new surface is drawn they still describe the former one, if it belongs to the same formula, values and box; otherwise nothing is stated for that moment.
- **Bars of the system.** The page says which mode was chosen, which colour stands at the bars and whether white or black is readable on it. Android colours clock, symbols and navigation bar after that colour. On iOS the clock follows the mode, so with own colours that are dark in the light mode it is hard to read. Windows and macOS colour the title bar after the mode; under Linux it depends on the desktop. Checked by a test so far: what the page says, and, in the emulator, what Android shows.
- **Words and room.** All sentences of evidence are made in `src/claims.ts`, from a result and nothing else, and its tests compare them with results of the engines: no limit of a former text is missing, and none is stronger. In the line no word is cut off; on phones the limits take two lines, and only on the narrowest phones and with large text the button for the details gives way, which the box of the line and the menu More have too. The arrangement of the page follows the width of the window in relation to the text, including the standard font of the browser. The numbers of the axes stand at their ticks or are left out. If an axis would have fewer than two that way, all of its numbers stand at the opposite border, and if that is full of curves as well, inside the plot, each at the end of a tick that reaches from the border to it. In a view that is so full that this fails too, the line below the plot names the view in place of the empty share; the details name it always.
- **Fonts.** Source Sans 3 for text and STIX Two Math for formulas, both under the SIL Open Font License 1.1, are part of the application. Formulas are MathML; a web view without it shows them in one line.
- **Separate from the engines.** `app/Cargo.toml` is a workspace of its own. The workspace at the root keeps its zero external crates. The third-party parts are listed with versions and licences in [THIRD_PARTY.md](THIRD_PARTY.md); `npm run licences` refuses unknown licences and an outdated list. The tools that make the packages add further parts, named in the last section of that file. The AppImage has the most, about 170 files of the Linux distribution on which it was built. A list of them lies beside it, and one of the Android libraries beside the APK.

## Space

**Surfaces.** z = f(x, y), or any equation in x, y and z such as `x^2 + y^2 + z^2 = 9`, with the same reading, errors and sliders as in the plane. Colour by height or one colour, opacity, contours, grid lines or the triangles themselves. A coarse surface appears at once, the wanted one after it, then its measured distance to the formula. Longer work shows its progress and can be stopped.

**What a surface claims.** It is computed at the points of a grid and joined by triangles. It is therefore a Preview, or Measured if the distance between triangles and formula was measured at test points, and never Enclosed. The page says in sentences what can be missing:

- For z = f(x, y), whatever is narrower than a cell: a peak, a crack or a step.
- For F(x, y, z) = 0, parts smaller than a cell, and parts of any size on which F does not change its sign or which lie closer together than a cell. A sphere given as `(x^2+y^2+z^2-9)^2 = 0` is not found at all, like the circle in the help by a test of the sign. After the distance, interval arithmetic therefore examines all cells away from the triangles. Either it excludes them all, and parts can be missing only in cells with triangles and in those that touch them, or the page gives the number of cells that are left, with a place. The method is in [METHODS, section 10](../docs/METHODS.md#10-surface-meshes).

Where z = f(x, y) has no value, as outside the circle of a hemisphere, the edge is looked for between the points of the grid. If the graphics are too slow, a moving picture has fewer triangles, and the page says that too. It compares with the pace of the screen at rest and tries the fine picture again after four seconds.

**Box.** x and y are chosen by the user, -5 to 5 at first. The heights of z = f(x, y) are chosen from the surface when a formula changes, not when a slider moves; near a pole they cover most of the values and not all. Axes as a box, as a cross or none. Lengths are equal on all axes; only a box more than three times as high as wide, or with one side more than ten times as long as another, is fitted at first. Then the picture, the description and the caption of a figure say so, for example "z drawn at 1/6 of its height", and one press makes the scales equal.

**View.** Dragging turns, Shift or the right button moves, the wheel or two fingers enlarge towards the pointer. The z axis always points up in the picture, so no order of turns tilts it. Standard views are in a menu, on the keys x, y, z and 0, and on the cross of the axes, where a second press looks from the other end. The way to another view is shown in a fifth of a second, except with reduced motion. The middle of the box stays in the middle, and every standard view shows all of it. An enlarged picture turns about the point of the surface that was taken hold of; where no number of an axis is left, a bar gives a length. The finished mesh lies on the graphics card; a test counts that turning sends no job to the engine.

**Section.** A plane x, y or z = constant, or any plane a x + b y + c z = d, by number, slider or handle. While it moves, a dotted line shows the cut of the triangles (Preview). At rest the plotter encloses the exact curve, also in a slanted plane, and its cells are drawn in space and as a flat picture (Enclosed). In a slanted plane the two directions are rounded to double precision, and the curve is enclosed in the plane with these rounded directions. Cut faces of closed surfaces are hatched. Switched off and on again, the section has its old place. Its colour is one that no surface has. The table of the cells of a slanted section names origin and directions of its two coordinates.

**Shapes.** Cube, simplex and cross-polytope in four to ten dimensions, and the 24-, 120- and 600-cell, as projection and as slice. `max(|x|, |y|, |z|, |w|) = 1` is recognised as a cube. Corners nearer to the plane of a slice than 3e-7 of the size count as lying in it, because angles have six decimals; at every mark of the slider the slice therefore has the corners of the exact one. A slice that contains a cell is that cell. A shape turns in chosen planes by dragging, by slider and by Play, which moves smoothly also with reduced motion, because somebody has asked for it. Surfaces and shapes are not drawn together: the chosen entry of the list decides.

**Without WebGL2, or after the graphics card was reset,** the surface is drawn with fewer triangles by the simple drawing of the browser, and the page says so. A figure of a surface cannot be saved then; 3D files and tables can.

**Limits.** Nothing is limited by a fixed size except the fields of the page: 500 cells per side and ten dimensions. The memory is estimated before the work and computed before it is taken; above 1 GB the page says how much is needed, keeps a coarser surface and goes on if the user agrees. The web version can address 4 GB at most. A shape cannot be interrupted while it is computed.

**Files.** OBJ has all digits. STL has seven; far from the origin the page says so and offers to move the shape there.

**Not there yet:** the edge of the domain for F(x, y, z) = 0, where a surface can end up to a cell early; reading a point on a surface with its slopes, measuring distances, curves in space, PDF.

How the C++ code gets into the application on every system is decided in [ADR-010](../docs/ADRS/ADR-010-cpp-engines-in-the-application.md).

## Simulate

**A system** is text, one line per equation, start value, definition or condition ([SIMULATION.md](../docs/SIMULATION.md#8-in-the-application)). An equation has a number if the picture shows its value as a curve of this colour over the time. Start values that no line gives are fields with names such as x(0) below the equation; every other letter has a slider. An error stands at its line, and the other lines keep their place. Several lines can be pasted at once.

**The picture** shows the path of the run up to the present moment in colour and the rest as a thin line. Both axes can show the time, any unknown and any definition that changes, and over the time several at once; x and y of a place have equal scales, everything else a scale of its own. Arrows of direction are there where every place has one, and only their direction is a result. The start and the arrow of its speed can be dragged, or moved by the arrow keys. The view follows a new system and not a value, unless the path leaves it; one that somebody has chosen stays. While somebody types, nothing in the picture moves until a pause of 600 ms. On phones the view keeps the path and its handles out from under the tools.

| Line | Meaning |
|---|---|
| solid, in colour | played |
| solid, thin and grey | computed, not played yet |
| dashed | both runs disagree from there on |
| dotted, grey | the run before the last change; nothing is stated about it |

**What a run claims.** Never Enclosed. Every run is compared with a finer one: Measured with the largest difference, or Preview with the time up to which both agree. The difference is no bound of the error. The line that joins the rows is compared as well: if the solution leaves it by more than 1 % of a range, as an oscillation does that is faster than the rows, the run is a Preview with "rows too far apart". How a run ended stands in the line, and the time ends there. While a value moves only the weak word Preview is there, because nothing is compared.

**Saving.** A project file holds system, values, axes, view and the state of the run, which goes on where it was, also if it was halted. Another version or system refuses that state; the page says so and computes the run again. The comparison is never saved, so no file can make a run Measured. The copy on the device has no state, and the run is computed again after a reload.

**Limits.** 20,000 rows. Ordinary differential equations only. Pictures of three unknowns show two of them.

## Data

**Pairs** x, y and perhaps the standard uncertainty of y come from a file (CSV, TSV or text), from the clipboard, by a drop on the window, or are typed. A table that can be read in one way is taken at once; otherwise the page asks which columns are meant and what a comma means, and names the lines that it leaves out. At most 10,000.

**Laws.** "Find law" looks through about 870 forms, without a network. The laws that the data do not separate come first, the others stand behind one line. Every law has its R² and the sign of its limits in its row, and the word in the line: rms, σ unknown, little explained, few points, constants not fixed, a point far off, laws alike, and "other forms can fit" where there is no other limit. Without uncertainties even noise can come back as a law, so nearly every law carries a warning. If no law describes the data, none is shown before somebody asks for the closest ones, and those are dotted. The search was tried on synthetic data and has no independent test.

**Numbers** that are typed are shown as they were read, 1,234 as 1.234 with a message. Tab goes to the next number, and Alt and Delete take a row away. A table with words in some of its cells is shown before it is taken, with the rows that are left out for them. Rows that lack a number are kept with the copy on the device.

**The picture** has the points as rings over the curve, with bars of uncertainty up to 2,000 points, the curve at less strength beyond the data, and below it what the law leaves over, as the engine gives it. "Draw the law in the plane" makes an equation with sliders at the fitted numbers; the points are drawn there as well, below the curve, and a tool hides them. The plane has one scale for both axes, so data whose x and y differ by powers of ten look flat there.

**Not saved** are the laws, like all results. They are found again by "Find law".

## Differences from the approved design

- The number of a curve stands beside it and not on it, and the explanation of the tiles is in the details and in the box of the line. Both would otherwise cover marked cells.
- The views Explore and Checks, the tools Point and Measure, PDF and copying the figure are not shown, because they do not exist.
- A sixth curve colour was added: plum in light, lime in dark mode.
- The range of a slider opens with its letter. On tablets and phones the slider has a line of its own, because a finger needs a longer way than a mouse.
- Hatched tiles, thin lines at poles and the choice "As fine as the screen" are new; the design had no function with a limited domain.
- On phones the plot takes the room that the list leaves, instead of two fifths of the window.
- The frame of the keyboard focus lies around the plot and not inside it, where it would cover marked cells.
- The logo is the letter alone on ink black; the design showed an earlier one.
- A formula with z opens the picture in space by itself only if it is the only equation of the plane. Otherwise the page offers it, so that nobody loses the picture that he is looking at. In the plane, z stays a letter with a slider.
- The mesh of z = f(x, y) has two numbers of cells, because its heights are computed and not looked for.
- On phones the choice between projection and slice stands in the picture.
- New are the choices of lines on a surface, opacity, box and cells, the button "Add a shape", Play, and what dragging turns.
- The picture keeps its size while it turns. In the design it was fitted again in every direction, which looks like breathing.
- The numbers of the flat section stand outside it, where they cover no cell. A long formula goes on in the next line before a sign.
