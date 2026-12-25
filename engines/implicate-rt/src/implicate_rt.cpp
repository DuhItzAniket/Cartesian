#include "cartesian/implicate_rt.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstring>
#include <fstream>
#include <functional>
#include <limits>
#include <mutex>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>
#include <thread>

namespace cartesian::implicate {

namespace {

constexpr char kCtsnMagic[8] = {'C', 'T', 'S', 'N', 'v', '0', '0', '1'};
constexpr float kLayerNormEps = 1e-5f;

void write_u32_le(std::ostream& out, uint32_t v) {
    const uint8_t b[4] = {
        static_cast<uint8_t>(v & 0xFFu),
        static_cast<uint8_t>((v >> 8) & 0xFFu),
        static_cast<uint8_t>((v >> 16) & 0xFFu),
        static_cast<uint8_t>((v >> 24) & 0xFFu),
    };
    out.write(reinterpret_cast<const char*>(b), 4);
}

void write_u64_le(std::ostream& out, uint64_t v) {
    uint8_t b[8];
    for (int i = 0; i < 8; ++i) {
        b[i] = static_cast<uint8_t>((v >> (8 * i)) & 0xFFu);
    }
    out.write(reinterpret_cast<const char*>(b), 8);
}

uint32_t read_u32_le(std::istream& in) {
    uint8_t b[4]{};
    if (!in.read(reinterpret_cast<char*>(b), 4)) {
        throw std::runtime_error("Unexpected EOF while reading u32 from .ctsn file");
    }
    return static_cast<uint32_t>(b[0]) |
           (static_cast<uint32_t>(b[1]) << 8) |
           (static_cast<uint32_t>(b[2]) << 16) |
           (static_cast<uint32_t>(b[3]) << 24);
}

uint64_t read_u64_le(std::istream& in) {
    uint8_t b[8]{};
    if (!in.read(reinterpret_cast<char*>(b), 8)) {
        throw std::runtime_error("Unexpected EOF while reading u64 from .ctsn file");
    }
    uint64_t v = 0;
    for (int i = 0; i < 8; ++i) {
        v |= (static_cast<uint64_t>(b[i]) << (8 * i));
    }
    return v;
}

inline float silu(float x) noexcept {
    return x / (1.0f + std::exp(-x));
}

inline float gelu_exact(float x) noexcept {
    constexpr float kInvSqrt2 = 0.7071067811865475244f;
    return 0.5f * x * (1.0f + std::erff(x * kInvSqrt2));
}

/// Apply LayerNorm along the last dimension of a `[seq_len, dim]` buffer.
void layer_norm(
    const float* x,
    const float* gamma,
    const float* beta,
    float* out,
    size_t seq_len,
    size_t dim) noexcept {
    for (size_t t = 0; t < seq_len; ++t) {
        const float* xr = x + t * dim;
        float* orow = out + t * dim;
        float mean = 0.0f;
        for (size_t d = 0; d < dim; ++d) {
            mean += xr[d];
        }
        mean /= static_cast<float>(dim);

        float var = 0.0f;
        for (size_t d = 0; d < dim; ++d) {
            const float diff = xr[d] - mean;
            var += diff * diff;
        }
        var /= static_cast<float>(dim);
        const float inv_std = 1.0f / std::sqrt(var + kLayerNormEps);

        for (size_t d = 0; d < dim; ++d) {
            orow[d] = (xr[d] - mean) * inv_std * gamma[d] + beta[d];
        }
    }
}

/// Linear layer: out[T, out_dim] = x[T, in_dim] * weight[out_dim, in_dim]^T + bias[out_dim] (bias optional).
void linear_forward(
    const float* x,
    const float* weight,
    const float* bias,
    float* out,
    size_t seq_len,
    size_t in_dim,
    size_t out_dim) noexcept {
    for (size_t t = 0; t < seq_len; ++t) {
        const float* xr = x + t * in_dim;
        float* orow = out + t * out_dim;
        for (size_t o = 0; o < out_dim; ++o) {
            const float* wr = weight + o * in_dim;
            float acc = bias ? bias[o] : 0.0f;
            for (size_t i = 0; i < in_dim; ++i) {
                acc += xr[i] * wr[i];
            }
            orow[o] = acc;
        }
    }
}

/// Lightweight persistent std::thread pool for row-partitioned GEMV (zero external deps).
/// Uses brief atomic spin-wait before condvar sleep to achieve sub-microsecond barrier latency.
class RowThreadPool {
public:
    static RowThreadPool& instance() {
        static RowThreadPool pool;
        return pool;
    }

    void ensure_workers(uint32_t total_threads) {
        const size_t need_workers = (total_threads > 1) ? static_cast<size_t>(total_threads - 1) : 0;
        std::lock_guard<std::mutex> lk(mu_);
        while (workers_.size() < need_workers) {
            const size_t wid = workers_.size();
            workers_.emplace_back([this, wid]() { worker_loop(wid); });
        }
    }

    template <typename Fn>
    void parallel_rows(size_t total_rows, uint32_t num_threads, Fn&& fn) {
        const uint32_t hw = std::max<uint32_t>(1u, num_threads);
        if (hw <= 1 || total_rows < 64) {
            fn(0, total_rows);
            return;
        }
        ensure_workers(hw);

        const size_t n_chunks = std::min<size_t>(hw, total_rows / 32);
        if (n_chunks <= 1) {
            fn(0, total_rows);
            return;
        }

        const size_t active_workers = n_chunks - 1;
        const size_t chunk_sz = (total_rows + n_chunks - 1) / n_chunks;
        std::function<void(size_t, size_t)> task_fn = [&](size_t r0, size_t r1) { fn(r0, r1); };

        current_task_ = &task_fn;
        current_total_ = total_rows;
        current_chunk_ = chunk_sz;
        current_active_ = active_workers;
        remaining_.store(active_workers, std::memory_order_release);
        generation_.fetch_add(1, std::memory_order_release);
        if (sleeping_workers_.load(std::memory_order_acquire) > 0) {
            std::lock_guard<std::mutex> lk(mu_);
            cv_work_.notify_all();
        }

        // Calling thread executes chunk 0 immediately
        const size_t c0_end = std::min(total_rows, chunk_sz);
        if (c0_end > 0) {
            fn(0, c0_end);
        }

        // Spin briefly for workers to complete chunks 1..active_workers
        while (remaining_.load(std::memory_order_acquire) != 0) {
            // Busy-wait on active short GEMV chunks (<50 us)
        }
    }

    ~RowThreadPool() {
        {
            std::lock_guard<std::mutex> lk(mu_);
            stop_.store(true, std::memory_order_release);
            generation_.fetch_add(1, std::memory_order_release);
        }
        cv_work_.notify_all();
        for (std::thread& t : workers_) {
            if (t.joinable()) t.join();
        }
    }

private:
    RowThreadPool() = default;

    void worker_loop(size_t wid) {
        uint64_t seen_gen = 0;
        for (;;) {
            // Brief spin to catch back-to-back GEMV calls without futex sleep/wake latency
            uint64_t g = generation_.load(std::memory_order_acquire);
            for (int spin = 0; g == seen_gen && spin < 20000; ++spin) {
                if (stop_.load(std::memory_order_relaxed)) return;
                g = generation_.load(std::memory_order_acquire);
            }
            if (g == seen_gen) {
                std::unique_lock<std::mutex> lk(mu_);
                sleeping_workers_.fetch_add(1, std::memory_order_acq_rel);
                cv_work_.wait(lk, [&]() {
                    return stop_.load(std::memory_order_acquire) ||
                           generation_.load(std::memory_order_acquire) != seen_gen;
                });
                sleeping_workers_.fetch_sub(1, std::memory_order_acq_rel);
                g = generation_.load(std::memory_order_acquire);
            }
            if (stop_.load(std::memory_order_acquire)) return;
            seen_gen = g;

            if (wid < current_active_) {
                const size_t r0 = (wid + 1) * current_chunk_;
                const size_t r1 = std::min(current_total_, r0 + current_chunk_);
                if (r0 < r1 && current_task_) {
                    (*current_task_)(r0, r1);
                }
                remaining_.fetch_sub(1, std::memory_order_release);
            }
        }
    }

