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

`gas.csv` holds one pair x, y per line and, if known, the standard uncertainty of y as a third column. Columns are separated by commas, semicolons or white space; with semicolons a comma is a decimal comma. Text after `#` and one line of names are skipped. The answer is a list of laws with J, the deviation and the constants, and a sentence if the data do not separate the first ones.

For WebAssembly compile `src/laws.cpp` with Emscripten, C++ exceptions enabled, for example `em++ -std=c++23 -O3 -fwasm-exceptions -sALLOW_MEMORY_GROWTH=1`. The test program runs in Node.js if the state file is embedded.
