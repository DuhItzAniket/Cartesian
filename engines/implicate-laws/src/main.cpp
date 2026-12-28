// Command line of the engine.
//
//   implicate_laws STATE --points FILE [--keep N]        measured pairs: x, y and optionally the uncertainty of y, one pair per line
//   implicate_laws STATE --problems FILE [--keep N] [--weight W]
//                                                        problems written by research-ai/cartesian_ai/hybrid_native.py, one JSON line each
#include "cartesian/laws.h"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

std::string read_file(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot read " + path);
    std::ostringstream out;
    out << in.rdbuf();
    return out.str();
}

struct Columns {
    std::vector<double> x, y, sigma;
};

// Fields are separated by commas, semicolons or white space. With semicolons, a comma is a decimal comma.
Columns read_points(const std::string& text) {
    Columns out;
    std::istringstream lines(text);
    std::string line;
    int number = 0;
    bool started = false;
    while (std::getline(lines, line)) {
        ++number;
        if (const size_t comment = line.find('#'); comment != std::string::npos) line.resize(comment);
        const bool decimal_comma = line.find(';') != std::string::npos;
        for (char& ch : line) {
            if (ch == ',') ch = decimal_comma ? '.' : ' ';
            else if (ch == ';' || ch == '\t' || ch == '\r') ch = ' ';
        }
        std::vector<double> row;
        std::istringstream words(line);
        std::string word;
        bool numeric = true;
        while (words >> word) {
            char* end = nullptr;
            row.push_back(std::strtod(word.c_str(), &end));
            numeric = numeric && *end == '\0';
        }
        if (row.empty()) continue;
        if (!numeric && !started) {  // one line with the names of the columns
            started = true;
            continue;
        }
        started = true;
        const size_t expected = out.x.empty() ? row.size() : out.sigma.empty() ? 2 : 3;
        if (!numeric || row.size() != expected || row.size() < 2 || row.size() > 3)
            throw std::runtime_error("line " + std::to_string(number) + ": expected 2 or 3 numbers, as in the lines before");
        out.x.push_back(row[0]);
        out.y.push_back(row[1]);
        if (row.size() == 3) out.sigma.push_back(row[2]);
    }
    return out;
}

using State = std::unique_ptr<cartesian_laws_state, decltype(&cartesian_laws_state_free)>;
using Result = std::unique_ptr<cartesian_laws_result, decltype(&cartesian_laws_result_free)>;

int run_points(const cartesian_laws_state* state, const std::string& path, const cartesian_laws_options& options) {
    const Columns c = read_points(read_file(path));
    char error[256];
    const Result result(cartesian_laws_measured(state, static_cast<int>(c.x.size()), c.x.data(), c.y.data(), c.sigma.empty() ? nullptr : c.sigma.data(),
                                                &options, error, sizeof error),
                        cartesian_laws_result_free);
    if (!result) throw std::runtime_error(error);
    std::printf("%zu points. J: smaller is better. The deviation is the root mean square of y - f(x).\n", c.x.size());
    cartesian_law law;
    for (int i = 0; cartesian_laws_get(result.get(), i, &law); ++i)
        std::printf("%2d  J %+9.2f  deviation %.4g  explained %.4g %%  y = %s\n", i + 1, law.score, law.misfit, 100.0 * law.explained, law.formula);
    if (*cartesian_laws_notice(result.get())) std::printf("Note: %s\n", cartesian_laws_notice(result.get()));
    cartesian_laws_point point;
    if (cartesian_laws_suspect(result.get(), &point)) std::printf("Without the point (%.6g, %.6g): y = %s\n", point.x, point.y, point.formula);
    return 0;
}

constexpr size_t kMostNumbers = 100'000'000;  // 10,000 x 10,000 values of a field

std::vector<double> numbers(std::istream& in, size_t rows, size_t columns = 1) {
    if (!in) throw std::runtime_error("the file of problems has a wrong count");
    if (rows > kMostNumbers || columns > kMostNumbers || rows * columns > kMostNumbers)
        throw std::runtime_error("a problem of " + std::to_string(rows) + " x " + std::to_string(columns) + " numbers is too large");
    std::vector<double> out;
    out.reserve(std::min<size_t>(rows * columns, 1 << 16));  // grows with the file, so that a wrong count costs no memory
    std::string word;
    for (size_t i = 0; i < rows * columns; ++i) {
        if (!(in >> word)) throw std::runtime_error("the file of problems ends too early");
        out.push_back(std::strtod(word.c_str(), nullptr));
    }
    return out;
}