    std::mutex mu_;
    std::condition_variable cv_work_;
    std::vector<std::thread> workers_;
    std::function<void(size_t, size_t)>* current_task_ = nullptr;
    size_t current_total_ = 0;
    size_t current_chunk_ = 0;
    size_t current_active_ = 0;
    std::atomic<size_t> remaining_{0};
    std::atomic<size_t> sleeping_workers_{0};
    std::atomic<uint64_t> generation_{0};
    std::atomic<bool> stop_{false};
};

/// Per-row symmetric INT8 weight + dynamic per-token INT8 activation GEMV (int32 accumulation):
///   out[t, o] = (x_scale * w_scale[row_offset + o]) * sum_i (qx[i] * qw[row_offset + o, i]) + bias[o].
void linear_forward_i8(
    const float* x,
    const QuantizedTensorI8& qw,
    size_t row_offset,
    const float* bias,
    float* out,
    size_t seq_len,
    size_t in_dim,
    size_t out_dim,
    uint32_t num_threads = 1) {
    const int8_t* wbase = qw.data.data() + row_offset * in_dim;
    const float* sbase = qw.scales.data() + row_offset;
    std::vector<int8_t> qx(in_dim);

    for (size_t t = 0; t < seq_len; ++t) {
        const float* xr = x + t * in_dim;
        float max_abs = 0.0f;
        for (size_t i = 0; i < in_dim; ++i) {
            const float a = std::abs(xr[i]);
            if (a > max_abs) max_abs = a;
        }
        const float x_scale = (max_abs > 1e-12f) ? (max_abs / 127.0f) : 1.0f;
        const float inv_x = (max_abs > 1e-12f) ? (127.0f / max_abs) : 0.0f;
        for (size_t i = 0; i < in_dim; ++i) {
            const long qv = std::lrintf(xr[i] * inv_x);
            qx[i] = static_cast<int8_t>(std::clamp(qv, -127L, 127L));
        }

        float* orow = out + t * out_dim;
        const int8_t* qxp = qx.data();
        auto compute_range = [&](size_t r0, size_t r1) {
            for (size_t o = r0; o < r1; ++o) {
                const int8_t* wr = wbase + o * in_dim;
                int32_t acc = 0;
                for (size_t i = 0; i < in_dim; ++i) {
                    acc += static_cast<int32_t>(qxp[i]) * static_cast<int32_t>(wr[i]);
                }
                orow[o] = static_cast<float>(acc) * (x_scale * sbase[o]) + (bias ? bias[o] : 0.0f);
            }
        };

        if (num_threads > 1 && out_dim * in_dim >= 400000) {
            RowThreadPool::instance().parallel_rows(out_dim, num_threads, compute_range);
        } else {
            compute_range(0, out_dim);
        }
    }
}

void ffn_gelu_i8(
    const float* x,
    const QuantizedTensorI8& w1,
    const float* b1,
    const QuantizedTensorI8& w2,
    const float* b2,
    float* out,
    size_t seq_len,
    size_t d_model,
    size_t d_ff,
    uint32_t num_threads = 1) {
    std::vector<float> hidden(seq_len * d_ff);
    linear_forward_i8(x, w1, 0, b1, hidden.data(), seq_len, d_model, d_ff, num_threads);
    for (float& v : hidden) {
        v = gelu_exact(v);
    }
    linear_forward_i8(hidden.data(), w2, 0, b2, out, seq_len, d_ff, d_model, num_threads);
}

/// Thread-parallel FP32 linear forward for large encoder matmuls (`seq_len * in_dim * out_dim >= 500000`).
void linear_forward_mt(
    const float* x,
    const float* weight,
    const float* bias,
    float* out,
    size_t seq_len,
    size_t in_dim,
    size_t out_dim,
    uint32_t num_threads) {
    if (num_threads <= 1 || seq_len * in_dim * out_dim < 500000) {
        linear_forward(x, weight, bias, out, seq_len, in_dim, out_dim);
        return;
    }
    RowThreadPool::instance().parallel_rows(out_dim, num_threads, [&](size_t r0, size_t r1) {
        for (size_t t = 0; t < seq_len; ++t) {
            const float* xr = x + t * in_dim;
            float* orow = out + t * out_dim;
            for (size_t o = r0; o < r1; ++o) {
                const float* wr = weight + o * in_dim;
                float acc = bias ? bias[o] : 0.0f;
                for (size_t i = 0; i < in_dim; ++i) {
                    acc += xr[i] * wr[i];
                }
                orow[o] = acc;
            }
        }
    });
}

/// Multi-Head Attention supporting both self-attention (causal or bidirectional) and cross-attention.
/// Follows PyTorch `nn.MultiheadAttention` packed `in_proj_weight` `[3*d_model, d_model]` layout:
///   rows `[0..D)` -> Q, `[D..2D)` -> K, `[2D..3D)` -> V.
void multihead_attention(
    const float* query,
    size_t q_len,
    const float* kv,
    size_t kv_len,
    const float* in_proj_w,
    const float* in_proj_b,
    const float* out_proj_w,
    const float* out_proj_b,
    float* out,
    size_t d_model,
    size_t n_heads,
    bool causal,
    uint32_t num_threads = 1) {
    const size_t head_dim = d_model / n_heads;
    const float scale = 1.0f / std::sqrt(static_cast<float>(head_dim));

    std::vector<float> q_proj(q_len * d_model);
    std::vector<float> k_proj(kv_len * d_model);
    std::vector<float> v_proj(kv_len * d_model);

    linear_forward_mt(query, in_proj_w, in_proj_b, q_proj.data(), q_len, d_model, d_model, num_threads);
    linear_forward_mt(kv, in_proj_w + d_model * d_model, in_proj_b + d_model, k_proj.data(), kv_len, d_model, d_model, num_threads);
    linear_forward_mt(kv, in_proj_w + 2 * d_model * d_model, in_proj_b + 2 * d_model, v_proj.data(), kv_len, d_model, d_model, num_threads);

    std::vector<float> ctx(q_len * d_model, 0.0f);
    std::vector<float> scores(kv_len, 0.0f);

    for (size_t h = 0; h < n_heads; ++h) {
        const size_t h_off = h * head_dim;
        for (size_t qi = 0; qi < q_len; ++qi) {
            const float* qvec = q_proj.data() + qi * d_model + h_off;
            const size_t max_k = causal ? std::min(kv_len, qi + 1) : kv_len;

            float max_score = -std::numeric_limits<float>::infinity();
            for (size_t ki = 0; ki < max_k; ++ki) {
                const float* kvec = k_proj.data() + ki * d_model + h_off;
                float dot = 0.0f;
                for (size_t d = 0; d < head_dim; ++d) {
                    dot += qvec[d] * kvec[d];
                }
                const float s = dot * scale;
                scores[ki] = s;
                if (s > max_score) {
                    max_score = s;
                }
            }

            float sum_exp = 0.0f;
            for (size_t ki = 0; ki < max_k; ++ki) {
                const float e = std::exp(scores[ki] - max_score);
                scores[ki] = e;
                sum_exp += e;
            }
            const float inv_sum = (sum_exp > 0.0f) ? (1.0f / sum_exp) : 0.0f;

            float* cvec = ctx.data() + qi * d_model + h_off;
            for (size_t ki = 0; ki < max_k; ++ki) {
                const float w = scores[ki] * inv_sum;
                const float* vvec = v_proj.data() + ki * d_model + h_off;
                for (size_t d = 0; d < head_dim; ++d) {
                    cvec[d] += w * vvec[d];
                }
            }
        }
    }

    linear_forward_mt(ctx.data(), out_proj_w, out_proj_b, out, q_len, d_model, d_model, num_threads);
}

/// Single-query multi-head attention against pre-projected K/V buffers `[kv_len, d_model]`.
void multihead_attention_single_query_cached(
    const float* q_proj,
    const float* k_proj,
    const float* v_proj,
    size_t kv_len,
    const float* out_proj_w,
    const float* out_proj_b,
    float* out,
    size_t d_model,
    size_t n_heads,
    std::vector<float>& ctx_scratch,
    std::vector<float>& scores_scratch) noexcept {
    const size_t head_dim = d_model / n_heads;
    const float scale = 1.0f / std::sqrt(static_cast<float>(head_dim));

    ctx_scratch.assign(d_model, 0.0f);
    if (scores_scratch.size() < kv_len) {
        scores_scratch.resize(kv_len);
    }

    for (size_t h = 0; h < n_heads; ++h) {
        const size_t h_off = h * head_dim;
        const float* qvec = q_proj + h_off;

        float max_score = -std::numeric_limits<float>::infinity();
        for (size_t ki = 0; ki < kv_len; ++ki) {
            const float* kvec = k_proj + ki * d_model + h_off;
            float dot = 0.0f;
            for (size_t d = 0; d < head_dim; ++d) {
                dot += qvec[d] * kvec[d];
            }
            const float s = dot * scale;
            scores_scratch[ki] = s;
            if (s > max_score) {
                max_score = s;
            }
        }

        float sum_exp = 0.0f;
        for (size_t ki = 0; ki < kv_len; ++ki) {
            const float e = std::exp(scores_scratch[ki] - max_score);
            scores_scratch[ki] = e;
            sum_exp += e;
        }
        const float inv_sum = (sum_exp > 0.0f) ? (1.0f / sum_exp) : 0.0f;

        float* cvec = ctx_scratch.data() + h_off;
        for (size_t ki = 0; ki < kv_len; ++ki) {
            const float w = scores_scratch[ki] * inv_sum;
            const float* vvec = v_proj + ki * d_model + h_off;
            for (size_t d = 0; d < head_dim; ++d) {
                cvec[d] += w * vvec[d];
            }
        }
    }

    linear_forward(ctx_scratch.data(), out_proj_w, out_proj_b, out, 1, d_model, d_model);
}

void ffn_gelu(
    const float* x,
    const float* w1,
    const float* b1,
    const float* w2,
    const float* b2,
    float* out,
    size_t seq_len,
    size_t d_model,
    size_t d_ff,
    uint32_t num_threads = 1) {
    std::vector<float> hidden(seq_len * d_ff);
    linear_forward_mt(x, w1, b1, hidden.data(), seq_len, d_model, d_ff, num_threads);
    for (float& v : hidden) {
        v = gelu_exact(v);
    }
    linear_forward_mt(hidden.data(), w2, b2, out, seq_len, d_ff, d_model, num_threads);
}

void add_inplace(std::vector<float>& dst, const std::vector<float>& src) noexcept {
    for (size_t i = 0; i < dst.size(); ++i) {
        dst[i] += src[i];
    }
}

} // namespace

// ============================================================================
// GrammarTokenizer (292-token vocabulary + O(1) arity automaton)
// ============================================================================

GrammarTokenizer::GrammarTokenizer() {
    vocab_.reserve(kVocabSize);

    // 11 Task/Special tokens (IDs 0..10)
    const std::array<const char*, 11> task_tokens = {
        "<PAD>",
        "<BOS>",
        "<EOS>",
        "<TASK:SKETCH_2D>",
        "<TASK:DATA_REG>",
        "<TASK:IMPLICIT_2D>",
        "<TASK:SDF_3D>",
        "<TASK:PDE_DISCOVER>",
        "<TASK:LAGRANGIAN>",
        "<TASK:INTEGRATE>",
        "<TASK:LEAN_TACTIC>",
    };
    for (const char* t : task_tokens) {
        vocab_.emplace_back(t);
    }

    // 7 Binary ops (IDs 11..17)
    const std::array<const char*, 7> binary_ops = {"+", "-", "*", "/", "^", "min", "max"};
    for (const char* op : binary_ops) {
        vocab_.emplace_back(std::string("OP:") + op);
    }

    // 10 Unary ops (IDs 18..27)
    const std::array<const char*, 10> unary_ops = {
        "neg", "sin", "cos", "exp", "ln", "sqrt", "abs", "sq", "diff_x", "diff_t"};
    for (const char* op : unary_ops) {
        vocab_.emplace_back(std::string("OP:") + op);
    }

    // 16 Variables (IDs 28..43)
    const std::array<const char*, 16> vars = {
        "x", "y", "z", "w", "t", "q", "dq", "p", "m", "k", "c0", "c1", "c2", "c3", "pi", "e"};
    for (const char* v : vars) {
        vocab_.emplace_back(std::string("VAR:") + v);
    }

    // 33 Small ints (IDs 44..76)
    for (int i = -16; i <= 16; ++i) {
        vocab_.emplace_back("INT:" + std::to_string(i));
    }

    // 2 Float signs (IDs 77..78)
    vocab_.emplace_back("F:+");
    vocab_.emplace_back("F:-");

    // 100 Mantissa Hi (IDs 79..178)
    for (int i = 0; i < 100; ++i) {
        char buf[16];
        std::snprintf(buf, sizeof(buf), "MH:%02d", i);
        vocab_.emplace_back(buf);
    }

    // 100 Mantissa Lo (IDs 179..278)
    for (int i = 0; i < 100; ++i) {
        char buf[16];
        std::snprintf(buf, sizeof(buf), "ML:%02d", i);
        vocab_.emplace_back(buf);
    }

    // 13 Exponents (IDs 279..291)
    for (int e = -6; e <= 6; ++e) {
        char buf[16];
        std::snprintf(buf, sizeof(buf), "E:%+d", e);
        vocab_.emplace_back(buf);
    }
}

void GrammarTokenizer::apply_grammar_mask(
    std::vector<float>& logits,
    const GrammarState& state,
    int32_t remaining_budget) noexcept {
    constexpr float kNegInf = -std::numeric_limits<float>::infinity();
    const uint32_t vocab = static_cast<uint32_t>(logits.size());

    for (uint32_t id = 0; id < vocab; ++id) {
        bool allowed = false;
        if (state.done) {
            allowed = (id == kPadId);
        } else if (state.float_phase == 1) {
            allowed = is_mh(id);
        } else if (state.float_phase == 2) {
            allowed = is_ml(id);
        } else if (state.float_phase == 3) {
            allowed = is_exp(id);
        } else if (state.open_slots == 0) {
            allowed = (id == kEosId);
        } else {
            if (is_leaf(id)) {
                allowed = true;
            } else if (is_float_sign(id) && remaining_budget >= state.open_slots + 3) {
                allowed = true;
            } else if (is_unary(id) && remaining_budget >= state.open_slots + 1) {
                allowed = true;
            } else if (is_binary(id) && remaining_budget >= state.open_slots + 2) {
                allowed = true;
            }
        }
        if (!allowed) {
            logits[id] = kNegInf;
        }
    }
}

GrammarState GrammarTokenizer::step_grammar(const GrammarState& state, uint32_t token_id) noexcept {
    if (token_id == kEosId) {
        return GrammarState{.open_slots = 0, .float_phase = 0, .done = true};
    }
    if (state.float_phase == 1) {
        return GrammarState{.open_slots = state.open_slots, .float_phase = 2, .done = false};
    }
    if (state.float_phase == 2) {
        return GrammarState{.open_slots = state.open_slots, .float_phase = 3, .done = false};
    }
    if (state.float_phase == 3) {
        return GrammarState{.open_slots = state.open_slots - 1, .float_phase = 0, .done = false};
    }
    if (is_float_sign(token_id)) {
        return GrammarState{.open_slots = state.open_slots, .float_phase = 1, .done = false};
    }
    if (is_binary(token_id)) {
        return GrammarState{.open_slots = state.open_slots + 1, .float_phase = 0, .done = false};
    }
    if (is_unary(token_id)) {
        return GrammarState{.open_slots = state.open_slots, .float_phase = 0, .done = false};
    }
    if (is_leaf(token_id)) {
        return GrammarState{.open_slots = state.open_slots - 1, .float_phase = 0, .done = false};
    }
    return state;
}

bool GrammarTokenizer::verify_sequence(const std::vector<uint32_t>& token_ids) noexcept {
    if (token_ids.size() < 4) {
        return false;
    }
    if (token_ids[0] != kBosId) {
        return false;
    }
    if (token_ids[1] < kTaskSketch2D || token_ids[1] > kTaskLeanTactic) {
        return false;
    }

    GrammarState state{};
    for (size_t i = 2; i < token_ids.size(); ++i) {
        const uint32_t id = token_ids[i];
        if (state.done) {
            if (id != kPadId) {
                return false;
            }
            continue;
        }
        if (state.float_phase == 1) {
            if (!is_mh(id)) return false;
        } else if (state.float_phase == 2) {
            if (!is_ml(id)) return false;
        } else if (state.float_phase == 3) {
            if (!is_exp(id)) return false;
        } else if (state.open_slots == 0) {
            if (id != kEosId) return false;
        } else {
            if (!(is_leaf(id) || is_float_sign(id) || is_unary(id) || is_binary(id))) {
                return false;
            }
        }
        state = step_grammar(state, id);
    }
    return state.done && state.open_slots == 0 && state.float_phase == 0;
}

const std::string& GrammarTokenizer::token_name(uint32_t id) const {
    if (id >= vocab_.size()) {
        throw std::out_of_range("Token ID out of GrammarTokenizer vocabulary range");
    }
    return vocab_[id];
}

std::string GrammarTokenizer::format_tokens(const std::vector<uint32_t>& token_ids) const {
    std::ostringstream oss;
    for (size_t i = 0; i < token_ids.size(); ++i) {
        if (i > 0) oss << ' ';
        oss << token_name(token_ids[i]);
    }
    return oss.str();
}

// ============================================================================
// CartesiaNetRuntime (.ctsn v1 binary loader/saver + C++23 forward pass)
// ============================================================================

const TensorF32& CartesiaNetRuntime::require_tensor(const std::string& name) const {
    const auto it = tensors_.find(name);
    if (it == tensors_.end()) {
        throw std::runtime_error("Missing required tensor in .ctsn model: " + name);
    }
    return it->second;
}

const TensorF32* CartesiaNetRuntime::find_tensor(const std::string& name) const noexcept {
    const auto it = tensors_.find(name);
    return (it == tensors_.end()) ? nullptr : &it->second;
}

const QuantizedTensorI8& CartesiaNetRuntime::require_qtensor(const std::string& name) const {
    const auto it = quantized_i8_.find(name);
    if (it == quantized_i8_.end()) {
        throw std::runtime_error("Missing quantized INT8 tensor (call quantize_weights_int8() first): " + name);
    }
    return it->second;
}

const QuantizedTensorI8* CartesiaNetRuntime::find_qtensor(const std::string& name) const noexcept {
    const auto it = quantized_i8_.find(name);
    return (it == quantized_i8_.end()) ? nullptr : &it->second;
}

void CartesiaNetRuntime::quantize_weights_int8() {
    quantized_i8_.clear();
    for (const std::string& name : tensor_order_) {
        const TensorF32& t = tensors_.at(name);
        if (t.shape.size() != 2) {
            continue;
        }
        const uint32_t rows = t.shape[0];
        const uint32_t cols = t.shape[1];
        QuantizedTensorI8 qt;
        qt.rows = rows;
        qt.cols = cols;
        qt.data.resize(static_cast<size_t>(rows) * static_cast<size_t>(cols));
        qt.scales.resize(rows);

        for (uint32_t r = 0; r < rows; ++r) {
            const float* row_ptr = t.data.data() + static_cast<size_t>(r) * cols;
            float max_abs = 0.0f;
            for (uint32_t c = 0; c < cols; ++c) {
                const float a = std::abs(row_ptr[c]);
                if (a > max_abs) {
                    max_abs = a;
                }
            }
            const float scale = (max_abs > 1e-12f) ? (max_abs / 127.0f) : 1.0f;
            const float inv_scale = (max_abs > 1e-12f) ? (127.0f / max_abs) : 0.0f;
            qt.scales[r] = scale;

            int8_t* q_row = qt.data.data() + static_cast<size_t>(r) * cols;
            for (uint32_t c = 0; c < cols; ++c) {
                const long qv = std::lrintf(row_ptr[c] * inv_scale);
                const long clamped = std::clamp(qv, -127L, 127L);
                q_row[c] = static_cast<int8_t>(clamped);
            }
        }
        quantized_i8_.emplace(name, std::move(qt));
    }
}

size_t CartesiaNetRuntime::fp32_weight_bytes() const noexcept {
    size_t total = 0;
    for (const auto& [name, t] : tensors_) {
        (void)name;
        total += t.data.size() * sizeof(float);
    }
    return total;
}

size_t CartesiaNetRuntime::int8_weight_bytes() const noexcept {
    size_t total = 0;
    for (const auto& [name, t] : tensors_) {
        const auto qit = quantized_i8_.find(name);
        if (qit != quantized_i8_.end()) {
            total += qit->second.data.size() * sizeof(int8_t) +
                     qit->second.scales.size() * sizeof(float);
        } else {
            total += t.data.size() * sizeof(float);
        }
    }
    return total;
}

void CartesiaNetRuntime::infer_numeric_geometry() {
    if (const TensorF32* freqs = find_tensor("num_embed.freqs")) {
        if (!freqs->shape.empty() && freqs->shape[0] > 0) {
            num_fourier_bands_ = freqs->shape[0];
        }
    }
    if (const TensorF32* w0 = find_tensor("num_embed.proj.0.weight")) {
        if (w0->shape.size() == 2) {
            const uint32_t feat_dim = w0->shape[1];
            const uint32_t denom = 1u + 2u * num_fourier_bands_;
            if (denom > 0 && (feat_dim % denom) == 0) {
                num_numeric_dims_ = feat_dim / denom;
            }
        }
    }
}

CartesiaNetRuntime CartesiaNetRuntime::load_ctsn(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        throw std::runtime_error("Failed to open .ctsn file for reading: " + path);
    }

