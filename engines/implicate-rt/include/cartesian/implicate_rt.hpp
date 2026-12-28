#pragma once

#include <cstddef>
#include <cstdint>
#include <limits>
#include <memory>
#include <span>
#include <string>
#include <unordered_map>
#include <vector>

namespace cartesian::implicate {

/// Header of a `.ctsn` v1 file (written by `research-ai/cartesian_ai/export_native.py`).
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

/// `float` with byte alignment. `.ctsn` v1 does not pad payloads, so weights that are used directly
/// from a memory-mapped file are in general not 4-byte aligned.
#if defined(__GNUC__) || defined(__clang__)
using UnalignedF32 = float __attribute__((aligned(1)));
#define CARTESIAN_IMPLICATE_UNALIGNED_F32 1
#else
using UnalignedF32 = float;
#define CARTESIAN_IMPLICATE_UNALIGNED_F32 0
#endif

/// Immutable FP32 tensor. `data` points into storage kept alive by `owner` (a memory-mapped file, a
/// whole-file buffer, or a per-tensor buffer). After `quantize_weights_int8(Fp32Weights::Release)`
/// a quantised tensor keeps its name and shape, but `data` is null.
struct TensorF32 {
    std::string name;
    std::vector<uint32_t> shape;
    const UnalignedF32* data = nullptr;
    std::shared_ptr<const void> owner;

    [[nodiscard]] size_t numel() const noexcept {
        size_t n = 1;
        for (const uint32_t d : shape) {
            n *= static_cast<size_t>(d);
        }
        return shape.empty() ? 0 : n;
    }
};

/// Grammar state of the decoder: open argument slots and position inside a four-token number. Follows
/// `research-ai/cartesian_ai/tokenizer.py`.
struct GrammarState {
    int32_t open_slots = 1;
    int32_t float_phase = 0; // 0=AST node, 1=MH, 2=ML, 3=EXP
    bool done = false;
};

/// Vocabulary of 292 tokens and the grammar mask, with a state of constant size.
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

/// Encoder output: numeric point tokens followed by visual patch tokens, each of width `d_model`.
/// The token counts travel with the data so that a decoder can refuse a memory that lacks the visual
/// tokens its model was trained with.
struct EncodedMemory {
    std::vector<float> data; // [num_points + num_visual_tokens, d_model]
    size_t num_points = 0;
    size_t num_visual_tokens = 0;

    [[nodiscard]] size_t len() const noexcept { return num_points + num_visual_tokens; }
};

/// Encoder cross-attention K/V of one decoder layer. Constant during decoding, so beams share it.
struct CrossAttentionKV {
    std::vector<float> k; // [mem_len, d_model]
    std::vector<float> v; // [mem_len, d_model]
};

/// Per-layer KV cache holding precomputed encoder cross-attention K/V and incremental self-attention K/V.
struct DecoderLayerKVCache {
    std::shared_ptr<const CrossAttentionKV> cross;
    std::vector<float> self_k; // [cur_len, d_model]
    std::vector<float> self_v; // [cur_len, d_model]
};

struct DecoderKVCache {
    size_t mem_len = 0;
    size_t cur_len = 0;
    std::vector<DecoderLayerKVCache> layers;
};

/// Per-row symmetric INT8 weights. A tensor with more than two axes is stored as a matrix:
/// `vis_stem.weight` `[D, 1, P, P]` as `[D, P*P]` and `vis_pos` `[1, N, D]` as `[N, D]`.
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
    double log_prob = 0.0;         // sum of token log-probabilities (not normalised)
    double normalized_score = 0.0; // log_prob / (token_ids.size() - 1): the ranking criterion
    double elapsed_ms = 0.0;
    double ms_per_token = 0.0;
    uint32_t beam_size = 3;
};

/// One sequence found by `CartesiaNetRuntime::structure_beam`.
struct StructureHypothesis {
    std::vector<uint32_t> token_ids;
    std::string formatted;
    bool valid_ast = false;
    double log_prob = 0.0; // sum over the structure tokens; the digits of numbers are not counted
};

/// Constants of the selection criterion, as `SelectionRule` in `research-ai/cartesian_ai/reranking.py`. The
/// defaults are those of that file, chosen on the validation records of one small model.
struct SelectionRule {
    uint32_t beam_size = 5;
    double kappa = 3.0;
    double lam = 1.0;
    double floor = 1e-9;

    /// Throws `std::invalid_argument` unless beam_size >= 1, kappa >= 0, lam >= 0 and floor > 0, all finite.
    /// (Python lets a NaN or infinite kappa or lam and an infinite floor through.)
    void validate() const;
};

/// What `choose` has to know about a hypothesis besides its log-probability. The caller supplies it.
struct HypothesisFit {
    double misfit = std::numeric_limits<double>::infinity(); // non-finite: the law cannot be evaluated
    uint32_t num_constants = 0;                              // constants in the canonical skeleton
};

