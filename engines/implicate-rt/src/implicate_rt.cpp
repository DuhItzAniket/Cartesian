#include "cartesian/implicate_rt.hpp"

#include "row_thread_pool.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <initializer_list>
#include <limits>
#include <random>
#include <sstream>
#include <stdexcept>
#include <system_error>
#include <utility>

#if defined(__unix__) || defined(__APPLE__)
#define CARTESIAN_IMPLICATE_HAS_MMAP 1
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#else
#define CARTESIAN_IMPLICATE_HAS_MMAP 0
#endif

namespace cartesian::implicate {

namespace {

constexpr char kCtsnMagic[8] = {'C', 'T', 'S', 'N', 'v', '0', '0', '1'};
constexpr float kLayerNormEps = 1e-5f;

/// INT8 products are accumulated in int32: 127 * 127 * cols must not exceed INT32_MAX.
constexpr size_t kMaxInt8Cols = static_cast<size_t>(std::numeric_limits<int32_t>::max()) / (127 * 127);

/// Whether payload bytes of a `.ctsn` image can be read as floats where they are.
constexpr bool kWeightsUsableInPlace =
    CARTESIAN_IMPLICATE_UNALIGNED_F32 != 0 && std::endian::native == std::endian::little;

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
    write_u32_le(out, static_cast<uint32_t>(v & 0xFFFFFFFFu));
    write_u32_le(out, static_cast<uint32_t>(v >> 32));
}

/// Bounds-checked cursor over a `.ctsn` image. No length read from the image is used before it has been
/// compared with the number of bytes that remain.
class ByteReader {
public:
    explicit ByteReader(std::span<const std::byte> bytes) noexcept : bytes_(bytes) {}

    [[nodiscard]] size_t remaining() const noexcept { return bytes_.size(); }

    [[nodiscard]] std::span<const std::byte> take(size_t n, const char* what) {
        if (n > bytes_.size()) {
            throw std::runtime_error(std::string("Unexpected end of .ctsn data while reading ") + what);
        }
        const auto out = bytes_.first(n);
        bytes_ = bytes_.subspan(n);
        return out;
    }

    [[nodiscard]] uint32_t u32(const char* what) {
        const auto b = take(4, what);
        uint32_t v = 0;
        for (size_t i = 0; i < 4; ++i) {
            v |= std::to_integer<uint32_t>(b[i]) << (8 * i);
        }
        return v;
    }

    [[nodiscard]] uint64_t u64(const char* what) {
        const uint64_t lo = u32(what);
        const uint64_t hi = u32(what);
        return lo | (hi << 32);
    }

private:
    std::span<const std::byte> bytes_;
};

#if CARTESIAN_IMPLICATE_HAS_MMAP
class FileDescriptor {
public:
    explicit FileDescriptor(const std::string& path) : fd_(::open(path.c_str(), O_RDONLY | O_CLOEXEC)) {
        if (fd_ < 0) {
            throw std::runtime_error("Failed to open .ctsn file for reading: " + path);
        }
    }
    ~FileDescriptor() { ::close(fd_); }
    FileDescriptor(const FileDescriptor&) = delete;
    FileDescriptor& operator=(const FileDescriptor&) = delete;
    [[nodiscard]] int get() const noexcept { return fd_; }

private:
    int fd_;
};

struct MappedBytes {
    std::shared_ptr<const void> owner;
    size_t size = 0;
};

MappedBytes map_file(const std::string& path) {
    const FileDescriptor fd(path);
    struct stat st {};
    if (::fstat(fd.get(), &st) != 0 || !S_ISREG(st.st_mode)) {
        throw std::runtime_error("Not a regular .ctsn file: " + path);
    }
    const size_t size = static_cast<size_t>(st.st_size);
    if (size == 0) {
        throw std::runtime_error("Empty .ctsn file: " + path);
    }
    void* const base = ::mmap(nullptr, size, PROT_READ, MAP_PRIVATE, fd.get(), 0);
    if (base == MAP_FAILED) {
        throw std::runtime_error("Failed to map .ctsn file: " + path);
    }
    return {std::shared_ptr<const void>(base, [size](const void* p) { ::munmap(const_cast<void*>(p), size); }), size};
}

/// Tell the kernel that the whole pages inside `[data, data + bytes)` of a file mapping are not needed.
/// A later access would read them again, so this affects residency only, never contents.
void drop_mapped_pages(const void* data, size_t bytes) noexcept {
    const long page_size = ::sysconf(_SC_PAGESIZE);
    if (page_size <= 0) {
        return;
    }
    const uintptr_t page = static_cast<uintptr_t>(page_size);
    const uintptr_t begin = reinterpret_cast<uintptr_t>(data);
    const uintptr_t first = (begin + page - 1) / page * page;
    const uintptr_t last = (begin + bytes) / page * page;
    if (last > first) {
        (void)::madvise(reinterpret_cast<void*>(first), last - first, MADV_DONTNEED);
    }
}
#endif

std::shared_ptr<const std::vector<std::byte>> read_file(const std::string& path) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    if (!in) {
        throw std::runtime_error("Failed to open .ctsn file for reading: " + path);
    }
    const std::streamoff size = in.tellg();
    if (size < 0) {
        throw std::runtime_error("Failed to determine the size of .ctsn file: " + path);
    }
    auto bytes = std::make_shared<std::vector<std::byte>>(static_cast<size_t>(size));
    in.seekg(0);
    if (size > 0 && !in.read(reinterpret_cast<char*>(bytes->data()), static_cast<std::streamsize>(size))) {
        throw std::runtime_error("I/O error while reading .ctsn file: " + path);
    }
    return bytes;
}

std::string shape_string(const std::vector<uint32_t>& shape) {
    std::string s = "[";
    for (size_t i = 0; i < shape.size(); ++i) {
        s += (i > 0 ? ", " : "") + std::to_string(shape[i]);
    }
    return s + "]";
}

inline float silu(float x) noexcept {
    return x / (1.0f + std::exp(-x));
}

inline float gelu_exact(float x) noexcept {
    constexpr float kInvSqrt2 = 0.7071067811865475244f;
    return 0.5f * x * (1.0f + std::erf(x * kInvSqrt2));
}

/// Dot product with 16 independent partial sums. Without them the compiler may not vectorise the FP32
/// kernel (floating-point addition is not associative), whereas it does vectorise the integer kernel,
/// and a comparison of the two would measure that difference rather than the effect of INT8.
inline float dot_f32(const float* x, const UnalignedF32* w, size_t n) noexcept {
    constexpr size_t kLanes = 16;
    float acc[kLanes] = {};
    size_t i = 0;
    for (; i + kLanes <= n; i += kLanes) {
        for (size_t j = 0; j < kLanes; ++j) {
            acc[j] += x[i + j] * w[i + j];
        }
    }
    float tail = 0.0f;
    for (; i < n; ++i) {
        tail += x[i] * w[i];
    }
    for (size_t width = kLanes / 2; width > 0; width /= 2) {
        for (size_t j = 0; j < width; ++j) {
            acc[j] += acc[j + width];
        }
    }
    return acc[0] + tail;
}

inline int32_t dot_i8(const int8_t* x, const int8_t* w, size_t n) noexcept {
    int32_t acc = 0;
    for (size_t i = 0; i < n; ++i) {
        acc += static_cast<int32_t>(x[i]) * static_cast<int32_t>(w[i]);
    }
    return acc;
}

/// Symmetric INT8 quantisation of one row. Returns the scale `s` with `x[i] ~= s * q[i]`. INT8 has no
/// code for NaN or infinity, so a row that holds one gets the scale NaN: every product with it is then NaN,
/// as in FP32, and the failure reaches the check in `project_logits`.
template <typename FloatPtr>
float quantize_row(FloatPtr x, int8_t* q, size_t n) noexcept {
    float max_abs = 0.0f;
    bool finite = true;
    for (size_t i = 0; i < n; ++i) {
        const float a = std::abs(x[i]);
        finite &= (a <= std::numeric_limits<float>::max()); // false for NaN
        max_abs = std::max(max_abs, a);
    }
    if (!finite) {
        std::fill(q, q + n, int8_t{0});
        return std::numeric_limits<float>::quiet_NaN();
    }
    const bool nonzero = max_abs > 1e-12f;
    const float inv = nonzero ? (127.0f / max_abs) : 0.0f;
    for (size_t i = 0; i < n; ++i) {
        q[i] = static_cast<int8_t>(std::clamp(std::lrint(x[i] * inv), -127L, 127L));
    }
    return nonzero ? (max_abs / 127.0f) : 1.0f;
}