    char magic[8]{};
    if (!in.read(magic, 8) || std::memcmp(magic, kCtsnMagic, 8) != 0) {
        throw std::runtime_error("Invalid .ctsn magic header in file: " + path);
    }

    CtsnConfig cfg{};
    cfg.version = read_u32_le(in);
    cfg.vocab_size = read_u32_le(in);
    cfg.d_model = read_u32_le(in);
    cfg.n_heads = read_u32_le(in);
    cfg.enc_layers = read_u32_le(in);
    cfg.dec_layers = read_u32_le(in);
    cfg.d_ff = read_u32_le(in);
    cfg.max_seq_len = read_u32_le(in);
    cfg.num_tensors = read_u32_le(in);

    if (cfg.version != 1) {
        throw std::runtime_error("Unsupported .ctsn version: " + std::to_string(cfg.version));
    }
    if (cfg.d_model == 0 || cfg.n_heads == 0 || (cfg.d_model % cfg.n_heads) != 0) {
        throw std::runtime_error("Invalid .ctsn d_model / n_heads configuration");
    }

    CartesiaNetRuntime rt;
    rt.cfg_ = cfg;
    rt.tensor_order_.reserve(cfg.num_tensors);

    for (uint32_t idx = 0; idx < cfg.num_tensors; ++idx) {
        const uint32_t name_len = read_u32_le(in);
        std::string name(name_len, '\0');
        if (name_len > 0 && !in.read(name.data(), static_cast<std::streamsize>(name_len))) {
            throw std::runtime_error("Unexpected EOF while reading tensor name");
        }

        const uint32_t ndim = read_u32_le(in);
        std::vector<uint32_t> shape(ndim);
        uint64_t expected_numel = (ndim == 0) ? 0 : 1;
        for (uint32_t d = 0; d < ndim; ++d) {
            shape[d] = read_u32_le(in);
            expected_numel *= static_cast<uint64_t>(shape[d]);
        }

        const uint32_t dtype = read_u32_le(in);
        if (dtype != 0) {
            throw std::runtime_error("Unsupported .ctsn tensor dtype (expected 0=f32) for tensor: " + name);
        }

        const uint64_t num_bytes = read_u64_le(in);
        if (num_bytes != expected_numel * sizeof(float)) {
            throw std::runtime_error("Tensor byte count mismatch for tensor: " + name);
        }

        std::vector<float> data(static_cast<size_t>(expected_numel));
        if (num_bytes > 0 &&
            !in.read(reinterpret_cast<char*>(data.data()), static_cast<std::streamsize>(num_bytes))) {
            throw std::runtime_error("Unexpected EOF while reading tensor payload: " + name);
        }

        std::string key = name;
        rt.tensor_order_.push_back(key);
        rt.tensors_.emplace(std::move(key), TensorF32{
            .name = std::move(name),
            .shape = std::move(shape),
            .data = std::move(data),
        });
    }