/// The criterion J = n ln(max(misfit, floor)) + kappa ln(n) k - 2 lam log p that `choose` minimises, for n
/// equations or points, k constants and structure log-probability log p. Infinity for a non-finite misfit.
/// Throws `std::invalid_argument` for an invalid rule or n == 0.
///
/// The runtime does not compute the misfit and the number of constants. They need the weak form of a field, a
/// regression and the canonical form of a law, which exist in Python only (`describe` in `reranking.py`).
[[nodiscard]] double criterion(
    double misfit, uint32_t num_constants, double log_prob, size_t n, const SelectionRule& rule = {});

/// Index of the hypothesis with the smallest criterion among the first `rule.beam_size`; the earlier one on a
/// tie. If no misfit is finite this is index 0, the most probable hypothesis. `fits[i]` belongs to
/// `hypotheses[i]`. Throws `std::invalid_argument` if there is no hypothesis or the sizes differ.
[[nodiscard]] size_t choose(
    std::span<const StructureHypothesis> hypotheses,
    std::span<const HypothesisFit> fits,
    size_t n,
    const SelectionRule& rule = {});

/// How `load_ctsn` holds the FP32 weights.
enum class LoadMode {
    /// Use the weights in place from a private read-only mapping (POSIX with GCC or Clang on a
    /// little-endian machine; otherwise falls back to `Copy`). Pages are read on first use. The file
    /// may be unlinked or replaced by rename while mapped, but must not be truncated or modified.
    Map,
    /// Read the whole file into memory.
    Copy,
};

/// What `quantize_weights_int8` does with the FP32 weights it has quantised.
enum class Fp32Weights {
    Release, ///< Drop them. Afterwards only the INT8 path is available.
    Keep,    ///< Hold both sets, so that both paths can be compared. Uses more memory than FP32 alone.
};

/// Native C++23 inference runtime for `CartesiaNetV0` (`.ctsn` v1).
///
/// Implements the numeric point-set encoder, the visual patch encoder (`vis_stem`, `vis_pos`,
/// `vis_encoder`) and the symbolic decoder of `research-ai/cartesian_ai/model_spec.py`, with an
/// uncached reference decoder, a KV cache, per-row INT8 weights, and grammar-constrained greedy decoding,
/// beam search over tokens and beam search over structures.
///
/// Raster input. A model whose file contains `vis_*` tensors was trained with a raster, and its output
/// without one is not the output of that model. Every encoding and decoding entry point therefore
/// throws `std::invalid_argument` if such a model receives no raster, or if a model without visual
/// tensors receives one. A raster is square, row-major, with the first row at the top, and holds the
/// values passed to PyTorch (`uint8 / 255`).
///
/// Methods with a `use_int8` argument throw `std::logic_error` if the weights of the requested
/// precision are not held.
class CartesiaNetRuntime {
public:
    /// Load weights from a `.ctsn` v1 little-endian binary file. The complete file structure is checked:
    /// the set of tensors and every shape must be exactly what the header implies. Throws
    /// `std::runtime_error` for anything else.
    [[nodiscard]] static CartesiaNetRuntime load_ctsn(const std::string& path, LoadMode mode = LoadMode::Map);

    /// Parse a `.ctsn` v1 image held in memory (the bytes are copied).
    [[nodiscard]] static CartesiaNetRuntime load_ctsn_from_memory(std::span<const std::byte> bytes);

    /// Save the FP32 weights to a `.ctsn` v1 file, through a temporary file and a rename. Throws
    /// `std::logic_error` if FP32 weights have been released.
    void save_ctsn(const std::string& path) const;

    /// Create a deterministically initialised runtime. `raster_size == 0` gives a model without the
    /// visual encoder.
    [[nodiscard]] static CartesiaNetRuntime create_seeded(
        CtsnConfig cfg,
        uint64_t seed = 2026,
        uint32_t num_numeric_dims = 2,
        uint32_t num_fourier_bands = 8,
        uint32_t raster_size = 0,
        uint32_t patch_size = 8);

    /// Number of threads for large matrix products, FP32 and INT8 (default 1). Results do not depend on it.
    void set_num_threads(uint32_t n) noexcept { num_threads_ = (n == 0) ? 1u : n; }
    [[nodiscard]] uint32_t num_threads() const noexcept { return num_threads_; }

    /// Smallest number of multiply-adds in one matrix product for which threads are used.
    void set_parallel_threshold(size_t min_macs) noexcept { parallel_threshold_ = min_macs; }
    [[nodiscard]] size_t parallel_threshold() const noexcept { return parallel_threshold_; }

