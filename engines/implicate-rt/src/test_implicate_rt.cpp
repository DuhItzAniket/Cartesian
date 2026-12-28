// Test suite and command-line tool of the Implicate runtime.
//
// Without arguments: run the test suite. With arguments:
//
//   --load          <model.ctsn>                 greedy decode of a fixed curve; requires a valid AST
//   --bench-kv      <model.ctsn>                 cached against uncached decoding, with logit comparison
//   --bench-int8    <model.ctsn> [--threads N]   INT8 against FP32, with logit comparison
//   --bench-beam    <model.ctsn> [--threads N]   beam search in FP32 and INT8
//   --bench-mt      <model.ctsn> [--threads N]   INT8 with 1 and N threads, with logit comparison
//   --bench-factors <model.ctsn> [--threads N] [--tokens T] [--repeats R]
//                   JSON: every combination of {no cache, cache} x {FP32, INT8} x {1, N threads} on the
//                   same input, in one process, in interleaved order, for the same token sequence
//   --memory        <model.ctsn> [--int8] [--copy]
//                   JSON: resident memory of the process after loading, quantising and decoding
//   --eval-logits   <model.ctsn> <prompts> <out> [--int8] [--uncached] [--threads N]
//                   write the logits of every prefix of every prompt (float32, little-endian)
//   --eval-decode   <model.ctsn> <prompts> [--beam B] [--max-new N] [--int8] [--threads N]
//                   print the decoded token IDs, one prompt per line (greedy without --beam)
//   --eval-structures <model.ctsn> <prompts> [--beam B] [--max-new N] [--int8] [--threads N]
//                   print the hypotheses of structure_beam, one per line: prompt, log-probability, token IDs
//   --eval-choose   <cases>                      print the index chosen by the selection rule and all criteria
//   --fuzz-loader   <iterations> [--seed S]      mutate a valid file and load it
//
// All benchmark modes use 64 points and, for a model with a visual encoder, a raster, which is the input
// the model is trained on. The prompt file format is defined in `read_prompts` and written by
// research-ai/tests/test_native_parity.py.

#include "cartesian/implicate_rt.hpp"

#include "row_thread_pool.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <new>
#include <random>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <utility>
#include <vector>

#if defined(__SANITIZE_ADDRESS__) || defined(__SANITIZE_THREAD__)
#define CARTESIAN_TEST_SANITIZED 1
#elif defined(__has_feature)
#if __has_feature(address_sanitizer) || __has_feature(thread_sanitizer) || __has_feature(memory_sanitizer)
#define CARTESIAN_TEST_SANITIZED 1
#endif
#endif
#ifndef CARTESIAN_TEST_SANITIZED
#define CARTESIAN_TEST_SANITIZED 0
#endif

