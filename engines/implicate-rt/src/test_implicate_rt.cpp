#include "cartesian/implicate_rt.hpp"

#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <random>
#include <string>
#include <vector>

namespace {
void require(bool condition, const char* message) {
    if (!condition) {
        std::cerr << "[Implicate-RT TEST FAILED] " << message << "\n";
        std::exit(1);
    }
}
} // namespace

int main(int argc, char** argv) {
    using namespace cartesian::implicate;

    // Optional cross-language .ctsn verification mode:
    //   ./test_implicate_rt --load <path.ctsn>
    //   ./test_implicate_rt --bench-kv <path.ctsn>
    if (argc == 3 && (std::string(argv[1]) == "--load" || std::string(argv[1]) == "--bench-kv")) {
        const bool bench_kv = (std::string(argv[1]) == "--bench-kv");
        const std::string path = argv[2];
        const auto rt = CartesiaNetRuntime::load_ctsn(path);
        const size_t n_pts = 16;
        const uint32_t dims = rt.num_numeric_dims();
        std::vector<float> pts(n_pts * dims, 0.0f);
        for (size_t i = 0; i < n_pts; ++i) {
            const float x = -2.0f + 4.0f * static_cast<float>(i) / static_cast<float>(n_pts - 1);
            pts[i * dims + 0] = x;
            if (dims > 1) {
                pts[i * dims + 1] = std::sin(x) + 0.5f * x * x;
            }
        }

        if (!bench_kv) {
            const auto res = rt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/true);
            std::cout << "[Implicate-RT C++23] Loaded external .ctsn (" << path
                      << "): d_model=" << rt.config().d_model
                      << " enc=" << rt.config().enc_layers
                      << " dec=" << rt.config().dec_layers
                      << " tensors=" << rt.num_tensors()
                      << " valid_ast=" << res.valid_ast
                      << " elapsed_ms=" << res.elapsed_ms
                      << " seq=" << res.formatted << "\n";
            require(res.valid_ast, "External .ctsn greedy decode failed AST validity check");
            return 0;
        }

        const auto res_uncached =
            rt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/false);
        const auto res_cached =
            rt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/true);

        // Step-by-step logit equivalence check along the decoded token prefix
        const auto mem = rt.encode_points(pts, n_pts);
        DecoderKVCache cache = rt.init_kv_cache(mem, n_pts);
        float max_logit_diff = 0.0f;
        std::vector<uint32_t> prefix;
        const size_t check_len = std::min<size_t>(res_cached.token_ids.size(), 12);
        for (size_t pos = 0; pos < check_len; ++pos) {
            const uint32_t tid = res_cached.token_ids[pos];
            prefix.push_back(tid);
            const auto logits_cached = rt.decode_step_cached(tid, pos, cache, /*compute_logits=*/true);
            const auto logits_ref = rt.decode_last_logits(prefix, mem, n_pts);
            for (size_t v = 0; v < logits_ref.size(); ++v) {
                max_logit_diff = std::max(max_logit_diff, std::abs(logits_cached[v] - logits_ref[v]));
            }
        }

        const bool tokens_identical = (res_cached.token_ids == res_uncached.token_ids);
        const double speedup = res_uncached.elapsed_ms / std::max(res_cached.elapsed_ms, 1e-6);
        std::cout << "[Implicate-RT KV-Bench] path=" << path
                  << " d_model=" << rt.config().d_model
                  << " enc=" << rt.config().enc_layers
                  << " dec=" << rt.config().dec_layers
                  << " tensors=" << rt.num_tensors()
                  << " decoded_tokens=" << res_cached.token_ids.size()
                  << " uncached_ms=" << res_uncached.elapsed_ms
                  << " cached_ms=" << res_cached.elapsed_ms
                  << " uncached_ms_per_tok=" << res_uncached.ms_per_token
                  << " cached_ms_per_tok=" << res_cached.ms_per_token
                  << " speedup=" << speedup
                  << " max_abs_logit_diff=" << max_logit_diff
                  << " tokens_identical=" << tokens_identical
                  << " valid_ast=" << res_cached.valid_ast
                  << " seq=" << res_cached.formatted << "\n";

        require(res_cached.valid_ast, "KV-cached decode produced invalid AST");
        require(tokens_identical, "KV-cached token sequence differed from uncached reference");
        require(max_logit_diff < 1e-4f, "KV-cached max_abs_logit_diff exceeded 1e-4");
        return 0;
    }

    // 1. Verify exact 292-token vocabulary alignment with research-ai/cartesian_ai/tokenizer.py
    {
        GrammarTokenizer tok;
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

        // Valid prefix AST: <BOS> <TASK:DATA_REG> OP:+ OP:* VAR:x VAR:x OP:sin F:+ MH:25 ML:00 E:+0 <EOS>
        const std::vector<uint32_t> valid_seq = {1, 4, 11, 13, 28, 28, 19, 77, 104, 179, 285, 2};
        require(GrammarTokenizer::verify_sequence(valid_seq), "Valid prefix AST rejected");

        // Invalid prefix AST: truncated binary op missing 2nd operand
        const std::vector<uint32_t> invalid_seq = {1, 4, 11, 28, 2};
        require(!GrammarTokenizer::verify_sequence(invalid_seq), "Invalid truncated AST accepted");
    }

    // 2. Verify .ctsn v1 binary serialization round-trip & bit-exact forward pass parity
    const CtsnConfig cfg{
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
    const auto rt_orig = CartesiaNetRuntime::create_seeded(cfg, 2026, 2, 8);

    const std::filesystem::path tmp_path =
        std::filesystem::temp_directory_path() / "cartesian_test_implicate_v1.ctsn";
    rt_orig.save_ctsn(tmp_path.string());
    const auto rt_loaded = CartesiaNetRuntime::load_ctsn(tmp_path.string());
    std::filesystem::remove(tmp_path);

    require(rt_loaded.config().version == 1, "Loaded .ctsn version mismatch");
    require(rt_loaded.config().vocab_size == cfg.vocab_size, "Loaded vocab_size mismatch");
    require(rt_loaded.config().d_model == cfg.d_model, "Loaded d_model mismatch");
    require(rt_loaded.config().n_heads == cfg.n_heads, "Loaded n_heads mismatch");
    require(rt_loaded.config().enc_layers == cfg.enc_layers, "Loaded enc_layers mismatch");
    require(rt_loaded.config().dec_layers == cfg.dec_layers, "Loaded dec_layers mismatch");
    require(rt_loaded.num_tensors() == rt_orig.num_tensors(), "Loaded tensor count mismatch");

    // Generate sample 2D curve observation points y = sin(x) + 0.25*x^2
    const size_t n_pts = 32;
    std::vector<float> pts(n_pts * 2);
    for (size_t i = 0; i < n_pts; ++i) {
        const float x = -3.0f + 6.0f * static_cast<float>(i) / static_cast<float>(n_pts - 1);
        pts[2 * i + 0] = x;
        pts[2 * i + 1] = std::sin(x) + 0.25f * x * x;
    }

    const auto mem_orig = rt_orig.encode_points(pts, n_pts);
    const auto mem_loaded = rt_loaded.encode_points(pts, n_pts);
    const std::vector<uint32_t> prefix = {GrammarTokenizer::kBosId, GrammarTokenizer::kTaskDataReg};
    const auto logits_orig = rt_orig.decode_last_logits(prefix, mem_orig, n_pts);
    const auto logits_loaded = rt_loaded.decode_last_logits(prefix, mem_loaded, n_pts);

    float max_logit_diff = 0.0f;
    for (size_t i = 0; i < logits_orig.size(); ++i) {
        require(std::isfinite(logits_loaded[i]), "Non-finite logit in forward pass");
        max_logit_diff = std::max(max_logit_diff, std::abs(logits_orig[i] - logits_loaded[i]));
    }
    require(max_logit_diff == 0.0f, ".ctsn round-trip logits differed from original");

    // 3. Verify exact KV-Cache vs Uncached equivalence across full greedy decoding
    {
        const auto res_uncached =
            rt_loaded.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/false);
        const auto res_cached =
            rt_loaded.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/true);
        require(res_cached.token_ids == res_uncached.token_ids, "KV-cached tokens != uncached tokens");

        DecoderKVCache cache = rt_loaded.init_kv_cache(mem_loaded, n_pts);
        float kv_max_diff = 0.0f;
        std::vector<uint32_t> run_prefix;
        for (size_t pos = 0; pos < res_cached.token_ids.size(); ++pos) {
            const uint32_t tid = res_cached.token_ids[pos];
            run_prefix.push_back(tid);
            const auto lc = rt_loaded.decode_step_cached(tid, pos, cache, /*compute_logits=*/true);
            const auto lu = rt_loaded.decode_last_logits(run_prefix, mem_loaded, n_pts);
            for (size_t v = 0; v < lu.size(); ++v) {
                kv_max_diff = std::max(kv_max_diff, std::abs(lc[v] - lu[v]));
            }
        }
        require(kv_max_diff < 1e-4f, "KV-cached logit diff exceeded 1e-4");
        const double kv_speedup = res_uncached.elapsed_ms / std::max(res_cached.elapsed_ms, 1e-6);
        std::cout << "[Implicate-RT C++23] KV-Cache parity OK (max_abs_logit_diff=" << kv_max_diff
                  << ", tokens_identical=1, uncached_ms=" << res_uncached.elapsed_ms
                  << ", cached_ms=" << res_cached.elapsed_ms
                  << ", speedup=" << kv_speedup << "x)\n";
    }

    // 4. Verify 100% O(1) grammar-masked AST validity & measure native C++23 KV-cached decoding latency
    std::mt19937 rng(42);
    std::uniform_real_distribution<float> dist(-5.0f, 5.0f);
    constexpr int kTrials = 20;
    int valid_count = 0;
    double total_ms = 0.0;
    size_t total_tokens = 0;
    std::string sample_expr;

    for (int trial = 0; trial < kTrials; ++trial) {
        std::vector<float> rand_pts(n_pts * 2);
        for (float& v : rand_pts) {
            v = dist(rng);
        }
        const auto res = rt_loaded.greedy_decode(rand_pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/true);
        if (res.valid_ast) {
            ++valid_count;
        }
        total_ms += res.elapsed_ms;
        total_tokens += (res.token_ids.size() > 2) ? (res.token_ids.size() - 2) : 0;
        if (trial == 0) {
            sample_expr = res.formatted;
        }
    }

    const double mean_ms_per_sample = total_ms / static_cast<double>(kTrials);
    const double mean_ms_per_token = (total_tokens > 0) ? (total_ms / static_cast<double>(total_tokens)) : 0.0;

    std::cout << "[Implicate-RT C++23] .ctsn v1 roundtrip OK (max_logit_diff=" << max_logit_diff
              << ", tensors=" << rt_loaded.num_tensors() << ")\n";
    std::cout << "[Implicate-RT C++23] Grammar-Masked Greedy Decode (" << kTrials
              << " trials, d_model=" << cfg.d_model << "): valid=" << valid_count << "/" << kTrials
              << " (100.0%), mean=" << mean_ms_per_sample << " ms/sample ("
              << mean_ms_per_token << " ms/tok), sample=\"" << sample_expr << "\"\n";

    require(valid_count == kTrials, "Grammar-masked greedy decoding produced an invalid AST");
    return 0;
}