    /// Quantise all weights with two or more axes (projections, embeddings, positional tables and the
    /// visual stem) to per-row symmetric INT8. Biases and LayerNorm parameters stay in FP32.
    /// The INT8 path also rounds the input of every matrix product to INT8, per token. Its logits deviate
    /// from those of the FP32 path by far more than rounding error, and they are a discontinuous function of
    /// the input: a change of one ulp can change them visibly.
    void quantize_weights_int8(Fp32Weights fp32 = Fp32Weights::Release);
    [[nodiscard]] bool has_int8_weights() const noexcept { return !quantized_i8_.empty(); }
    [[nodiscard]] bool has_fp32_weights() const noexcept { return has_fp32_; }

    /// Size of all weights in FP32, computed from the shapes, whether or not they are held.
    [[nodiscard]] size_t fp32_weight_bytes() const noexcept;
    /// Size of the weights used by the INT8 path (INT8 data, row scales, FP32 biases and norms).
    [[nodiscard]] size_t int8_weight_bytes() const noexcept;
    /// Size of the weight arrays this object currently holds. For a mapped file this counts the mapped
    /// tensors in full, although only the pages that have been read are resident.
    [[nodiscard]] size_t held_weight_bytes() const noexcept;
    /// True if some weights are used in place from a mapped file.
    [[nodiscard]] bool is_memory_mapped() const noexcept { return mapped_; }

    [[nodiscard]] const CtsnConfig& config() const noexcept { return cfg_; }
    [[nodiscard]] size_t num_tensors() const noexcept { return tensors_.size(); }
    [[nodiscard]] uint32_t num_numeric_dims() const noexcept { return num_numeric_dims_; }
    [[nodiscard]] uint32_t num_fourier_bands() const noexcept { return num_fourier_bands_; }

    /// Whether the model has a visual encoder and hence requires a raster.
    [[nodiscard]] bool requires_raster() const noexcept { return num_patches_ != 0; }
    [[nodiscard]] uint32_t num_visual_tokens() const noexcept { return num_patches_; }
    [[nodiscard]] uint32_t patch_size() const noexcept { return patch_size_; }
    /// Side of the smallest accepted raster, `patch_size * sqrt(num_visual_tokens)`; 0 without visual encoder.
    /// Up to `patch_size - 1` additional rows and columns are accepted and ignored, as in `nn.Conv2d`.
    [[nodiscard]] uint32_t raster_size() const noexcept { return patch_size_ * patch_grid_; }

    /// Encode the observations: `points` `[num_points, num_numeric_dims]` row-major and, for a model with
    /// a visual encoder, `raster` `[S, S]`. Output order is that of `CartesiaNetV0.forward`.
    [[nodiscard]] EncodedMemory encode(
        const std::vector<float>& points,
        size_t num_points,
        std::span<const float> raster = {},
        bool use_int8 = false) const;

    /// Reference decoder without a cache, over the full prefix `tgt_tokens`. Returns the logits
    /// `[vocab_size]` of the last position.
    [[nodiscard]] std::vector<float> decode_last_logits(
        const std::vector<uint32_t>& tgt_tokens,
        const EncodedMemory& memory,
        bool use_int8 = false) const;

    /// Precompute each decoder layer's cross-attention K/V once per encoded memory.
    [[nodiscard]] DecoderKVCache init_kv_cache(const EncodedMemory& memory, bool use_int8 = false) const;

    /// Advance the KV-cached decoder by one token at sequence index `pos` (FP32 weights).
    [[nodiscard]] std::vector<float> decode_step_cached(
        uint32_t token_id,
        size_t pos,
        DecoderKVCache& cache,
        bool compute_logits = true) const;

    /// Advance the KV-cached decoder by one token at sequence index `pos` (INT8 weights).
    [[nodiscard]] std::vector<float> decode_step_cached_int8(
        uint32_t token_id,
        size_t pos,
        DecoderKVCache& cache,
        bool compute_logits = true) const;

    /// Greedy grammar-constrained decoding. The sequence, including `<EOS>`, has at most
    /// `2 + min(max_new_tokens, max_seq_len - 2)` tokens.
    [[nodiscard]] DecodeResult greedy_decode(
        const std::vector<float>& points,
        size_t num_points,
        uint32_t task_token_id = GrammarTokenizer::kTaskDataReg,
        uint32_t max_new_tokens = 32,
        bool use_kv_cache = true,
        bool use_int8 = false,
        std::span<const float> raster = {}) const;

    /// Grammar-constrained beam search with per-beam KV caches. Candidates are ranked by
    /// `log_prob / (length - 1)`, as in `grammar_constrained_beam_decode` of `train.py`. The digits of numbers
    /// are counted, which disfavours laws with one term (heat, wave); see `structure_beam`.
    [[nodiscard]] BeamDecodeResult beam_decode(
        const std::vector<float>& points,
        size_t num_points,
        uint32_t task_token_id = GrammarTokenizer::kTaskDataReg,
        uint32_t beam_size = 3,
        uint32_t max_new_tokens = 24,
        bool use_int8 = false,
        std::span<const float> raster = {}) const;

