# Implicate laws

Ranked lists of laws for measured data, in C++23 without external libraries, threads and global state. The method is described in [METHODS.md, section 14.9](../../docs/METHODS.md#149-hybrid-method); the reference in Python is [`hybrid.py`](../../research-ai/cartesian_ai/hybrid.py).

| File | Content |
|---|---|
| `include/cartesian/laws.h` | C interface |
| `src/laws.cpp` | the engine; the only file that an application needs beside the header |
| `src/main.cpp` | command line `implicate_laws` |
| `src/test_laws.cpp` | tests without Python, run by CTest |
| `data/hybrid_state.txt` | what was learned from the training corpora: shares, constants and starts of the structures, and the rules. A text file, written by `hybrid_state.py` and read by both programs. It is the only trained file in git, because the engine and its tests need it; it holds statistics and no records |

```bash
cmake -S . -B build && cmake --build build --target implicate_laws
build/engines/implicate-laws/implicate_laws engines/implicate-laws/data/hybrid_state.txt --points gas.csv
```

`gas.csv` holds one pair x, y per line and, if known, the standard uncertainty of y as a third column. Columns are separated by commas, semicolons or white space; with semicolons a comma is a decimal comma. Text after `#` and one line of names are skipped. The answer is a list of laws with J, the deviation, the share of the variation that is explained, and the constants, and a note if no law of the list describes the data, if one point decides, if the points are few, or if the data do not separate the first laws.

For applications: `cartesian_laws_described` returns 0 if the first law does not describe the data. Then show the notice and do not present the law as a result. Show the explained share beside every formula. `cartesian_laws_suspect` names a point that decides, with the law that follows without it. Trajectories need p = dq/dt in the units of q and t. The time for measured pairs hardly grows above 500 points; that for trajectories grows in proportion to their number. Every call reports its progress and can be cancelled.

To draw a law of measured pairs take `cartesian_laws_text`: `formula` has six digits, which moves the curve, and for an offset such as 1700000195 names another function. `explained` is 1 as soon as the deviations are below 2·10⁻⁶ of the largest |y|, also where they are a large part of the variation; subtract a constant from such data first. `cartesian_laws_residuals` gives the deviation of every point, `cartesian_laws_signs` the facts of the notice as bits.

For WebAssembly compile `src/laws.cpp` with Emscripten, C++ exceptions enabled, for example `em++ -std=c++23 -O3 -fwasm-exceptions -sALLOW_MEMORY_GROWTH=1`. The test program runs in Node.js if the state file is embedded.
