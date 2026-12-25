#pragma once

#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

namespace cartesian::implicate {

/// Exact `.ctsn` v1 binary header configuration (matches `research-ai/cartesian_ai/export_native.py`).
struct CtsnConfig {
    uint32_t version = 1;
    uint32_t vocab_size = 292;
    uint32_t d_model = 64;
    uint32_t n_heads = 4;
    uint32_t enc_layers = 2;
    uint32_t dec_layers = 2;
    uint32_t d_ff = 256;
    uint32_t max_seq_len = 64;
    uint32_t num_tensors = 0;
};

struct TensorF32 {
    std::string name;
    std::vector<uint32_t> shape;
    std::vector<float> data;

    [[nodiscard]] size_t numel() const noexcept {
        size_t n = 1;
        for (const uint32_t d : shape) {
            n *= static_cast<size_t>(d);
        }
        return shape.empty() ? 0 : n;
    }
};

/// Exact O(1) arity-stack + scientific-float micro-token grammar state
/// (100% aligned with `research-ai/cartesian_ai/tokenizer.py`).
struct GrammarState {
    int32_t open_slots = 1;
    int32_t float_phase = 0; // 0=AST node, 1=MH, 2=ML, 3=EXP
    bool done = false;
};

/// Exact 292-token Cartesian Mathematical & Scientific-Float Vocabulary + O(1) Grammar Automaton.
class GrammarTokenizer {
public:
    static constexpr uint32_t kPadId = 0;
    static constexpr uint32_t kBosId = 1;
    static constexpr uint32_t kEosId = 2;
    static constexpr uint32_t kTaskSketch2D = 3;
    static constexpr uint32_t kTaskDataReg = 4;
    static constexpr uint32_t kTaskImplicit2D = 5;
    static constexpr uint32_t kTaskSdf3D = 6;
    static constexpr uint32_t kTaskPdeDiscover = 7;
    static constexpr uint32_t kTaskLagrangian = 8;
    static constexpr uint32_t kTaskIntegrate = 9;
    static constexpr uint32_t kTaskSymbolicDiff = kTaskIntegrate; // Disambiguated calculus task slot (vocab_size=292 preserved)
    static constexpr uint32_t kTaskLeanTactic = 10;

    static constexpr uint32_t kBinaryBegin = 11;
    static constexpr uint32_t kBinaryEnd = 18;      // [11, 18) -> 7 binary ops
    static constexpr uint32_t kUnaryBegin = 18;
    static constexpr uint32_t kUnaryEnd = 28;       // [18, 28) -> 10 unary ops
    static constexpr uint32_t kLeafBegin = 28;
    static constexpr uint32_t kLeafEnd = 77;        // [28, 77) -> 16 vars + 33 small ints
    static constexpr uint32_t kFloatSignBegin = 77;
    static constexpr uint32_t kFloatSignEnd = 79;   // [77, 79) -> F:+, F:-
    static constexpr uint32_t kMantissaHiBegin = 79;
    static constexpr uint32_t kMantissaHiEnd = 179; // [79, 179) -> MH:00..MH:99
    static constexpr uint32_t kMantissaLoBegin = 179;
    static constexpr uint32_t kMantissaLoEnd = 279; // [179, 279) -> ML:00..ML:99
    static constexpr uint32_t kExpBegin = 279;
    static constexpr uint32_t kExpEnd = 292;        // [279, 292) -> E:-6..E:+6
    static constexpr uint32_t kVocabSize = 292;

    GrammarTokenizer();

