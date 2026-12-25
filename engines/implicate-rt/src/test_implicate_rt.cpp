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

    // Optional cross-language .ctsn verification modes:
    //   ./test_implicate_rt --load <path.ctsn>
    //   ./test_implicate_rt --bench-kv <path.ctsn>
    //   ./test_implicate_rt --bench-int8 <path.ctsn> [--threads N]
    //   ./test_implicate_rt --bench-beam <path.ctsn> [--threads N]
    //   ./test_implicate_rt --bench-mt <path.ctsn> [--threads N]
    if ((argc == 3 || argc == 5) &&
        (std::string(argv[1]) == "--load" ||
         std::string(argv[1]) == "--bench-kv" ||
         std::string(argv[1]) == "--bench-int8" ||
         std::string(argv[1]) == "--bench-beam" ||
         std::string(argv[1]) == "--bench-mt")) {
        const std::string mode = argv[1];
        const std::string path = argv[2];
        uint32_t threads = 1;
        if (argc == 5 && std::string(argv[3]) == "--threads") {
            threads = static_cast<uint32_t>(std::max(1, std::atoi(argv[4])));
        }
        auto rt = CartesiaNetRuntime::load_ctsn(path);
        rt.set_num_threads(threads);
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

        if (mode == "--bench-mt") {
            const uint32_t mt_threads = (threads > 1) ? threads : 4u;
            rt.quantize_weights_int8();

            rt.set_num_threads(1);
            const auto g_t1 = rt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, true, true);
            const auto b_t1 = rt.beam_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 3, 24, true);

            rt.set_num_threads(mt_threads);
            const auto g_tn = rt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, true, true);
            const auto b_tn = rt.beam_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 3, 24, true);

            // Bit-exact logit check (threads=1 vs threads=N)
            const auto mem = rt.encode_points(pts, n_pts);
            rt.set_num_threads(1);
            auto c1 = rt.init_kv_cache(mem, n_pts, true);
            (void)rt.decode_step_cached_int8(GrammarTokenizer::kBosId, 0, c1, false);
            const auto l1 = rt.decode_step_cached_int8(GrammarTokenizer::kTaskDataReg, 1, c1, true);

            rt.set_num_threads(mt_threads);
            auto cn = rt.init_kv_cache(mem, n_pts, true);
            (void)rt.decode_step_cached_int8(GrammarTokenizer::kBosId, 0, cn, false);
            const auto ln = rt.decode_step_cached_int8(GrammarTokenizer::kTaskDataReg, 1, cn, true);

            float max_diff = 0.0f;
            for (size_t i = 0; i < l1.size(); ++i) {
                max_diff = std::max(max_diff, std::abs(l1[i] - ln[i]));
            }
            const bool g_same = (g_t1.token_ids == g_tn.token_ids);
            const bool b_same = (b_t1.token_ids == b_tn.token_ids);
            const double g_speedup = g_t1.elapsed_ms / std::max(g_tn.elapsed_ms, 1e-6);
            const double b_speedup = b_t1.elapsed_ms / std::max(b_tn.elapsed_ms, 1e-6);
            const double g_tok_s_1 = 1000.0 / std::max(g_t1.ms_per_token, 1e-6);
            const double g_tok_s_n = 1000.0 / std::max(g_tn.ms_per_token, 1e-6);
            const double b_tok_s_1 = 1000.0 / std::max(b_t1.ms_per_token, 1e-6);
            const double b_tok_s_n = 1000.0 / std::max(b_tn.ms_per_token, 1e-6);

            std::cout << "[Implicate-RT MT-INT8-Bench] path=" << path
                      << " d_model=" << rt.config().d_model
                      << " tensors=" << rt.num_tensors()
                      << " threads=" << mt_threads
                      << " greedy_t1_ms=" << g_t1.elapsed_ms
                      << " greedy_tn_ms=" << g_tn.elapsed_ms
                      << " greedy_t1_tok_s=" << g_tok_s_1
                      << " greedy_tn_tok_s=" << g_tok_s_n
                      << " greedy_speedup=" << g_speedup
                      << " beam3_t1_ms=" << b_t1.elapsed_ms
                      << " beam3_tn_ms=" << b_tn.elapsed_ms
                      << " beam3_t1_tok_s=" << b_tok_s_1
                      << " beam3_tn_tok_s=" << b_tok_s_n
                      << " beam3_speedup=" << b_speedup
                      << " max_abs_logit_diff=" << max_diff
                      << " tokens_identical=" << (g_same && b_same)
                      << " valid_ast=" << (g_tn.valid_ast && b_tn.valid_ast) << "\n";
            require(max_diff == 0.0f, "Multi-threaded INT8 logits differed from single-threaded");
            require(g_same && b_same, "Multi-threaded INT8 token sequence differed from single-threaded");
            require(g_tn.valid_ast && b_tn.valid_ast, "Multi-threaded INT8 produced invalid AST");
            return 0;
        }

        if (mode == "--load") {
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

        if (mode == "--bench-int8") {
            rt.quantize_weights_int8();
            const double fp32_mb = static_cast<double>(rt.fp32_weight_bytes()) / (1024.0 * 1024.0);
            const double int8_mb = static_cast<double>(rt.int8_weight_bytes()) / (1024.0 * 1024.0);
            const double compression = fp32_mb / std::max(int8_mb, 1e-6);

            const auto res_uncached =
                rt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/false, /*use_int8=*/false);
            const auto res_fp32 =
                rt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/true, /*use_int8=*/false);
            const auto res_int8 =
                rt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/true, /*use_int8=*/true);

            // Compute first-step logit cosine similarity and max absolute logit diff (FP32 vs INT8)
            const auto mem = rt.encode_points(pts, n_pts);
            auto c_fp32 = rt.init_kv_cache(mem, n_pts, false);
            auto c_int8 = rt.init_kv_cache(mem, n_pts, true);
            (void)rt.decode_step_cached(GrammarTokenizer::kBosId, 0, c_fp32, false);
            (void)rt.decode_step_cached_int8(GrammarTokenizer::kBosId, 0, c_int8, false);
            const auto l_fp32 = rt.decode_step_cached(GrammarTokenizer::kTaskDataReg, 1, c_fp32, true);
            const auto l_int8 = rt.decode_step_cached_int8(GrammarTokenizer::kTaskDataReg, 1, c_int8, true);

            double dot = 0.0, n1 = 0.0, n2 = 0.0;
            float max_diff = 0.0f;
            for (size_t i = 0; i < l_fp32.size(); ++i) {
                dot += static_cast<double>(l_fp32[i]) * static_cast<double>(l_int8[i]);
                n1 += static_cast<double>(l_fp32[i]) * static_cast<double>(l_fp32[i]);
                n2 += static_cast<double>(l_int8[i]) * static_cast<double>(l_int8[i]);
                max_diff = std::max(max_diff, std::abs(l_fp32[i] - l_int8[i]));
            }
            const double cos_sim = dot / std::max(std::sqrt(n1 * n2), 1e-12);
            const double spd_vs_uncached = res_uncached.elapsed_ms / std::max(res_int8.elapsed_ms, 1e-6);
            const double spd_vs_fp32 = res_fp32.elapsed_ms / std::max(res_int8.elapsed_ms, 1e-6);

            std::cout << "[Implicate-RT INT8-Bench] path=" << path
                      << " d_model=" << rt.config().d_model
                      << " tensors=" << rt.num_tensors()
                      << " fp32_mb=" << fp32_mb
                      << " int8_mb=" << int8_mb
                      << " compression=" << compression
                      << " uncached_ms=" << res_uncached.elapsed_ms
                      << " fp32_cached_ms=" << res_fp32.elapsed_ms
                      << " int8_cached_ms=" << res_int8.elapsed_ms
                      << " fp32_ms_per_tok=" << res_fp32.ms_per_token
                      << " int8_ms_per_tok=" << res_int8.ms_per_token
                      << " speedup_vs_uncached=" << spd_vs_uncached
                      << " speedup_vs_fp32=" << spd_vs_fp32
                      << " logit_cos_sim=" << cos_sim
                      << " logit_max_diff=" << max_diff
                      << " tokens_match_fp32=" << (res_int8.token_ids == res_fp32.token_ids)
                      << " decoded_tokens=" << res_int8.token_ids.size()
                      << " valid_ast=" << res_int8.valid_ast
                      << " seq=" << res_int8.formatted << "\n";
            require(res_int8.valid_ast, "INT8 KV-cached decode produced invalid AST");
            require(cos_sim > 0.99, "INT8 logit cosine similarity below 0.99");
            return 0;
        }

        if (mode == "--bench-beam") {
            rt.quantize_weights_int8();
            const auto greedy_fp32 =
                rt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, /*use_kv_cache=*/true, /*use_int8=*/false);
            const auto beam1_fp32 =
                rt.beam_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, /*beam_size=*/1, 24, /*use_int8=*/false);
            const auto beam3_fp32 =
                rt.beam_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, /*beam_size=*/3, 24, /*use_int8=*/false);
            const auto beam3_int8 =
                rt.beam_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, /*beam_size=*/3, 24, /*use_int8=*/true);

            const bool b1_eq_greedy = (beam1_fp32.token_ids == greedy_fp32.token_ids);
            std::cout << "[Implicate-RT Beam-Bench] path=" << path
                      << " d_model=" << rt.config().d_model
                      << " tensors=" << rt.num_tensors()
                      << " b1_eq_greedy=" << b1_eq_greedy
                      << " b3_fp32_ms=" << beam3_fp32.elapsed_ms
                      << " b3_fp32_ms_per_tok=" << beam3_fp32.ms_per_token
                      << " b3_fp32_logp=" << beam3_fp32.log_prob
                      << " b3_fp32_tokens=" << beam3_fp32.token_ids.size()
                      << " b3_fp32_valid=" << beam3_fp32.valid_ast
                      << " b3_int8_ms=" << beam3_int8.elapsed_ms
                      << " b3_int8_ms_per_tok=" << beam3_int8.ms_per_token
                      << " b3_int8_logp=" << beam3_int8.log_prob
                      << " b3_int8_tokens=" << beam3_int8.token_ids.size()
                      << " b3_int8_valid=" << beam3_int8.valid_ast
                      << " b3_fp32_seq=" << beam3_fp32.formatted << "\n";
            require(b1_eq_greedy, "beam_decode(B=1) did not match greedy_decode");
            require(beam3_fp32.valid_ast && beam3_int8.valid_ast, "beam_decode(B=3) produced invalid AST");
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

    // 5. Verify Grammar-Constrained Beam Search (B=1 == greedy, B=3 valid) & INT8 Weight Quantization
    {
        auto rt_q = rt_loaded;
        rt_q.quantize_weights_int8();
        require(rt_q.has_int8_weights(), "INT8 quantization did not populate quantized tensors");
        const double comp_ratio =
            static_cast<double>(rt_q.fp32_weight_bytes()) / std::max<double>(rt_q.int8_weight_bytes(), 1.0);
        require(comp_ratio > 3.2, "INT8 weight compression ratio unexpectedly low");

        const auto g_fp32 = rt_q.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 24, true, false);
        const auto b1_fp32 = rt_q.beam_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 1, 24, false);
        const auto b3_fp32 = rt_q.beam_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 3, 24, false);
        const auto b3_int8 = rt_q.beam_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 3, 24, true);

        require(b1_fp32.token_ids == g_fp32.token_ids, "beam_decode(B=1) must match greedy_decode exactly");
        require(b3_fp32.valid_ast, "beam_decode(B=3, FP32) produced invalid AST");
        require(b3_int8.valid_ast, "beam_decode(B=3, INT8) produced invalid AST");

        auto c_f = rt_q.init_kv_cache(mem_loaded, n_pts, false);
        auto c_i = rt_q.init_kv_cache(mem_loaded, n_pts, true);
        (void)rt_q.decode_step_cached(GrammarTokenizer::kBosId, 0, c_f, false);
        (void)rt_q.decode_step_cached_int8(GrammarTokenizer::kBosId, 0, c_i, false);
        const auto lf = rt_q.decode_step_cached(GrammarTokenizer::kTaskDataReg, 1, c_f, true);
        const auto li = rt_q.decode_step_cached_int8(GrammarTokenizer::kTaskDataReg, 1, c_i, true);
        double dot = 0.0, nf = 0.0, ni = 0.0;
        for (size_t i = 0; i < lf.size(); ++i) {
            dot += static_cast<double>(lf[i]) * static_cast<double>(li[i]);
            nf += static_cast<double>(lf[i]) * static_cast<double>(lf[i]);
            ni += static_cast<double>(li[i]) * static_cast<double>(li[i]);
        }
        const double cos_sim = dot / std::max(std::sqrt(nf * ni), 1e-12);
        require(cos_sim > 0.99, "INT8 quantized logit cosine similarity < 0.99");

        std::cout << "[Implicate-RT C++23] Beam(B=3) & INT8 OK (b1_eq_greedy=1, comp=" << comp_ratio
                  << "x, cos_sim=" << cos_sim
                  << ", b3_fp32_ms=" << b3_fp32.elapsed_ms
                  << ", b3_int8_ms=" << b3_int8.elapsed_ms << ")\n";

        // 6. Verify bit-exact multi-threaded (threads=4) vs single-threaded (threads=1) INT8 GEMV
        CtsnConfig cfg_mt = cfg;
        cfg_mt.d_model = 128;
        cfg_mt.d_ff = 256;
        cfg_mt.enc_layers = 1;
        cfg_mt.dec_layers = 1;
        auto rt_mt = CartesiaNetRuntime::create_seeded(cfg_mt, 2027, 2, 8);
        rt_mt.quantize_weights_int8();
        const auto mem_mt = rt_mt.encode_points(pts, n_pts);

        rt_mt.set_num_threads(1);
        const auto g_t1 = rt_mt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 16, true, true);
        auto c_t1 = rt_mt.init_kv_cache(mem_mt, n_pts, true);
        (void)rt_mt.decode_step_cached_int8(GrammarTokenizer::kBosId, 0, c_t1, false);
        const auto l_t1 = rt_mt.decode_step_cached_int8(GrammarTokenizer::kTaskDataReg, 1, c_t1, true);

        rt_mt.set_num_threads(4);
        const auto g_t4 = rt_mt.greedy_decode(pts, n_pts, GrammarTokenizer::kTaskDataReg, 16, true, true);
        auto c_t4 = rt_mt.init_kv_cache(mem_mt, n_pts, true);
        (void)rt_mt.decode_step_cached_int8(GrammarTokenizer::kBosId, 0, c_t4, false);
        const auto l_t4 = rt_mt.decode_step_cached_int8(GrammarTokenizer::kTaskDataReg, 1, c_t4, true);

        float mt_max_diff = 0.0f;
        for (size_t i = 0; i < l_t1.size(); ++i) {
            mt_max_diff = std::max(mt_max_diff, std::abs(l_t1[i] - l_t4[i]));
        }
        require(mt_max_diff == 0.0f, "Multi-threaded INT8 logits differed from single-threaded");
        require(g_t1.token_ids == g_t4.token_ids, "Multi-threaded INT8 tokens differed from single-threaded");
        std::cout << "[Implicate-RT C++23] Multi-thread INT8 parity OK (threads=1 vs 4, max_abs_logit_diff="
                  << mt_max_diff << ", tokens_identical=1)\n";
    }

    return 0;
}
