#pragma once

// Internal header: persistent thread pool for row-partitioned matrix products.
// Kept separate from implicate_rt.cpp so that the test suite can stress it directly.

#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <mutex>
#include <system_error>
#include <thread>
#include <vector>

#if defined(__x86_64__) || defined(_M_X64) || defined(__i386__)
#include <immintrin.h>
#endif

namespace cartesian::implicate::detail {

inline void cpu_relax() noexcept {
#if defined(__x86_64__) || defined(_M_X64) || defined(__i386__)
    _mm_pause();
#endif
}

/// Fork-join pool in which each worker has its own mailbox.
///
/// Invariant: the job fields are written only while no worker is reading them. A worker reads them only
/// after its own `Slot::generation` has been advanced, which `parallel_rows` does for exactly the
/// workers that take part in a job, and `parallel_rows` does not return before each of these has
/// decremented `remaining_`, which is a worker's last access to the job. A worker that does not take
/// part is not notified and therefore cannot observe a job at all.
///
/// The pool runs one job at a time. A call made while a job is running (from another user thread, or
/// from inside a job) executes its rows on the calling thread.
class RowThreadPool {
public:
    static constexpr size_t kMinRowsPerChunk = 32;

    static RowThreadPool& instance() {
        static RowThreadPool pool;
        return pool;
    }

    RowThreadPool() = default;
    RowThreadPool(const RowThreadPool&) = delete;
    RowThreadPool& operator=(const RowThreadPool&) = delete;

    ~RowThreadPool() {
        stop_.store(true, std::memory_order_seq_cst);
        for (const auto& slot : slots_) {
            wake(*slot);
        }
        for (const auto& slot : slots_) {
            slot->thread.join();
        }
    }

    [[nodiscard]] size_t num_workers() const noexcept { return slots_.size(); }

    /// Call `fn(begin, end)` on disjoint ranges that cover `[0, total_rows)`. `fn` must not throw.
    template <typename Fn>
    void parallel_rows(size_t total_rows, uint32_t num_threads, const Fn& fn) {
        size_t n_chunks = std::min<size_t>(num_threads, total_rows / kMinRowsPerChunk);
        if (n_chunks <= 1 || busy_.exchange(true, std::memory_order_acquire)) {
            fn(size_t{0}, total_rows);
            return;
        }
        n_chunks = std::min(n_chunks, ensure_workers(n_chunks - 1) + 1);

        const size_t active = n_chunks - 1;
        job_context_ = &fn;
        job_invoke_ = [](const void* context, size_t r0, size_t r1) { (*static_cast<const Fn*>(context))(r0, r1); };
        job_total_ = total_rows;
        job_chunk_ = (total_rows + n_chunks - 1) / n_chunks;
        remaining_.store(active, std::memory_order_relaxed);
        for (size_t i = 0; i < active; ++i) {
            wake(*slots_[i]);
        }

        fn(size_t{0}, std::min(total_rows, job_chunk_));

        for (uint32_t spin = 0; remaining_.load(std::memory_order_acquire) != 0; ++spin) {
            if (spin < kSpinIterations) {
                cpu_relax();
            } else {
                std::this_thread::yield();
            }
        }
        busy_.store(false, std::memory_order_release);
    }

private:
    static constexpr uint32_t kSpinIterations = 20000;

    struct alignas(64) Slot {
        std::atomic<uint64_t> generation{0};
        std::atomic<bool> sleeping{false};
        std::mutex mutex;
        std::condition_variable cv;
        std::thread thread;
    };

    /// Advance the slot's generation and wake its worker if it sleeps. The generation store and the
    /// `sleeping` load are sequentially consistent, and so are the `sleeping` store and the generation
    /// load in `wait_for_work`. Hence either this thread sees `sleeping`, or the worker sees the new
    /// generation before it blocks.
    static void wake(Slot& slot) {
        slot.generation.fetch_add(1, std::memory_order_seq_cst);
        if (slot.sleeping.load(std::memory_order_seq_cst)) {
            const std::lock_guard<std::mutex> lock(slot.mutex);
            slot.cv.notify_one();
        }
    }

    static uint64_t wait_for_work(Slot& slot, uint64_t seen) {
        for (uint32_t spin = 0; spin < kSpinIterations; ++spin) {
            const uint64_t g = slot.generation.load(std::memory_order_acquire);
            if (g != seen) {
                return g;
            }
            cpu_relax();
        }
        std::unique_lock<std::mutex> lock(slot.mutex);
        slot.sleeping.store(true, std::memory_order_seq_cst);
        slot.cv.wait(lock, [&] { return slot.generation.load(std::memory_order_seq_cst) != seen; });
        slot.sleeping.store(false, std::memory_order_relaxed);
        return slot.generation.load(std::memory_order_acquire);
    }

    /// Called with `busy_` held. Returns the number of workers available, which is less than `count` only
    /// if the system refuses to create more threads.
    size_t ensure_workers(size_t count) {
        while (slots_.size() < count) {
            try {
                auto slot = std::make_unique<Slot>();
                slots_.reserve(slots_.size() + 1);
                const size_t index = slots_.size();
                slot->thread = std::thread([this, index, s = slot.get()] { worker_loop(index, *s); });
                slots_.push_back(std::move(slot));
            } catch (const std::system_error&) {
                break;
            }
        }
        return std::min(count, slots_.size());
    }

    void worker_loop(size_t index, Slot& slot) {
        uint64_t seen = 0;
        for (;;) {
            seen = wait_for_work(slot, seen);
            if (stop_.load(std::memory_order_acquire)) {
                return;
            }
            const size_t r0 = std::min(job_total_, (index + 1) * job_chunk_);
            const size_t r1 = std::min(job_total_, r0 + job_chunk_);
            if (r0 < r1) {
                job_invoke_(job_context_, r0, r1);
            }
            remaining_.fetch_sub(1, std::memory_order_release);
        }
    }

    std::vector<std::unique_ptr<Slot>> slots_;
    const void* job_context_ = nullptr;
    void (*job_invoke_)(const void*, size_t, size_t) = nullptr;
    size_t job_total_ = 0;
    size_t job_chunk_ = 0;
    std::atomic<size_t> remaining_{0};
    std::atomic<bool> busy_{false};
    std::atomic<bool> stop_{false};
};

} // namespace cartesian::implicate::detail