    /// Beam search over structures, as `structure_beam` in `research-ai/cartesian_ai/reranking.py`: up to
    /// `beam_size` hypotheses, best first. Branches on structure tokens only (operators, variables, integers,
    /// signs of numbers, <EOS>), completes the digits of every number greedily without scoring them, and ranks by the
    /// sum of the log-probabilities. Equal scores keep the order finished before unfinished, then the
    /// order of the parents, then the smaller token ID. (Python leaves the last case to `torch.topk`.)
    ///
    /// Length. Python generates at most `max(4, max_seq_len - 3) + 1` tokens after `[BOS, TASK]`, <EOS>
    /// included. The default of `max_new_tokens` is cut to `max_seq_len - 2`, which is the same number, and
    /// the same mask at every step, for every model with `max_seq_len >= 7`. A smaller
    /// `max_new_tokens = m >= 5` corresponds to `max_seq_len = m + 2` in Python. For `max_seq_len < 7`
    /// Python exceeds the length of the model; the runtime does not.
    ///
    /// Throws `std::invalid_argument` for `beam_size == 0` and for the inputs that `beam_decode` refuses.
    [[nodiscard]] std::vector<StructureHypothesis> structure_beam(
        const std::vector<float>& points,
        size_t num_points,
        uint32_t task_token_id = GrammarTokenizer::kTaskDataReg,
        uint32_t beam_size = SelectionRule{}.beam_size,
        uint32_t max_new_tokens = std::numeric_limits<uint32_t>::max(),
        bool use_int8 = false,
        std::span<const float> raster = {}) const;

private:
    struct WeightRef;
    struct Beam;
    enum class SearchKind { Tokens, Structures };

    [[nodiscard]] static CartesiaNetRuntime parse(
        std::span<const std::byte> bytes,
        const std::shared_ptr<const void>& owner);

    [[nodiscard]] const TensorF32& require_tensor(const std::string& name) const;
    [[nodiscard]] const UnalignedF32* vector_param(const std::string& name) const;
    [[nodiscard]] WeightRef weight(const std::string& name, bool use_int8) const;
    void require_precision(bool use_int8) const;
    void validate_and_infer_geometry();
    void add_tensor(std::string name, std::vector<uint32_t> shape, std::vector<float> values);

    void linear(
        const WeightRef& w, size_t row_offset, const UnalignedF32* bias,
        const float* x, size_t seq_len, float* out, size_t out_dim) const;
    void add_attention_block(
        std::vector<float>& x, size_t len, const std::string& norm, const std::string& attn,
        const EncodedMemory* memory, bool causal, bool use_int8) const;
    void add_ffn_block(
        std::vector<float>& x, size_t len, const std::string& layer, const char* norm, bool use_int8) const;
    void run_encoder(std::vector<float>& x, size_t len, const char* stack, uint32_t layers, bool use_int8) const;
    [[nodiscard]] std::vector<float> encode_points(
        const std::vector<float>& points, size_t num_points, bool use_int8) const;
    [[nodiscard]] std::vector<float> encode_raster(std::span<const float> raster, bool use_int8) const;
    void check_memory(const EncodedMemory& memory) const;
    void embed_token(uint32_t token_id, size_t pos, bool use_int8, float* out) const;
    [[nodiscard]] std::vector<float> project_logits(const float* hidden, bool use_int8) const;
    [[nodiscard]] std::vector<float> decode_step(
        uint32_t token_id, size_t pos, DecoderKVCache& cache, bool compute_logits, bool use_int8) const;
    /// The search behind `beam_decode` and `structure_beam`. Returns the final beams, best first.
    [[nodiscard]] std::vector<Beam> search(
        SearchKind kind, const std::vector<float>& points, size_t num_points, uint32_t task_token_id,
        uint32_t beam_size, uint32_t max_new_tokens, bool use_int8, std::span<const float> raster) const;

    CtsnConfig cfg_{};
    uint32_t num_numeric_dims_ = 2;
    uint32_t num_fourier_bands_ = 8;
    uint32_t num_vis_layers_ = 0;
    uint32_t patch_size_ = 0;
    uint32_t patch_grid_ = 0;
    uint32_t num_patches_ = 0;
    uint32_t num_threads_ = 1;
    size_t parallel_threshold_ = 400000;
    bool has_fp32_ = true;
    bool mapped_ = false;
    std::vector<std::string> tensor_order_;
    std::unordered_map<std::string, TensorF32> tensors_;
    std::unordered_map<std::string, std::shared_ptr<const QuantizedTensorI8>> quantized_i8_;
};

} // namespace cartesian::implicate
