// What the C library of Emscripten expects from its environment. With these two functions the module needs no imports.
// The memory is grown in one place only: the allocator of the C library, which Rust uses as well (app/wasm/src/lib.rs).
// Two allocators would each take the memory after the last page for their own.
#include <cstddef>

extern "C" {

[[noreturn]] void _abort_js() { __builtin_trap(); }

/// Called when the heap has to reach `wanted` bytes. Returns 0 if the browser refuses.
int emscripten_resize_heap(size_t wanted) {
    constexpr size_t page = 65536;
    const size_t present = __builtin_wasm_memory_size(0) * page;
    if (wanted <= present) {
        return 1;
    }
    // At least an eighth more than now, because growing can copy the whole memory; exactly as asked if that is refused.
    const size_t needed = (wanted - present + page - 1) / page;
    const size_t ample = needed > present / page / 8 ? needed : present / page / 8;
    const auto grow = [](size_t pages) { return __builtin_wasm_memory_grow(0, pages) != static_cast<size_t>(-1); };
    return grow(ample) || grow(needed) ? 1 : 0;
}

} // extern "C"