    rt.infer_numeric_geometry();
    return rt;
}

void CartesiaNetRuntime::save_ctsn(const std::string& path) const {
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    if (!out) {
        throw std::runtime_error("Failed to open .ctsn file for writing: " + path);
    }

    out.write(kCtsnMagic, 8);
    write_u32_le(out, cfg_.version);
    write_u32_le(out, cfg_.vocab_size);
    write_u32_le(out, cfg_.d_model);
    write_u32_le(out, cfg_.n_heads);
    write_u32_le(out, cfg_.enc_layers);
    write_u32_le(out, cfg_.dec_layers);
    write_u32_le(out, cfg_.d_ff);
    write_u32_le(out, cfg_.max_seq_len);
    write_u32_le(out, static_cast<uint32_t>(tensor_order_.size()));

    for (const std::string& name : tensor_order_) {
        const TensorF32& t = tensors_.at(name);
        write_u32_le(out, static_cast<uint32_t>(t.name.size()));
        out.write(t.name.data(), static_cast<std::streamsize>(t.name.size()));
        write_u32_le(out, static_cast<uint32_t>(t.shape.size()));
        for (const uint32_t dim : t.shape) {
            write_u32_le(out, dim);
        }
        write_u32_le(out, 0u); // dtype = f32
        const uint64_t num_bytes = static_cast<uint64_t>(t.data.size()) * sizeof(float);
        write_u64_le(out, num_bytes);
        if (num_bytes > 0) {
            out.write(reinterpret_cast<const char*>(t.data.data()), static_cast<std::streamsize>(num_bytes));
        }
    }

    if (!out.good()) {
        throw std::runtime_error("I/O error while writing .ctsn file: " + path);
    }
}

CartesiaNetRuntime CartesiaNetRuntime::create_seeded(
    CtsnConfig cfg,
    uint64_t seed,
    uint32_t num_numeric_dims,
    uint32_t num_fourier_bands) {
    if (cfg.d_model == 0 || cfg.n_heads == 0 || (cfg.d_model % cfg.n_heads) != 0) {
        throw std::invalid_argument("CartesiaNetRuntime::create_seeded requires d_model divisible by n_heads");
    }

    std::mt19937_64 rng(seed);
    std::normal_distribution<float> norm_dist(0.0f, 0.02f);

    CartesiaNetRuntime rt;
    rt.cfg_ = cfg;
    rt.cfg_.version = 1;
    rt.num_numeric_dims_ = num_numeric_dims;
    rt.num_fourier_bands_ = num_fourier_bands;

    auto add_normal = [&](const std::string& name, std::vector<uint32_t> shape) {
        size_t n = 1;
        for (uint32_t d : shape) n *= d;
        std::vector<float> data(n);
        for (float& v : data) v = norm_dist(rng);
        rt.tensor_order_.push_back(name);
        rt.tensors_.emplace(name, TensorF32{name, std::move(shape), std::move(data)});
    };

    auto add_fill = [&](const std::string& name, std::vector<uint32_t> shape, float val) {
        size_t n = 1;
        for (uint32_t d : shape) n *= d;
        rt.tensor_order_.push_back(name);
        rt.tensors_.emplace(name, TensorF32{name, std::move(shape), std::vector<float>(n, val)});
    };

    // 1. SignLogFourierEmbed
    {
        std::vector<float> freqs(num_fourier_bands);
        for (uint32_t k = 0; k < num_fourier_bands; ++k) {
            freqs[k] = std::pow(2.0f, static_cast<float>(k));
        }
        rt.tensor_order_.emplace_back("num_embed.freqs");
        rt.tensors_.emplace("num_embed.freqs",
                            TensorF32{"num_embed.freqs", {num_fourier_bands}, std::move(freqs)});
        const uint32_t feat_dim = num_numeric_dims * (1u + 2u * num_fourier_bands);
        add_normal("num_embed.proj.0.weight", {cfg.d_model, feat_dim});
        add_fill("num_embed.proj.0.bias", {cfg.d_model}, 0.0f);
        add_normal("num_embed.proj.2.weight", {cfg.d_model, cfg.d_model});
        add_fill("num_embed.proj.2.bias", {cfg.d_model}, 0.0f);
    }

    // 2. Numeric Transformer Encoder layers
    for (uint32_t i = 0; i < cfg.enc_layers; ++i) {
        const std::string p = "num_encoder.layers." + std::to_string(i) + ".";
        add_fill(p + "norm1.weight", {cfg.d_model}, 1.0f);
        add_fill(p + "norm1.bias", {cfg.d_model}, 0.0f);
        add_normal(p + "self_attn.in_proj_weight", {3u * cfg.d_model, cfg.d_model});
        add_fill(p + "self_attn.in_proj_bias", {3u * cfg.d_model}, 0.0f);
        add_normal(p + "self_attn.out_proj.weight", {cfg.d_model, cfg.d_model});
        add_fill(p + "self_attn.out_proj.bias", {cfg.d_model}, 0.0f);
        add_fill(p + "norm2.weight", {cfg.d_model}, 1.0f);
        add_fill(p + "norm2.bias", {cfg.d_model}, 0.0f);
        add_normal(p + "linear1.weight", {cfg.d_ff, cfg.d_model});
        add_fill(p + "linear1.bias", {cfg.d_ff}, 0.0f);
        add_normal(p + "linear2.weight", {cfg.d_model, cfg.d_ff});
        add_fill(p + "linear2.bias", {cfg.d_model}, 0.0f);
    }

    // 3. Embeddings
    add_normal("tok_emb.weight", {cfg.vocab_size, cfg.d_model});
    add_normal("pos_emb.weight", {cfg.max_seq_len, cfg.d_model});

    // 4. Symbolic Transformer Decoder layers
    for (uint32_t i = 0; i < cfg.dec_layers; ++i) {
        const std::string p = "decoder.layers." + std::to_string(i) + ".";
        add_fill(p + "norm1.weight", {cfg.d_model}, 1.0f);
        add_fill(p + "norm1.bias", {cfg.d_model}, 0.0f);
        add_normal(p + "self_attn.in_proj_weight", {3u * cfg.d_model, cfg.d_model});
        add_fill(p + "self_attn.in_proj_bias", {3u * cfg.d_model}, 0.0f);
        add_normal(p + "self_attn.out_proj.weight", {cfg.d_model, cfg.d_model});
        add_fill(p + "self_attn.out_proj.bias", {cfg.d_model}, 0.0f);

        add_fill(p + "norm2.weight", {cfg.d_model}, 1.0f);
        add_fill(p + "norm2.bias", {cfg.d_model}, 0.0f);
        add_normal(p + "multihead_attn.in_proj_weight", {3u * cfg.d_model, cfg.d_model});
        add_fill(p + "multihead_attn.in_proj_bias", {3u * cfg.d_model}, 0.0f);
        add_normal(p + "multihead_attn.out_proj.weight", {cfg.d_model, cfg.d_model});
        add_fill(p + "multihead_attn.out_proj.bias", {cfg.d_model}, 0.0f);

        add_fill(p + "norm3.weight", {cfg.d_model}, 1.0f);
        add_fill(p + "norm3.bias", {cfg.d_model}, 0.0f);
        add_normal(p + "linear1.weight", {cfg.d_ff, cfg.d_model});
        add_fill(p + "linear1.bias", {cfg.d_ff}, 0.0f);
        add_normal(p + "linear2.weight", {cfg.d_model, cfg.d_ff});
        add_fill(p + "linear2.bias", {cfg.d_model}, 0.0f);
    }

    // 5. Final LayerNorm (lm_head shares tok_emb.weight via weight tying)
    add_fill("norm_f.weight", {cfg.d_model}, 1.0f);
    add_fill("norm_f.bias", {cfg.d_model}, 0.0f);

    rt.cfg_.num_tensors = static_cast<uint32_t>(rt.tensor_order_.size());
    return rt;
}