namespace {

using namespace cartesian::implicate;

#include "reference_logits.inc"

void require(bool condition, const std::string& message) {
    if (!condition) {
        std::cerr << "[Implicate-RT TEST FAILED] " << message << std::endl;
        std::exit(1);
    }
}

template <typename Exception, typename Fn>
void require_throws(const Fn& fn, const std::string& message) {
    bool thrown = false;
    try {
        fn();
    } catch (const Exception&) {
        thrown = true;
    }
    require(thrown, message);
}

float max_abs_diff(const std::vector<float>& a, const std::vector<float>& b) {
    require(a.size() == b.size(), "Compared buffers differ in size");
    float diff = 0.0f;
    for (size_t i = 0; i < a.size(); ++i) {
        const float d = std::abs(a[i] - b[i]);
        if (std::isnan(d)) { // std::max would ignore it
            return std::numeric_limits<float>::infinity();
        }
        diff = std::max(diff, d);
    }
    return diff;
}

double cosine_similarity(const std::vector<float>& a, const std::vector<float>& b) {
    double dot = 0.0;
    double na = 0.0;
    double nb = 0.0;
    for (size_t i = 0; i < a.size(); ++i) {
        dot += static_cast<double>(a[i]) * static_cast<double>(b[i]);
        na += static_cast<double>(a[i]) * static_cast<double>(a[i]);
        nb += static_cast<double>(b[i]) * static_cast<double>(b[i]);
    }
    return dot / std::max(std::sqrt(na * nb), 1e-12);
}

// ----------------------------------------------------------------------------
// Inputs
// ----------------------------------------------------------------------------

struct Observation {
    std::vector<float> points;
    size_t num_points = 0;
    std::vector<float> raster; // empty for a model without a visual encoder
};

/// The curve y = sin(x) + 0.5 x^2 as data_factory.py presents an explicit_1d sample: 64 points at cell
/// midpoints of [-4, 4], and an anti-aliased curve raster on [-4, 4]^2.
Observation curve_observation(const CartesiaNetRuntime& rt) {
    const auto f = [](double x) { return std::sin(x) + 0.5 * x * x; };
    Observation obs;
    obs.num_points = 64;
    const uint32_t dims = rt.num_numeric_dims();
    obs.points.assign(obs.num_points * dims, 0.0f);
    for (size_t i = 0; i < obs.num_points; ++i) {
        const double x = -4.0 + 8.0 * (static_cast<double>(i) + 0.5) / static_cast<double>(obs.num_points);
        obs.points[i * dims] = static_cast<float>(x);
        if (dims > 1) {
            obs.points[i * dims + 1] = static_cast<float>(f(x));
        }
    }
    const size_t side = rt.raster_size();
    obs.raster.resize(side * side);
    const double pixel = 8.0 / static_cast<double>(std::max<size_t>(side, 1));
    for (size_t r = 0; r < side; ++r) {
        for (size_t c = 0; c < side; ++c) {
            const double x = -4.0 + (static_cast<double>(c) + 0.5) * pixel;
            const double y = 4.0 - (static_cast<double>(r) + 0.5) * pixel;
            const double slope = std::cos(x) + x;
            const double dist = std::abs(y - f(x)) / (1.15 * pixel * std::sqrt(1.0 + slope * slope));
            obs.raster[r * side + c] = static_cast<float>(std::rint(255.0 * std::exp(-dist * dist))) / 255.0f;
        }
    }
    return obs;
}

/// Logits of `tokens.back()` after feeding all tokens through the KV cache.
std::vector<float> cached_logits(
    const CartesiaNetRuntime& rt,
    const EncodedMemory& memory,
    const std::vector<uint32_t>& tokens,
    bool use_int8) {
    DecoderKVCache cache = rt.init_kv_cache(memory, use_int8);
    std::vector<float> logits;
    for (size_t pos = 0; pos < tokens.size(); ++pos) {
        const bool last = pos + 1 == tokens.size();
        logits = use_int8 ? rt.decode_step_cached_int8(tokens[pos], pos, cache, last)
                          : rt.decode_step_cached(tokens[pos], pos, cache, last);
    }
    return logits;
}

const std::vector<uint32_t> kTaskPrefix = {GrammarTokenizer::kBosId, GrammarTokenizer::kTaskDataReg};

// ----------------------------------------------------------------------------
// Process memory
// ----------------------------------------------------------------------------

/// Kilobyte fields of /proc/self/status; empty where that file does not exist.
std::map<std::string, size_t> process_memory_kb() {
    std::map<std::string, size_t> out;
    std::ifstream in("/proc/self/status");
    std::string line;
    while (std::getline(in, line)) {
        for (const char* key : {"VmRSS", "VmHWM", "RssAnon", "RssFile"}) {
            if (line.starts_with(std::string(key) + ":")) {
                out[key] = std::strtoull(line.c_str() + std::strlen(key) + 1, nullptr, 10);
            }
        }
    }
    return out;
}

// ----------------------------------------------------------------------------
// Reference model: weights are a function of the tensor name, so that PyTorch and C++ can build the same
// model without a weight file. Mirrors `reference_tensor` in research-ai/tests/test_native_parity.py.
// ----------------------------------------------------------------------------

uint64_t splitmix64(uint64_t x) {
    x += 0x9E3779B97F4A7C15ull;
    x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ull;
    x = (x ^ (x >> 27)) * 0x94D049BB133111EBull;
    return x ^ (x >> 31);
}

std::vector<float> reference_tensor(const std::string& name, size_t numel) {
    std::vector<float> values(numel);
    if (name == "num_embed.freqs") {
        for (size_t k = 0; k < numel; ++k) {
            values[k] = std::ldexp(1.0f, static_cast<int>(k));
        }
        return values;
    }
    const bool embedding = name == "tok_emb.weight" || name == "lm_head.weight"; // tied
    const std::string key = embedding ? "tok_emb.weight.5" : name; // chosen so that decoded sequences vary in length
    uint64_t seed = 0xCBF29CE484222325ull; // FNV-1a
    for (const char c : key) {
        seed = (seed ^ static_cast<unsigned char>(c)) * 0x100000001B3ull;
    }
    const bool norm = key.find("norm") != std::string::npos;
    const bool bias = key.ends_with("bias");
    const double scale = embedding ? 1.0 : (norm || bias) ? 0.25 : 0.5;
    const double offset = (norm && !bias) ? 1.0 : 0.0;
    for (size_t j = 0; j < numel; ++j) {
        const double u = static_cast<double>(splitmix64(seed + j) >> 40) / 8388608.0 - 1.0; // [-1, 1)
        values[j] = static_cast<float>(offset + scale * u);
    }
    return values;
}

struct TensorSpec {
    std::string name;
    std::vector<uint32_t> shape;
};

std::vector<TensorSpec> model_tensors(const CtsnConfig& c, uint32_t bands, uint32_t patch, uint32_t num_patches) {
    const uint32_t d = c.d_model;
    std::vector<TensorSpec> out;
    const auto linear = [&](const std::string& p, uint32_t rows, uint32_t cols) {
        out.push_back({p + ".weight", {rows, cols}});
        out.push_back({p + ".bias", {rows}});
    };
    const auto attention = [&](const std::string& p) {
        out.push_back({p + ".in_proj_weight", {3 * d, d}});
        out.push_back({p + ".in_proj_bias", {3 * d}});
        linear(p + ".out_proj", d, d);
    };
    const auto norm = [&](const std::string& p) {
        out.push_back({p + ".weight", {d}});
        out.push_back({p + ".bias", {d}});
    };
    const auto layers = [&](const std::string& stack, uint32_t n, bool decoder) {
        for (uint32_t i = 0; i < n; ++i) {
            const std::string p = stack + ".layers." + std::to_string(i) + ".";
            attention(p + "self_attn");
            if (decoder) {
                attention(p + "multihead_attn");
            }
            linear(p + "linear1", c.d_ff, d);
            linear(p + "linear2", d, c.d_ff);
            norm(p + "norm1");
            norm(p + "norm2");
            if (decoder) {
                norm(p + "norm3");
            }
        }
    };
    out.push_back({"vis_pos", {1, num_patches, d}});
    out.push_back({"num_embed.freqs", {bands}});
    linear("num_embed.proj.0", d, 2 * (1 + 2 * bands));
    linear("num_embed.proj.2", d, d);
    layers("num_encoder", c.enc_layers, false);
    out.push_back({"vis_stem.weight", {d, 1, patch, patch}});
    out.push_back({"vis_stem.bias", {d}});
    layers("vis_encoder", std::max(2u, c.enc_layers / 2), false);
    out.push_back({"tok_emb.weight", {c.vocab_size, d}});
    out.push_back({"pos_emb.weight", {c.max_seq_len, d}});
    layers("decoder", c.dec_layers, true);
    norm("norm_f");
    out.push_back({"lm_head.weight", {c.vocab_size, d}});
    return out;
}

using Bytes = std::vector<std::byte>;

void put_u32(Bytes& out, uint32_t v) {
    for (int i = 0; i < 4; ++i) {
        out.push_back(static_cast<std::byte>((v >> (8 * i)) & 0xFFu));
    }
}

/// A `.ctsn` image built without the runtime's own writer, with the positions of its non-payload bytes.
struct CtsnImage {
    Bytes bytes;
    std::vector<size_t> structural;
};

CtsnImage build_ctsn(
    const std::array<uint32_t, 9>& header,
    const std::vector<TensorSpec>& tensors,
    const std::function<std::vector<float>(const std::string&, size_t)>& values = reference_tensor) {
    CtsnImage image;
    Bytes& b = image.bytes;
    size_t mark = 0;
    const auto end_structural = [&] {
        for (; mark < b.size(); ++mark) {
            image.structural.push_back(mark);
        }
    };
    for (const char c : std::string_view("CTSNv001")) {
        b.push_back(static_cast<std::byte>(c));
    }
    for (const uint32_t v : header) {
        put_u32(b, v);
    }
    for (const TensorSpec& t : tensors) {
        put_u32(b, static_cast<uint32_t>(t.name.size()));
        for (const char c : t.name) {
            b.push_back(static_cast<std::byte>(c));
        }
        put_u32(b, static_cast<uint32_t>(t.shape.size()));
        size_t numel = 1;
        for (const uint32_t dim : t.shape) {
            put_u32(b, dim);
            numel *= dim;
        }
        put_u32(b, 0);
        put_u32(b, static_cast<uint32_t>(numel * 4));
        put_u32(b, 0);
        end_structural();
        for (const float v : values(t.name, numel)) {
            put_u32(b, std::bit_cast<uint32_t>(v));
        }
        mark = b.size();
    }
    return image;
}

CtsnConfig reference_config() {
    return CtsnConfig{
        .version = 1,
        .vocab_size = GrammarTokenizer::kVocabSize,
        .d_model = kRefDModel,
        .n_heads = kRefNHeads,
        .enc_layers = kRefEncLayers,
        .dec_layers = kRefDecLayers,
        .d_ff = kRefDff,
        .max_seq_len = kRefMaxSeqLen,
        .num_tensors = 0,
    };
}

std::vector<TensorSpec> reference_tensors() {
    const uint32_t grid = kRefRasterSize / kRefPatchSize;
    return model_tensors(reference_config(), 8, kRefPatchSize, grid * grid);
}

std::array<uint32_t, 9> header_of(const CtsnConfig& c, size_t num_tensors) {
    return {c.version, c.vocab_size, c.d_model, c.n_heads, c.enc_layers, c.dec_layers,
            c.d_ff, c.max_seq_len, static_cast<uint32_t>(num_tensors)};
}

CtsnImage reference_image() {
    const auto tensors = reference_tensors();
    return build_ctsn(header_of(reference_config(), tensors.size()), tensors);
}

uint32_t reference_task(uint32_t index) {
    return GrammarTokenizer::kTaskSketch2D + index % 8;
}

/// Input `index` of the reference file. Mirrors `reference_observation` in test_native_parity.py. The
/// raster is not symmetric under transposition, so a wrong patch order changes the result.
Observation reference_observation(uint32_t index) {
    Observation obs;
    obs.num_points = 10;
    for (uint32_t i = 0; i < obs.num_points; ++i) {
        const float x = -2.25f + 0.5f * static_cast<float>(i);
        obs.points.push_back(x);
        obs.points.push_back((x * x - static_cast<float>(index)) * 0.5f);
    }
    for (uint32_t r = 0; r < kRefRasterSize; ++r) {
        for (uint32_t c = 0; c < kRefRasterSize; ++c) {
            const uint32_t u8 = (r * r + 7 * c * (index + 1) + 31 * r) % 256;
            obs.raster.push_back(static_cast<float>(u8) / 255.0f);
        }
    }
    return obs;
}

// ----------------------------------------------------------------------------
// Loader fuzzing
// ----------------------------------------------------------------------------

struct FuzzCounts {
    size_t rejected = 0;
    size_t loaded = 0;
};

/// Mutate a valid image and load it. The loader must either throw `std::runtime_error` or return a model
/// that can be used. In particular it must not attempt an allocation derived from an unchecked length.
FuzzCounts fuzz_loader(size_t iterations, uint64_t seed) {
    const CtsnImage image = reference_image();
    std::mt19937_64 rng(seed);
    const auto below = [&](size_t n) { return static_cast<size_t>(rng() % n); };
    const std::array<uint32_t, 14> interesting = {
        0u, 1u, 2u, 3u, 4u, 16u, 32u, 64u, 255u, 4096u, 65536u, 0x3FFFFFFFu, 0x80000000u, 0xFFFFFFFFu};
    const Observation obs = reference_observation(0);

    FuzzCounts counts;
    for (size_t it = 0; it < iterations; ++it) {
        Bytes b = image.bytes;
        const size_t edits = 1 + below(3);
        for (size_t e = 0; e < edits && b.size() > 64; ++e) {
            const size_t at = std::min(image.structural[below(image.structural.size())], b.size() - 5);
            switch (below(8)) {
            case 0: // bit flip in the header, a name, a shape, a type or a byte count
                b[at] ^= static_cast<std::byte>(1u << below(8));
                break;
            case 1: { // header field
                const uint32_t v = interesting[below(interesting.size())];
                std::memcpy(b.data() + 8 + 4 * below(9), &v, 4);
                break;
            }
            case 2: { // word in structural data
                const uint32_t v = interesting[below(interesting.size())];
                std::memcpy(b.data() + at, &v, 4);
                break;
            }
            case 3: // truncation
                b.resize(below(b.size()));
                break;
            case 4: // trailing data
                b.resize(b.size() + 1 + below(64));
                break;
            case 5: { // removed slice
                const size_t n = std::min(1 + below(64), b.size() - at);
                b.erase(b.begin() + static_cast<std::ptrdiff_t>(at), b.begin() + static_cast<std::ptrdiff_t>(at + n));
                break;
            }
            case 6: { // duplicated slice
                const size_t n = std::min(1 + below(64), b.size() - at);
                const Bytes slice(b.begin() + static_cast<std::ptrdiff_t>(at), b.begin() + static_cast<std::ptrdiff_t>(at + n));
                b.insert(b.begin() + static_cast<std::ptrdiff_t>(at), slice.begin(), slice.end());
                break;
            }
            default: { // weight, including NaN and infinity
                const uint32_t v = (below(2) == 0) ? static_cast<uint32_t>(rng()) : 0x7F800000u + static_cast<uint32_t>(below(2));
                std::memcpy(b.data() + below(b.size() - 4), &v, 4);
                break;
            }
            }
        }
        try {
            // An exactly sized heap block, so that AddressSanitizer detects any read past the end.
            CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn_from_memory(b);
            ++counts.loaded;
            const std::span<const float> raster =
                rt.requires_raster() ? std::span<const float>(obs.raster) : std::span<const float>{};
            try {
                (void)rt.greedy_decode(obs.points, obs.num_points, GrammarTokenizer::kTaskDataReg, 3, true, false, raster);
                rt.quantize_weights_int8();
                (void)rt.greedy_decode(obs.points, obs.num_points, GrammarTokenizer::kTaskDataReg, 3, true, true, raster);
            } catch (const std::runtime_error&) { // non-finite weight or logit
            } catch (const std::invalid_argument&) { // input does not match the mutated geometry
            }
        } catch (const std::runtime_error&) {
            ++counts.rejected;
        } catch (const std::exception& e) {
            require(false, "Loader fuzzing, iteration " + std::to_string(it) + ": unexpected " + e.what());
        }
    }
    return counts;
}

// ----------------------------------------------------------------------------
// Test suite
// ----------------------------------------------------------------------------

void test_grammar() {
    // Vocabulary alignment with research-ai/cartesian_ai/tokenizer.py
    const GrammarTokenizer tok;
    require(tok.token_name(0) == "<PAD>", "ID 0 must be <PAD>");
    require(tok.token_name(1) == "<BOS>", "ID 1 must be <BOS>");
    require(tok.token_name(2) == "<EOS>", "ID 2 must be <EOS>");
    require(tok.token_name(4) == "<TASK:DATA_REG>", "ID 4 must be <TASK:DATA_REG>");
    require(tok.token_name(11) == "OP:+", "ID 11 must be OP:+");
    require(tok.token_name(19) == "OP:sin", "ID 19 must be OP:sin");
    require(tok.token_name(28) == "VAR:x", "ID 28 must be VAR:x");
    require(tok.token_name(60) == "INT:0", "ID 60 must be INT:0");
    require(tok.token_name(77) == "F:+", "ID 77 must be F:+");
    require(tok.token_name(79) == "MH:00", "ID 79 must be MH:00");
    require(tok.token_name(179) == "ML:00", "ID 179 must be ML:00");
    require(tok.token_name(279) == "E:-6", "ID 279 must be E:-6");
    require(tok.token_name(291) == "E:+6", "ID 291 must be E:+6");

    // <BOS> <TASK:DATA_REG> OP:+ OP:* VAR:x VAR:x OP:sin F:+ MH:25 ML:00 E:+0 <EOS>
    require(GrammarTokenizer::verify_sequence({1, 4, 11, 13, 28, 28, 19, 77, 104, 179, 285, 2}), "Valid prefix AST rejected");
    // Binary operator without its second operand
    require(!GrammarTokenizer::verify_sequence({1, 4, 11, 28, 2}), "Invalid truncated AST accepted");
}

void test_thread_pool() {
    using cartesian::implicate::detail::RowThreadPool;
    // Row counts and thread counts vary from call to call, so that the set of participating workers
    // changes. In an earlier version a worker that did not take part in a job could read the fields of the
    // next one, run a chunk twice, and let the caller return early.
    const std::array<size_t, 7> row_counts = {96, 1536, 64, 384, 63, 1152, 292};
    const std::array<uint32_t, 5> thread_counts = {16, 4, 2, 13, 1};
    const int calls = CARTESIAN_TEST_SANITIZED ? 1500 : 5000;
    const auto exercise = [&](RowThreadPool& pool, int offset) {
        std::vector<uint32_t> hits(1536); // not atomic: ThreadSanitizer then also checks disjointness
        for (int call = 0; call < calls; ++call) {
            const size_t rows = row_counts[static_cast<size_t>(call + offset) % row_counts.size()];
            const uint32_t threads = thread_counts[static_cast<size_t>(call / 3) % thread_counts.size()];
            pool.parallel_rows(rows, threads, [&](size_t r0, size_t r1) {
                for (size_t r = r0; r < r1; ++r) {
                    ++hits[r];
                }
            });
            for (size_t r = 0; r < hits.size(); ++r) {
                if (hits[r] != (r < rows ? 1u : 0u)) {
                    require(false, "Thread pool executed row " + std::to_string(r) + " of " + std::to_string(rows) + " " +
                                       std::to_string(hits[r]) + " times");
                }
                hits[r] = 0;
            }
        }
    };
    {
        RowThreadPool pool;
        exercise(pool, 0);
        require(pool.num_workers() == 15, "Thread pool did not use 16 threads");
        // Several callers at once, as when one runtime serves several user threads
        std::vector<std::thread> callers;
        for (int i = 0; i < 3; ++i) {
            callers.emplace_back([&, i] { exercise(pool, i); });
        }
        for (std::thread& t : callers) {
            t.join();
        }
        // A job that itself uses the pool must not deadlock
        std::atomic<size_t> inner{0};
        pool.parallel_rows(64, 2, [&](size_t r0, size_t r1) {
            for (size_t r = r0; r < r1; ++r) {
                pool.parallel_rows(64, 2, [&](size_t s0, size_t s1) { inner += s1 - s0; });
            }
        });
        require(inner == 64 * 64, "Nested thread pool call lost rows");
    }
    for (int i = 0; i < 50; ++i) { // construction and shutdown, with workers spinning or asleep
        RowThreadPool pool;
        std::atomic<size_t> rows{0};
        pool.parallel_rows(256, 8, [&](size_t r0, size_t r1) { rows += r1 - r0; });
        require(rows == 256, "Fresh thread pool lost rows");
        if (i % 10 == 0) {
            std::this_thread::sleep_for(std::chrono::milliseconds(2));
        }
    }
    std::cout << "[Implicate-RT C++23] Thread pool OK (" << 4 * calls << " calls, up to 16 threads, 3 concurrent callers)\n";
}

/// The gate of the runtime: logits and decoded sequences of PyTorch's CartesiaNetV0 on the same weights.
void test_pytorch_reference() {
    CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn_from_memory(reference_image().bytes);
    require(rt.requires_raster() && rt.raster_size() == kRefRasterSize, "Reference model geometry");
    rt.quantize_weights_int8(Fp32Weights::Keep);

    float fp32_diff = 0.0f;
    float int8_diff = 0.0f;           // INT8 runtime against FP32 PyTorch: the error of the approximation
    // INT8 runtime against the same approximation computed in PyTorch, best and worst input
    float int8_definition_min = std::numeric_limits<float>::infinity();
    float int8_definition_max = 0.0f;
    float without_raster_signal = 0.0f;
    std::vector<uint32_t> prefix(kRefPrefix.begin(), kRefPrefix.end());
    for (uint32_t i = 0; i < kRefLogits.size(); ++i) {
        prefix[1] = reference_task(i);
        const Observation obs = reference_observation(i);
        const std::vector<float> expected(kRefLogits[i].begin(), kRefLogits[i].end());
        const EncodedMemory mem = rt.encode(obs.points, obs.num_points, obs.raster);
        require(mem.num_visual_tokens == rt.num_visual_tokens(), "Memory lacks visual tokens");
        const std::vector<float> uncached = rt.decode_last_logits(prefix, mem);
        fp32_diff = std::max(fp32_diff, max_abs_diff(uncached, expected));
        fp32_diff = std::max(fp32_diff, max_abs_diff(cached_logits(rt, mem, prefix, false), expected));

        const EncodedMemory mem8 = rt.encode(obs.points, obs.num_points, obs.raster, true);
        const std::vector<float> l8 = cached_logits(rt, mem8, prefix, true);
        require(max_abs_diff(l8, rt.decode_last_logits(prefix, mem8, true)) < 1e-4f, "INT8 cached != uncached");
        int8_diff = std::max(int8_diff, max_abs_diff(l8, expected));
        const std::vector<float> expected8(kRefInt8Logits[i].begin(), kRefInt8Logits[i].end());
        const float definition_diff = max_abs_diff(l8, expected8);
        int8_definition_min = std::min(int8_definition_min, definition_diff);
        int8_definition_max = std::max(int8_definition_max, definition_diff);

        // The reference must be able to tell whether the raster was used.
        const std::vector<float> blank(obs.raster.size(), 0.0f);
        without_raster_signal = std::max(
            without_raster_signal,
            max_abs_diff(rt.decode_last_logits(prefix, rt.encode(obs.points, obs.num_points, blank)), expected));
    }
    require(without_raster_signal > 0.1f, "The reference logits do not depend on the raster");
    // The gate is 1e-3. The bound is lower because the measured difference is of the order of 1e-5, and a
    // wrong constant in a small model can stay below the gate.
    require(fp32_diff < 1e-4f, "FP32 logits differ from PyTorch by " + std::to_string(fp32_diff));
    // Rounding to INT8 codes is discontinuous: a difference of one ulp in an activation close to the middle
    // between two codes changes the code, and the change propagates. Whether that happens for an input depends
    // on the compiler and the CPU. An error in the implementation, in contrast, affects every input.
    require(int8_definition_min < 1e-4f,
            "INT8 logits differ from the INT8 approximation computed by PyTorch by at least " + std::to_string(int8_definition_min));
    require(int8_definition_max < 0.25f && int8_diff < 1.0f, "INT8 logits deviate too far from PyTorch");

    size_t normalisation_matters = 0;
    size_t budget_matters = 0;
    for (uint32_t i = 0; i < kRefGreedy.size(); ++i) {
        const Observation obs = reference_observation(i);
        const auto greedy = rt.greedy_decode(
            obs.points, obs.num_points, reference_task(i), kRefMaxSeqLen, true, false, obs.raster);
        require(greedy.token_ids == kRefGreedy[i], "Greedy sequence differs from PyTorch, input " + std::to_string(i));
        const auto beam = rt.beam_decode(
            obs.points, obs.num_points, reference_task(i), 3, kRefMaxSeqLen, false, obs.raster);
        require(beam.token_ids == kRefBeam3[i], "Beam-3 sequence differs from PyTorch, input " + std::to_string(i));
        require(beam.valid_ast && greedy.valid_ast, "Invalid AST");
        // Under a length limit the grammar must close the expression in time.
        const auto greedy_short = rt.greedy_decode(
            obs.points, obs.num_points, reference_task(i), kRefShortLen - 2, true, false, obs.raster);
        const auto beam_short = rt.beam_decode(
            obs.points, obs.num_points, reference_task(i), 3, kRefShortLen - 2, false, obs.raster);
        require(greedy_short.token_ids == kRefGreedyShort[i], "Length-limited greedy sequence, input " + std::to_string(i));
        require(beam_short.token_ids == kRefBeam3Short[i], "Length-limited beam-3 sequence, input " + std::to_string(i));
        budget_matters += (kRefGreedy[i] != kRefGreedyShort[i]) ? 1 : 0;
        for (const uint32_t budget : {2u, 3u, 4u, 5u, 7u}) {
            for (const bool int8 : {false, true}) {
                const auto g = rt.greedy_decode(obs.points, obs.num_points, reference_task(i), budget, true, int8, obs.raster);
                const auto b = rt.beam_decode(obs.points, obs.num_points, reference_task(i), 3, budget, int8, obs.raster);
                require(g.valid_ast && b.valid_ast && g.token_ids.size() <= budget + 2 && b.token_ids.size() <= budget + 2,
                        "Invalid or overlong AST for a budget of " + std::to_string(budget) + " tokens");
            }
        }
        normalisation_matters += (kRefBeam3[i] != kRefBeam3Unnormalised[i]) ? 1 : 0;
    }
    require(normalisation_matters > 0, "The reference sequences do not depend on length normalisation");
    require(budget_matters > 0, "The reference sequences do not reach the length limit");
    for (uint32_t i = 0; i < kRefStructures.size(); ++i) {
        const Observation obs = reference_observation(i);
        const auto found = rt.structure_beam(
            obs.points, obs.num_points, reference_task(i), 3, kRefMaxSeqLen, false, obs.raster);
        require(found.size() == kRefStructures[i].size(), "Number of structure hypotheses, input " + std::to_string(i));
        for (size_t j = 0; j < found.size(); ++j) {
            require(found[j].token_ids == kRefStructures[i][j],
                    "Structure hypothesis " + std::to_string(j) + " differs from PyTorch, input " + std::to_string(i));
            require(std::abs(found[j].log_prob - kRefStructureScores[i][j]) < 1e-4, "Score of a structure hypothesis");
        }
    }
    std::cout << "[Implicate-RT C++23] PyTorch reference OK (inputs=" << kRefLogits.size()
              << ", fp32_max_abs_logit_diff=" << fp32_diff << ", int8_max_abs_logit_diff=" << int8_diff
              << ", int8_diff_from_definition=" << int8_definition_min << ".." << int8_definition_max << ", greedy, beam-3 and structure sequences identical on " << kRefGreedy.size()
              << " inputs)\n";
}

void test_input_contract() {
    CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn_from_memory(reference_image().bytes);
    rt.quantize_weights_int8(Fp32Weights::Keep);
    const Observation obs = reference_observation(0);
    const auto& [pts, n, raster] = obs;
    constexpr uint32_t kTask = GrammarTokenizer::kTaskDataReg;
    for (const bool int8 : {false, true}) {
        require_throws<std::invalid_argument>([&] { (void)rt.encode(pts, n, {}, int8); }, "encode accepted a missing raster");
        for (const bool cache : {false, true}) {
            require_throws<std::invalid_argument>(
                [&] { (void)rt.greedy_decode(pts, n, kTask, 8, cache, int8); }, "greedy_decode accepted a missing raster");
        }
        require_throws<std::invalid_argument>(
            [&] { (void)rt.beam_decode(pts, n, kTask, 3, 8, int8); }, "beam_decode accepted a missing raster");
        require_throws<std::invalid_argument>(
            [&] { (void)rt.structure_beam(pts, n, kTask, 3, 8, int8); }, "structure_beam accepted a missing raster");
    }
    // nn.Conv2d ignores rows and columns that do not fill a patch
    const size_t side = kRefRasterSize + kRefPatchSize - 1;
    std::vector<float> padded(side * side, 9.0f);
    for (size_t r = 0; r < kRefRasterSize; ++r) {
        std::copy_n(raster.begin() + static_cast<std::ptrdiff_t>(r * kRefRasterSize), kRefRasterSize,
                    padded.begin() + static_cast<std::ptrdiff_t>(r * side));
    }
    require(rt.encode(pts, n, padded).data == rt.encode(pts, n, raster).data, "Incomplete patches changed the encoding");

    // Decoding out of order, past the positional table or with an unknown token is refused
    const EncodedMemory memory = rt.encode(pts, n, raster);
    DecoderKVCache cache = rt.init_kv_cache(memory);
    require_throws<std::invalid_argument>([&] { (void)rt.decode_step_cached(1, 1, cache); }, "Skipped position accepted");
    require_throws<std::out_of_range>(
        [&] { (void)rt.decode_step_cached(GrammarTokenizer::kVocabSize, 0, cache); }, "Unknown token accepted");
    for (uint32_t pos = 0; pos < kRefMaxSeqLen; ++pos) {
        (void)rt.decode_step_cached(1, pos, cache, false);
    }
    require_throws<std::out_of_range>(
        [&] { (void)rt.decode_step_cached(1, kRefMaxSeqLen, cache); }, "Position past max_seq_len accepted");
    require_throws<std::invalid_argument>([&] { (void)rt.decode_last_logits({}, memory); }, "Empty prefix accepted");
    require_throws<std::invalid_argument>(
        [&] { (void)rt.decode_last_logits(std::vector<uint32_t>(kRefMaxSeqLen + 1, 1), memory); }, "Overlong prefix accepted");

    // A memory assembled without visual tokens is refused by every decoder
    EncodedMemory partial = rt.encode(pts, n, raster);
    partial.data.resize(n * rt.config().d_model);
    partial.num_visual_tokens = 0;
    require_throws<std::invalid_argument>([&] { (void)rt.init_kv_cache(partial); }, "init_kv_cache accepted a partial memory");
    require_throws<std::invalid_argument>(
        [&] { (void)rt.decode_last_logits(kTaskPrefix, partial); }, "decode_last_logits accepted a partial memory");

    std::vector<float> bad = raster;
    bad.pop_back();
    require_throws<std::invalid_argument>([&] { (void)rt.encode(pts, n, bad); }, "Non-square raster accepted");
    require_throws<std::invalid_argument>(
        [&] { (void)rt.encode(pts, n, std::vector<float>(32 * 32)); }, "Raster of the wrong size accepted");
    bad = raster;
    bad[5] = std::numeric_limits<float>::quiet_NaN();
    require_throws<std::invalid_argument>([&] { (void)rt.encode(pts, n, bad); }, "NaN in raster accepted");
    std::vector<float> bad_pts = pts;
    bad_pts[3] = std::numeric_limits<float>::infinity();
    require_throws<std::invalid_argument>([&] { (void)rt.encode(bad_pts, n, raster); }, "Infinite point accepted");
    require_throws<std::invalid_argument>([&] { (void)rt.encode({}, 0, raster); }, "Empty point set accepted");
    require_throws<std::invalid_argument>(
        [&] { (void)rt.greedy_decode(pts, n, GrammarTokenizer::kLeafBegin, 8, true, false, raster); }, "Non-task token accepted");

    CtsnConfig cfg = reference_config();
    const auto numeric_only = CartesiaNetRuntime::create_seeded(cfg);
    require(!numeric_only.requires_raster(), "create_seeded default must have no visual encoder");
    require_throws<std::invalid_argument>(
        [&] { (void)numeric_only.encode(pts, n, raster); }, "A model without visual encoder accepted a raster");
}

void test_loader(const std::filesystem::path& dir) {
    const CtsnConfig cfg = reference_config();
    const std::vector<TensorSpec> tensors = reference_tensors();
    const auto header = header_of(cfg, tensors.size());
    const Bytes good = build_ctsn(header, tensors).bytes;
    (void)CartesiaNetRuntime::load_ctsn_from_memory(good);

    const auto rejects = [&](const Bytes& bytes, const std::string& what) {
        require_throws<std::runtime_error>(
            [&] { (void)CartesiaNetRuntime::load_ctsn_from_memory(bytes); }, "Loader accepted a file with " + what);
    };
    // Header fields that contradict the tensors: {field, value}
    const std::array<const char*, 9> field_names = {
        "version", "vocab_size", "d_model", "n_heads", "enc_layers", "dec_layers", "d_ff", "max_seq_len", "num_tensors"};
    const std::vector<std::pair<size_t, uint32_t>> bad_fields = {
        {0, 2}, {1, 5000}, {1, 100}, {2, 2 * cfg.d_model}, {2, 0}, {2, 0xFFFFFFF0u}, {3, 0}, {3, 3}, {4, 100}, {4, 1},
        {4, 0xFFFFFFFFu}, {5, 0}, {5, 1}, {5, 100}, {6, 4096}, {6, 0}, {7, 4096}, {7, 0},
        {8, 0}, {8, header[8] - 1}, {8, header[8] + 1}, {8, 0xFFFFFFFFu}};
    for (const auto& [field, value] : bad_fields) {
        auto h = header;
        h[field] = value;
        rejects(build_ctsn(h, tensors).bytes, std::string(field_names[field]) + "=" + std::to_string(value));
    }
    // Every single missing tensor, except the tied head, and every transposed or reshaped one
    for (size_t i = 0; i < tensors.size(); ++i) {
        auto t = tensors;
        t.erase(t.begin() + static_cast<std::ptrdiff_t>(i));
        auto h = header;
        h[8] -= 1;
        if (tensors[i].name == "lm_head.weight") {
            const auto tied = CartesiaNetRuntime::load_ctsn_from_memory(build_ctsn(h, t).bytes);
            const auto full = CartesiaNetRuntime::load_ctsn_from_memory(good);
            const Observation obs = reference_observation(0);
            const EncodedMemory mem = full.encode(obs.points, obs.num_points, obs.raster);
            require(tied.decode_last_logits(kTaskPrefix, mem) == full.decode_last_logits(kTaskPrefix, mem), "Tied output head");
        } else {
            rejects(build_ctsn(h, t).bytes, "missing " + tensors[i].name);
        }
        t = tensors;
        t[i].shape.push_back(1);
        rejects(build_ctsn(header, t).bytes, "an additional axis on " + tensors[i].name);
        t = tensors;
        t[i].shape.back() += 1;
        rejects(build_ctsn(header, t).bytes, "a wider " + tensors[i].name);
    }
    {
        auto h = header;
        h[8] += 1;
        auto t = tensors;
        t.push_back({"extra.weight", {4, 4}});
        rejects(build_ctsn(h, t).bytes, "an unknown tensor");
        t.back() = tensors.front();
        rejects(build_ctsn(h, t).bytes, "a duplicate tensor");
        t = tensors;
        t[0].shape = {1, 60, cfg.d_model};
        rejects(build_ctsn(header, t).bytes, "a non-square number of patches");
    }
    // Lengths of 2^32 - 1 must be rejected before they are used for an allocation
    const size_t first_record = 8 + 9 * 4;
    const size_t name_len = tensors[0].name.size();
    for (const size_t at : {first_record, first_record + 4 + name_len, first_record + 8 + name_len}) {
        Bytes b = good;
        std::fill_n(b.begin() + static_cast<std::ptrdiff_t>(at), 4, std::byte{0xFF});
        rejects(b, "a length field of 2^32 - 1 at offset " + std::to_string(at));
    }
    // Type and byte count of the first record (three axes)
    const size_t dtype_at = first_record + 4 + name_len + 4 + 3 * 4;
    for (const size_t at : {dtype_at, dtype_at + 4, dtype_at + 8}) {
        Bytes b = good;
        b[at] ^= std::byte{1};
        rejects(b, "a wrong type or byte count at offset " + std::to_string(at));
    }
    {
        // From 6 numeric encoder layers on there are more than 2 visual ones
        CtsnConfig deep = cfg;
        deep.enc_layers = 6;
        const auto t = model_tensors(deep, 8, kRefPatchSize, 64);
        const Bytes image = build_ctsn(header_of(deep, t.size()), t).bytes;
        require(std::count_if(t.begin(), t.end(), [](const TensorSpec& s) { return s.name.starts_with("vis_encoder.layers.2."); }) == 12,
                "A model with 6 encoder layers has 3 visual encoder layers");
        (void)CartesiaNetRuntime::load_ctsn_from_memory(image);
    }
    Bytes b = good;
    b.push_back(std::byte{0});
    rejects(b, "a trailing byte");
    // Truncation at every structural boundary and at a regular stride
    const CtsnImage image = reference_image();
    size_t truncations = 0;
    for (size_t len = 0; len < good.size(); len += (len < 4096) ? 1 : 997) {
        rejects(Bytes(good.begin(), good.begin() + static_cast<std::ptrdiff_t>(len)), "length " + std::to_string(len));
        ++truncations;
    }
    for (size_t i = 0; i < image.structural.size(); i += 5) {
        rejects(Bytes(good.begin(), good.begin() + static_cast<std::ptrdiff_t>(image.structural[i])), "a truncated record");
        ++truncations;
    }

    // Files: both load modes give the same model; saving over a mapped file leaves the mapping intact
    const std::string path = (dir / "model.ctsn").string();
    std::ofstream(path, std::ios::binary).write(reinterpret_cast<const char*>(good.data()), static_cast<std::streamsize>(good.size()));
    const auto mapped = CartesiaNetRuntime::load_ctsn(path);
    const auto copied = CartesiaNetRuntime::load_ctsn(path, LoadMode::Copy);
    require(!copied.is_memory_mapped(), "LoadMode::Copy mapped the file");
    const Observation obs = reference_observation(1);
    const auto logits = [&](const CartesiaNetRuntime& rt) {
        return rt.decode_last_logits(kTaskPrefix, rt.encode(obs.points, obs.num_points, obs.raster));
    };
    const std::vector<float> before = logits(copied);
    require(max_abs_diff(logits(mapped), before) == 0.0f, "Mapped and copied weights give different logits");
    mapped.save_ctsn(path);
    require(max_abs_diff(logits(mapped), before) == 0.0f, "Saving over a mapped file changed the model");
    require(std::filesystem::file_size(path) == good.size(), "save_ctsn changed the file size");
    require(max_abs_diff(logits(CartesiaNetRuntime::load_ctsn(path)), before) == 0.0f, "Round trip changed the logits");
    std::filesystem::remove(path);
    require(max_abs_diff(logits(mapped), before) == 0.0f, "Removing a mapped file changed the model");
    require_throws<std::runtime_error>([&] { (void)CartesiaNetRuntime::load_ctsn(path); }, "Missing file accepted");
    require_throws<std::runtime_error>([&] { (void)CartesiaNetRuntime::load_ctsn(dir.string()); }, "Directory accepted");

    // A non-finite weight must not lead to a decoded expression
    b = good;
    const uint32_t nan_bits = 0x7FC00000u;
    std::memcpy(b.data() + good.size() - 4 * 7, &nan_bits, 4); // in lm_head.weight
    CartesiaNetRuntime nan_model = CartesiaNetRuntime::load_ctsn_from_memory(b);
    require_throws<std::runtime_error>([&] { (void)logits(nan_model); }, "NaN logit not reported");
    require_throws<std::runtime_error>([&] { nan_model.quantize_weights_int8(); }, "NaN weight quantised");
    // Biases, norms and frequencies stay in FP32 in INT8 mode. INT8 activations cannot represent the NaN
    // that results from a corrupt one, so it must be passed on by other means.
    for (const float bad : {std::numeric_limits<float>::quiet_NaN(), std::numeric_limits<float>::infinity()}) {
        size_t payload_end = good.size();
        for (size_t i = tensors.size(); i-- > 0;) {
            size_t bytes = 4;
            for (const uint32_t dim : tensors[i].shape) {
                bytes *= dim;
            }
            const size_t payload = payload_end - bytes;
            payload_end = payload - (4 + tensors[i].name.size() + 4 + 4 * tensors[i].shape.size() + 4 + 8);
            if (tensors[i].shape.size() != 1) {
                continue;
            }
            b = good;
            std::memcpy(b.data() + payload, &bad, 4);
            CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn_from_memory(b);
            rt.quantize_weights_int8(Fp32Weights::Keep);
            for (const bool int8 : {false, true}) {
                require_throws<std::runtime_error>(
                    [&] {
                        (void)rt.greedy_decode(obs.points, obs.num_points, GrammarTokenizer::kTaskDataReg, 4, true, int8, obs.raster);
                    },
                    std::string(int8 ? "INT8" : "FP32") + " decoding hides a non-finite value in " + tensors[i].name);
            }
        }
        require(payload_end == first_record, "Test error: record offsets");
    }

    // int32 sums of 127 * 127 are exact up to 133,144 columns only
    CtsnConfig wide = cfg;
    wide.d_model = 4;
    CartesiaNetRuntime wide_model = CartesiaNetRuntime::create_seeded(wide, 1, 2, 33300);
    require_throws<std::runtime_error>([&] { wide_model.quantize_weights_int8(); }, "INT8 accumulator can overflow");
    CartesiaNetRuntime::create_seeded(wide, 1, 2, 33200).quantize_weights_int8();

    const FuzzCounts fuzz = fuzz_loader(CARTESIAN_TEST_SANITIZED ? 1500 : 3000, 2026);
    require(fuzz.rejected > 0 && fuzz.loaded > 0, "Loader fuzzing must exercise both outcomes");
    std::cout << "[Implicate-RT C++23] Loader OK (" << bad_fields.size() << " header errors, " << 3 * tensors.size()
              << " tensor errors, " << truncations << " truncations; fuzzing: " << fuzz.rejected << " rejected, "
              << fuzz.loaded << " loaded)\n";
}

CtsnConfig small_config() {
    return CtsnConfig{
        .version = 1,
        .vocab_size = GrammarTokenizer::kVocabSize,
        .d_model = 64,
        .n_heads = 4,
        .enc_layers = 2,
        .dec_layers = 2,
        .d_ff = 256,
        .max_seq_len = 64,
        .num_tensors = 0,
    };
}

/// Round trip, KV cache, grammar and beam search, for a model without and with the visual encoder.
void test_decoding(const std::filesystem::path& dir, uint32_t raster_size) {
    const CtsnConfig cfg = small_config();
    const auto rt_orig = CartesiaNetRuntime::create_seeded(cfg, 2026, 2, 8, raster_size);
    const std::string path = (dir / "roundtrip.ctsn").string();
    rt_orig.save_ctsn(path);
    const auto rt = CartesiaNetRuntime::load_ctsn(path);
    std::filesystem::remove(path);
    require(rt.config().version == 1, "Loaded .ctsn version mismatch");
    require(rt.config().vocab_size == cfg.vocab_size, "Loaded vocab_size mismatch");
    require(rt.config().d_model == cfg.d_model, "Loaded d_model mismatch");
    require(rt.config().n_heads == cfg.n_heads, "Loaded n_heads mismatch");
    require(rt.config().enc_layers == cfg.enc_layers, "Loaded enc_layers mismatch");
    require(rt.config().dec_layers == cfg.dec_layers, "Loaded dec_layers mismatch");
    require(rt.num_tensors() == rt_orig.num_tensors(), "Loaded tensor count mismatch");
    require(rt.raster_size() == raster_size, "Loaded raster size mismatch");

    const Observation obs = curve_observation(rt);
    const EncodedMemory mem = rt.encode(obs.points, obs.num_points, obs.raster);
    const std::vector<float> logits_orig =
        rt_orig.decode_last_logits(kTaskPrefix, rt_orig.encode(obs.points, obs.num_points, obs.raster));
    const float roundtrip_diff = max_abs_diff(rt.decode_last_logits(kTaskPrefix, mem), logits_orig);
    require(roundtrip_diff == 0.0f, ".ctsn round-trip logits differed from original");

    // KV cache against the uncached reference, along a full greedy decode
    constexpr uint32_t kTask = GrammarTokenizer::kTaskDataReg;
    const auto uncached = rt.greedy_decode(obs.points, obs.num_points, kTask, 24, false, false, obs.raster);
    const auto cached = rt.greedy_decode(obs.points, obs.num_points, kTask, 24, true, false, obs.raster);
    require(cached.token_ids == uncached.token_ids, "KV-cached tokens != uncached tokens");
    DecoderKVCache cache = rt.init_kv_cache(mem);
    float kv_max_diff = 0.0f;
    std::vector<uint32_t> prefix;
    for (size_t pos = 0; pos < cached.token_ids.size(); ++pos) {
        prefix.push_back(cached.token_ids[pos]);
        const auto lc = rt.decode_step_cached(prefix.back(), pos, cache, /*compute_logits=*/true);
        kv_max_diff = std::max(kv_max_diff, max_abs_diff(lc, rt.decode_last_logits(prefix, mem)));
    }
    require(kv_max_diff < 1e-4f, "KV-cached logit diff exceeded 1e-4");

    // Grammar mask: every decode of random points is a valid AST
    std::mt19937 rng(42);
    std::uniform_real_distribution<float> dist(-5.0f, 5.0f);
    constexpr int kTrials = 20;
    for (int trial = 0; trial < kTrials; ++trial) {
        std::vector<float> rand_pts(32 * 2);
        for (float& v : rand_pts) {
            v = dist(rng);
        }
        const auto res = rt.greedy_decode(rand_pts, 32, kTask, 24, true, false, obs.raster);
        require(res.valid_ast, "Grammar-masked greedy decoding produced an invalid AST");
        // The shortest possible budget: one AST token and <EOS>
        require(rt.greedy_decode(rand_pts, 32, kTask, 2, true, false, obs.raster).token_ids.size() == 4, "Budget of 2 tokens");
    }

    // Beam search and INT8
    auto rt_q = rt;
    rt_q.quantize_weights_int8(Fp32Weights::Keep);
    const auto g_fp32 = rt_q.greedy_decode(obs.points, obs.num_points, kTask, 24, true, false, obs.raster);
    const auto b1_fp32 = rt_q.beam_decode(obs.points, obs.num_points, kTask, 1, 24, false, obs.raster);
    const auto b3_fp32 = rt_q.beam_decode(obs.points, obs.num_points, kTask, 3, 24, false, obs.raster);
    const auto b3_int8 = rt_q.beam_decode(obs.points, obs.num_points, kTask, 3, 24, true, obs.raster);
    require(b1_fp32.token_ids == g_fp32.token_ids, "beam_decode(B=1) must match greedy_decode exactly");
    require(b3_fp32.valid_ast, "beam_decode(B=3, FP32) produced invalid AST");
    require(b3_int8.valid_ast, "beam_decode(B=3, INT8) produced invalid AST");
    require(b3_fp32.normalized_score >= b1_fp32.normalized_score - 1e-9, "beam_decode(B=3) ranked below greedy");
    const EncodedMemory mem8 = rt_q.encode(obs.points, obs.num_points, obs.raster, true);
    const double cos_sim =
        cosine_similarity(cached_logits(rt_q, mem, kTaskPrefix, false), cached_logits(rt_q, mem8, kTaskPrefix, true));
    require(cos_sim > 0.99, "INT8 quantized logit cosine similarity < 0.99");
    const double ratio = static_cast<double>(rt_q.fp32_weight_bytes()) / static_cast<double>(rt_q.int8_weight_bytes());
    require(ratio > 3.2, "INT8 weight compression ratio unexpectedly low");

    std::cout << "[Implicate-RT C++23] Decoding OK (memory=" << obs.num_points << "+" << mem.num_visual_tokens
              << " tokens, tensors=" << rt.num_tensors() << ", roundtrip_diff=" << roundtrip_diff
              << ", kv_max_abs_logit_diff=" << kv_max_diff << ", valid=" << kTrials << "/" << kTrials
              << ", b1_eq_greedy=1, int8_cos_sim=" << cos_sim << ", weight size ratio=" << ratio << ")\n";
}

constexpr uint32_t kNeg = GrammarTokenizer::kUnaryBegin;        // OP:neg
constexpr uint32_t kSin = GrammarTokenizer::kUnaryBegin + 1;    // OP:sin
constexpr uint32_t kX = GrammarTokenizer::kLeafBegin;           // VAR:x
constexpr uint32_t kPlus = GrammarTokenizer::kFloatSignBegin;   // F:+
constexpr uint32_t kMh0 = GrammarTokenizer::kMantissaHiBegin;
constexpr uint32_t kMl0 = GrammarTokenizer::kMantissaLoBegin;
constexpr uint32_t kExp0 = GrammarTokenizer::kExpBegin;
constexpr uint32_t kEos = GrammarTokenizer::kEosId;

/// A model with the same logits for every input and prefix: `favoured`, and -50 for all other tokens.
CartesiaNetRuntime constant_model(const std::map<uint32_t, float>& favoured) {
    const auto tensors = reference_tensors();
    const auto values = [&](const std::string& name, size_t numel) {
        std::vector<float> v = reference_tensor(name, numel);
        if (name == "norm_f.weight" || name == "norm_f.bias") { // the decoder output is the first unit vector
            std::fill(v.begin(), v.end(), 0.0f);
            v[0] = name == "norm_f.bias" ? 1.0f : 0.0f;
        } else if (name == "lm_head.weight") { // the first column holds the logits
            for (uint32_t id = 0; id < kRefDModel * GrammarTokenizer::kVocabSize; ++id) {
                v[id] = id % kRefDModel == 0 ? -50.0f : 0.0f;
            }
            for (const auto& [id, logit] : favoured) {
                v[id * kRefDModel] = logit;
            }
        }
        return v;
    };
    return CartesiaNetRuntime::load_ctsn_from_memory(
        build_ctsn(header_of(reference_config(), tensors.size()), tensors, values).bytes);
}

struct Rescored {
    double structure = 0.0; // log-probability of the structure tokens
    double digits = 0.0;
    size_t num_digits = 0;
    bool digits_greedy = true;
};

/// Scores `tokens` with the uncached decoder, for a search that may generate `budget` tokens.
Rescored rescore(
    const CartesiaNetRuntime& rt, const EncodedMemory& memory, const std::vector<uint32_t>& tokens, uint32_t budget, bool int8) {
    Rescored out;
    GrammarState state{};
    for (size_t i = 2; i < tokens.size(); ++i) {
        const std::vector<uint32_t> prefix(tokens.begin(), tokens.begin() + static_cast<std::ptrdiff_t>(i));
        std::vector<float> logits = rt.decode_last_logits(prefix, memory, int8);
        GrammarTokenizer::apply_grammar_mask(logits, state, static_cast<int32_t>(budget) - 1 - static_cast<int32_t>(i - 2));
        double total = 0.0;
        for (const float v : logits) {
            total += std::exp(static_cast<double>(v)); // 0 for a masked token
        }
        const double log_prob = static_cast<double>(logits[tokens[i]]) - std::log(total);
        if (state.float_phase == 0) {
            out.structure += log_prob;
        } else {
            out.digits += log_prob;
            ++out.num_digits;
            // The cached and the uncached decoder differ by rounding, which may decide between equal digits.
            out.digits_greedy &= logits[tokens[i]] >= *std::max_element(logits.begin(), logits.end()) - 1e-4f;
        }
        state = GrammarTokenizer::step_grammar(state, tokens[i]);
    }
    return out;
}

void test_structure_beam() {
    constexpr uint32_t kTask = GrammarTokenizer::kTaskDataReg;
    CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn_from_memory(reference_image().bytes);
    rt.quantize_weights_int8(Fp32Weights::Keep);
    size_t hypotheses = 0;
    size_t with_digits = 0;
    double max_score_diff = 0.0;
    for (uint32_t i = 0; i < 4; ++i) {
        const auto [pts, n, raster] = reference_observation(i);
        const uint32_t task = reference_task(i);
        for (const bool int8 : {false, true}) {
            const EncodedMemory mem = rt.encode(pts, n, raster, int8);
            for (const uint32_t max_new : {2u, 3u, 5u, 6u, kRefMaxSeqLen - 2, 1000u}) {
                const uint32_t budget = std::min(max_new, kRefMaxSeqLen - 2);
                const auto greedy = rt.greedy_decode(pts, n, task, max_new, true, int8, raster);
                for (const uint32_t B : {1u, 2u, 5u}) {
                    const auto found = rt.structure_beam(pts, n, task, B, max_new, int8, raster);
                    require(found.size() == B, "structure_beam returned fewer hypotheses than exist");
                    for (size_t j = 0; j < found.size(); ++j) {
                        const auto& h = found[j];
                        require(h.valid_ast && h.token_ids.size() <= budget + 2, "Invalid or overlong structure hypothesis");
                        require(h.formatted == GrammarTokenizer{}.format_tokens(h.token_ids), "Formatted hypothesis");
                        require(j == 0 || found[j - 1].log_prob >= h.log_prob, "Hypotheses are not sorted");
                        for (size_t k = 0; k < j; ++k) {
                            require(found[k].token_ids != h.token_ids, "structure_beam returned a sequence twice");
                        }
                        const Rescored again = rescore(rt, mem, h.token_ids, budget, int8);
                        max_score_diff = std::max(max_score_diff, std::abs(again.structure - h.log_prob));
                        require(again.digits_greedy, "A digit is not the most probable one");
                        ++hypotheses;
                        with_digits += (again.num_digits > 0 && again.digits < -1.0) ? 1 : 0;
                    }
                    if (B == 1) {
                        require(found[0].token_ids == greedy.token_ids, "structure_beam(B=1) must match greedy_decode");
                    }
                }
            }
            // The default length is that of the model.
            const auto full = rt.structure_beam(pts, n, task, 3, kRefMaxSeqLen - 2, int8, raster);
            const auto by_default = rt.structure_beam(pts, n, task, 3, std::numeric_limits<uint32_t>::max(), int8, raster);
            for (size_t j = 0; j < full.size(); ++j) {
                require(full[j].token_ids == by_default[j].token_ids && full[j].log_prob == by_default[j].log_prob,
                        "The default length differs from max_seq_len - 2");
            }
        }
    }
    require(max_score_diff < 1e-4, "Structure scores differ from the uncached decoder by " + std::to_string(max_score_diff));
    require(with_digits > 0, "No hypothesis shows whether digits are counted");

    const auto [pts, n, raster] = reference_observation(0);
    // With room for one or two tokens before <EOS> the hypotheses can be counted: 49 leaves, and 10 unary
    // operators on them. A beam that holds all of them has total probability 1.
    for (const auto& [max_new, count] : {std::pair{2u, 49u}, std::pair{3u, 49u + 10u * 49u}}) {
        const auto all = rt.structure_beam(pts, n, kTask, 1000, max_new, false, raster);
        double total = 0.0;
        for (const auto& h : all) {
            total += std::exp(h.log_prob);
        }
        require(all.size() == count && std::abs(total - 1.0) < 1e-6, "Enumeration of all short expressions");
    }
    for (const uint32_t max_new : {0u, 1u}) {
        require_throws<std::invalid_argument>(
            [&] { (void)rt.structure_beam(pts, n, kTask, 3, max_new, false, raster); }, "Budget without room for <EOS> accepted");
    }
    require_throws<std::invalid_argument>(
        [&] { (void)rt.structure_beam(pts, n, kTask, 0, 8, false, raster); }, "Beam size 0 accepted");
    require_throws<std::invalid_argument>(
        [&] { (void)rt.structure_beam(pts, n, kX, 3, 8, false, raster); }, "Non-task token accepted");
    require_throws<std::invalid_argument>(
        [&] { (void)rt.structure_beam({}, 0, kTask, 3, 8, false, raster); }, "Empty point set accepted");

    // Hand-computed scores. F:+ is more probable than x. Its digits are uncertain: 1 of 100, 1 of 100, 1 of 13.
    {
        const auto model = constant_model({{kX, 0.0f}, {kPlus, 1.0f}});
        const auto found = model.structure_beam(pts, n, kTask, 2, 8, false, raster);
        const std::vector<uint32_t> number = {1, kTask, kPlus, kMh0, kMl0, kExp0, kEos};
        const std::vector<uint32_t> variable = {1, kTask, kX, kEos};
        require(found.size() == 2 && found[0].token_ids == number && found[1].token_ids == variable, "Digits change the order");
        require(std::abs(found[0].log_prob + 0.31326168751822286) < 1e-6, "Score of the number: -ln(1 + 1/e)");
        require(std::abs(found[1].log_prob + 1.3132616875182228) < 1e-6, "Score of the variable: -ln(1 + e)");
        const auto token_beam = model.beam_decode(pts, n, kTask, 2, 8, false, raster);
        require(token_beam.token_ids == variable, "The token beam counts digits, so the variable comes first");
    }
    // Four tokens of probability 1/4 each, so that scores tie. By hand: a finished hypothesis precedes an
    // unfinished one of the same score, although `neg F:+` is expanded before `sin x`; then the order of the
    // parents decides, then the token ID.
    {
        const auto model = constant_model({{kNeg, 0.0f}, {kSin, 0.0f}, {kX, 0.0f}, {kPlus, 0.0f}});
        const auto found = model.structure_beam(pts, n, kTask, 10, 8, false, raster);
        const std::vector<std::vector<uint32_t>> expected = {
            {1, kTask, kX, kEos},
            {1, kTask, kPlus, kMh0, kMl0, kExp0, kEos},
            {1, kTask, kNeg, kX, kEos},
            {1, kTask, kSin, kX, kEos},
            {1, kTask, kNeg, kPlus, kMh0, kMl0, kExp0, kEos},
            {1, kTask, kSin, kPlus, kMh0, kMl0, kExp0, kEos},
            {1, kTask, kNeg, kNeg, kX, kEos},
            {1, kTask, kNeg, kNeg, kPlus, kMh0, kMl0, kExp0, kEos},
        };
        const std::array<int, 8> factors = {1, 1, 2, 2, 2, 2, 3, 3};
        require(found.size() == 10, "Number of tied hypotheses");
        for (size_t j = 0; j < expected.size(); ++j) {
            require(found[j].token_ids == expected[j], "Order of tied hypothesis " + std::to_string(j) + ": " + found[j].formatted);
            require(std::abs(found[j].log_prob + factors[j] * std::log(4.0)) < 1e-6, "Score of a tied hypothesis");
        }
    }
    // The same probabilities in another order give the same score, bit for bit, so the order is stable.
    {
        const auto model = constant_model({{kNeg, 0.3141593f}, {kSin, 0.1732051f}, {kSin + 1, -0.4360679f}, {kX, 0.8862269f}});
        const auto found = model.structure_beam(pts, n, kTask, 200, 8, false, raster);
        size_t ties = 0;
        for (size_t j = 1; j < found.size(); ++j) {
            std::vector<uint32_t> a = found[j - 1].token_ids;
            std::vector<uint32_t> b = found[j].token_ids;
            if (a.size() == b.size() && std::is_permutation(a.begin(), a.end(), b.begin())) {
                require(found[j - 1].log_prob == found[j].log_prob, "Permuted sequences differ in their score");
                ++ties;
            }
        }
        require(ties >= 20, "No permuted sequences were found");
    }
    // `neg` is certain up to 1e-8. In single precision its log-probability is 0, as in PyTorch, so `neg neg neg x`
    // ties with `neg neg x <EOS>`, whose parent is worse, and displaces it. By hand, for three beams.
    {
        const auto model = constant_model({{kNeg, 0.0f}, {kX, -19.3f}, {kSin, -38.9f}});
        const auto found = model.structure_beam(pts, n, kTask, 3, 6, false, raster);
        const std::vector<std::vector<uint32_t>> expected = {
            {1, kTask, kNeg, kNeg, kNeg, kNeg, kX, kEos}, {1, kTask, kX, kEos}, {1, kTask, kNeg, kNeg, kNeg, kX, kEos}};
        for (size_t j = 0; j < expected.size(); ++j) {
            require(found.at(j).token_ids == expected[j], "A nearly certain token decides a tie: " + found[j].formatted);
        }
        require(found[0].log_prob == 0.0 && found[1].log_prob == found[2].log_prob, "A nearly certain token has a score");
    }
    // INT8 weights alone suffice
    rt.quantize_weights_int8(Fp32Weights::Release);
    require(rt.structure_beam(pts, n, kTask, 2, 8, true, raster).size() == 2, "INT8 structure beam without FP32 weights");
    require_throws<std::logic_error>(
        [&] { (void)rt.structure_beam(pts, n, kTask, 2, 8, false, raster); }, "FP32 search accepted without FP32 weights");
    std::cout << "[Implicate-RT C++23] Structure beam OK (" << hypotheses << " hypotheses rescored, max score diff="
              << max_score_diff << ", " << with_digits << " with uncertain digits)\n";
}

void test_selection() {
    constexpr double kInf = std::numeric_limits<double>::infinity();
    constexpr double kNan = std::numeric_limits<double>::quiet_NaN();
    const auto near = [](double a, double b) { return std::abs(a - b) <= 1e-12 * std::max(1.0, std::abs(b)); };
    const SelectionRule rule; // 5, 3, 1, 1e-9
    require(rule.beam_size == 5 && rule.kappa == 3.0 && rule.lam == 1.0 && rule.floor == 1e-9, "Default rule");
    // ln 100 = 4.605170185988091, ln 0.01 = -4.605170185988091, ln 1e-9 = -20.72326583694641
    require(near(criterion(0.01, 2, -1.5, 100, rule), -429.88599748288056), "100 ln 0.01 + 6 ln 100 + 3");
    require(near(criterion(0.01, 2, -1.5, 100, {.beam_size = 5, .kappa = 0.0, .lam = 0.0, .floor = 1e-9}), -460.5170185988091),
            "The misfit alone");
    require(near(criterion(0.01, 2, -1.5, 100, {.beam_size = 5, .kappa = 1.0, .lam = 0.0, .floor = 1e-9}), -451.3066782268329),
            "Bayesian information criterion");
    for (const double misfit : {0.0, 1e-12, 1e-9, -1.0}) {
        require(near(criterion(misfit, 0, 0.0, 10, rule), -207.2326583694641), "The floor limits the misfit");
    }
    require(near(criterion(0.5, 7, -2.0, 1, rule), 3.3068528194400546), "One observation: ln 1 = 0");
    for (const double misfit : {kInf, -kInf, kNan}) {
        require(criterion(misfit, 1, -1.0, 81, rule) == kInf, "A non-finite misfit has an infinite criterion");
    }
    require_throws<std::invalid_argument>([&] { (void)criterion(0.1, 1, -1.0, 0, rule); }, "Zero observations accepted");

    for (const SelectionRule bad : {
             SelectionRule{.beam_size = 0}, SelectionRule{.kappa = -1.0}, SelectionRule{.kappa = kNan},
             SelectionRule{.kappa = kInf}, SelectionRule{.lam = -0.5}, SelectionRule{.lam = kNan}, SelectionRule{.lam = kInf},
             SelectionRule{.floor = 0.0}, SelectionRule{.floor = -1.0}, SelectionRule{.floor = kNan}, SelectionRule{.floor = kInf}}) {
        require_throws<std::invalid_argument>([&] { bad.validate(); }, "Invalid rule accepted");
        require_throws<std::invalid_argument>([&] { (void)criterion(kInf, 1, -1.0, 81, bad); }, "Criterion of an invalid rule");
    }
    SelectionRule{.beam_size = 1, .kappa = 0.0, .lam = 0.0, .floor = 1e-300}.validate();

    std::vector<StructureHypothesis> hyps(3);
    hyps[0].log_prob = -0.5;
    hyps[1].log_prob = -1.0;
    hyps[2].log_prob = -4.0;
    const auto pick = [&](const std::vector<HypothesisFit>& fits, const SelectionRule& r) { return choose(hyps, fits, 100, r); };
    // The larger law fits slightly better, 100 ln(1e-3 / 9e-4) = 10.5, and pays 3 ln 100 = 13.8 for its constant.
    const std::vector<HypothesisFit> nested = {{9e-4, 2}, {1e-3, 1}, {1e-2, 1}};
    require(pick(nested, rule) == 1, "The smaller of two nested laws");
    require(pick(nested, {.beam_size = 5, .kappa = 0.0, .lam = 0.0, .floor = 1e-9}) == 0, "By misfit alone the larger one");
    require(pick(nested, {.beam_size = 1, .kappa = 3.0, .lam = 1.0, .floor = 1e-9}) == 0, "Only the first beam_size hypotheses count");
    // -2 lam log p: the first hypothesis is ahead by 1 in -2 log p and behind by 0.5 in 100 ln(misfit).
    const std::vector<HypothesisFit> close = {{std::exp(-4.995), 1}, {std::exp(-5.0), 1}, {1.0, 1}};
    require(pick(close, {.beam_size = 3, .kappa = 3.0, .lam = 1.0, .floor = 1e-9}) == 0, "The network as a prior");
    require(pick(close, {.beam_size = 3, .kappa = 3.0, .lam = 0.0, .floor = 1e-9}) == 1, "Without the prior");
    require(pick({{kInf, 0}, {kNan, 0}, {0.9, 1}}, rule) == 2, "The only law that can be evaluated");
    require(pick({{kInf, 0}, {kInf, 0}, {kNan, 0}}, rule) == 0, "The most probable one if none can be evaluated");
    hyps[1].log_prob = hyps[2].log_prob;
    require(pick({{0.5, 1}, {0.1, 1}, {0.1, 1}}, rule) == 1, "The earlier of two equal ones");

    require_throws<std::invalid_argument>([&] { (void)choose({}, {}, 100, rule); }, "Empty list accepted");
    require_throws<std::invalid_argument>([&] { (void)pick({{0.1, 1}}, rule); }, "Lists of different length accepted");
    require_throws<std::invalid_argument>([&] { (void)pick(nested, {.beam_size = 0}); }, "Invalid rule accepted by choose");
    require_throws<std::invalid_argument>([&] { (void)choose(hyps, nested, 0, rule); }, "Zero observations accepted by choose");
    std::cout << "[Implicate-RT C++23] Selection rule OK\n";
}

/// Results must not depend on the number of threads, on models for which threads are actually used.
void test_thread_invariance() {
    using cartesian::implicate::detail::RowThreadPool;
    CtsnConfig small = small_config();
    small.d_model = 128;
    small.enc_layers = 1;
    small.dec_layers = 1;
    CtsnConfig large = small; // the layer widths of the 35M configuration, at the default threshold
    large.d_model = 384;
    large.n_heads = 8;
    large.d_ff = 1536;
    for (const bool force : {true, false}) {
        auto rt = CartesiaNetRuntime::create_seeded(force ? small : large, 2027, 2, 8, 64);
        if (force) {
            rt.set_parallel_threshold(1);
        }
        rt.quantize_weights_int8(Fp32Weights::Keep);
        const Observation obs = curve_observation(rt);
        for (const bool int8 : {false, true}) {
            std::vector<float> reference;
            std::vector<uint32_t> tokens;
            for (const uint32_t threads : {1u, 16u, 4u, 3u}) {
                if (CARTESIAN_TEST_SANITIZED && !force && threads != 1 && threads != 16) {
                    continue; // the large model is slow under ThreadSanitizer
                }
                rt.set_num_threads(threads);
                const EncodedMemory mem = rt.encode(obs.points, obs.num_points, obs.raster, int8);
                std::vector<float> logits = cached_logits(rt, mem, kTaskPrefix, int8);
                const std::vector<float> direct = rt.decode_last_logits(kTaskPrefix, mem, int8);
                logits.insert(logits.end(), direct.begin(), direct.end());
                const auto decoded = rt.beam_decode(
                    obs.points, obs.num_points, GrammarTokenizer::kTaskDataReg, 2, force ? 16 : 4, int8, obs.raster);
                if (threads == 1) {
                    reference = logits;
                    tokens = decoded.token_ids;
                }
                require(logits == reference, "Logits depend on the number of threads");
                require(decoded.token_ids == tokens, "Decoded tokens depend on the number of threads");
            }
            if (force) { // several user threads share one runtime and hence the pool
                rt.set_num_threads(4);
                std::array<bool, 3> same{};
                std::vector<std::thread> users;
                for (bool& ok : same) {
                    users.emplace_back([&] {
                        ok = rt.beam_decode(obs.points, obs.num_points, GrammarTokenizer::kTaskDataReg, 2, 16, int8, obs.raster)
                                 .token_ids == tokens;
                    });
                }
                for (std::thread& u : users) {
                    u.join();
                }
                require(same == std::array<bool, 3>{true, true, true}, "Concurrent decodes differ from a single one");
            }
        }
    }
    require(RowThreadPool::instance().num_workers() == 15, "The thread tests did not use the thread pool");
    std::cout << "[Implicate-RT C++23] Thread invariance OK (FP32 and INT8, d_model=128 with 1/3/4/16 threads, d_model=384 with "
              << (CARTESIAN_TEST_SANITIZED ? "1/16" : "1/3/4/16") << " threads, bit-identical logits)\n";
}

/// INT8 mode must hold less memory than FP32 mode: by the runtime's own account and by the kernel's.
void test_int8_memory(const std::filesystem::path& dir) {
    CtsnConfig cfg = small_config();
    cfg.d_model = 384;
    cfg.n_heads = 8;
    cfg.d_ff = 1536;
    const std::string path = (dir / "memory.ctsn").string();
    bool measured = false;
    CartesiaNetRuntime::create_seeded(cfg, 1, 2, 8, 64).save_ctsn(path);
    for (const LoadMode mode : {LoadMode::Map, LoadMode::Copy}) {
        const auto before = process_memory_kb();
        auto rt = CartesiaNetRuntime::load_ctsn(path, mode);
        const size_t fp32 = rt.fp32_weight_bytes();
        require(rt.held_weight_bytes() == fp32, "FP32 mode must hold the FP32 weights");
        rt.quantize_weights_int8();
        require(!rt.has_fp32_weights() && !rt.is_memory_mapped(), "FP32 weights still held");
        require(rt.held_weight_bytes() == rt.int8_weight_bytes(), "INT8 mode holds more than the INT8 weights");
        require(rt.fp32_weight_bytes() == fp32, "fp32_weight_bytes must not depend on the state");
        require(static_cast<double>(fp32) / static_cast<double>(rt.int8_weight_bytes()) > 3.8, "INT8 weight size");

        const Observation obs = curve_observation(rt);
        const auto res = rt.greedy_decode(
            obs.points, obs.num_points, GrammarTokenizer::kTaskDataReg, 4, true, true, obs.raster);
        require(res.valid_ast, "INT8 decode without FP32 weights produced an invalid AST");
        require_throws<std::logic_error>(
            [&] { (void)rt.greedy_decode(obs.points, obs.num_points, GrammarTokenizer::kTaskDataReg, 4, true, false, obs.raster); },
            "FP32 decode accepted after the FP32 weights were released");
        require_throws<std::logic_error>([&] { rt.save_ctsn(path); }, "save_ctsn accepted without FP32 weights");

        const auto after = process_memory_kb();
        if (!CARTESIAN_TEST_SANITIZED && !before.empty() && !after.empty()) {
            const double grown = (static_cast<double>(after.at("VmRSS")) - static_cast<double>(before.at("VmRSS"))) * 1024.0;
            require(grown < 0.5 * static_cast<double>(fp32),
                    "Resident memory grew by " + std::to_string(grown) + " bytes for " + std::to_string(fp32) + " bytes of FP32 weights");
            measured = true;
        }
    }
    std::filesystem::remove(path);
    std::cout << "[Implicate-RT C++23] INT8 memory OK (FP32 weights released, resident growth "
              << (measured ? "below half of FP32" : "not measured in this build or on this system") << ")\n";
}

int run_suite() {
    const std::filesystem::path dir =
        std::filesystem::temp_directory_path() / ("cartesian_implicate_rt_" + std::to_string(std::random_device{}()));
    std::filesystem::create_directory(dir);
    test_grammar();
    test_int8_memory(dir); // first, while the heap has no free blocks that would hide growth
    test_pytorch_reference();
    test_input_contract();
    test_loader(dir);
    test_decoding(dir, 0);
    test_decoding(dir, 64);
    test_structure_beam();
    test_selection();
    test_thread_pool();
    test_thread_invariance();
    std::filesystem::remove_all(dir);
    return 0;
}

// ----------------------------------------------------------------------------
// Command-line modes
// ----------------------------------------------------------------------------

struct Options {
    std::map<std::string, std::string> values;