    [[nodiscard]] static constexpr bool is_binary(uint32_t id) noexcept {
        return id >= kBinaryBegin && id < kBinaryEnd;
    }
    [[nodiscard]] static constexpr bool is_unary(uint32_t id) noexcept {
        return id >= kUnaryBegin && id < kUnaryEnd;
    }
    [[nodiscard]] static constexpr bool is_leaf(uint32_t id) noexcept {
        return id >= kLeafBegin && id < kLeafEnd;
    }
    [[nodiscard]] static constexpr bool is_float_sign(uint32_t id) noexcept {
        return id >= kFloatSignBegin && id < kFloatSignEnd;
    }
    [[nodiscard]] static constexpr bool is_mh(uint32_t id) noexcept {
        return id >= kMantissaHiBegin && id < kMantissaHiEnd;
    }
    [[nodiscard]] static constexpr bool is_ml(uint32_t id) noexcept {
        return id >= kMantissaLoBegin && id < kMantissaLoEnd;
    }
    [[nodiscard]] static constexpr bool is_exp(uint32_t id) noexcept {
        return id >= kExpBegin && id < kExpEnd;
    }

    /// Mask disallowed tokens in `logits` to -infinity in O(V) with O(1) range checks.
    static void apply_grammar_mask(
        std::vector<float>& logits,
        const GrammarState& state,
        int32_t remaining_budget) noexcept;

    /// Advance the grammar automaton by one emitted token ID.
    [[nodiscard]] static GrammarState step_grammar(
        const GrammarState& state,
        uint32_t token_id) noexcept;

    /// Independent verifier confirming a generated token sequence `[BOS, TASK, ..., EOS]`
    /// forms a syntactically complete, well-typed Polish prefix mathematical AST.
    [[nodiscard]] static bool verify_sequence(const std::vector<uint32_t>& token_ids) noexcept;

    [[nodiscard]] const std::string& token_name(uint32_t id) const;
    [[nodiscard]] std::string format_tokens(const std::vector<uint32_t>& token_ids) const;

private:
    std::vector<std::string> vocab_;
};

/// Per-layer KV cache holding precomputed encoder cross-attention K/V and incremental self-attention K/V.
struct DecoderLayerKVCache {
    std::vector<float> cross_k; // [mem_len, d_model]
    std::vector<float> cross_v; // [mem_len, d_model]
    std::vector<float> self_k;  // [cur_len, d_model]
    std::vector<float> self_v;  // [cur_len, d_model]
};

struct DecoderKVCache {
    size_t mem_len = 0;
    size_t cur_len = 0;
    std::vector<DecoderLayerKVCache> layers;
};

struct QuantizedTensorI8 {
    uint32_t rows = 0;
    uint32_t cols = 0;
    std::vector<int8_t> data;  // [rows, cols]
    std::vector<float> scales; // [rows]: w_fp32[r, c] ~= scales[r] * data[r, c]
};

struct DecodeResult {
    std::vector<uint32_t> token_ids;
    std::string formatted;
    bool valid_ast = false;
    double elapsed_ms = 0.0;
    double ms_per_token = 0.0;
};

struct BeamDecodeResult {
    std::vector<uint32_t> token_ids;
    std::string formatted;
    bool valid_ast = false;
    double log_prob = 0.0;
    double elapsed_ms = 0.0;
    double ms_per_token = 0.0;
    uint32_t beam_size = 3;
};

/// Native Zero-Python C++23 Inference Runtime for `CartesiaNetV0` (`.ctsn` v1).
/// Implements SignLogFourierEmbed + Pre-LN Multi-Head Self/Cross-Attention + GELU FFN + LayerNorm
/// + Incremental Decoder/Cross-Attention KV-Cache + Per-Row INT8 Quantized GEMV
/// + O(1) Arity Grammar-Constrained Greedy & Beam Decoding.
class CartesiaNetRuntime {
public:
    /// Load weights from a `.ctsn` v1 little-endian binary file.
    [[nodiscard]] static CartesiaNetRuntime load_ctsn(const std::string& path);

    /// Save current weights to a `.ctsn` v1 little-endian binary file.
    void save_ctsn(const std::string& path) const;

    /// Create a deterministically initialized CartesiaNetRuntime.
    [[nodiscard]] static CartesiaNetRuntime create_seeded(
        CtsnConfig cfg,
        uint64_t seed = 2026,
        uint32_t num_numeric_dims = 2,
        uint32_t num_fourier_bands = 8);