std::vector<float> CartesiaNetRuntime::encode_points(
    const std::vector<float>& points,
    size_t num_points) const {
    const size_t D = num_numeric_dims_;
    const size_t K = num_fourier_bands_;
    const size_t d_model = cfg_.d_model;
    const size_t feat_dim = D * (1 + 2 * K);

    if (points.size() != num_points * D) {
        throw std::invalid_argument("encode_points: points buffer size does not match num_points * num_numeric_dims");
    }

    const TensorF32& freqs = require_tensor("num_embed.freqs");
    const TensorF32& w0 = require_tensor("num_embed.proj.0.weight");
    const TensorF32& b0 = require_tensor("num_embed.proj.0.bias");
    const TensorF32& w2 = require_tensor("num_embed.proj.2.weight");
    const TensorF32& b2 = require_tensor("num_embed.proj.2.bias");

    // SignLogFourier feature expansion
    std::vector<float> feats(num_points * feat_dim, 0.0f);
    for (size_t n = 0; n < num_points; ++n) {
        const float* pt = points.data() + n * D;
        float* frow = feats.data() + n * feat_dim;
        for (size_t d = 0; d < D; ++d) {
            const float x = pt[d];
            const float sgn = (x > 0.0f) ? 1.0f : ((x < 0.0f) ? -1.0f : 0.0f);
            const float sl = sgn * std::log1pf(std::abs(x));
            frow[d] = sl;
            for (size_t k = 0; k < K; ++k) {
                const float angle = sl * freqs.data[k];
                frow[D + d * K + k] = std::sin(angle);
                frow[D + D * K + d * K + k] = std::cos(angle);
            }
        }
    }

    std::vector<float> h1(num_points * d_model);
    linear_forward(feats.data(), w0.data.data(), b0.data.data(), h1.data(), num_points, feat_dim, d_model);
    for (float& v : h1) {
        v = silu(v);
    }
    std::vector<float> x(num_points * d_model);
    linear_forward(h1.data(), w2.data.data(), b2.data.data(), x.data(), num_points, d_model, d_model);

    // Optional Pre-LN TransformerEncoder layers
    std::vector<float> norm_buf(num_points * d_model);
    std::vector<float> sub_out(num_points * d_model);
    for (uint32_t i = 0; i < cfg_.enc_layers; ++i) {
        const std::string p = "num_encoder.layers." + std::to_string(i) + ".";
        if (!find_tensor(p + "norm1.weight")) {
            break;
        }
        const auto& n1w = require_tensor(p + "norm1.weight");
        const auto& n1b = require_tensor(p + "norm1.bias");
        const auto& aiw = require_tensor(p + "self_attn.in_proj_weight");
        const auto& aib = require_tensor(p + "self_attn.in_proj_bias");
        const auto& aow = require_tensor(p + "self_attn.out_proj.weight");
        const auto& aob = require_tensor(p + "self_attn.out_proj.bias");

        layer_norm(x.data(), n1w.data.data(), n1b.data.data(), norm_buf.data(), num_points, d_model);
        multihead_attention(
            norm_buf.data(), num_points, norm_buf.data(), num_points,
            aiw.data.data(), aib.data.data(), aow.data.data(), aob.data.data(),
            sub_out.data(), d_model, cfg_.n_heads, false, num_threads_);
        add_inplace(x, sub_out);

        const auto& n2w = require_tensor(p + "norm2.weight");
        const auto& n2b = require_tensor(p + "norm2.bias");
        const auto& l1w = require_tensor(p + "linear1.weight");
        const auto& l1b = require_tensor(p + "linear1.bias");
        const auto& l2w = require_tensor(p + "linear2.weight");
        const auto& l2b = require_tensor(p + "linear2.bias");

        layer_norm(x.data(), n2w.data.data(), n2b.data.data(), norm_buf.data(), num_points, d_model);
        ffn_gelu(
            norm_buf.data(), l1w.data.data(), l1b.data.data(), l2w.data.data(), l2b.data.data(),
            sub_out.data(), num_points, d_model, cfg_.d_ff, num_threads_);
        add_inplace(x, sub_out);
    }

    return x;
}

std::vector<float> CartesiaNetRuntime::decode_last_logits(
    const std::vector<uint32_t>& tgt_tokens,
    const std::vector<float>& memory,
    size_t mem_len) const {
    const size_t T = tgt_tokens.size();
    const size_t d_model = cfg_.d_model;
    if (T == 0 || T > cfg_.max_seq_len) {
        throw std::invalid_argument("decode_last_logits: target sequence length out of [1, max_seq_len]");
    }
    if (memory.size() != mem_len * d_model) {
        throw std::invalid_argument("decode_last_logits: memory size mismatch");
    }

    const TensorF32& tok_emb = require_tensor("tok_emb.weight");
    const TensorF32& pos_emb = require_tensor("pos_emb.weight");

    std::vector<float> x(T * d_model);
    for (size_t t = 0; t < T; ++t) {
        const uint32_t tid = tgt_tokens[t];
        if (tid >= cfg_.vocab_size) {
            throw std::out_of_range("decode_last_logits: token ID >= vocab_size");
        }
        const float* te = tok_emb.data.data() + static_cast<size_t>(tid) * d_model;
        const float* pe = pos_emb.data.data() + t * d_model;
        float* xr = x.data() + t * d_model;
        for (size_t d = 0; d < d_model; ++d) {
            xr[d] = te[d] + pe[d];
        }
    }

    std::vector<float> norm_buf(T * d_model);
    std::vector<float> sub_out(T * d_model);

    for (uint32_t i = 0; i < cfg_.dec_layers; ++i) {
        const std::string p = "decoder.layers." + std::to_string(i) + ".";

        // 1. Causal Self-Attention
        {
            const auto& n1w = require_tensor(p + "norm1.weight");
            const auto& n1b = require_tensor(p + "norm1.bias");
            const auto& aiw = require_tensor(p + "self_attn.in_proj_weight");
            const auto& aib = require_tensor(p + "self_attn.in_proj_bias");
            const auto& aow = require_tensor(p + "self_attn.out_proj.weight");
            const auto& aob = require_tensor(p + "self_attn.out_proj.bias");

            layer_norm(x.data(), n1w.data.data(), n1b.data.data(), norm_buf.data(), T, d_model);
            multihead_attention(
                norm_buf.data(), T, norm_buf.data(), T,
                aiw.data.data(), aib.data.data(), aow.data.data(), aob.data.data(),
                sub_out.data(), d_model, cfg_.n_heads, true);
            add_inplace(x, sub_out);
        }

        // 2. Cross-Attention to Encoded Observations Memory
        {
            const auto& n2w = require_tensor(p + "norm2.weight");
            const auto& n2b = require_tensor(p + "norm2.bias");
            const auto& ciw = require_tensor(p + "multihead_attn.in_proj_weight");
            const auto& cib = require_tensor(p + "multihead_attn.in_proj_bias");
            const auto& cow = require_tensor(p + "multihead_attn.out_proj.weight");
            const auto& cob = require_tensor(p + "multihead_attn.out_proj.bias");

            layer_norm(x.data(), n2w.data.data(), n2b.data.data(), norm_buf.data(), T, d_model);
            multihead_attention(
                norm_buf.data(), T, memory.data(), mem_len,
                ciw.data.data(), cib.data.data(), cow.data.data(), cob.data.data(),
                sub_out.data(), d_model, cfg_.n_heads, false);
            add_inplace(x, sub_out);
        }

        // 3. Pre-LN GELU FeedForward
        {
            const auto& n3w = require_tensor(p + "norm3.weight");
            const auto& n3b = require_tensor(p + "norm3.bias");
            const auto& l1w = require_tensor(p + "linear1.weight");
            const auto& l1b = require_tensor(p + "linear1.bias");
            const auto& l2w = require_tensor(p + "linear2.weight");
            const auto& l2b = require_tensor(p + "linear2.bias");

            layer_norm(x.data(), n3w.data.data(), n3b.data.data(), norm_buf.data(), T, d_model);
            ffn_gelu(
                norm_buf.data(), l1w.data.data(), l1b.data.data(), l2w.data.data(), l2b.data.data(),
                sub_out.data(), T, d_model, cfg_.d_ff);
            add_inplace(x, sub_out);
        }
    }

    // Final LayerNorm on last token position only -> LM Head projection
    const auto& nfw = require_tensor("norm_f.weight");
    const auto& nfb = require_tensor("norm_f.bias");
    std::vector<float> last_norm(d_model);
    layer_norm(x.data() + (T - 1) * d_model, nfw.data.data(), nfb.data.data(), last_norm.data(), 1, d_model);

    const TensorF32* lm_head = find_tensor("lm_head.weight");
    const TensorF32& head_w = lm_head ? *lm_head : tok_emb;

    std::vector<float> logits(cfg_.vocab_size);
    linear_forward(last_norm.data(), head_w.data.data(), nullptr, logits.data(), 1, d_model, cfg_.vocab_size);
    return logits;
}