    [[nodiscard]] bool has(const std::string& key) const { return values.contains(key); }
    [[nodiscard]] uint32_t number(const std::string& key, uint32_t fallback) const {
        const auto it = values.find(key);
        return it == values.end() ? fallback : static_cast<uint32_t>(std::max(1, std::atoi(it->second.c_str())));
    }
};

Options parse_options(int argc, char** argv, int first) {
    Options opts;
    for (int i = first; i < argc; ++i) {
        const std::string key = argv[i];
        if (key == "--int8" || key == "--uncached" || key == "--copy") {
            opts.values[key] = "1";
        } else if ((key == "--threads" || key == "--tokens" || key == "--repeats" || key == "--beam" ||
                    key == "--max-new" || key == "--seed") && i + 1 < argc) {
            opts.values[key] = argv[++i];
        } else {
            throw std::invalid_argument("Unknown or incomplete option: " + key);
        }
    }
    return opts;
}

struct Prompt {
    Observation obs;
    std::vector<uint32_t> tokens;
};

/// Prompt file: "CTSNPRM1", u32 count, then per prompt: u32 num_points, u32 dims, f32[num_points * dims],
/// u32 raster_values, f32[raster_values], u32 num_tokens, u32[num_tokens]. Little-endian.
std::vector<Prompt> read_prompts(const std::string& path, uint32_t dims) {
    std::ifstream in(path, std::ios::binary);
    const auto read = [&](void* dst, size_t bytes) {
        if (!in.read(static_cast<char*>(dst), static_cast<std::streamsize>(bytes))) {
            throw std::runtime_error("Truncated or unreadable prompt file: " + path);
        }
    };
    const auto u32 = [&] {
        uint32_t v = 0;
        read(&v, 4);
        return v;
    };
    char magic[8];
    read(magic, 8);
    if (std::memcmp(magic, "CTSNPRM1", 8) != 0) {
        throw std::runtime_error("Not a prompt file: " + path);
    }
    std::vector<Prompt> prompts(u32());
    for (Prompt& p : prompts) {
        p.obs.num_points = u32();
        if (u32() != dims) {
            throw std::runtime_error("Prompt and model differ in the number of coordinates");
        }
        p.obs.points.resize(p.obs.num_points * dims);
        read(p.obs.points.data(), 4 * p.obs.points.size());
        p.obs.raster.resize(u32());
        read(p.obs.raster.data(), 4 * p.obs.raster.size());
        p.tokens.resize(u32());
        read(p.tokens.data(), 4 * p.tokens.size());
    }
    return prompts;
}

int eval_logits(CartesiaNetRuntime& rt, const std::string& prompts_path, const std::string& out_path, const Options& opts) {
    const bool int8 = opts.has("--int8");
    if (int8) {
        rt.quantize_weights_int8();
    }
    std::ofstream out(out_path, std::ios::binary);
    for (const Prompt& p : read_prompts(prompts_path, rt.num_numeric_dims())) {
        const EncodedMemory mem = rt.encode(p.obs.points, p.obs.num_points, p.obs.raster, int8);
        DecoderKVCache cache = rt.init_kv_cache(mem, int8);
        std::vector<uint32_t> prefix;
        for (size_t pos = 0; pos < p.tokens.size(); ++pos) {
            prefix.push_back(p.tokens[pos]);
            const std::vector<float> logits = opts.has("--uncached") ? rt.decode_last_logits(prefix, mem, int8)
                : int8 ? rt.decode_step_cached_int8(prefix.back(), pos, cache)
                       : rt.decode_step_cached(prefix.back(), pos, cache);
            out.write(reinterpret_cast<const char*>(logits.data()), static_cast<std::streamsize>(4 * logits.size()));
        }
    }
    out.close();
    require(!out.fail(), "I/O error while writing " + out_path);
    return 0;
}

int eval_decode(CartesiaNetRuntime& rt, const std::string& prompts_path, const Options& opts) {
    const bool int8 = opts.has("--int8");
    if (int8) {
        rt.quantize_weights_int8();
    }
    const uint32_t max_new = opts.number("--max-new", rt.config().max_seq_len);
    for (const Prompt& p : read_prompts(prompts_path, rt.num_numeric_dims())) {
        require(p.tokens.size() >= 2, "A prompt needs <BOS> and a task token");
        const auto& [pts, n, raster] = p.obs;
        const std::vector<uint32_t> tokens = opts.has("--beam")
            ? rt.beam_decode(pts, n, p.tokens[1], opts.number("--beam", 3), max_new, int8, raster).token_ids
            : rt.greedy_decode(pts, n, p.tokens[1], max_new, true, int8, raster).token_ids;
        for (size_t i = 0; i < tokens.size(); ++i) {
            std::cout << (i > 0 ? " " : "") << tokens[i];
        }
        std::cout << "\n";
    }
    return 0;
}

int eval_structures(CartesiaNetRuntime& rt, const std::string& prompts_path, const Options& opts) {
    const bool int8 = opts.has("--int8");
    if (int8) {
        rt.quantize_weights_int8();
    }
    const uint32_t max_new = opts.number("--max-new", std::numeric_limits<uint32_t>::max());
    const uint32_t beam = opts.number("--beam", SelectionRule{}.beam_size);
    std::cout.precision(std::numeric_limits<double>::max_digits10);
    size_t index = 0;
    for (const Prompt& p : read_prompts(prompts_path, rt.num_numeric_dims())) {
        require(p.tokens.size() >= 2, "A prompt needs <BOS> and a task token");
        for (const auto& h : rt.structure_beam(p.obs.points, p.obs.num_points, p.tokens[1], beam, max_new, int8, p.obs.raster)) {
            std::cout << index << ' ' << h.log_prob;
            for (const uint32_t id : h.token_ids) {
                std::cout << ' ' << id;
            }
            std::cout << "\n";
        }
        ++index;
    }
    return 0;
}

/// Each case is one line: beam_size kappa lam floor n, then misfit, number of constants and log-probability of
/// every hypothesis. `nan` and `inf` are read as in C.
int eval_choose(const std::string& path) {
    std::ifstream in(path);
    require(in.good(), "Unreadable file: " + path);
    std::cout.precision(std::numeric_limits<double>::max_digits10);
    for (std::string line; std::getline(in, line);) {
        std::istringstream words(line);
        std::vector<double> v;
        for (std::string word; words >> word;) {
            v.push_back(std::strtod(word.c_str(), nullptr));
        }
        require(v.size() >= 8 && (v.size() - 5) % 3 == 0, "A case needs a rule, n and at least one hypothesis");
        const SelectionRule rule{.beam_size = static_cast<uint32_t>(v[0]), .kappa = v[1], .lam = v[2], .floor = v[3]};
        const size_t n = static_cast<size_t>(v[4]);
        std::vector<StructureHypothesis> hyps((v.size() - 5) / 3);
        std::vector<HypothesisFit> fits(hyps.size());
        for (size_t i = 0; i < hyps.size(); ++i) {
            fits[i] = {.misfit = v[5 + 3 * i], .num_constants = static_cast<uint32_t>(v[6 + 3 * i])};
            hyps[i].log_prob = v[7 + 3 * i];
        }
        std::cout << choose(hyps, fits, n, rule);
        for (size_t i = 0; i < hyps.size(); ++i) {
            std::cout << ' ' << criterion(fits[i].misfit, fits[i].num_constants, hyps[i].log_prob, n, rule);
        }
        std::cout << "\n";
    }
    return 0;
}

int report_memory(const std::string& path, const Options& opts) {
    const auto baseline = process_memory_kb();
    require(!baseline.empty(), "--memory needs /proc/self/status");
    std::vector<std::pair<std::string, std::map<std::string, size_t>>> stages = {{"start", baseline}};
    CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn(path, opts.has("--copy") ? LoadMode::Copy : LoadMode::Map);
    stages.emplace_back("loaded", process_memory_kb());
    const bool int8 = opts.has("--int8");
    if (int8) {
        rt.quantize_weights_int8();
        stages.emplace_back("quantized", process_memory_kb());
    }
    {
        const Observation obs = curve_observation(rt);
        (void)rt.greedy_decode(obs.points, obs.num_points, GrammarTokenizer::kTaskDataReg, 24, true, int8, obs.raster);
    }
    stages.emplace_back("decoded", process_memory_kb());

    std::cout << "{\"precision\": \"" << (int8 ? "int8" : "fp32") << "\", \"load_mode\": \""
              << (opts.has("--copy") ? "copy" : "map") << "\", \"fp32_weight_bytes_computed\": " << rt.fp32_weight_bytes()
              << ", \"held_weight_bytes_computed\": " << rt.held_weight_bytes() << ", \"process_kb\": {";
    for (size_t i = 0; i < stages.size(); ++i) {
        std::cout << (i > 0 ? ", " : "") << "\"" << stages[i].first << "\": {";
        const char* sep = "";
        for (const auto& [key, kb] : stages[i].second) {
            std::cout << sep << "\"" << key << "\": " << kb;
            sep = ", ";
        }
        std::cout << "}";
    }
    std::cout << "}}\n";
    return 0;
}

double median(std::vector<double> v) {
    std::sort(v.begin(), v.end());
    const size_t n = v.size();
    return (n % 2 == 1) ? v[n / 2] : 0.5 * (v[n / 2 - 1] + v[n / 2]);
}

/// Full factorial benchmark. Every configuration computes the logits for the same forced token sequence on
/// the same observation, so all of them do the same task. The configurations run in the same process,
/// interleaved in a different order in every repetition, and are summarised by medians.
int bench_factors(const std::string& path, const Options& opts) {
    CartesiaNetRuntime fp32 = CartesiaNetRuntime::load_ctsn(path);
    CartesiaNetRuntime int8 = fp32;
    int8.quantize_weights_int8();
    const Observation obs = curve_observation(fp32);
    const uint32_t threads = std::max(2u, opts.number("--threads", 4));
    const uint32_t repeats = opts.number("--repeats", 5);
    const uint32_t generated = std::min(opts.number("--tokens", 24), fp32.config().max_seq_len - 1);
    // Position 0 is <BOS>, position 1 the task. Generating token g needs the logits at position g.
    std::vector<uint32_t> forced(generated + 1, GrammarTokenizer::kLeafBegin);
    forced[0] = GrammarTokenizer::kBosId;
    if (generated >= 1) {
        forced[1] = GrammarTokenizer::kTaskDataReg;
    }

    struct Config {
        bool cache;
        bool int8;
        uint32_t threads;
        std::vector<double> encode_ms;
        std::vector<double> decode_ms;
        std::vector<double> total_ms;
        std::vector<float> logits;
    };
    std::vector<Config> configs;
    for (const bool cache : {false, true}) {
        for (const bool q : {false, true}) {
            for (const uint32_t t : {1u, threads}) {
                configs.push_back({cache, q, t, {}, {}, {}, {}});
            }
        }
    }
    using Clock = std::chrono::steady_clock;
    const auto ms = [](Clock::time_point a, Clock::time_point b) {
        return std::chrono::duration<double, std::milli>(b - a).count();
    };
    std::vector<size_t> order(configs.size());
    for (size_t i = 0; i < order.size(); ++i) {
        order[i] = i;
    }
    std::mt19937 rng(2026);
    for (uint32_t rep = 0; rep <= repeats; ++rep) { // repetition 0 warms up and is discarded
        std::shuffle(order.begin(), order.end(), rng);
        for (const size_t ci : order) {
            Config& c = configs[ci];
            CartesiaNetRuntime& rt = c.int8 ? int8 : fp32;
            rt.set_num_threads(c.threads);
            const auto t0 = Clock::now();
            const EncodedMemory mem = rt.encode(obs.points, obs.num_points, obs.raster, c.int8);
            const auto t1 = Clock::now();
            std::vector<float> logits;
            if (c.cache) {
                DecoderKVCache cache = rt.init_kv_cache(mem, c.int8);
                for (size_t pos = 0; pos < forced.size(); ++pos) {
                    logits = c.int8 ? rt.decode_step_cached_int8(forced[pos], pos, cache, pos > 0)
                                    : rt.decode_step_cached(forced[pos], pos, cache, pos > 0);
                }
            } else {
                std::vector<uint32_t> prefix = {forced[0]};
                for (size_t pos = 1; pos < forced.size(); ++pos) {
                    prefix.push_back(forced[pos]);
                    logits = rt.decode_last_logits(prefix, mem, c.int8);
                }
            }
            const auto t2 = Clock::now();
            if (rep > 0) {
                c.encode_ms.push_back(ms(t0, t1));
                c.decode_ms.push_back(ms(t1, t2));
                c.total_ms.push_back(ms(t0, t2));
            }
            c.logits = std::move(logits);
        }
    }
    const auto find = [&](bool cache, bool q, uint32_t t) -> const Config& {
        return *std::find_if(configs.begin(), configs.end(), [&](const Config& c) {
            return c.cache == cache && c.int8 == q && c.threads == t;
        });
    };
    const Config& base = find(false, false, 1);
    const Config& cached = find(true, false, 1);
    const Config& quantized = find(true, true, 1);
    const Config& threaded = find(true, true, threads);
    require(quantized.logits == threaded.logits && cached.logits == find(true, false, threads).logits,
            "Logits depend on the number of threads");
    require(max_abs_diff(base.logits, cached.logits) < 1e-3f, "Cached and uncached logits differ");

    std::cout << "{\n  \"benchmark\": \"implicate_rt_factors\",\n  \"model\": \"" << std::filesystem::path(path).filename().string()
              << "\",\n  \"d_model\": " << fp32.config().d_model << ",\n  \"enc_layers\": " << fp32.config().enc_layers
              << ",\n  \"dec_layers\": " << fp32.config().dec_layers << ",\n  \"point_tokens\": " << obs.num_points
              << ",\n  \"visual_tokens\": " << fp32.num_visual_tokens() << ",\n  \"generated_tokens\": " << generated
              << ",\n  \"repeats\": " << repeats << ",\n  \"hardware_threads\": " << std::thread::hardware_concurrency()
              << ",\n  \"statistic\": \"median\",\n  \"configurations\": [\n";
    for (size_t i = 0; i < configs.size(); ++i) {
        const Config& c = configs[i];
        std::cout << "    {\"kv_cache\": " << (c.cache ? "true" : "false") << ", \"precision\": \"" << (c.int8 ? "int8" : "fp32")
                  << "\", \"threads\": " << c.threads << ", \"encode_ms\": " << median(c.encode_ms)
                  << ", \"decode_ms\": " << median(c.decode_ms) << ", \"total_ms\": " << median(c.total_ms) << "}"
                  << (i + 1 < configs.size() ? "," : "") << "\n";
    }
    const auto factor = [](const Config& a, const Config& b) { return median(a.total_ms) / median(b.total_ms); };
    std::cout << "  ],\n  \"factors_of_total_ms\": {\n"
              << "    \"kv_cache (fp32, 1 thread)\": " << factor(base, cached) << ",\n"
              << "    \"int8 (kv cache, 1 thread)\": " << factor(cached, quantized) << ",\n"
              << "    \"threads (kv cache, int8)\": " << factor(quantized, threaded) << ",\n"
              << "    \"all three\": " << factor(base, threaded) << "\n  },\n"
              << "  \"int8_vs_fp32_max_abs_logit_diff\": " << max_abs_diff(cached.logits, quantized.logits) << "\n}\n";
    return 0;
}

int run_model_mode(const std::string& mode, const std::string& path, const Options& opts) {
    constexpr uint32_t kTask = GrammarTokenizer::kTaskDataReg;
    constexpr uint32_t kMaxNew = 24;
    CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn(path);
    const uint32_t threads = opts.number("--threads", 1);
    rt.set_num_threads(threads);
    const Observation obs = curve_observation(rt);
    const auto& [pts, n_pts, raster] = obs;
    const auto greedy = [&](bool cache, bool int8) { return rt.greedy_decode(pts, n_pts, kTask, kMaxNew, cache, int8, raster); };
    const auto beam = [&](uint32_t size, bool int8) { return rt.beam_decode(pts, n_pts, kTask, size, kMaxNew, int8, raster); };
    const auto first_logits = [&](bool int8) {
        return cached_logits(rt, rt.encode(pts, n_pts, raster, int8), kTaskPrefix, int8);
    };
    const std::string common = " path=" + path + " d_model=" + std::to_string(rt.config().d_model) +
                               " enc=" + std::to_string(rt.config().enc_layers) + " dec=" + std::to_string(rt.config().dec_layers) +
                               " tensors=" + std::to_string(rt.num_tensors()) + " points=" + std::to_string(n_pts) +
                               " visual_tokens=" + std::to_string(rt.num_visual_tokens());

    if (mode == "--load") {
        const auto res = greedy(true, false);
        std::cout << "[Implicate-RT C++23] Loaded external .ctsn (" << path << "): d_model=" << rt.config().d_model
                  << " enc=" << rt.config().enc_layers << " dec=" << rt.config().dec_layers << " tensors=" << rt.num_tensors()
                  << " points=" << n_pts << " visual_tokens=" << rt.num_visual_tokens() << " valid_ast=" << res.valid_ast
                  << " elapsed_ms=" << res.elapsed_ms << " seq=" << res.formatted << "\n";
        require(res.valid_ast, "External .ctsn greedy decode failed AST validity check");
        return 0;
    }

    if (mode == "--bench-kv") {
        const auto res_uncached = greedy(false, false);
        const auto res_cached = greedy(true, false);
        const EncodedMemory mem = rt.encode(pts, n_pts, raster);
        DecoderKVCache cache = rt.init_kv_cache(mem);
        float max_logit_diff = 0.0f;
        std::vector<uint32_t> prefix;
        for (size_t pos = 0; pos < std::min<size_t>(res_cached.token_ids.size(), 12); ++pos) {
            prefix.push_back(res_cached.token_ids[pos]);
            const auto logits = rt.decode_step_cached(prefix.back(), pos, cache, /*compute_logits=*/true);
            max_logit_diff = std::max(max_logit_diff, max_abs_diff(logits, rt.decode_last_logits(prefix, mem)));
        }
        const bool same = res_cached.token_ids == res_uncached.token_ids;
        std::cout << "[Implicate-RT KV-Bench]" << common << " decoded_tokens=" << res_cached.token_ids.size()
                  << " uncached_ms=" << res_uncached.elapsed_ms << " cached_ms=" << res_cached.elapsed_ms
                  << " uncached_ms_per_tok=" << res_uncached.ms_per_token << " cached_ms_per_tok=" << res_cached.ms_per_token
                  << " speedup=" << res_uncached.elapsed_ms / std::max(res_cached.elapsed_ms, 1e-6)
                  << " max_abs_logit_diff=" << max_logit_diff << " tokens_identical=" << same
                  << " valid_ast=" << res_cached.valid_ast << " seq=" << res_cached.formatted << "\n";
        require(res_cached.valid_ast, "KV-cached decode produced invalid AST");
        require(same, "KV-cached token sequence differed from uncached reference");
        require(max_logit_diff < 1e-4f, "KV-cached max_abs_logit_diff exceeded 1e-4");
        return 0;
    }

    // The remaining modes compare FP32 with INT8, or need only INT8.
    rt.quantize_weights_int8(mode == "--bench-mt" ? Fp32Weights::Release : Fp32Weights::Keep);

    if (mode == "--bench-int8") {
        const double fp32_mb = static_cast<double>(rt.fp32_weight_bytes()) / (1024.0 * 1024.0);
        const double int8_mb = static_cast<double>(rt.int8_weight_bytes()) / (1024.0 * 1024.0);
        const auto res_uncached = greedy(false, false);
        const auto res_fp32 = greedy(true, false);
        const auto res_int8 = greedy(true, true);
        const auto l_fp32 = first_logits(false);
        const auto l_int8 = first_logits(true);
        const double cos_sim = cosine_similarity(l_fp32, l_int8);
        // fp32_mb and int8_mb are weight sizes computed from the shapes; see --memory for resident memory.
        std::cout << "[Implicate-RT INT8-Bench]" << common << " fp32_mb=" << fp32_mb << " int8_mb=" << int8_mb
                  << " compression=" << fp32_mb / int8_mb << " uncached_ms=" << res_uncached.elapsed_ms
                  << " fp32_cached_ms=" << res_fp32.elapsed_ms << " int8_cached_ms=" << res_int8.elapsed_ms
                  << " fp32_ms_per_tok=" << res_fp32.ms_per_token << " int8_ms_per_tok=" << res_int8.ms_per_token
                  << " speedup_vs_uncached=" << res_uncached.elapsed_ms / std::max(res_int8.elapsed_ms, 1e-6)
                  << " speedup_vs_fp32=" << res_fp32.elapsed_ms / std::max(res_int8.elapsed_ms, 1e-6)
                  << " logit_cos_sim=" << cos_sim << " logit_max_diff=" << max_abs_diff(l_fp32, l_int8)
                  << " tokens_match_fp32=" << (res_int8.token_ids == res_fp32.token_ids)
                  << " decoded_tokens=" << res_int8.token_ids.size() << " valid_ast=" << res_int8.valid_ast
                  << " seq=" << res_int8.formatted << "\n";
        require(res_int8.valid_ast, "INT8 KV-cached decode produced invalid AST");
        require(cos_sim > 0.99, "INT8 logit cosine similarity below 0.99");
        return 0;
    }

    if (mode == "--bench-beam") {
        const auto greedy_fp32 = greedy(true, false);
        const auto beam1_fp32 = beam(1, false);
        const auto beam3_fp32 = beam(3, false);
        const auto beam3_int8 = beam(3, true);
        const bool b1_eq_greedy = beam1_fp32.token_ids == greedy_fp32.token_ids;
        std::cout << "[Implicate-RT Beam-Bench]" << common << " b1_eq_greedy=" << b1_eq_greedy
                  << " b3_fp32_ms=" << beam3_fp32.elapsed_ms << " b3_fp32_ms_per_tok=" << beam3_fp32.ms_per_token
                  << " b3_fp32_logp=" << beam3_fp32.log_prob << " b3_fp32_tokens=" << beam3_fp32.token_ids.size()
                  << " b3_fp32_valid=" << beam3_fp32.valid_ast << " b3_int8_ms=" << beam3_int8.elapsed_ms
                  << " b3_int8_ms_per_tok=" << beam3_int8.ms_per_token << " b3_int8_logp=" << beam3_int8.log_prob
                  << " b3_int8_tokens=" << beam3_int8.token_ids.size() << " b3_int8_valid=" << beam3_int8.valid_ast
                  << " b3_fp32_seq=" << beam3_fp32.formatted << "\n";
        require(b1_eq_greedy, "beam_decode(B=1) did not match greedy_decode");
        require(beam3_fp32.valid_ast && beam3_int8.valid_ast, "beam_decode(B=3) produced invalid AST");
        return 0;
    }

    // --bench-mt
    const uint32_t mt_threads = (threads > 1) ? threads : 4u;
    rt.set_num_threads(1);
    const auto g_t1 = greedy(true, true);
    const auto b_t1 = beam(3, true);
    const auto l1 = first_logits(true);
    rt.set_num_threads(mt_threads);
    const auto g_tn = greedy(true, true);
    const auto b_tn = beam(3, true);
    const auto ln = first_logits(true);
    const float max_diff = max_abs_diff(l1, ln);
    const bool g_same = g_t1.token_ids == g_tn.token_ids;
    const bool b_same = b_t1.token_ids == b_tn.token_ids;
    const auto tok_s = [](const auto& r) { return 1000.0 / std::max(r.ms_per_token, 1e-6); };
    std::cout << "[Implicate-RT MT-INT8-Bench]" << common << " threads=" << mt_threads
              << " greedy_t1_ms=" << g_t1.elapsed_ms << " greedy_tn_ms=" << g_tn.elapsed_ms
              << " greedy_t1_tok_s=" << tok_s(g_t1) << " greedy_tn_tok_s=" << tok_s(g_tn)
              << " greedy_speedup=" << g_t1.elapsed_ms / std::max(g_tn.elapsed_ms, 1e-6)
              << " beam3_t1_ms=" << b_t1.elapsed_ms << " beam3_tn_ms=" << b_tn.elapsed_ms
              << " beam3_t1_tok_s=" << tok_s(b_t1) << " beam3_tn_tok_s=" << tok_s(b_tn)
              << " beam3_speedup=" << b_t1.elapsed_ms / std::max(b_tn.elapsed_ms, 1e-6)
              << " max_abs_logit_diff=" << max_diff << " tokens_identical=" << (g_same && b_same)
              << " valid_ast=" << (g_tn.valid_ast && b_tn.valid_ast) << "\n";
    require(max_diff == 0.0f, "Multi-threaded INT8 logits differed from single-threaded");
    require(g_same && b_same, "Multi-threaded INT8 token sequence differed from single-threaded");
    require(g_tn.valid_ast && b_tn.valid_ast, "Multi-threaded INT8 produced invalid AST");
    return 0;
}

int run_command(int argc, char** argv) {
    const std::string mode = argv[1];
    const bool model_mode = mode == "--load" || mode == "--bench-kv" || mode == "--bench-int8" ||
                            mode == "--bench-beam" || mode == "--bench-mt";
    if (argc >= 3 && model_mode) {
        return run_model_mode(mode, argv[2], parse_options(argc, argv, 3));
    }
    if (argc >= 3 && mode == "--bench-factors") {
        return bench_factors(argv[2], parse_options(argc, argv, 3));
    }
    if (argc >= 3 && mode == "--memory") {
        return report_memory(argv[2], parse_options(argc, argv, 3));
    }
    if (argc >= 5 && mode == "--eval-logits") {
        const Options opts = parse_options(argc, argv, 5);
        CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn(argv[2]);
        rt.set_num_threads(opts.number("--threads", 1));
        return eval_logits(rt, argv[3], argv[4], opts);
    }
    if (argc >= 4 && (mode == "--eval-decode" || mode == "--eval-structures")) {
        const Options opts = parse_options(argc, argv, 4);
        CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn(argv[2]);
        rt.set_num_threads(opts.number("--threads", 1));
        return mode == "--eval-decode" ? eval_decode(rt, argv[3], opts) : eval_structures(rt, argv[3], opts);
    }
    if (argc == 3 && mode == "--eval-choose") {
        return eval_choose(argv[2]);
    }
    if (argc >= 3 && mode == "--fuzz-loader") {
        const auto counts = fuzz_loader(std::strtoull(argv[2], nullptr, 10), parse_options(argc, argv, 3).number("--seed", 1));
        std::cout << "[Implicate-RT C++23] Loader fuzzing OK (" << counts.rejected << " rejected, " << counts.loaded << " loaded)\n";
        return 0;
    }
    throw std::invalid_argument("Unknown mode or missing argument: " + mode);
}

} // namespace

int main(int argc, char** argv) {
    try {
        return argc == 1 ? run_suite() : run_command(argc, argv);
    } catch (const std::exception& e) {
        std::cerr << "[Implicate-RT ERROR] " << e.what() << "\n";
        return 1;
    }
}