    /// Configure portable std::thread worker count for INT8 GEMV (default 1).
    void set_num_threads(uint32_t n) noexcept { num_threads_ = (n == 0) ? 1u : n; }
    [[nodiscard]] uint32_t num_threads() const noexcept { return num_threads_; }

    /// Quantize all 2D projection weight matrices to per-row symmetric INT8 + FP32 scale.
    void quantize_weights_int8();
    [[nodiscard]] bool has_int8_weights() const noexcept { return !quantized_i8_.empty(); }
    [[nodiscard]] size_t fp32_weight_bytes() const noexcept;
    [[nodiscard]] size_t int8_weight_bytes() const noexcept;

    [[nodiscard]] const CtsnConfig& config() const noexcept { return cfg_; }
    [[nodiscard]] size_t num_tensors() const noexcept { return tensors_.size(); }
    [[nodiscard]] uint32_t num_numeric_dims() const noexcept { return num_numeric_dims_; }
    [[nodiscard]] uint32_t num_fourier_bands() const noexcept { return num_fourier_bands_; }

    /// Encode numeric observation point cloud `points` of shape `[num_points, num_numeric_dims]`
    /// (flattened row-major) via SignLogFourierEmbed + optional `num_encoder` layers -> `[num_points, d_model]`.
    [[nodiscard]] std::vector<float> encode_points(
        const std::vector<float>& points,
        size_t num_points) const;

    /// Uncached reference decoder over full prefix `tgt_tokens` attending to `memory` `[mem_len, d_model]`.
    /// Returns logits for the final sequence position `[vocab_size]`.
    [[nodiscard]] std::vector<float> decode_last_logits(
        const std::vector<uint32_t>& tgt_tokens,
        const std::vector<float>& memory,
        size_t mem_len) const;

    /// Precompute each decoder layer's cross-attention K/V once per encoded memory sequence.
    [[nodiscard]] DecoderKVCache init_kv_cache(
        const std::vector<float>& memory,
        size_t mem_len,
        bool use_int8 = false) const;

    /// Advance the incremental KV-cached decoder by one token at sequence index `pos` (FP32 weights).
    [[nodiscard]] std::vector<float> decode_step_cached(
        uint32_t token_id,
        size_t pos,
        DecoderKVCache& cache,
        bool compute_logits = true) const;

    /// Advance the incremental KV-cached decoder using per-row symmetric INT8 quantized weights.
    [[nodiscard]] std::vector<float> decode_step_cached_int8(
        uint32_t token_id,
        size_t pos,
        DecoderKVCache& cache,
        bool compute_logits = true) const;

    /// Full greedy grammar-constrained decoding from numeric observations `[num_points, num_numeric_dims]`.
    [[nodiscard]] DecodeResult greedy_decode(
        const std::vector<float>& points,
        size_t num_points,
        uint32_t task_token_id = GrammarTokenizer::kTaskDataReg,
        uint32_t max_new_tokens = 32,
        bool use_kv_cache = true,
        bool use_int8 = false) const;

    /// Full grammar-constrained beam search with per-beam KV caches and exact <EOS> reservation.
    [[nodiscard]] BeamDecodeResult beam_decode(
        const std::vector<float>& points,
        size_t num_points,
        uint32_t task_token_id = GrammarTokenizer::kTaskDataReg,
        uint32_t beam_size = 3,
        uint32_t max_new_tokens = 24,
        bool use_int8 = false) const;

private:
    const TensorF32& require_tensor(const std::string& name) const;
    const TensorF32* find_tensor(const std::string& name) const noexcept;
    const QuantizedTensorI8& require_qtensor(const std::string& name) const;
    const QuantizedTensorI8* find_qtensor(const std::string& name) const noexcept;
    void infer_numeric_geometry();

    CtsnConfig cfg_{};
    uint32_t num_numeric_dims_ = 2;
    uint32_t num_fourier_bands_ = 8;
    uint32_t num_threads_ = 1;
    std::vector<std::string> tensor_order_;
    std::unordered_map<std::string, TensorF32> tensors_;
    std::unordered_map<std::string, QuantizedTensorI8> quantized_i8_;
};

} // namespace cartesian::implicate