DecoderKVCache CartesiaNetRuntime::init_kv_cache(
    const std::vector<float>& memory,
    size_t mem_len,
    bool use_int8) const {
    const size_t d_model = cfg_.d_model;
    if (memory.size() != mem_len * d_model) {
        throw std::invalid_argument("init_kv_cache: memory size mismatch");
    }

    DecoderKVCache cache;
    cache.mem_len = mem_len;
    cache.cur_len = 0;
    cache.layers.resize(cfg_.dec_layers);

    for (uint32_t i = 0; i < cfg_.dec_layers; ++i) {
        const std::string p = "decoder.layers." + std::to_string(i) + ".";
        const auto& cib = require_tensor(p + "multihead_attn.in_proj_bias");

        DecoderLayerKVCache& lc = cache.layers[i];
        lc.cross_k.resize(mem_len * d_model);
        lc.cross_v.resize(mem_len * d_model);
        if (use_int8) {
            const auto& qciw = require_qtensor(p + "multihead_attn.in_proj_weight");
            linear_forward_i8(
                memory.data(), qciw, d_model, cib.data.data() + d_model,
                lc.cross_k.data(), mem_len, d_model, d_model, num_threads_);
            linear_forward_i8(
                memory.data(), qciw, 2 * d_model, cib.data.data() + 2 * d_model,
                lc.cross_v.data(), mem_len, d_model, d_model, num_threads_);
        } else {
            const auto& ciw = require_tensor(p + "multihead_attn.in_proj_weight");
            linear_forward(
                memory.data(),
                ciw.data.data() + d_model * d_model,
                cib.data.data() + d_model,
                lc.cross_k.data(),
                mem_len,
                d_model,
                d_model);
            linear_forward(
                memory.data(),
                ciw.data.data() + 2 * d_model * d_model,
                cib.data.data() + 2 * d_model,
                lc.cross_v.data(),
                mem_len,
                d_model,
                d_model);
        }

        lc.self_k.reserve(static_cast<size_t>(cfg_.max_seq_len) * d_model);
        lc.self_v.reserve(static_cast<size_t>(cfg_.max_seq_len) * d_model);
    }
    return cache;
}

std::vector<float> CartesiaNetRuntime::decode_step_cached(
    uint32_t token_id,
    size_t pos,
    DecoderKVCache& cache,
    bool compute_logits) const {
    const size_t d_model = cfg_.d_model;
    if (pos >= cfg_.max_seq_len) {
        throw std::out_of_range("decode_step_cached: pos >= max_seq_len");
    }
    if (pos != cache.cur_len) {
        throw std::invalid_argument("decode_step_cached: pos must equal cache.cur_len for sequential decoding");
    }
    if (token_id >= cfg_.vocab_size) {
        throw std::out_of_range("decode_step_cached: token_id >= vocab_size");
    }
    if (cache.layers.size() != cfg_.dec_layers) {
        throw std::invalid_argument("decode_step_cached: cache layer count mismatch");
    }

    const TensorF32& tok_emb = require_tensor("tok_emb.weight");
    const TensorF32& pos_emb = require_tensor("pos_emb.weight");

    std::vector<float> x(d_model);
    const float* te = tok_emb.data.data() + static_cast<size_t>(token_id) * d_model;
    const float* pe = pos_emb.data.data() + pos * d_model;
    for (size_t d = 0; d < d_model; ++d) {
        x[d] = te[d] + pe[d];
    }

    std::vector<float> norm_buf(d_model);
    std::vector<float> q_proj(d_model);
    std::vector<float> k_step(d_model);
    std::vector<float> v_step(d_model);
    std::vector<float> sub_out(d_model);
    std::vector<float> ctx_scratch(d_model);
    std::vector<float> scores_scratch(std::max(cache.mem_len, pos + 1));

    const size_t new_len = pos + 1;

    for (uint32_t i = 0; i < cfg_.dec_layers; ++i) {
        const std::string p = "decoder.layers." + std::to_string(i) + ".";
        DecoderLayerKVCache& lc = cache.layers[i];

        // 1. Causal Self-Attention (project single step q/k/v, append k/v to cache)
        {
            const auto& n1w = require_tensor(p + "norm1.weight");
            const auto& n1b = require_tensor(p + "norm1.bias");
            const auto& aiw = require_tensor(p + "self_attn.in_proj_weight");
            const auto& aib = require_tensor(p + "self_attn.in_proj_bias");
            const auto& aow = require_tensor(p + "self_attn.out_proj.weight");
            const auto& aob = require_tensor(p + "self_attn.out_proj.bias");

            layer_norm(x.data(), n1w.data.data(), n1b.data.data(), norm_buf.data(), 1, d_model);
            linear_forward(norm_buf.data(), aiw.data.data(), aib.data.data(), q_proj.data(), 1, d_model, d_model);
            linear_forward(
                norm_buf.data(),
                aiw.data.data() + d_model * d_model,
                aib.data.data() + d_model,
                k_step.data(),
                1,
                d_model,
                d_model);
            linear_forward(
                norm_buf.data(),
                aiw.data.data() + 2 * d_model * d_model,
                aib.data.data() + 2 * d_model,
                v_step.data(),
                1,
                d_model,
                d_model);

            lc.self_k.insert(lc.self_k.end(), k_step.begin(), k_step.end());
            lc.self_v.insert(lc.self_v.end(), v_step.begin(), v_step.end());

            multihead_attention_single_query_cached(
                q_proj.data(),
                lc.self_k.data(),
                lc.self_v.data(),
                new_len,
                aow.data.data(),
                aob.data.data(),
                sub_out.data(),
                d_model,
                cfg_.n_heads,
                ctx_scratch,
                scores_scratch);
            add_inplace(x, sub_out);
        }

        // 2. Cross-Attention using precomputed memory K/V (project Q only)
        {
            const auto& n2w = require_tensor(p + "norm2.weight");
            const auto& n2b = require_tensor(p + "norm2.bias");
            const auto& ciw = require_tensor(p + "multihead_attn.in_proj_weight");
            const auto& cib = require_tensor(p + "multihead_attn.in_proj_bias");
            const auto& cow = require_tensor(p + "multihead_attn.out_proj.weight");
            const auto& cob = require_tensor(p + "multihead_attn.out_proj.bias");

            layer_norm(x.data(), n2w.data.data(), n2b.data.data(), norm_buf.data(), 1, d_model);
            linear_forward(norm_buf.data(), ciw.data.data(), cib.data.data(), q_proj.data(), 1, d_model, d_model);

            multihead_attention_single_query_cached(
                q_proj.data(),
                lc.cross_k.data(),
                lc.cross_v.data(),
                cache.mem_len,
                cow.data.data(),
                cob.data.data(),
                sub_out.data(),
                d_model,
                cfg_.n_heads,
                ctx_scratch,
                scores_scratch);
            add_inplace(x, sub_out);
        }

        // 3. Pre-LN GELU FeedForward (single position)
        {
            const auto& n3w = require_tensor(p + "norm3.weight");
            const auto& n3b = require_tensor(p + "norm3.bias");
            const auto& l1w = require_tensor(p + "linear1.weight");
            const auto& l1b = require_tensor(p + "linear1.bias");
            const auto& l2w = require_tensor(p + "linear2.weight");
            const auto& l2b = require_tensor(p + "linear2.bias");

            layer_norm(x.data(), n3w.data.data(), n3b.data.data(), norm_buf.data(), 1, d_model);
            ffn_gelu(
                norm_buf.data(), l1w.data.data(), l1b.data.data(), l2w.data.data(), l2b.data.data(),
                sub_out.data(), 1, d_model, cfg_.d_ff);
            add_inplace(x, sub_out);
        }
    }

    cache.cur_len = new_len;

    if (!compute_logits) {
        return {};
    }

    const auto& nfw = require_tensor("norm_f.weight");
    const auto& nfb = require_tensor("norm_f.bias");
    std::vector<float> last_norm(d_model);
    layer_norm(x.data(), nfw.data.data(), nfb.data.data(), last_norm.data(), 1, d_model);

    const TensorF32* lm_head = find_tensor("lm_head.weight");
    const TensorF32& head_w = lm_head ? *lm_head : tok_emb;

    std::vector<float> logits(cfg_.vocab_size);
    linear_forward(last_norm.data(), head_w.data.data(), nullptr, logits.data(), 1, d_model, cfg_.vocab_size);
    return logits;
}