/// Apply LayerNorm along the last dimension of a `[seq_len, dim]` buffer.
void layer_norm(
    const float* x,
    const UnalignedF32* gamma,
    const UnalignedF32* beta,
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

/// Scaled dot-product attention on projected `[len, d_model]` buffers. With `causal`, query `i` sees
/// keys `0..=i` only. Writes the concatenated heads to `ctx` `[q_len, d_model]`.
void attend(
    const float* q,
    size_t q_len,
    const float* k,
    const float* v,
    size_t kv_len,
    float* ctx,
    size_t d_model,
    size_t n_heads,
    bool causal) {
    const size_t head_dim = d_model / n_heads;
    const float scale = 1.0f / std::sqrt(static_cast<float>(head_dim));
    std::vector<float> scores(kv_len);
    std::fill(ctx, ctx + q_len * d_model, 0.0f);

    for (size_t h = 0; h < n_heads; ++h) {
        const size_t h_off = h * head_dim;
        for (size_t qi = 0; qi < q_len; ++qi) {
            const float* qvec = q + qi * d_model + h_off;
            const size_t visible = causal ? std::min(kv_len, qi + 1) : kv_len;

            float max_score = -std::numeric_limits<float>::infinity();
            for (size_t ki = 0; ki < visible; ++ki) {
                scores[ki] = dot_f32(qvec, k + ki * d_model + h_off, head_dim) * scale;
                max_score = std::max(max_score, scores[ki]);
            }
            float sum_exp = 0.0f;
            for (size_t ki = 0; ki < visible; ++ki) {
                scores[ki] = std::exp(scores[ki] - max_score);
                sum_exp += scores[ki];
            }
            const float inv_sum = 1.0f / sum_exp;

            float* cvec = ctx + qi * d_model + h_off;
            for (size_t ki = 0; ki < visible; ++ki) {
                const float w = scores[ki] * inv_sum;
                const float* vvec = v + ki * d_model + h_off;
                for (size_t d = 0; d < head_dim; ++d) {
                    cvec[d] += w * vvec[d];
                }
            }
        }
    }
}

void add_inplace(std::vector<float>& dst, const std::vector<float>& src) noexcept {
    for (size_t i = 0; i < dst.size(); ++i) {
        dst[i] += src[i];
    }
}

void require_finite(std::span<const float> values, const char* what) {
    for (const float v : values) {
        if (!std::isfinite(v)) {
            throw std::invalid_argument(std::string(what) + " contains a non-finite value");
        }
    }
}

/// Number of tokens after `[BOS, TASK]` that decoding may generate, including `<EOS>`.
uint32_t generation_budget(const CtsnConfig& cfg, uint32_t task_token_id, uint32_t max_new_tokens) {
    if (task_token_id < GrammarTokenizer::kTaskSketch2D || task_token_id > GrammarTokenizer::kTaskLeanTactic) {
        throw std::invalid_argument("Decoding requires a <TASK:...> token ID");
    }
    const uint32_t budget = std::min(max_new_tokens, cfg.max_seq_len > 2 ? cfg.max_seq_len - 2 : 0u);
    if (budget < 2) {
        throw std::invalid_argument("Decoding needs room for at least one AST token and <EOS>");
    }
    return budget;
}

uint32_t argmax(const std::vector<float>& logits) noexcept {
    return static_cast<uint32_t>(std::max_element(logits.begin(), logits.end()) - logits.begin());
}

double elapsed_ms_since(std::chrono::steady_clock::time_point t0) {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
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
// CartesiaNetRuntime: weights
// ============================================================================

struct CartesiaNetRuntime::WeightRef {
    const UnalignedF32* f32 = nullptr;
    const QuantizedTensorI8* i8 = nullptr;
    size_t cols = 0;
};

namespace {

/// Matrix layout `[rows, cols]` of a weight with two or more axes (see `QuantizedTensorI8`).
std::pair<uint32_t, uint32_t> matrix_layout(const TensorF32& t) {
    const uint32_t rows = (t.name == "vis_pos") ? t.shape[1] : t.shape[0];
    return {rows, static_cast<uint32_t>(t.numel() / rows)};
}

} // namespace

const TensorF32& CartesiaNetRuntime::require_tensor(const std::string& name) const {
    const auto it = tensors_.find(name);
    if (it == tensors_.end()) {
        throw std::runtime_error("Missing required tensor in .ctsn model: " + name);
    }
    return it->second;
}

const UnalignedF32* CartesiaNetRuntime::vector_param(const std::string& name) const {
    return require_tensor(name).data;
}

CartesiaNetRuntime::WeightRef CartesiaNetRuntime::weight(const std::string& name, bool use_int8) const {
    if (use_int8) {
        const auto it = quantized_i8_.find(name);
        if (it == quantized_i8_.end()) {
            throw std::logic_error("Missing INT8 tensor: " + name);
        }
        return WeightRef{.f32 = nullptr, .i8 = it->second.get(), .cols = it->second->cols};
    }
    const TensorF32& t = require_tensor(name);
    return WeightRef{.f32 = t.data, .i8 = nullptr, .cols = matrix_layout(t).second};
}

void CartesiaNetRuntime::require_precision(bool use_int8) const {
    if (use_int8 && !has_int8_weights()) {
        throw std::logic_error("INT8 weights requested, but quantize_weights_int8() has not been called");
    }
    if (!use_int8 && !has_fp32_) {
        throw std::logic_error("FP32 weights requested, but quantize_weights_int8() has released them");
    }
}

void CartesiaNetRuntime::add_tensor(std::string name, std::vector<uint32_t> shape, std::vector<float> values) {
    auto storage = std::make_shared<const std::vector<float>>(std::move(values));
    const float* data = storage->data();
    tensor_order_.push_back(name);
    TensorF32 tensor{.name = name, .shape = std::move(shape), .data = data, .owner = std::move(storage)};
    tensors_.emplace(std::move(name), std::move(tensor));
}

void CartesiaNetRuntime::quantize_weights_int8(Fp32Weights fp32) {
    require_precision(/*use_int8=*/false);
    std::unordered_map<std::string, std::shared_ptr<const QuantizedTensorI8>> quantized;
    for (const std::string& name : tensor_order_) {
        const TensorF32& t = tensors_.at(name);
        if (t.shape.size() < 2) {
            continue;
        }
        const auto [rows, cols] = matrix_layout(t);
        if (cols > kMaxInt8Cols) {
            throw std::runtime_error("Tensor is too wide for int32 accumulation: " + name);
        }
        const size_t numel = t.numel();
        for (size_t i = 0; i < numel; ++i) {
            if (!std::isfinite(t.data[i])) {
                throw std::runtime_error("Cannot quantise a tensor with a non-finite weight: " + name);
            }
        }
        auto qt = std::make_shared<QuantizedTensorI8>();
        qt->rows = rows;
        qt->cols = cols;
        qt->data.resize(numel);
        qt->scales.resize(rows);
        for (size_t r = 0; r < rows; ++r) {
            qt->scales[r] = quantize_row(t.data + r * cols, qt->data.data() + r * cols, cols);
        }
        quantized.emplace(name, std::move(qt));
#if CARTESIAN_IMPLICATE_HAS_MMAP
        if (mapped_ && fp32 == Fp32Weights::Release) {
            drop_mapped_pages(t.data, numel * sizeof(float));
        }
#endif
    }
    quantized_i8_ = std::move(quantized);

    if (fp32 == Fp32Weights::Keep) {
        return;
    }
    // Every tensor may point into one shared buffer or mapping, which is freed only when no tensor refers
    // to it. The parameters that remain in FP32 therefore move to buffers of their own.
    for (auto& [name, t] : tensors_) {
        if (t.shape.size() >= 2) {
            t.data = nullptr;
            t.owner.reset();
        } else {
            auto storage = std::make_shared<const std::vector<float>>(t.data, t.data + t.numel());
            t.data = storage->data();
            t.owner = std::move(storage);
        }
    }
    has_fp32_ = false;
    mapped_ = false;
}

size_t CartesiaNetRuntime::fp32_weight_bytes() const noexcept {
    size_t total = 0;
    for (const auto& [name, t] : tensors_) {
        total += t.numel() * sizeof(float);
    }
    return total;
}

size_t CartesiaNetRuntime::int8_weight_bytes() const noexcept {
    size_t total = 0;
    for (const auto& [name, t] : tensors_) {
        const auto it = quantized_i8_.find(name);
        total += (it == quantized_i8_.end())
            ? t.numel() * sizeof(float)
            : it->second->data.size() * sizeof(int8_t) + it->second->scales.size() * sizeof(float);
    }
    return total;
}

size_t CartesiaNetRuntime::held_weight_bytes() const noexcept {
    size_t total = 0;
    for (const auto& [name, t] : tensors_) {
        total += (t.data != nullptr) ? t.numel() * sizeof(float) : 0;
    }
    for (const auto& [name, q] : quantized_i8_) {
        total += q->data.size() * sizeof(int8_t) + q->scales.size() * sizeof(float);
    }
    return total;
}

/// Derive the dimensions that the header does not store, and require that the tensors are exactly those of
/// `CartesiaNetV0` with these dimensions. An unknown tensor is an error: ignoring it would mean computing
/// something other than the exported model.
void CartesiaNetRuntime::validate_and_infer_geometry() {
    if (cfg_.version != 1) {
        throw std::runtime_error("Unsupported .ctsn version: " + std::to_string(cfg_.version));
    }
    if (cfg_.vocab_size != GrammarTokenizer::kVocabSize) {
        throw std::runtime_error(
            "Unsupported .ctsn vocab_size " + std::to_string(cfg_.vocab_size) + " (the grammar has " +
            std::to_string(GrammarTokenizer::kVocabSize) + " tokens)");
    }
    if (cfg_.d_model == 0 || cfg_.n_heads == 0 || (cfg_.d_model % cfg_.n_heads) != 0) {
        throw std::runtime_error("Invalid .ctsn d_model / n_heads configuration");
    }
    if (cfg_.dec_layers == 0 || cfg_.d_ff == 0 || cfg_.max_seq_len == 0) {
        throw std::runtime_error("Invalid .ctsn header: dec_layers, d_ff and max_seq_len must be positive");
    }

    size_t matched = 0;
    const auto expect = [&](const std::string& name, std::initializer_list<uint64_t> shape) {
        const TensorF32& t = require_tensor(name);
        if (!std::equal(shape.begin(), shape.end(), t.shape.begin(), t.shape.end())) {
            std::string wanted;
            for (const uint64_t d : shape) {
                wanted += (wanted.empty() ? "" : ", ") + std::to_string(d);
            }
            throw std::runtime_error(
                "Tensor " + name + " has shape " + shape_string(t.shape) + ", but the header implies [" + wanted + "]");
        }
        ++matched;
    };
    const uint64_t d = cfg_.d_model;
    const uint64_t ff = cfg_.d_ff;
    const auto expect_attention = [&](const std::string& p) {
        expect(p + "in_proj_weight", {3 * d, d});
        expect(p + "in_proj_bias", {3 * d});
        expect(p + "out_proj.weight", {d, d});
        expect(p + "out_proj.bias", {d});
    };
    const auto expect_ffn = [&](const std::string& p) {
        expect(p + "linear1.weight", {ff, d});
        expect(p + "linear1.bias", {ff});
        expect(p + "linear2.weight", {d, ff});
        expect(p + "linear2.bias", {d});
    };
    const auto expect_norm = [&](const std::string& p) {
        expect(p + ".weight", {d});
        expect(p + ".bias", {d});
    };
    const auto expect_encoder = [&](const std::string& stack, uint32_t layers) {
        for (uint32_t i = 0; i < layers; ++i) {
            const std::string p = stack + ".layers." + std::to_string(i) + ".";
            expect_attention(p + "self_attn.");
            expect_ffn(p);
            expect_norm(p + "norm1");
            expect_norm(p + "norm2");
        }
    };

    // Numeric point-set encoder. in_features = num_numeric_dims * (1 + 2 * num_fourier_bands).
    const TensorF32& freqs = require_tensor("num_embed.freqs");
    const TensorF32& w0 = require_tensor("num_embed.proj.0.weight");
    if (freqs.shape.size() != 1 || w0.shape.size() != 2) {
        throw std::runtime_error("Invalid rank of num_embed.freqs or num_embed.proj.0.weight");
    }
    const uint64_t per_dim = 1 + 2 * static_cast<uint64_t>(freqs.shape[0]);
    if (w0.shape[1] % per_dim != 0) {
        throw std::runtime_error("num_embed.proj.0.weight does not match the number of Fourier bands");
    }
    num_fourier_bands_ = freqs.shape[0];
    num_numeric_dims_ = static_cast<uint32_t>(w0.shape[1] / per_dim);
    expect("num_embed.freqs", {num_fourier_bands_});
    expect("num_embed.proj.0.weight", {d, num_numeric_dims_ * per_dim});
    expect("num_embed.proj.0.bias", {d});
    expect("num_embed.proj.2.weight", {d, d});
    expect("num_embed.proj.2.bias", {d});
    expect_encoder("num_encoder", cfg_.enc_layers);

    // Visual patch encoder, present if any vis_* tensor is.
    const bool visual = std::any_of(
        tensor_order_.begin(), tensor_order_.end(), [](const std::string& n) { return n.starts_with("vis_"); });
    if (visual) {
        const TensorF32& stem = require_tensor("vis_stem.weight");
        const TensorF32& pos = require_tensor("vis_pos");
        if (stem.shape.size() != 4 || pos.shape.size() != 3) {
            throw std::runtime_error("Invalid rank of vis_stem.weight or vis_pos");
        }
        patch_size_ = stem.shape[2];
        num_patches_ = pos.shape[1];
        patch_grid_ = static_cast<uint32_t>(std::lround(std::sqrt(static_cast<double>(num_patches_))));
        if (static_cast<uint64_t>(patch_grid_) * patch_grid_ != num_patches_) {
            throw std::runtime_error("vis_pos does not hold a square number of patches");
        }
        if (static_cast<uint64_t>(patch_grid_) * patch_size_ > std::numeric_limits<uint32_t>::max() - patch_size_) {
            throw std::runtime_error("Visual encoder raster is too large");
        }
        num_vis_layers_ = std::max(2u, cfg_.enc_layers / 2); // model_spec.py
        expect("vis_stem.weight", {d, 1, patch_size_, patch_size_});
        expect("vis_stem.bias", {d});
        expect("vis_pos", {1, num_patches_, d});
        expect_encoder("vis_encoder", num_vis_layers_);
    }

    // Symbolic decoder.
    expect("tok_emb.weight", {cfg_.vocab_size, d});
    expect("pos_emb.weight", {cfg_.max_seq_len, d});
    for (uint32_t i = 0; i < cfg_.dec_layers; ++i) {
        const std::string p = "decoder.layers." + std::to_string(i) + ".";
        expect_attention(p + "self_attn.");
        expect_attention(p + "multihead_attn.");
        expect_ffn(p);
        expect_norm(p + "norm1");
        expect_norm(p + "norm2");
        expect_norm(p + "norm3");
    }
    expect_norm("norm_f");
    if (tensors_.contains("lm_head.weight")) { // otherwise tied to tok_emb.weight
        expect("lm_head.weight", {cfg_.vocab_size, d});
    }

    if (matched != tensors_.size()) {
        throw std::runtime_error(
            "The .ctsn file holds " + std::to_string(tensors_.size() - matched) +
            " tensor(s) that are not part of the model described by its header");
    }
}

CartesiaNetRuntime CartesiaNetRuntime::parse(
    std::span<const std::byte> bytes,
    const std::shared_ptr<const void>& owner) {
    ByteReader in(bytes);
    const auto magic = in.take(sizeof(kCtsnMagic), "magic");
    if (std::memcmp(magic.data(), kCtsnMagic, sizeof(kCtsnMagic)) != 0) {
        throw std::runtime_error("Invalid .ctsn magic header");
    }

    CartesiaNetRuntime rt;
    CtsnConfig& cfg = rt.cfg_;
    cfg.version = in.u32("header");
    cfg.vocab_size = in.u32("header");
    cfg.d_model = in.u32("header");
    cfg.n_heads = in.u32("header");
    cfg.enc_layers = in.u32("header");
    cfg.dec_layers = in.u32("header");
    cfg.d_ff = in.u32("header");
    cfg.max_seq_len = in.u32("header");
    cfg.num_tensors = in.u32("header");

    for (uint32_t idx = 0; idx < cfg.num_tensors; ++idx) {
        const uint32_t name_len = in.u32("tensor name length");
        const auto name_bytes = in.take(name_len, "tensor name");
        std::string name(reinterpret_cast<const char*>(name_bytes.data()), name_bytes.size());

        const uint32_t ndim = in.u32("tensor rank");
        if (ndim == 0 || ndim > in.remaining() / 4) {
            throw std::runtime_error("Invalid rank of tensor: " + name);
        }
        std::vector<uint32_t> shape(ndim);
        uint64_t numel = 1;
        for (uint32_t& dim : shape) {
            dim = in.u32("tensor shape");
            // Dividing the limit instead of multiplying first keeps the product from overflowing.
            if (dim == 0 || dim > in.remaining() / sizeof(float) / numel) {
                throw std::runtime_error("Shape of tensor exceeds the file size or is empty: " + name);
            }
            numel *= dim;
        }
        if (in.u32("tensor dtype") != 0) {
            throw std::runtime_error("Unsupported .ctsn tensor dtype (expected 0=f32) for tensor: " + name);
        }
        if (in.u64("tensor byte count") != numel * sizeof(float)) {
            throw std::runtime_error("Tensor byte count mismatch for tensor: " + name);
        }
        const auto payload = in.take(static_cast<size_t>(numel) * sizeof(float), "tensor payload");

        if (rt.tensors_.contains(name)) {
            throw std::runtime_error("Duplicate tensor in .ctsn file: " + name);
        }
        if constexpr (kWeightsUsableInPlace) {
            rt.tensor_order_.push_back(name);
            TensorF32 tensor{
                .name = name,
                .shape = std::move(shape),
                .data = reinterpret_cast<const UnalignedF32*>(payload.data()),
                .owner = owner,
            };
            rt.tensors_.emplace(std::move(name), std::move(tensor));
        } else {
            std::vector<float> values(static_cast<size_t>(numel));
            ByteReader words(payload);
            for (float& v : values) {
                v = std::bit_cast<float>(words.u32("tensor payload"));
            }
            rt.add_tensor(std::move(name), std::move(shape), std::move(values));
        }
    }
    if (in.remaining() != 0) {
        throw std::runtime_error("Unexpected trailing bytes at end of .ctsn file");
    }

    rt.validate_and_infer_geometry();
    return rt;
}

CartesiaNetRuntime CartesiaNetRuntime::load_ctsn(const std::string& path, LoadMode mode) {
#if CARTESIAN_IMPLICATE_HAS_MMAP
    if (mode == LoadMode::Map && kWeightsUsableInPlace) {
        const MappedBytes file = map_file(path);
        CartesiaNetRuntime rt = parse({static_cast<const std::byte*>(file.owner.get()), file.size}, file.owner);
        rt.mapped_ = true;
        return rt;
    }
#else
    (void)mode;
#endif
    const auto bytes = read_file(path);
    return parse(*bytes, bytes);
}

CartesiaNetRuntime CartesiaNetRuntime::load_ctsn_from_memory(std::span<const std::byte> bytes) {
    const auto copy = std::make_shared<const std::vector<std::byte>>(bytes.begin(), bytes.end());
    return parse(*copy, copy);
}

void CartesiaNetRuntime::save_ctsn(const std::string& path) const {
    require_precision(/*use_int8=*/false);
    // Never truncate `path` itself: this runtime, or another one, may have it mapped.
    static std::atomic<uint64_t> counter{0};
    const std::string tmp_path = path + ".tmp" + std::to_string(std::random_device{}()) + "_" +
                                 std::to_string(counter.fetch_add(1, std::memory_order_relaxed));
    std::ofstream out(tmp_path, std::ios::binary | std::ios::trunc);
    if (!out) {
        throw std::runtime_error("Failed to open .ctsn file for writing: " + tmp_path);
    }

    out.write(kCtsnMagic, sizeof(kCtsnMagic));
    for (const uint32_t v : {cfg_.version, cfg_.vocab_size, cfg_.d_model, cfg_.n_heads, cfg_.enc_layers,
                             cfg_.dec_layers, cfg_.d_ff, cfg_.max_seq_len,
                             static_cast<uint32_t>(tensor_order_.size())}) {
        write_u32_le(out, v);
    }
    for (const std::string& name : tensor_order_) {
        const TensorF32& t = tensors_.at(name);
        write_u32_le(out, static_cast<uint32_t>(t.name.size()));
        out.write(t.name.data(), static_cast<std::streamsize>(t.name.size()));
        write_u32_le(out, static_cast<uint32_t>(t.shape.size()));
        for (const uint32_t dim : t.shape) {
            write_u32_le(out, dim);
        }
        write_u32_le(out, 0u); // dtype = f32
        const size_t numel = t.numel();
        write_u64_le(out, static_cast<uint64_t>(numel) * sizeof(float));
        if constexpr (std::endian::native == std::endian::little) {
            out.write(reinterpret_cast<const char*>(t.data), static_cast<std::streamsize>(numel * sizeof(float)));
        } else {
            for (size_t i = 0; i < numel; ++i) {
                write_u32_le(out, std::bit_cast<uint32_t>(static_cast<float>(t.data[i])));
            }
        }
    }
    out.close();

    std::error_code ec;
    if (out.fail()) {
        std::filesystem::remove(tmp_path, ec);
        throw std::runtime_error("I/O error while writing .ctsn file: " + tmp_path);
    }
    std::filesystem::rename(tmp_path, path, ec);
    if (ec) {
        std::error_code ignored;
        std::filesystem::remove(tmp_path, ignored);
        throw std::runtime_error("Failed to move .ctsn file into place: " + path);
    }
}

CartesiaNetRuntime CartesiaNetRuntime::create_seeded(
    CtsnConfig cfg,
    uint64_t seed,
    uint32_t num_numeric_dims,
    uint32_t num_fourier_bands,
    uint32_t raster_size,
    uint32_t patch_size) {
    if (cfg.d_model == 0 || cfg.n_heads == 0 || (cfg.d_model % cfg.n_heads) != 0) {
        throw std::invalid_argument("CartesiaNetRuntime::create_seeded requires d_model divisible by n_heads");
    }
    if (num_numeric_dims == 0 || num_fourier_bands == 0) {
        throw std::invalid_argument("CartesiaNetRuntime::create_seeded requires numeric dimensions and Fourier bands");
    }
    if (raster_size != 0 && (patch_size == 0 || raster_size < patch_size)) {
        throw std::invalid_argument("CartesiaNetRuntime::create_seeded requires raster_size >= patch_size > 0");
    }

    std::mt19937_64 rng(seed);
    std::normal_distribution<float> norm_dist(0.0f, 0.02f);

    CartesiaNetRuntime rt;
    rt.cfg_ = cfg;
    rt.cfg_.version = 1;

    const auto numel = [](const std::vector<uint32_t>& shape) {
        size_t n = 1;
        for (const uint32_t dim : shape) {
            n *= dim;
        }
        return n;
    };
    const auto add_normal = [&](const std::string& name, std::vector<uint32_t> shape) {
        std::vector<float> values(numel(shape));
        for (float& v : values) {
            v = norm_dist(rng);
        }
        rt.add_tensor(name, std::move(shape), std::move(values));
    };
    const auto add_fill = [&](const std::string& name, std::vector<uint32_t> shape, float value) {
        std::vector<float> values(numel(shape), value);
        rt.add_tensor(name, std::move(shape), std::move(values));
    };
    const uint32_t d = cfg.d_model;
    const auto add_norm = [&](const std::string& p) {
        add_fill(p + ".weight", {d}, 1.0f);
        add_fill(p + ".bias", {d}, 0.0f);
    };
    const auto add_attention = [&](const std::string& p) {
        add_normal(p + "in_proj_weight", {3u * d, d});
        add_fill(p + "in_proj_bias", {3u * d}, 0.0f);
        add_normal(p + "out_proj.weight", {d, d});
        add_fill(p + "out_proj.bias", {d}, 0.0f);
    };
    const auto add_ffn = [&](const std::string& p) {
        add_normal(p + "linear1.weight", {cfg.d_ff, d});
        add_fill(p + "linear1.bias", {cfg.d_ff}, 0.0f);
        add_normal(p + "linear2.weight", {d, cfg.d_ff});
        add_fill(p + "linear2.bias", {d}, 0.0f);
    };
    const auto add_encoder = [&](const std::string& stack, uint32_t layers) {
        for (uint32_t i = 0; i < layers; ++i) {
            const std::string p = stack + ".layers." + std::to_string(i) + ".";
            add_norm(p + "norm1");
            add_attention(p + "self_attn.");
            add_norm(p + "norm2");
            add_ffn(p);
        }
    };

    // 1. SignLogFourierEmbed and numeric encoder
    std::vector<float> freqs(num_fourier_bands);
    for (uint32_t k = 0; k < num_fourier_bands; ++k) {
        freqs[k] = std::ldexp(1.0f, static_cast<int>(k));
    }
    rt.add_tensor("num_embed.freqs", {num_fourier_bands}, std::move(freqs));
    add_normal("num_embed.proj.0.weight", {d, num_numeric_dims * (1u + 2u * num_fourier_bands)});
    add_fill("num_embed.proj.0.bias", {d}, 0.0f);
    add_normal("num_embed.proj.2.weight", {d, d});
    add_fill("num_embed.proj.2.bias", {d}, 0.0f);
    add_encoder("num_encoder", cfg.enc_layers);

    // 2. Token and position embeddings, symbolic decoder, final LayerNorm (lm_head is tied to tok_emb)
    add_normal("tok_emb.weight", {cfg.vocab_size, d});
    add_normal("pos_emb.weight", {cfg.max_seq_len, d});
    for (uint32_t i = 0; i < cfg.dec_layers; ++i) {
        const std::string p = "decoder.layers." + std::to_string(i) + ".";
        add_norm(p + "norm1");
        add_attention(p + "self_attn.");
        add_norm(p + "norm2");
        add_attention(p + "multihead_attn.");
        add_norm(p + "norm3");
        add_ffn(p);
    }
    add_norm("norm_f");

    // 3. Visual patch encoder
    if (raster_size != 0) {
        const uint32_t grid = raster_size / patch_size;
        add_normal("vis_stem.weight", {d, 1u, patch_size, patch_size});
        add_fill("vis_stem.bias", {d}, 0.0f);
        add_normal("vis_pos", {1u, grid * grid, d});
        add_encoder("vis_encoder", std::max(2u, cfg.enc_layers / 2));
    }

    rt.cfg_.num_tensors = static_cast<uint32_t>(rt.tensor_order_.size());
    rt.validate_and_infer_geometry();
    return rt;
}

// ============================================================================
// CartesiaNetRuntime: layers
// ============================================================================

/// `out[t, o] = dot(x[t], W[row_offset + o]) + bias[o]`. Each output depends on its own row only, so
/// the partition into threads does not change any bit of the result.
void CartesiaNetRuntime::linear(
    const WeightRef& w,
    size_t row_offset,
    const UnalignedF32* bias,
    const float* x,
    size_t seq_len,
    float* out,
    size_t out_dim) const {
    const size_t in_dim = w.cols;
    const auto run = [&](const auto& rows) {
        if (num_threads_ > 1 && seq_len * in_dim * out_dim >= parallel_threshold_) {
            detail::RowThreadPool::instance().parallel_rows(out_dim, num_threads_, rows);
        } else {
            rows(size_t{0}, out_dim);
        }
    };

    if (w.i8 == nullptr) {
        const UnalignedF32* base = w.f32 + row_offset * in_dim;
        run([&](size_t r0, size_t r1) noexcept {
            for (size_t o = r0; o < r1; ++o) {
                const float b = (bias != nullptr) ? bias[o] : 0.0f;
                for (size_t t = 0; t < seq_len; ++t) {
                    out[t * out_dim + o] = dot_f32(x + t * in_dim, base + o * in_dim, in_dim) + b;
                }
            }
        });
        return;
    }

    // Dynamic symmetric INT8 activations, one scale per token; int32 accumulation.
    std::vector<int8_t> qx(seq_len * in_dim);
    std::vector<float> x_scales(seq_len);
    for (size_t t = 0; t < seq_len; ++t) {
        x_scales[t] = quantize_row(x + t * in_dim, qx.data() + t * in_dim, in_dim);
    }
    const int8_t* base = w.i8->data.data() + row_offset * in_dim;
    const float* scales = w.i8->scales.data() + row_offset;
    run([&](size_t r0, size_t r1) noexcept {
        for (size_t o = r0; o < r1; ++o) {
            const float b = (bias != nullptr) ? bias[o] : 0.0f;
            for (size_t t = 0; t < seq_len; ++t) {
                const int32_t acc = dot_i8(qx.data() + t * in_dim, base + o * in_dim, in_dim);
                out[t * out_dim + o] = static_cast<float>(acc) * (x_scales[t] * scales[o]) + b;
            }
        }
    });
}

/// Pre-LN attention with residual: `x += Attention(LN(x), kv)`, where `kv` is `memory` or `LN(x)`.
/// `in_proj_weight` `[3D, D]` stacks the query, key and value projections, as in `nn.MultiheadAttention`.
void CartesiaNetRuntime::add_attention_block(
    std::vector<float>& x,
    size_t len,
    const std::string& norm,
    const std::string& attn,
    const EncodedMemory* memory,
    bool causal,
    bool use_int8) const {
    const size_t d = cfg_.d_model;
    std::vector<float> h(len * d);
    layer_norm(x.data(), vector_param(norm + ".weight"), vector_param(norm + ".bias"), h.data(), len, d);

    const float* kv = (memory != nullptr) ? memory->data.data() : h.data();
    const size_t kv_len = (memory != nullptr) ? memory->len() : len;
    const WeightRef in_w = weight(attn + "in_proj_weight", use_int8);
    const UnalignedF32* in_b = vector_param(attn + "in_proj_bias");
    std::vector<float> q(len * d);
    std::vector<float> k(kv_len * d);
    std::vector<float> v(kv_len * d);
    linear(in_w, 0, in_b, h.data(), len, q.data(), d);
    linear(in_w, d, in_b + d, kv, kv_len, k.data(), d);
    linear(in_w, 2 * d, in_b + 2 * d, kv, kv_len, v.data(), d);

    attend(q.data(), len, k.data(), v.data(), kv_len, h.data(), d, cfg_.n_heads, causal);
    linear(weight(attn + "out_proj.weight", use_int8), 0, vector_param(attn + "out_proj.bias"), h.data(), len, q.data(), d);
    add_inplace(x, q);
}

/// Pre-LN feed-forward with residual: `x += W2 GELU(W1 LN(x) + b1) + b2`.
void CartesiaNetRuntime::add_ffn_block(
    std::vector<float>& x,
    size_t len,
    const std::string& layer,
    const char* norm,
    bool use_int8) const {
    const size_t d = cfg_.d_model;
    std::vector<float> h(len * d);
    const std::string n = layer + norm;
    layer_norm(x.data(), vector_param(n + ".weight"), vector_param(n + ".bias"), h.data(), len, d);
    std::vector<float> hidden(len * cfg_.d_ff);
    linear(weight(layer + "linear1.weight", use_int8), 0, vector_param(layer + "linear1.bias"), h.data(), len, hidden.data(), cfg_.d_ff);
    for (float& value : hidden) {
        value = gelu_exact(value);
    }
    linear(weight(layer + "linear2.weight", use_int8), 0, vector_param(layer + "linear2.bias"), hidden.data(), len, h.data(), d);
    add_inplace(x, h);
}

void CartesiaNetRuntime::run_encoder(
    std::vector<float>& x,
    size_t len,
    const char* stack,
    uint32_t layers,
    bool use_int8) const {
    for (uint32_t i = 0; i < layers; ++i) {
        const std::string p = std::string(stack) + ".layers." + std::to_string(i) + ".";
        add_attention_block(x, len, p + "norm1", p + "self_attn.", nullptr, /*causal=*/false, use_int8);
        add_ffn_block(x, len, p, "norm2", use_int8);
    }
}

// ============================================================================
// CartesiaNetRuntime: encoders
// ============================================================================

std::vector<float> CartesiaNetRuntime::encode_points(
    const std::vector<float>& points,
    size_t num_points,
    bool use_int8) const {
    const size_t D = num_numeric_dims_;
    const size_t K = num_fourier_bands_;
    const size_t d_model = cfg_.d_model;
    const size_t feat_dim = D * (1 + 2 * K);
    if (num_points == 0 || points.size() / D != num_points || points.size() % D != 0) {
        throw std::invalid_argument("encode: points must hold num_points * num_numeric_dims values, num_points > 0");
    }
    require_finite(points, "encode: points");

    // SignLogFourierEmbed: [signed_log, sin(signed_log * freqs), cos(signed_log * freqs)]
    const UnalignedF32* freqs = vector_param("num_embed.freqs");
    std::vector<float> feats(num_points * feat_dim);
    for (size_t n = 0; n < num_points; ++n) {
        const float* pt = points.data() + n * D;
        float* frow = feats.data() + n * feat_dim;
        for (size_t d = 0; d < D; ++d) {
            const float signed_log = std::copysign(std::log1p(std::abs(pt[d])), pt[d]);
            frow[d] = signed_log;
            for (size_t k = 0; k < K; ++k) {
                const float angle = signed_log * freqs[k];
                frow[D + d * K + k] = std::sin(angle);
                frow[D + D * K + d * K + k] = std::cos(angle);
            }
        }
    }

    std::vector<float> hidden(num_points * d_model);
    linear(weight("num_embed.proj.0.weight", use_int8), 0, vector_param("num_embed.proj.0.bias"), feats.data(), num_points, hidden.data(), d_model);
    for (float& v : hidden) {
        v = silu(v);
    }
    std::vector<float> x(num_points * d_model);
    linear(weight("num_embed.proj.2.weight", use_int8), 0, vector_param("num_embed.proj.2.bias"), hidden.data(), num_points, x.data(), d_model);

    run_encoder(x, num_points, "num_encoder", cfg_.enc_layers, use_int8);
    return x;
}

std::vector<float> CartesiaNetRuntime::encode_raster(std::span<const float> raster, bool use_int8) const {
    const size_t P = patch_size_;
    const size_t grid = patch_grid_;
    const size_t d_model = cfg_.d_model;
    const size_t side = static_cast<size_t>(std::lround(std::sqrt(static_cast<double>(raster.size()))));
    if (side * side != raster.size() || side / P != grid) {
        throw std::invalid_argument(
            "encode: the raster must be square with side " + std::to_string(raster_size()) + ", got " +
            std::to_string(raster.size()) + " values");
    }
    require_finite(raster, "encode: raster");

    // Conv2d(1, D, kernel=P, stride=P) is one linear map per patch. flatten(2).transpose(1, 2) orders the
    // patches row by row.
    std::vector<float> patches(num_patches_ * P * P);
    for (size_t gy = 0; gy < grid; ++gy) {
        for (size_t gx = 0; gx < grid; ++gx) {
            float* patch = patches.data() + (gy * grid + gx) * P * P;
            for (size_t py = 0; py < P; ++py) {
                const auto row = raster.subspan((gy * P + py) * side + gx * P, P);
                std::copy(row.begin(), row.end(), patch + py * P);
            }
        }
    }
    std::vector<float> x(num_patches_ * d_model);
    linear(weight("vis_stem.weight", use_int8), 0, vector_param("vis_stem.bias"), patches.data(), num_patches_, x.data(), d_model);

    const WeightRef pos = weight("vis_pos", use_int8);
    for (size_t i = 0; i < x.size(); ++i) {
        x[i] += (pos.i8 != nullptr) ? pos.i8->scales[i / d_model] * static_cast<float>(pos.i8->data[i]) : pos.f32[i];
    }

    run_encoder(x, num_patches_, "vis_encoder", num_vis_layers_, use_int8);
    return x;
}

EncodedMemory CartesiaNetRuntime::encode(
    const std::vector<float>& points,
    size_t num_points,
    std::span<const float> raster,
    bool use_int8) const {
    require_precision(use_int8);
    if (requires_raster() && raster.empty()) {
        throw std::invalid_argument(
            "This model has a visual encoder (vis_* tensors) and requires a " + std::to_string(raster_size()) + "x" +
            std::to_string(raster_size()) + " raster");
    }
    if (!requires_raster() && !raster.empty()) {
        throw std::invalid_argument("This model has no visual encoder and cannot use a raster");
    }

    EncodedMemory memory;
    memory.data = encode_points(points, num_points, use_int8);
    memory.num_points = num_points;
    if (requires_raster()) {
        const std::vector<float> visual = encode_raster(raster, use_int8);
        memory.data.insert(memory.data.end(), visual.begin(), visual.end());
        memory.num_visual_tokens = num_patches_;
    }
    return memory;
}

// ============================================================================
// CartesiaNetRuntime: decoder
// ============================================================================

void CartesiaNetRuntime::check_memory(const EncodedMemory& memory) const {
    if (memory.num_points == 0 || memory.data.size() != memory.len() * cfg_.d_model) {
        throw std::invalid_argument("Encoder memory does not hold [num_points + num_visual_tokens, d_model] values");
    }
    if (memory.num_visual_tokens != num_patches_) {
        throw std::invalid_argument(
            "Encoder memory holds " + std::to_string(memory.num_visual_tokens) + " visual tokens, but the model expects " +
            std::to_string(num_patches_));
    }
}

void CartesiaNetRuntime::embed_token(uint32_t token_id, size_t pos, bool use_int8, float* out) const {
    if (token_id >= cfg_.vocab_size) {
        throw std::out_of_range("Token ID >= vocab_size");
    }
    const size_t d_model = cfg_.d_model;
    const auto add_row = [&](const WeightRef& w, size_t row) {
        for (size_t d = 0; d < d_model; ++d) {
            out[d] += (w.i8 != nullptr) ? w.i8->scales[row] * static_cast<float>(w.i8->data[row * d_model + d])
                                        : w.f32[row * d_model + d];
        }
    };
    std::fill(out, out + d_model, 0.0f);
    add_row(weight("tok_emb.weight", use_int8), token_id);
    add_row(weight("pos_emb.weight", use_int8), pos);
}

std::vector<float> CartesiaNetRuntime::project_logits(const float* hidden, bool use_int8) const {
    std::vector<float> h(cfg_.d_model);
    layer_norm(hidden, vector_param("norm_f.weight"), vector_param("norm_f.bias"), h.data(), 1, cfg_.d_model);
    const char* head = tensors_.contains("lm_head.weight") ? "lm_head.weight" : "tok_emb.weight";
    std::vector<float> logits(cfg_.vocab_size);
    linear(weight(head, use_int8), 0, nullptr, h.data(), 1, logits.data(), cfg_.vocab_size);
    if (!std::all_of(logits.begin(), logits.end(), [](float v) { return std::isfinite(v); })) {
        throw std::runtime_error("The model produced a non-finite logit (corrupt weights or overflow)");
    }
    return logits;
}

std::vector<float> CartesiaNetRuntime::decode_last_logits(
    const std::vector<uint32_t>& tgt_tokens,
    const EncodedMemory& memory,
    bool use_int8) const {
    require_precision(use_int8);
    check_memory(memory);
    const size_t T = tgt_tokens.size();
    const size_t d_model = cfg_.d_model;
    if (T == 0 || T > cfg_.max_seq_len) {
        throw std::invalid_argument("decode_last_logits: target sequence length out of [1, max_seq_len]");
    }

    std::vector<float> x(T * d_model);
    for (size_t t = 0; t < T; ++t) {
        embed_token(tgt_tokens[t], t, use_int8, x.data() + t * d_model);
    }
    for (uint32_t i = 0; i < cfg_.dec_layers; ++i) {
        const std::string p = "decoder.layers." + std::to_string(i) + ".";
        add_attention_block(x, T, p + "norm1", p + "self_attn.", nullptr, /*causal=*/true, use_int8);
        add_attention_block(x, T, p + "norm2", p + "multihead_attn.", &memory, /*causal=*/false, use_int8);
        add_ffn_block(x, T, p, "norm3", use_int8);
    }
    return project_logits(x.data() + (T - 1) * d_model, use_int8);
}

DecoderKVCache CartesiaNetRuntime::init_kv_cache(const EncodedMemory& memory, bool use_int8) const {
    require_precision(use_int8);
    check_memory(memory);
    const size_t d = cfg_.d_model;

    DecoderKVCache cache;
    cache.mem_len = memory.len();
    cache.layers.resize(cfg_.dec_layers);
    for (uint32_t i = 0; i < cfg_.dec_layers; ++i) {
        const std::string attn = "decoder.layers." + std::to_string(i) + ".multihead_attn.";
        const WeightRef in_w = weight(attn + "in_proj_weight", use_int8);
        const UnalignedF32* in_b = vector_param(attn + "in_proj_bias");
        auto cross = std::make_shared<CrossAttentionKV>();
        cross->k.resize(cache.mem_len * d);
        cross->v.resize(cache.mem_len * d);
        linear(in_w, d, in_b + d, memory.data.data(), cache.mem_len, cross->k.data(), d);
        linear(in_w, 2 * d, in_b + 2 * d, memory.data.data(), cache.mem_len, cross->v.data(), d);
        cache.layers[i].cross = std::move(cross);
    }
    return cache;
}

std::vector<float> CartesiaNetRuntime::decode_step(
    uint32_t token_id,
    size_t pos,
    DecoderKVCache& cache,
    bool compute_logits,
    bool use_int8) const {
    require_precision(use_int8);
    const size_t d = cfg_.d_model;
    if (pos >= cfg_.max_seq_len) {
        throw std::out_of_range("decode_step_cached: pos >= max_seq_len");
    }
    if (pos != cache.cur_len) {
        throw std::invalid_argument("decode_step_cached: pos must equal cache.cur_len for sequential decoding");
    }
    if (cache.layers.size() != cfg_.dec_layers) {
        throw std::invalid_argument("decode_step_cached: cache layer count mismatch");
    }

    std::vector<float> x(d);
    embed_token(token_id, pos, use_int8, x.data());
    std::vector<float> h(d);
    std::vector<float> q(d);
    std::vector<float> ctx(d);

    for (uint32_t i = 0; i < cfg_.dec_layers; ++i) {
        const std::string p = "decoder.layers." + std::to_string(i) + ".";
        DecoderLayerKVCache& lc = cache.layers[i];

        // 1. Causal self-attention: append this position's K/V to the cache.
        {
            const std::string attn = p + "self_attn.";
            const WeightRef in_w = weight(attn + "in_proj_weight", use_int8);
            const UnalignedF32* in_b = vector_param(attn + "in_proj_bias");
            layer_norm(x.data(), vector_param(p + "norm1.weight"), vector_param(p + "norm1.bias"), h.data(), 1, d);
            lc.self_k.resize((pos + 1) * d);
            lc.self_v.resize((pos + 1) * d);
            linear(in_w, 0, in_b, h.data(), 1, q.data(), d);
            linear(in_w, d, in_b + d, h.data(), 1, lc.self_k.data() + pos * d, d);
            linear(in_w, 2 * d, in_b + 2 * d, h.data(), 1, lc.self_v.data() + pos * d, d);
            attend(q.data(), 1, lc.self_k.data(), lc.self_v.data(), pos + 1, ctx.data(), d, cfg_.n_heads, false);
            linear(weight(attn + "out_proj.weight", use_int8), 0, vector_param(attn + "out_proj.bias"), ctx.data(), 1, h.data(), d);
            add_inplace(x, h);
        }

        // 2. Cross-attention to the precomputed memory K/V.
        {
            const std::string attn = p + "multihead_attn.";
            layer_norm(x.data(), vector_param(p + "norm2.weight"), vector_param(p + "norm2.bias"), h.data(), 1, d);
            linear(weight(attn + "in_proj_weight", use_int8), 0, vector_param(attn + "in_proj_bias"), h.data(), 1, q.data(), d);
            attend(q.data(), 1, lc.cross->k.data(), lc.cross->v.data(), cache.mem_len, ctx.data(), d, cfg_.n_heads, false);
            linear(weight(attn + "out_proj.weight", use_int8), 0, vector_param(attn + "out_proj.bias"), ctx.data(), 1, h.data(), d);
            add_inplace(x, h);
        }

        // 3. Feed-forward.
        add_ffn_block(x, 1, p, "norm3", use_int8);
    }

    cache.cur_len = pos + 1;
    return compute_logits ? project_logits(x.data(), use_int8) : std::vector<float>{};
}

std::vector<float> CartesiaNetRuntime::decode_step_cached(
    uint32_t token_id,
    size_t pos,
    DecoderKVCache& cache,
    bool compute_logits) const {
    return decode_step(token_id, pos, cache, compute_logits, /*use_int8=*/false);
}

std::vector<float> CartesiaNetRuntime::decode_step_cached_int8(
    uint32_t token_id,
    size_t pos,
    DecoderKVCache& cache,
    bool compute_logits) const {
    return decode_step(token_id, pos, cache, compute_logits, /*use_int8=*/true);
}

// ============================================================================
// CartesiaNetRuntime: grammar-constrained search
// ============================================================================

DecodeResult CartesiaNetRuntime::greedy_decode(
    const std::vector<float>& points,
    size_t num_points,
    uint32_t task_token_id,
    uint32_t max_new_tokens,
    bool use_kv_cache,
    bool use_int8,
    std::span<const float> raster) const {
    const auto t0 = std::chrono::steady_clock::now();
    const uint32_t budget = generation_budget(cfg_, task_token_id, max_new_tokens);
    const EncodedMemory memory = encode(points, num_points, raster, use_int8);

    std::vector<uint32_t> tokens = {GrammarTokenizer::kBosId, task_token_id};
    GrammarState state{};
    DecoderKVCache cache;
    if (use_kv_cache) {
        cache = init_kv_cache(memory, use_int8);
        (void)decode_step(GrammarTokenizer::kBosId, 0, cache, /*compute_logits=*/false, use_int8);
    }
    for (uint32_t step = 0; step < budget && !state.done; ++step) {
        std::vector<float> logits = use_kv_cache
            ? decode_step(tokens.back(), tokens.size() - 1, cache, /*compute_logits=*/true, use_int8)
            : decode_last_logits(tokens, memory, use_int8);
        // Reserve one token for <EOS>, as tokenizer.valid_next_token_mask does.
        GrammarTokenizer::apply_grammar_mask(logits, state, static_cast<int32_t>(budget - step) - 1);
        const uint32_t best = argmax(logits);
        tokens.push_back(best);
        state = GrammarTokenizer::step_grammar(state, best);
    }

    const double elapsed_ms = elapsed_ms_since(t0);
    return DecodeResult{
        .token_ids = tokens,
        .formatted = GrammarTokenizer{}.format_tokens(tokens),
        .valid_ast = GrammarTokenizer::verify_sequence(tokens),
        .elapsed_ms = elapsed_ms,
        .ms_per_token = elapsed_ms / static_cast<double>(tokens.size() - 2),
    };
}

struct CartesiaNetRuntime::Beam {
    std::vector<uint32_t> tokens;
    GrammarState state;
    double log_prob = 0.0;
    double rank = 0.0;
    DecoderKVCache cache; // empty once the beam is finished
};

std::vector<CartesiaNetRuntime::Beam> CartesiaNetRuntime::search(
    SearchKind kind,
    const std::vector<float>& points,
    size_t num_points,
    uint32_t task_token_id,
    uint32_t beam_size,
    uint32_t max_new_tokens,
    bool use_int8,
    std::span<const float> raster) const {
    const uint32_t budget = generation_budget(cfg_, task_token_id, max_new_tokens);
    const EncodedMemory memory = encode(points, num_points, raster, use_int8);
    const bool structures = kind == SearchKind::Structures;

    struct Candidate {
        double log_prob;
        double rank;
        size_t parent;
        uint32_t token; // ignored if the parent is finished
    };
    const auto rank = [&](double log_prob, size_t length) {
        return structures ? log_prob : log_prob / static_cast<double>(length - 1);
    };

    std::vector<Beam> beams(1);
    beams[0].tokens = {GrammarTokenizer::kBosId, task_token_id};
    beams[0].cache = init_kv_cache(memory, use_int8);
    (void)decode_step(GrammarTokenizer::kBosId, 0, beams[0].cache, /*compute_logits=*/false, use_int8);

    for (uint32_t step = 0; step < budget; ++step) {
        if (std::all_of(beams.begin(), beams.end(), [](const Beam& b) { return b.state.done; })) {
            break;
        }

        // As in Python: finished beams first, then expansions, then a stable sort.
        std::vector<Candidate> candidates;
        for (size_t bi = 0; bi < beams.size(); ++bi) {
            if (beams[bi].state.done) {
                candidates.push_back({beams[bi].log_prob, beams[bi].rank, bi, 0});
            }
        }
        for (size_t bi = 0; bi < beams.size(); ++bi) {
            Beam& b = beams[bi];
            if (b.state.done) {
                continue;
            }
            std::vector<float> logits =
                decode_step(b.tokens.back(), b.tokens.size() - 1, b.cache, /*compute_logits=*/true, use_int8);
            GrammarTokenizer::apply_grammar_mask(logits, b.state, static_cast<int32_t>(budget - step) - 1);
            if (structures && b.state.float_phase != 0) { // a digit: greedy and not scored
                candidates.push_back({b.log_prob, b.rank, bi, argmax(logits)});
                continue;
            }

            // Log-softmax over the tokens that the grammar allows
            const double max_logit = static_cast<double>(*std::max_element(logits.begin(), logits.end()));
            std::vector<std::pair<float, uint32_t>> allowed;
            double sum_exp = 0.0;
            for (uint32_t id = 0; id < logits.size(); ++id) {
                if (std::isfinite(logits[id])) {
                    allowed.emplace_back(logits[id], id);
                    sum_exp += std::exp(static_cast<double>(logits[id]) - max_logit);
                }
            }
            const double log_z = max_logit + std::log(sum_exp);
            const size_t k = std::min<size_t>(beam_size, allowed.size());
            std::partial_sort(
                allowed.begin(), allowed.begin() + static_cast<std::ptrdiff_t>(k), allowed.end(),
                [](const auto& a, const auto& c) { return a.first > c.first || (a.first == c.first && a.second < c.second); });
            for (size_t j = 0; j < k; ++j) {
                double token_log_prob = static_cast<double>(allowed[j].first) - log_z;
                if (structures) {
                    // log_softmax in single precision, as in PyTorch: a nearly certain token gets exactly 0
                    // there, not -1e-12. Sums of such values in double do not depend on the order of the
                    // terms, so sequences that contain the same probabilities tie, as they do in Python.
                    token_log_prob = static_cast<double>(
                        (allowed[j].first - static_cast<float>(max_logit)) - std::log(static_cast<float>(sum_exp)));
                }
                const double log_prob = b.log_prob + token_log_prob;
                candidates.push_back({log_prob, rank(log_prob, b.tokens.size() + 1), bi, allowed[j].second});
            }
        }
        std::stable_sort(candidates.begin(), candidates.end(), [](const Candidate& a, const Candidate& c) {
            return a.rank > c.rank;
        });
        candidates.resize(std::min<size_t>(beam_size, candidates.size()));

        std::vector<size_t> children(beams.size(), 0);
        for (const Candidate& c : candidates) {
            ++children[c.parent];
        }
        std::vector<Beam> next;
        next.reserve(candidates.size());
        for (const Candidate& c : candidates) {
            Beam& parent = beams[c.parent];
            // The KV cache is copied only for a parent that has further children.
            Beam child = --children[c.parent] == 0 ? std::move(parent) : parent;
            if (!child.state.done) {
                child.tokens.push_back(c.token);
                child.state = GrammarTokenizer::step_grammar(child.state, c.token);
                child.log_prob = c.log_prob;
                child.rank = c.rank;
                if (child.state.done) {
                    child.cache = {};
                }
            }
            next.push_back(std::move(child));
        }
        beams = std::move(next);
    }
    // The grammar budget closes every beam, and the beams are sorted by rank.
    return beams;
}

BeamDecodeResult CartesiaNetRuntime::beam_decode(
    const std::vector<float>& points,
    size_t num_points,
    uint32_t task_token_id,
    uint32_t beam_size,
    uint32_t max_new_tokens,
    bool use_int8,
    std::span<const float> raster) const {
    const auto t0 = std::chrono::steady_clock::now();
    const uint32_t B = std::max<uint32_t>(1u, beam_size);
    const std::vector<Beam> beams =
        search(SearchKind::Tokens, points, num_points, task_token_id, B, max_new_tokens, use_int8, raster);
    const Beam& winner = beams.front();
    const double elapsed_ms = elapsed_ms_since(t0);
    return BeamDecodeResult{
        .token_ids = winner.tokens,
        .formatted = GrammarTokenizer{}.format_tokens(winner.tokens),
        .valid_ast = GrammarTokenizer::verify_sequence(winner.tokens),
        .log_prob = winner.log_prob,
        .normalized_score = winner.rank,
        .elapsed_ms = elapsed_ms,
        .ms_per_token = elapsed_ms / static_cast<double>(winner.tokens.size() - 2),
        .beam_size = B,
    };
}

std::vector<StructureHypothesis> CartesiaNetRuntime::structure_beam(
    const std::vector<float>& points,
    size_t num_points,
    uint32_t task_token_id,
    uint32_t beam_size,
    uint32_t max_new_tokens,
    bool use_int8,
    std::span<const float> raster) const {
    if (beam_size == 0) {
        throw std::invalid_argument("structure_beam: the beam size must be positive");
    }
    std::vector<Beam> beams =
        search(SearchKind::Structures, points, num_points, task_token_id, beam_size, max_new_tokens, use_int8, raster);
    const GrammarTokenizer tokenizer;
    std::vector<StructureHypothesis> out;
    out.reserve(beams.size());
    for (Beam& b : beams) {
        out.push_back({
            .token_ids = std::move(b.tokens),
            .formatted = {},
            .valid_ast = false,
            .log_prob = b.log_prob,
        });
        out.back().formatted = tokenizer.format_tokens(out.back().token_ids);
        out.back().valid_ast = GrammarTokenizer::verify_sequence(out.back().token_ids);
    }
    return out;
}

// ============================================================================
// Selection among hypotheses
// ============================================================================

void SelectionRule::validate() const {
    if (beam_size == 0 || !(kappa >= 0.0) || !(lam >= 0.0) || !(floor > 0.0) ||
        !std::isfinite(kappa) || !std::isfinite(lam) || !std::isfinite(floor)) {
        throw std::invalid_argument("SelectionRule needs beam_size >= 1, kappa >= 0, lam >= 0 and floor > 0, all finite");
    }
}

double criterion(double misfit, uint32_t num_constants, double log_prob, size_t n, const SelectionRule& rule) {
    rule.validate();
    if (n == 0) {
        throw std::invalid_argument("criterion: the number of observations must be positive");
    }
    if (!std::isfinite(misfit)) {
        return std::numeric_limits<double>::infinity();
    }
    const double count = static_cast<double>(n);
    return count * std::log(std::max(misfit, rule.floor)) +
           rule.kappa * std::log(count) * static_cast<double>(num_constants) - 2.0 * rule.lam * log_prob;
}

size_t choose(
    std::span<const StructureHypothesis> hypotheses,
    std::span<const HypothesisFit> fits,
    size_t n,
    const SelectionRule& rule) {
    if (hypotheses.empty() || hypotheses.size() != fits.size()) {
        throw std::invalid_argument("choose: needs at least one hypothesis and one fit for each");
    }
    size_t best = 0;
    double best_value = criterion(fits[0].misfit, fits[0].num_constants, hypotheses[0].log_prob, n, rule);
    for (size_t i = 1; i < std::min<size_t>(hypotheses.size(), rule.beam_size); ++i) {
        const double value = criterion(fits[i].misfit, fits[i].num_constants, hypotheses[i].log_prob, n, rule);
        if (value < best_value) {
            best = i;
            best_value = value;
        }
    }
    return best;
}

} // namespace cartesian::implicate