int run_problems(const cartesian_laws_state* state, const std::string& path, cartesian_laws_options options) {
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot read " + path);
    std::string word, kind, id, line, proposals;
    int failures = 0;
    while (in >> word) {
        if (word == "proposals") {
            size_t count = 0;
            in >> count;
            std::getline(in, line);
            proposals.clear();
            for (size_t i = 0; i < count && std::getline(in, line); ++i) proposals += line + "\n";
            continue;
        }
        if (word != "problem") throw std::runtime_error("expected the word problem, found " + word);
        in >> kind >> id;
        options.proposals = proposals.empty() ? nullptr : proposals.c_str();
        char error[256] = "";
        size_t n = 0;
        cartesian_laws_result* raw = nullptr;
        std::chrono::steady_clock::time_point begin;
        if (kind == "field") {
            size_t nt = 0, nx = 0;
            in >> nt >> nx >> n;
            const std::vector<double> pixels = numbers(in, nt, nx), points = numbers(in, n, 3);
            const std::vector<unsigned char> raster(pixels.begin(), pixels.end());
            begin = std::chrono::steady_clock::now();
            raw = cartesian_laws_raster_field(state, static_cast<int>(nt), static_cast<int>(nx), raster.data(), static_cast<int>(n), points.data(), &options,
                                              error, sizeof error);
        } else {
            int width = 0;
            in >> n >> width;
            if (width < 2 || width > 3) throw std::runtime_error("a problem with the wrong number of columns");
            std::vector<std::vector<double>> c;
            for (int i = 0; i < width; ++i) c.push_back(numbers(in, n));
            begin = std::chrono::steady_clock::now();
            if (kind == "trajectory" && width == 3)
                raw = cartesian_laws_trajectory(state, static_cast<int>(n), c[0].data(), c[1].data(), c[2].data(), &options, error, sizeof error);
            else if (kind == "measured")
                raw = cartesian_laws_measured(state, static_cast<int>(n), c[0].data(), c[1].data(), width == 3 ? c[2].data() : nullptr, &options, error, sizeof error);
            else
                raw = cartesian_laws_points(state, kind.c_str(), static_cast<int>(n), c[0].data(), c[1].data(), &options, error, sizeof error);
        }
        const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - begin).count();
        const Result result(raw, cartesian_laws_result_free);
        failures += static_cast<int>(!result);
        std::printf("{\"id\":\"%s\",\"seconds\":%.6f,\"error\":\"%s\",\"result\":%s}\n", id.c_str(), seconds, error, cartesian_laws_json(result.get()));
        std::fflush(stdout);
        proposals.clear();
    }
    return failures ? 1 : 0;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        std::string points, problems;
        cartesian_laws_options options;
        cartesian_laws_defaults(&options);
        if (argc < 4 || argc % 2 != 0) throw std::runtime_error("usage: implicate_laws STATE (--points FILE | --problems FILE) [--keep N] [--weight W]");
        for (int i = 2; i + 1 < argc; i += 2) {
            const std::string name = argv[i], value = argv[i + 1];
            if (name == "--points") points = value;
            else if (name == "--problems") problems = value;
            else if (name == "--keep") options.keep = std::atoi(value.c_str());
            else if (name == "--weight") options.weight = std::atof(value.c_str());
            else throw std::runtime_error("unknown option " + name);
        }
        if (points.empty() == problems.empty()) throw std::runtime_error("give either --points or --problems");
        const std::string text = read_file(argv[1]);
        char error[256];
        const State state(cartesian_laws_state_read(text.data(), text.size(), error, sizeof error), cartesian_laws_state_free);
        if (!state) throw std::runtime_error(std::string(argv[1]) + ": " + error);
        return points.empty() ? run_problems(state.get(), problems, options) : run_points(state.get(), points, options);
    } catch (const std::exception& e) {
        std::fprintf(stderr, "implicate_laws: %s\n", e.what());
        return 2;
    }
}