std::vector<float> CartesiaNetRuntime::decode_step_cached_int8(
    uint32_t token_id,
    size_t pos,
    DecoderKVCache& cache,
    bool compute_logits) const {
    const size_t d_model = cfg_.d_model;
    if (pos >= cfg_.max_seq_len) {
        throw std::out_of_range("decode_step_cached_int8: pos >= max_seq_len");
    }
    if (pos != cache.cur_len) {
        throw std::invalid_argument("decode_step_cached_int8: pos must equal cache.cur_len");
    }
    if (token_id >= cfg_.vocab_size) {
        throw std::out_of_range("decode_step_cached_int8: token_id >= vocab_size");
    }
    if (cache.layers.size() != cfg_.dec_layers) {
        throw std::invalid_argument("decode_step_cached_int8: cache layer count mismatch");
    }

    const TensorF32& tok_emb = require_tensor("tok_emb.weight");
    const TensorF32& pos_emb = require_tensor("pos_emb.weight");

    std::vector<float> x(d_model);
    const float* te = tok_emb.data.data() + static_cast<size_t>(token_id) * d_model;
    const float* pe = pos_emb.data.data() + pos * d_model;
    for (size_t d = 0; d < d_model; ++d) {
        x[d] = te[d] + pe[d];
    }

    std::vector<float> norm_buf(d_model);
    std::vector<float> q_proj(d_model);
    std::vector<float> k_step(d_model);
    std::vector<float> v_step(d_model);
    std::vector<float> sub_out(d_model);
    std::vector<float> ctx_scratch(d_model);
    std::vector<float> scores_scratch(std::max(cache.mem_len, pos + 1));

    const size_t new_len = pos + 1;
    const size_t head_dim = d_model / cfg_.n_heads;
    const float scale = 1.0f / std::sqrt(static_cast<float>(head_dim));

    auto mha_i8_out = [&](
                          const float* qvec_all,
                          const float* k_all,
                          const float* v_all,
                          size_t kv_len,
                          const QuantizedTensorI8& qow,
                          const float* ob) {
        ctx_scratch.assign(d_model, 0.0f);
        if (scores_scratch.size() < kv_len) {
            scores_scratch.resize(kv_len);
        }
        for (size_t h = 0; h < cfg_.n_heads; ++h) {
            const size_t h_off = h * head_dim;
            const float* qvec = qvec_all + h_off;
            float max_score = -std::numeric_limits<float>::infinity();
            for (size_t ki = 0; ki < kv_len; ++ki) {
                const float* kvec = k_all + ki * d_model + h_off;
                float dot = 0.0f;
                for (size_t d = 0; d < head_dim; ++d) {
                    dot += qvec[d] * kvec[d];
                }
                const float s = dot * scale;
                scores_scratch[ki] = s;
                if (s > max_score) max_score = s;
            }
            float sum_exp = 0.0f;
            for (size_t ki = 0; ki < kv_len; ++ki) {
                const float e = std::exp(scores_scratch[ki] - max_score);
                scores_scratch[ki] = e;
                sum_exp += e;
            }
            const float inv_sum = (sum_exp > 0.0f) ? (1.0f / sum_exp) : 0.0f;
            float* cvec = ctx_scratch.data() + h_off;
            for (size_t ki = 0; ki < kv_len; ++ki) {
                const float w = scores_scratch[ki] * inv_sum;
                const float* vvec = v_all + ki * d_model + h_off;
                for (size_t d = 0; d < head_dim; ++d) {
                    cvec[d] += w * vvec[d];
                }
            }
        }
        linear_forward_i8(ctx_scratch.data(), qow, 0, ob, sub_out.data(), 1, d_model, d_model, num_threads_);
    };

    for (uint32_t i = 0; i < cfg_.dec_layers; ++i) {
        const std::string p = "decoder.layers." + std::to_string(i) + ".";
        DecoderLayerKVCache& lc = cache.layers[i];

        // 1. Causal Self-Attention (INT8 projections, FP32 accumulation)
        {
            const auto& n1w = require_tensor(p + "norm1.weight");
            const auto& n1b = require_tensor(p + "norm1.bias");
            const auto& qaiw = require_qtensor(p + "self_attn.in_proj_weight");
            const auto& aib = require_tensor(p + "self_attn.in_proj_bias");
            const auto& qaow = require_qtensor(p + "self_attn.out_proj.weight");
            const auto& aob = require_tensor(p + "self_attn.out_proj.bias");

            layer_norm(x.data(), n1w.data.data(), n1b.data.data(), norm_buf.data(), 1, d_model);
            linear_forward_i8(norm_buf.data(), qaiw, 0, aib.data.data(), q_proj.data(), 1, d_model, d_model, num_threads_);
            linear_forward_i8(norm_buf.data(), qaiw, d_model, aib.data.data() + d_model, k_step.data(), 1, d_model, d_model, num_threads_);
            linear_forward_i8(norm_buf.data(), qaiw, 2 * d_model, aib.data.data() + 2 * d_model, v_step.data(), 1, d_model, d_model, num_threads_);

            lc.self_k.insert(lc.self_k.end(), k_step.begin(), k_step.end());
            lc.self_v.insert(lc.self_v.end(), v_step.begin(), v_step.end());

            mha_i8_out(q_proj.data(), lc.self_k.data(), lc.self_v.data(), new_len, qaow, aob.data.data());
            add_inplace(x, sub_out);
        }

        // 2. Cross-Attention using precomputed memory K/V (INT8 Q & out_proj)
        {
            const auto& n2w = require_tensor(p + "norm2.weight");
            const auto& n2b = require_tensor(p + "norm2.bias");
            const auto& qciw = require_qtensor(p + "multihead_attn.in_proj_weight");
            const auto& cib = require_tensor(p + "multihead_attn.in_proj_bias");
            const auto& qcow = require_qtensor(p + "multihead_attn.out_proj.weight");
            const auto& cob = require_tensor(p + "multihead_attn.out_proj.bias");

            layer_norm(x.data(), n2w.data.data(), n2b.data.data(), norm_buf.data(), 1, d_model);
            linear_forward_i8(norm_buf.data(), qciw, 0, cib.data.data(), q_proj.data(), 1, d_model, d_model, num_threads_);

            mha_i8_out(q_proj.data(), lc.cross_k.data(), lc.cross_v.data(), cache.mem_len, qcow, cob.data.data());
            add_inplace(x, sub_out);
        }

        // 3. Pre-LN GELU FFN (INT8 weights)
        {
            const auto& n3w = require_tensor(p + "norm3.weight");
            const auto& n3b = require_tensor(p + "norm3.bias");
            const auto& ql1w = require_qtensor(p + "linear1.weight");
            const auto& l1b = require_tensor(p + "linear1.bias");
            const auto& ql2w = require_qtensor(p + "linear2.weight");
            const auto& l2b = require_tensor(p + "linear2.bias");

            layer_norm(x.data(), n3w.data.data(), n3b.data.data(), norm_buf.data(), 1, d_model);
            ffn_gelu_i8(norm_buf.data(), ql1w, l1b.data.data(), ql2w, l2b.data.data(), sub_out.data(), 1, d_model, cfg_.d_ff, num_threads_);
            add_inplace(x, sub_out);
        }
    }

    cache.cur_len = new_len;
    if (!compute_logits) {
        return {};
    }

    const auto& nfw = require_tensor("norm_f.weight");
    const auto& nfb = require_tensor("norm_f.bias");
    std::vector<float> last_norm(d_model);
    layer_norm(x.data(), nfw.data.data(), nfb.data.data(), last_norm.data(), 1, d_model);

    const QuantizedTensorI8* qlm = find_qtensor("lm_head.weight");
    const QuantizedTensorI8& qhead = qlm ? *qlm : require_qtensor("tok_emb.weight");

    std::vector<float> logits(cfg_.vocab_size);
    linear_forward_i8(last_norm.data(), qhead, 0, nullptr, logits.data(), 1, d_model, cfg_.vocab_size, num_threads_);
    return logits;
}

