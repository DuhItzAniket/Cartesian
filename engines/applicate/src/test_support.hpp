#pragma once

#include <cmath>
#include <iostream>
#include <string>

namespace cartesian::applicate::testing {

inline int g_failures = 0;

inline void check(bool ok, const std::string& what, const char* file, int line) {
    if (!ok) {
        ++g_failures;
        std::cerr << "FAILED " << file << ":" << line << ": " << what << "\n";
    }
}

/// True iff `f` throws an exception of type E (other exceptions propagate).
template <class E, class F>
bool throws(F&& f) {
    try {
        f();
    } catch (const E&) {
        return true;
    }
    return false;
}

/// Exit status for main(): prints a one-line verdict.
inline int finish(const char* suite) {
    std::cout << "[" << suite << "] " << (g_failures == 0 ? "PASS" : "FAIL (" + std::to_string(g_failures) + ")") << "\n";
    return g_failures == 0 ? 0 : 1;
}

} // namespace cartesian::applicate::testing

#define CHECK(cond) ::cartesian::applicate::testing::check(static_cast<bool>(cond), #cond, __FILE__, __LINE__)
/// |a - b| <= tol, printing the values on failure. NaN fails.
#define CHECK_NEAR(a, b, tol)                                                                                   \
    do {                                                                                                        \
        const double check_a = (a);                                                                             \
        const double check_b = (b);                                                                             \
        ::cartesian::applicate::testing::check(                                                                 \
            std::abs(check_a - check_b) <= (tol),                                                               \
            std::string(#a " ~ " #b ": ") + std::to_string(check_a) + " vs " + std::to_string(check_b) +        \
                ", difference " + std::to_string((check_a - check_b) / (tol)) + " x tolerance",                 \
            __FILE__, __LINE__);                                                                                \
    } while (false)
