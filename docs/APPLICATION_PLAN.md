# Plan for the application

Plan of 28 December 2026. When it was written, only throwaway trials existed. No dates are promised. Phases 4b and 4c were added on the same day. Phases 1 to 3 and 4b have begun: the application is in [`app/`](../app/README.md), and its state is recorded in entries 044 to 055 of the [research log](RESEARCH_LOG.md) and in [HANDOFF.md](../HANDOFF.md). Since 1 January 2027 parts of 4c, 5 and 6 exist below the page ([state](#state-of-1-january-2027)).

**[T]** means tested during the preparation of this plan or counted from stored results. The programs of these trials are not in the repository. **[S]** means from a source (section 9).

## 1. The plan in short

The engines do what the documents claim. The application around them is missing. It is built in steps, and each ends with something that can be tried:

1. a trial on the laptop and the phone of the maintainer;
2. a first release with one excellent view, the plotter;
3. "Find a formula";
4. checked simplification and the pendulum. This is version 1.0.

The paper comes last.

## 2. Where the project stands

| Part | State | Missing for the application |
|---|---|---|
| Rust: algebra, plots | Finished; 138 tests pass [T] | A callable interface; normal formula input |
| C++: simulations, relativity | Finished; 12 of 12 suites pass [T] | Most solvers cannot be called from outside |
| Lean: rules and checker | Finished; tested automatically | Packaging |
| Models, prover | Runs finished; several goals missed, which is a result | Nothing for the first release |
| Studio | A demonstration | Six labs calculate in JavaScript, not in the engines |
| Windows, macOS, phones | The Rust engines pass a compile check for all of them [T] | Everything else: nothing was ever run there |

- **Formula input is the weakest point.** It rejects `y = 2x`, `sin(2x)`, `tan(x)` and `x²`, and reads `xy` as one name. [T]
- **The plotter runs as WebAssembly**, a format that browsers execute. All 36 test plots matched the normal build exactly. It ran on a server, not on a phone. [T]
- **Rust is not faster than the present JavaScript on simple curves.** It accepts free formulas. [T]

## 3. Decisions for the maintainer

Already decided: five systems; offline first; macOS and iOS built now, signed later; a server later; paper last. The table lists the questions with the recommendation of this plan.

| # | Question | Recommendation | Cost |
|---|---|---|---|
| 1 | Second copy of the model weights and once-only test reports? | Yes, this week, outside the present Drive account | About 2.4 GB, time of the maintainer |
| 2 | Tauri 2 with Svelte and TypeScript? | Yes. It uses each system's web view and links the Rust code | No fee; the interface will contain third-party code |
| 3 | May the network be optional? | Yes. The trained classical method comes first | Changes the original aim; see phase 5 |
| 4 | Unsigned Windows downloads at first? | Yes, clearly described | Windows warns. With Smart App Control on, it blocks the program completely [S1] |
| 5 | Google Play? | Later. Start with a direct download | $25 once; 12 testers for 14 days [S2] |
| 6 | Apple membership? | Not now | $99 a year [S3]. Until then, iPhone users get the web version |
| 7 | Edit the public issues and milestones? | Yes: correct them, close dropped goals, add "Application 1.0" | People who follow them are notified |
| 8 | Who tests the first version? | Five students or researchers, found by the maintainer | Time of the maintainer |

## 4. Phases

"Cloud" means servers. The next phase starts only when the gate is met. Phase 0 runs beside phase 1.

| Phase | What can be opened at the end | Needs | Size | Gate |
|---|---|---|---|---|
| 0. Secure and design | Second copy; corrected documents; screens for approval | Maintainer, cloud | Small | Checksums agree; the maintainer approves the screens |
| 1. Trial | One engine plot on a laptop, a phone and a web page | Cloud, laptop, phone | Medium | See 5.1 |
| 2. Core | New test versions: first normal formulas, then equal results everywhere, then speed | Cloud, laptop, phone | Medium | See 5.2 |
| 3. Graph view | The new interface with one excellent view | Cloud, maintainer, testers | Large | Four of five testers plot their own equation within two minutes, without help |
| 4. First release | Downloads and a web version | Cloud, laptop, phone | Medium | See below |
| 4b. Space view | A surface such as z = sin(x)·cos(y), a sphere or a 4D cube that can be turned, enlarged and cut with mouse or finger | Cloud, laptop, phone | Medium | Smooth turning on the laptop and the phone; the shape matches the mesh tests of the engine |
| 4c. Simulate | A view in which users type their own equations and run them: systems of differential equations of any size, mechanics, fields on grids in one to three dimensions, light and particles in an own spacetime. Results move in the Graph and Space views | Cloud, laptop | Large | Known solutions are reproduced with the expected order; a long run can be paused, saved and continued |
| 5. Find a formula | Points give a short list of formulas with their errors | Cloud, laptop, phone | Large | See below |
| 6. Version 1.0 | Simplification checked by Lean; the pendulum from the C++ engine; a manual | Cloud, laptop, phone | Large | The pendulum matches the engine's tests |
| Later, one by one | Images of black holes, more equation types, calculation on graphics cards; the server; the network experiment | Cloud, Colab | Large each | A decision of the maintainer each time; the server needs a security review and a cost estimate |
| Last. Paper | Text from the finished version | Cloud, maintainer | Medium | Every number comes from the ledger |

**Phase 4: the release.** Windows and the web version must be ready; Linux and Android follow when they pass. macOS and iOS are complete but unsigned builds, marked "not tested on a real device". GitHub's servers offer the iPhone simulator [S4].

Before release:

- a clean Windows computer installs it, works offline, saves, reopens and exports;
- a second installer works without internet (about 127 MB larger [S1]);
- the Android signing key is stored in two safe places; without it, installed copies cannot be updated;
- "Check for updates" only opens the download page; there is no account and no telemetry, and a privacy text says so;
- all licences, fonts included, are in the application;
- the name "Cartesian" is checked, because other software companies hold trademarks on it [S5];
- the version number is new: `0.7.0-alpha` contains withdrawn statements.

Then an application for free Windows signing (SignPath) follows, which reportedly requires an existing release.

**Phase 5: why the classical method leads.** For physical laws, all classical methods together recover 3,453 of 3,640 stored test records. The network adds 2. Even with the correct structure given, only 3,467 count [T]. These records had been seen before, so this is only a guide.

**This evidence does not cover ordinary functions and curves, which people will draw.** The network found 7 of 100 known functions that the classical program Operon missed. For new kinds of functions, the network found none of 100 and Operon 28 [T]. A simple list was never tested on these records. So:

1. Laws first: measured trajectories, then field equations.
2. For functions and curves, compare list, Operon and a small network on new development records, with limits set before looking. Ship what wins, even if it is the network.
3. Hand-drawn sketches only after a test with real drawings. None exists yet.

The gate for laws, on validation records:

- at least 535 of 540 field equations;
- at least 262 of 300 known trajectories;
- at least 190 of 300 trajectories whose own structure was removed from training;
- the same choices as the Python version;
- under 50 MB; at most 0.2 s on the laptop and 1 s on the phone (median).

A trial reached 265 and 199 trajectories [T], but one setting was chosen on those same records. The limits therefore check the programming, not the quality. If two laws fit equally well, the application shows both.

**The network experiment, later.** On problems too large to list, the classical method is compared alone, with network proposals, and with proposals from trained statistics, in equal computing time. The network stays only if, on at least 1,000 fresh records and in two separate trainings, it finds at least 2 percentage points more laws than the classical method (exact paired test, p < 0.05) and 1 point more than the trained statistics. The limit is two weeks. Otherwise the work stops and the negative result is recorded.

## 5. The first three pieces of work

### 5.1 Trial on real devices

1. A small window: one equation, one engine plot. A Linux trial already ran [T].
2. GitHub builds it for Windows, Android, Linux and the web. This shows whether its tools accept the format of the repository (SHA-256).
3. The maintainer installs it on the laptop and the phone, and moves, zooms, types and rotates.
4. Measure sin(xy) = 0 at depth 8, the normal detail. The server needs about 4 ms [T].
5. Beside this: macOS and iOS builds, and the C++ tests on Windows and macOS. The plotter needs no C++, so C++ problems cannot delay the first release.

**Go on** if it installs on both devices, typing works, and the phone needs less than about 100 ms. **Otherwise:** Android gets the web version; Linux gets another frame (Electron).

### 5.2 The core

1. **Formula input.** Accept `2x`, `sin 2x`, `sin^2 x`, `tan`, `|x|`, `x²`, `π` and ordinary LaTeX. Always show "Read as: …". Errors name the place.
2. **One mathematics library.** Today sin, cos, exp and ln come from each system, and only Linux was tested. One open-source library is copied into the repository, after a check of its licence. With it, normal and WebAssembly builds agreed in 1.4 million values [T]. Rust and C++ must change together, or their exact agreement breaks.
3. **One interface** for all engine calls. Every result carries its method, settings, version and kind of evidence.
4. **Speed and safety.** A memory fix makes plots 1.3 to 1.5 times faster [T]. Limit nested brackets; very deep ones stop the WebAssembly version [T].

**Done when** all five systems (iOS in the simulator) and WebAssembly give the same stored plots and pass the accuracy tests.

The Lean checker waits for phase 6. A WebAssembly trial gave the same verdicts on 20,000 certificates [T]. It is an unofficial build, so automatic tests must repeat this.

### 5.3 Screens and Graph view

1. The first drafts say "Proved empty". No plot may say "proved": write "Empty", with a link to the assumptions.
2. Build the Graph view: up to six expressions, sliders, pinch zoom, keyboard use, undo. Appearance: light, dark or as the system; ready palettes; own colours, checked for contrast and saved as a file.
3. Use three words everywhere: **Enclosed** (the true curve lies inside the marked cells), **Measured** (an error was measured), **Preview** (only sampled).
4. Save projects in an open text format. Export SVG, PNG and CSV.

Import of measured points comes with phase 5; PDF and LaTeX export, dragging a curve, sound and command search come later.

**Done when** the gate of phase 3 is met, no "Enclosed" result is calculated in JavaScript, and a test shows that the drawing hides no marked cell.

### 5.4 The server, later

- It runs the same engine library behind an encrypted web interface, as one package for a laptop, a home computer or a small rented machine. It can also deliver the web version.
- The application works without it. Settings has one empty field for an address; there is no online/offline switch on the main screen. Each result says where it was calculated. If the server does not answer, the device does the work or says that the job is too large.
- Each device is paired once by a code and gets its own key, which can be withdrawn. Jobs have limits on size, time and number, and run without access to files. Input is not stored unless the user asks for it.
- It starts in a private network. It goes public only after a separate security review and a cost estimate.
- The present Studio server has no login and must never be put on the internet.

### 5.5 What universities need

| Need | Phase |
|---|---|
| Open project files; every result with method, settings and version | 3 |
| Vector figures (SVG) and data (CSV) | 3 |
| Installer without account, tracking or internet; privacy text; licences | 4 |
| Keyboard use, contrast and screen reader support (WCAG 2.2 AA) | 3, checked again in 4 |
| Import of measurements | 5 |
| Manual with worked examples, validation report from the ledger, citation text, PDF and LaTeX export | 6 |
| Command line for repeated work | exists for single expressions; extended in 6 |
| Silent installation for IT departments (MSI, deb) | 6 |
| Listening to a curve; quiet sounds, off at first on computers | after the Graph view is accepted |

## 6. What is not done

| Not done | Reason |
|---|---|
| A hybrid built around the 46-million-parameter network | On laws it adds 2 of 3,640 and a 177 MB file |
| 40 GB data sets, 10M corpus, 65M prover, more 3D equations | Neither the application nor the paper needs them |
| The breadth of MATLAB or Mathematica | Too much for one person |

## 7. Record now, write later

**Before results are seen (this cannot be repaired later):**

- Register fresh test records before scoring: generator version, seeds, number, methods, scoring, stop rule. Exclude old records. Keep answers in separate files.
- Fix the scoring for all methods. The present common refit rejects correct answers: one method scores 687 of 811 with it and 785 with its own constants. Report both.
- Write down all limits and the testers' tasks. Measure the old Studio before replacing it.

**As it happens:** decisions with reasons, failures, changed numbers, device and version for each timing. The numbers behind phase 5 are exploratory.

**Start early:** ask a teacher or known author for an arXiv endorsement. A university address alone is no longer enough for new authors [S6].

**Before the paper:** PySR, public benchmarks and one registered test on fresh records.

## 8. Risks

| Risk | Answer |
|---|---|
| The work grows too large | Windows and web first; everything after 1.0 is a separate decision |
| Linux graphics can fail [S7] | Simple 2D drawing as the base |
| "Enclosed" is wrong on some system | One library, tests everywhere. The error bound of sin, cos, exp and ln stays an assumption: sampled, not proved |
| Formula search disappoints on real data | Show errors and alternatives; do not promise every formula |
| Android tightens its rules in 2027 | A free account covers up to 50 devices; wider distribution costs $25 [S2] |
| Third-party parts get security holes | Few parts, a monthly check |

## 9. Sources and open points

Read on 28 December 2026:

- [S1] Tauri: [Windows signing](https://raw.githubusercontent.com/tauri-apps/tauri-docs/v2/src/content/docs/distribute/Sign/windows.mdx), [Windows installer](https://raw.githubusercontent.com/tauri-apps/tauri-docs/v2/src/content/docs/distribute/windows-installer.mdx).
- [S2] Google, through search extracts: [testing rule](https://support.google.com/googleplay/android-developer/answer/14151465), [fee](https://support.google.com/googleplay/android-developer/answer/6112435). Read directly: [developer verification](https://developer.android.com/developer-verification/guides/faq).
- [S3] [Tauri on Apple signing](https://raw.githubusercontent.com/tauri-apps/tauri-docs/v2/src/content/docs/distribute/Sign/ios.mdx).
- [S4] [GitHub macOS image](https://github.com/actions/runner-images/blob/main/images/macos/macos-26-arm64-Readme.md). Standard servers are [free for public repositories](https://github.com/github/docs/blob/main/content/billing/concepts/product-billing/github-actions.md).
- [S5] [One US trademark entry](https://trademarks.justia.com/859/04/cartesian-85904153.html), from a search extract.
- [S6] [arXiv, 10 December 2025](https://blog.arxiv.org/arxiv/2025/12/10/updated-endorsement-policy-for-arxiv-mathematics), for mathematics. The extension to all fields in January 2026 comes from search extracts.
- [S7] [Tauri on Linux graphics](https://raw.githubusercontent.com/tauri-apps/tauri-docs/v2/src/content/docs/develop/debug/linux-graphics.md).

**Not confirmed:** anything on a phone, Windows, macOS or a real graphics card; the SignPath conditions; the licence of the mathematics library; the formula search outside Python.

**Guesses:** all sizes, the phone limits, the two-minute test, and writing the formula search in Rust instead of C++.

## Addition of 28 December 2026: motion

The Simulate view shows motion, not only curves: objects are launched by dragging an arrow (place, speed, direction), move live with trail and arrows for velocity and force, and equations can be changed while they run. Many particles at once, vector fields as arrows and as flowing particles, a camera that follows, export as video. A trial with the real solver as WebAssembly exists outside the repository.

## State of 1 January 2027

No gate of the phases below is met. Simulate and Data have a view since 2 January 2027; simplification has none yet.

| Phase | Exists, natively and as WebAssembly | Missing |
|---|---|---|
| 4c. Simulate | Systems of ordinary differential equations as text, runs that are compared with a finer run, pause, saving and continuing, arrows of the direction field (entry 052) | Fields, many particles, a Hamiltonian as input, own spacetimes, changes during a run |
| 5. Find a formula | Laws from measured pairs, tables from files and pasted text (entry 054) | Trajectories and fields, about which the gate speaks; the comparison on the validation records. The limit of 0.2 s is missed: a search takes 0.3 to 10 s on a laptop. No phone was measured |
| 6. Version 1.0 | Simplification with steps, conditions and a certificate as a file, and derivatives (entry 053), and their view | A check by Lean in the application; the run of the workflow that gives 12 stored certificates to Lean; the manual |
