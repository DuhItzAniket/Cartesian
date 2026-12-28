// Command-line decoder used by `studio/server.py --ctsn <model>`.
//
//   implicate_infer --ctsn <model.ctsn> [--task SKETCH_2D|DATA_REG|IMPLICIT_2D]
//                   [--search structure|token] [--beam N] [--max-new-tokens N] [--threads N] [--int8]
//
// Observations are read from standard input as text:
//
//   points <n>
//   <x> <y>            (n lines)
//   raster <s>         (optional)
//   <s*s integers 0..255, row-major, first row at the top>
//
// `structure` (default) is CartesiaNetRuntime::structure_beam, up to N hypotheses, best first. `token` is
// beam_decode, which returns only its best sequence.
//
// One JSON object is written to standard output:
//
//   schema       "cartesian.implicate_infer.v1"
//   search       "structure" or "token"
//   hypotheses   list, best first, of {valid_ast, log_prob, token_ids, tokens}
//   valid_ast, log_prob, token_ids, tokens
//                those of the first hypothesis. log_prob is the sum over the structure tokens for `structure`
//                and over all tokens for `token`, so the two cannot be compared; null if it is not finite.
//   beam_size, int8, raster_used, d_model, num_tensors, num_points
//
// Exit status: 0 decoded, 2 bad usage or input, 3 the model could not be loaded or run.

#include "cartesian/implicate_rt.hpp"

#include <charconv>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using cartesian::implicate::CartesiaNetRuntime;
using cartesian::implicate::GrammarTokenizer;
using cartesian::implicate::StructureHypothesis;

constexpr uint32_t kMaxPoints = 4096;
constexpr uint32_t kMaxRasterSide = 512;
constexpr double kMaxCoordinate = 1e6; // the limit of studio/server.py; the model computes in float

struct UsageError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct Options {
    std::string ctsn;
    uint32_t task = GrammarTokenizer::kTaskSketch2D;
    uint32_t beam = 3;
    uint32_t max_new_tokens = 32;
    uint32_t threads = 1;
    bool int8 = false;
    bool structures = true;
};

struct Observations {
    std::vector<double> xy; // [n, 2]
    std::vector<float> raster;
    size_t num_points = 0;
};

uint32_t parse_count(std::string_view text, uint32_t lo, uint32_t hi, const char* what) {
    uint32_t value = 0;
    const auto [end, ec] = std::from_chars(text.data(), text.data() + text.size(), value);
    if (ec != std::errc{} || end != text.data() + text.size() || value < lo || value > hi) {
        throw UsageError(std::string(what) + " must be an integer in [" + std::to_string(lo) + ", " +
                         std::to_string(hi) + "]");
    }
    return value;
}

Options parse_options(int argc, char** argv) {
    Options opt;
    for (int i = 1; i < argc; ++i) {
        const std::string_view arg = argv[i];
        if (arg == "--int8") {
            opt.int8 = true;
            continue;
        }
        if (i + 1 >= argc) {
            throw UsageError("missing value for " + std::string(arg));
        }
        const std::string_view value = argv[++i];
        if (arg == "--ctsn") {
            opt.ctsn = value;
        } else if (arg == "--task") {
            if (value == "SKETCH_2D") {
                opt.task = GrammarTokenizer::kTaskSketch2D;
            } else if (value == "DATA_REG") {
                opt.task = GrammarTokenizer::kTaskDataReg;
            } else if (value == "IMPLICIT_2D") {
                opt.task = GrammarTokenizer::kTaskImplicit2D;
            } else {
                throw UsageError("unknown task " + std::string(value));
            }
        } else if (arg == "--search") {
            if (value != "structure" && value != "token") {
                throw UsageError("unknown search " + std::string(value));
            }
            opt.structures = value == "structure";
        } else if (arg == "--beam") {
            opt.beam = parse_count(value, 1, 16, "--beam");
        } else if (arg == "--max-new-tokens") {
            opt.max_new_tokens = parse_count(value, 2, 512, "--max-new-tokens");
        } else if (arg == "--threads") {
            opt.threads = parse_count(value, 1, 64, "--threads");
        } else {
            throw UsageError("unknown option " + std::string(arg));
        }
    }
    if (opt.ctsn.empty()) {
        throw UsageError("--ctsn <model.ctsn> is required");
    }
    return opt;
}

Observations read_observations(std::istream& in) {
    Observations obs;
    std::string keyword;
    std::string count;
    if (!(in >> keyword >> count) || keyword != "points") {
        throw UsageError("standard input must start with 'points <n>'");
    }
    obs.num_points = parse_count(count, 1, kMaxPoints, "the number of points");
    obs.xy.resize(2 * obs.num_points);
    for (double& v : obs.xy) {
        if (!(in >> v) || !(std::fabs(v) <= kMaxCoordinate)) {
            throw UsageError("expected finite point coordinates of magnitude at most 1e6");
        }
    }
    if (in >> keyword) {
        if (keyword != "raster" || !(in >> count)) {
            throw UsageError("expected 'raster <side>' after the points");
        }
        const size_t side = parse_count(count, 1, kMaxRasterSide, "the raster side");
        obs.raster.resize(side * side);
        for (float& v : obs.raster) {
            int pixel = 0;
            if (!(in >> pixel) || pixel < 0 || pixel > 255) {
                throw UsageError("expected raster values in 0..255");
            }
            v = static_cast<float>(pixel) / 255.0F;
        }
        if (in >> keyword) {
            throw UsageError("unexpected input after the raster");
        }
    }
    return obs;
}

