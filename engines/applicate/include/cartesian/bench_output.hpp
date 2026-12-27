#pragma once
// Command line and output file of the benchmark programs:
//
//   PROGRAM [OUTPUT.json] [--flag INPUT.json ...]
//
// Without an output path nothing is saved. A wrong command line, an unreadable input and an output
// that cannot be opened end the program with status 2 before anything is measured.

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <initializer_list>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <system_error>

namespace cartesian {

class BenchOutput {
public:
    // The result, saved by `save`.
    std::ostringstream json;

    // `input_flags` name the options that take a JSON file to be embedded in the result.
    BenchOutput(int argc, char** argv, std::initializer_list<std::string> input_flags = {})
        : program_(std::filesystem::path(argv[0]).filename().string()) {
        usage_ = "usage: " + program_ + " [OUTPUT.json]";
        for (const auto& flag : input_flags) {
            inputs_[flag] = "";
            usage_ += " [" + flag + " INPUT.json]";
        }
        for (int i = 1; i < argc; ++i) {
            const std::string arg = argv[i];
            if (const auto input = inputs_.find(arg); input != inputs_.end()) {
                if (++i == argc) fail(arg + " needs a file");
                std::ifstream file(argv[i]);
                std::ostringstream text;
                if (!file || !(text << file.rdbuf())) fail(std::string("cannot read ") + argv[i]);
                input->second = text.str();
            } else if (arg.empty() || arg.starts_with('-')) {
                fail("unknown option " + arg);
            } else if (!path_.empty()) {
                fail("at most one output path");
            } else {
                path_ = arg;
            }
        }
        if (path_.empty()) return;
        std::error_code ignored;  // reported by the open below
        if (path_.has_parent_path()) std::filesystem::create_directories(path_.parent_path(), ignored);
        // Appending keeps an existing file intact until the measurements are complete.
        if (!std::ofstream(path_, std::ios::app)) fail("cannot write " + path_.string());
    }

    [[nodiscard]] bool has_path() const { return !path_.empty(); }

    // Contents of the file given for `flag`, or an empty string.
    [[nodiscard]] const std::string& input(const std::string& flag) const { return inputs_.at(flag); }

    // Writes the result to the output path, if there is one. Returns the exit status of the program.
    [[nodiscard]] int save() const {
        if (path_.empty()) {
            // Not on standard output, where bench_applicate_gates prints the result itself.
            std::cerr << "No output path given: the measurements were not saved.\n";
            return EXIT_SUCCESS;
        }
        std::ofstream file(path_, std::ios::trunc);
        file << json.str();
        file.close();
        if (!file) {
            std::cerr << program_ << ": cannot write " << path_.string() << "\n";
            return EXIT_FAILURE;
        }
        std::cout << "Wrote the measurements to " << path_.string() << "\n";
        return EXIT_SUCCESS;
    }

private:
    [[noreturn]] void fail(const std::string& message) const {
        std::cerr << program_ << ": " << message << "\n" << usage_ << "\n";
        std::exit(2);
    }

    std::string program_;
    std::string usage_;
    std::map<std::string, std::string> inputs_;
    std::filesystem::path path_;
};

} // namespace cartesian