DecodeResult CartesiaNetRuntime::greedy_decode(
    const std::vector<float>& points,
    size_t num_points,
    uint32_t task_token_id,
    uint32_t max_new_tokens,
    bool use_kv_cache,
    bool use_int8) const {
    const auto t0 = std::chrono::steady_clock::now();

    const std::vector<float> memory = encode_points(points, num_points);
    const uint32_t capped_new =
        std::min<uint32_t>(max_new_tokens, (cfg_.max_seq_len > 2) ? (cfg_.max_seq_len - 2) : 1);

    std::vector<uint32_t> tokens;
    tokens.reserve(2 + capped_new);
    tokens.push_back(GrammarTokenizer::kBosId);
    tokens.push_back(task_token_id);

    GrammarState state{};
    if (use_kv_cache) {
        DecoderKVCache cache = init_kv_cache(memory, num_points, use_int8);
        if (use_int8) {
            (void)decode_step_cached_int8(GrammarTokenizer::kBosId, 0, cache, /*compute_logits=*/false);
        } else {
            (void)decode_step_cached(GrammarTokenizer::kBosId, 0, cache, /*compute_logits=*/false);
        }
        uint32_t cur_tok = task_token_id;
        size_t cur_pos = 1;

        for (uint32_t step = 0; step < capped_new && !state.done; ++step) {
            std::vector<float> logits = use_int8
                ? decode_step_cached_int8(cur_tok, cur_pos, cache, /*compute_logits=*/true)
                : decode_step_cached(cur_tok, cur_pos, cache, /*compute_logits=*/true);
            // Reserve 1 token for final <EOS>, matching Python tokenizer.get_valid_token_mask semantics.
            const int32_t remaining_budget = static_cast<int32_t>(capped_new - step) - 1;
            GrammarTokenizer::apply_grammar_mask(logits, state, remaining_budget);

            uint32_t best_id = GrammarTokenizer::kPadId;
            float best_val = -std::numeric_limits<float>::infinity();
            for (uint32_t id = 0; id < logits.size(); ++id) {
                if (logits[id] > best_val) {
                    best_val = logits[id];
                    best_id = id;
                }
            }

            tokens.push_back(best_id);
            state = GrammarTokenizer::step_grammar(state, best_id);
            cur_tok = best_id;
            ++cur_pos;
        }
    } else {
        for (uint32_t step = 0; step < capped_new && !state.done; ++step) {
            std::vector<float> logits = decode_last_logits(tokens, memory, num_points);
            // Reserve 1 token for final <EOS>, matching Python tokenizer.get_valid_token_mask semantics.
            const int32_t remaining_budget = static_cast<int32_t>(capped_new - step) - 1;
            GrammarTokenizer::apply_grammar_mask(logits, state, remaining_budget);

            uint32_t best_id = GrammarTokenizer::kPadId;
            float best_val = -std::numeric_limits<float>::infinity();
            for (uint32_t id = 0; id < logits.size(); ++id) {
                if (logits[id] > best_val) {
                    best_val = logits[id];
                    best_id = id;
                }
            }

            tokens.push_back(best_id);
            state = GrammarTokenizer::step_grammar(state, best_id);
        }
    }

    const auto t1 = std::chrono::steady_clock::now();
    const double elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    const size_t generated = (tokens.size() > 2) ? (tokens.size() - 2) : 1;

    GrammarTokenizer tok;
    return DecodeResult{
        .token_ids = tokens,
        .formatted = tok.format_tokens(tokens),
        .valid_ast = GrammarTokenizer::verify_sequence(tokens),
        .elapsed_ms = elapsed_ms,
        .ms_per_token = elapsed_ms / static_cast<double>(generated),
    };
}

BeamDecodeResult CartesiaNetRuntime::beam_decode(
    const std::vector<float>& points,
    size_t num_points,
    uint32_t task_token_id,
    uint32_t beam_size,
    uint32_t max_new_tokens,
    bool use_int8) const {
    const auto t0 = std::chrono::steady_clock::now();
    const uint32_t B = std::max<uint32_t>(1u, beam_size);

    const std::vector<float> memory = encode_points(points, num_points);
    const uint32_t capped_new =
        std::min<uint32_t>(max_new_tokens, (cfg_.max_seq_len > 2) ? (cfg_.max_seq_len - 2) : 1);

    DecoderKVCache base_cache = init_kv_cache(memory, num_points, use_int8);
    if (use_int8) {
        (void)decode_step_cached_int8(GrammarTokenizer::kBosId, 0, base_cache, /*compute_logits=*/false);
    } else {
        (void)decode_step_cached(GrammarTokenizer::kBosId, 0, base_cache, /*compute_logits=*/false);
    }

    struct BeamHyp {
        std::vector<uint32_t> tokens;
        GrammarState state;
        double score = 0.0;
        uint32_t last_tok = GrammarTokenizer::kTaskDataReg;
        size_t cur_pos = 1;
        DecoderKVCache cache;
    };

    std::vector<BeamHyp> beams;
    beams.push_back(BeamHyp{
        .tokens = {GrammarTokenizer::kBosId, task_token_id},
        .state = GrammarState{},
        .score = 0.0,
        .last_tok = task_token_id,
        .cur_pos = 1,
        .cache = std::move(base_cache),
    });

    for (uint32_t step = 0; step < capped_new; ++step) {
        bool all_done = true;
        for (const auto& b : beams) {
            if (!b.state.done) {
                all_done = false;
                break;
            }
        }
        if (all_done) {
            break;
        }

        struct Candidate {
            double score;
            size_t parent_idx;
            uint32_t next_tok;
            bool carry_done;
        };
        std::vector<Candidate> candidates;
        candidates.reserve(beams.size() * B);

        const int32_t remaining_budget = static_cast<int32_t>(capped_new - step) - 1;

        for (size_t bi = 0; bi < beams.size(); ++bi) {
            auto& b = beams[bi];
            if (b.state.done) {
                candidates.push_back(Candidate{b.score, bi, GrammarTokenizer::kPadId, true});
                continue;
            }

            std::vector<float> logits = use_int8
                ? decode_step_cached_int8(b.last_tok, b.cur_pos, b.cache, /*compute_logits=*/true)
                : decode_step_cached(b.last_tok, b.cur_pos, b.cache, /*compute_logits=*/true);
            GrammarTokenizer::apply_grammar_mask(logits, b.state, remaining_budget);

            // Exact log-softmax over grammar-allowed tokens
            float max_l = -std::numeric_limits<float>::infinity();
            for (const float lv : logits) {
                if (lv > max_l) max_l = lv;
            }
            double sum_exp = 0.0;
            for (const float lv : logits) {
                if (std::isfinite(lv)) {
                    sum_exp += std::exp(static_cast<double>(lv - max_l));
                }
            }
            const double log_denom = static_cast<double>(max_l) + std::log(std::max(sum_exp, 1e-30));

            std::vector<std::pair<double, uint32_t>> scored;
            scored.reserve(logits.size());
            for (uint32_t id = 0; id < logits.size(); ++id) {
                if (std::isfinite(logits[id])) {
                    const double lp = static_cast<double>(logits[id]) - log_denom;
                    scored.emplace_back(b.score + lp, id);
                }
            }
            const size_t k = std::min<size_t>(B, scored.size());
            std::partial_sort(
                scored.begin(),
                scored.begin() + static_cast<std::ptrdiff_t>(k),
                scored.end(),
                [](const auto& lhs, const auto& rhs) { return lhs.first > rhs.first; });
            for (size_t j = 0; j < k; ++j) {
                candidates.push_back(Candidate{scored[j].first, bi, scored[j].second, false});
            }
        }

        const size_t keep = std::min<size_t>(B, candidates.size());
        std::partial_sort(
            candidates.begin(),
            candidates.begin() + static_cast<std::ptrdiff_t>(keep),
            candidates.end(),
            [](const Candidate& a, const Candidate& b) { return a.score > b.score; });

        std::vector<BeamHyp> next_beams;
        next_beams.reserve(keep);
        for (size_t j = 0; j < keep; ++j) {
            const Candidate& cand = candidates[j];
            const BeamHyp& parent = beams[cand.parent_idx];
            if (cand.carry_done) {
                next_beams.push_back(parent);
            } else {
                BeamHyp child = parent;
                child.tokens.push_back(cand.next_tok);
                child.state = GrammarTokenizer::step_grammar(parent.state, cand.next_tok);
                child.score = cand.score;
                child.last_tok = cand.next_tok;
                child.cur_pos = parent.cur_pos + 1;
                next_beams.push_back(std::move(child));
            }
        }
        beams = std::move(next_beams);
    }

    // Select highest-scoring completed (valid) beam
    size_t best_idx = 0;
    double best_score = -std::numeric_limits<double>::infinity();
    for (size_t i = 0; i < beams.size(); ++i) {
        if (beams[i].state.done && beams[i].score > best_score) {
            best_score = beams[i].score;
            best_idx = i;
        }
    }
    const BeamHyp& winner = beams[best_idx];

    const auto t1 = std::chrono::steady_clock::now();
    const double elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    const size_t generated = (winner.tokens.size() > 2) ? (winner.tokens.size() - 2) : 1;

    GrammarTokenizer tok;
    return BeamDecodeResult{
        .token_ids = winner.tokens,
        .formatted = tok.format_tokens(winner.tokens),
        .valid_ast = GrammarTokenizer::verify_sequence(winner.tokens),
        .log_prob = winner.score,
        .elapsed_ms = elapsed_ms,
        .ms_per_token = elapsed_ms / static_cast<double>(generated),
        .beam_size = B,
    };
}

} // namespace cartesian::implicate