/// The hypotheses of the chosen search, best first; never empty.
std::vector<StructureHypothesis> decode(
    const CartesiaNetRuntime& rt, const std::vector<float>& points, const Observations& obs, const Options& opt) {
    std::span<const float> raster;
    if (rt.requires_raster()) {
        if (obs.raster.empty()) {
            throw UsageError("this model has a visual encoder and needs a raster");
        }
        raster = obs.raster;
    }
    if (opt.structures) {
        return rt.structure_beam(points, obs.num_points, opt.task, opt.beam, opt.max_new_tokens, opt.int8, raster);
    }
    auto best = rt.beam_decode(points, obs.num_points, opt.task, opt.beam, opt.max_new_tokens, opt.int8, raster);
    return {{std::move(best.token_ids), std::move(best.formatted), best.valid_ast, best.log_prob}};
}

std::string json_string(std::string_view text) {
    std::string out = "\"";
    for (const char c : text) {
        const auto u = static_cast<unsigned char>(c);
        if (c == '"' || c == '\\') {
            out += '\\';
            out += c;
        } else if (u < 0x20) {
            char buf[8];
            std::snprintf(buf, sizeof buf, "\\u%04x", u);
            out += buf;
        } else {
            out += c;
        }
    }
    return out + "\"";
}

/// The members `valid_ast`, `log_prob`, `token_ids` and `tokens` of a hypothesis, without braces.
std::string json_members(const StructureHypothesis& h, const GrammarTokenizer& tokenizer) {
    std::ostringstream out;
    out << "\"valid_ast\":" << (h.valid_ast ? "true" : "false") << ",\"log_prob\":";
    if (std::isfinite(h.log_prob)) {
        out << h.log_prob;
    } else {
        out << "null";
    }
    out << ",\"token_ids\":[";
    for (size_t i = 0; i < h.token_ids.size(); ++i) {
        out << (i == 0 ? "" : ",") << h.token_ids[i];
    }
    out << "],\"tokens\":[";
    for (size_t i = 0; i < h.token_ids.size(); ++i) {
        out << (i == 0 ? "" : ",") << json_string(tokenizer.token_name(h.token_ids[i]));
    }
    out << "]";
    return out.str();
}

int run(int argc, char** argv) {
    const Options opt = parse_options(argc, argv);
    const Observations obs = read_observations(std::cin);

    CartesiaNetRuntime rt = CartesiaNetRuntime::load_ctsn(opt.ctsn);
    rt.set_num_threads(opt.threads);
    if (opt.int8) {
        rt.quantize_weights_int8();
    }
    const size_t dims = rt.num_numeric_dims();
    if (dims < 2) {
        throw std::runtime_error("the model accepts fewer than two numeric columns");
    }
    // As in training (adapt_points in train.py), the last column holds the dependent variable: a model with
    // three numeric columns receives (x, 0, y).
    std::vector<float> points(obs.num_points * dims, 0.0F);
    for (size_t i = 0; i < obs.num_points; ++i) {
        points[i * dims] = static_cast<float>(obs.xy[2 * i]);
        points[i * dims + dims - 1] = static_cast<float>(obs.xy[2 * i + 1]);
    }

    const std::vector<StructureHypothesis> found = decode(rt, points, obs, opt);
    const GrammarTokenizer tokenizer;
    std::cout << "{\"schema\":\"cartesian.implicate_infer.v1\",\"search\":\"" << (opt.structures ? "structure" : "token")
              << "\"," << json_members(found.front(), tokenizer) << ",\"hypotheses\":[";
    for (size_t i = 0; i < found.size(); ++i) {
        std::cout << (i == 0 ? "{" : ",{") << json_members(found[i], tokenizer) << "}";
    }
    std::cout << "],\"beam_size\":" << opt.beam << ",\"int8\":" << (opt.int8 ? "true" : "false")
              << ",\"raster_used\":" << (rt.requires_raster() ? "true" : "false") << ",\"d_model\":" << rt.config().d_model
              << ",\"num_tensors\":" << rt.num_tensors() << ",\"num_points\":" << obs.num_points << "}\n";
    return 0;
}

} // namespace

int main(int argc, char** argv) {
    try {
        return run(argc, argv);
    } catch (const UsageError& e) {
        std::cerr << "implicate_infer: " << e.what() << "\n";
        return 2;
    } catch (const std::exception& e) {
        std::cerr << "implicate_infer: " << e.what() << "\n";
        return 3;
    }
}
