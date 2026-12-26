#pragma once

#include <cstdlib>
#include <functional>
#include <iostream>
#include <stdexcept>
#include <string>

inline void require(bool condition, const std::string& message) {
    if (!condition) {
        std::cerr << "[Spissitude TEST FAILED] " << message << "\n";
        std::exit(1);
    }
}

inline void require_throws(const std::function<void()>& f, const std::string& message) {
    try {
        f();
    } catch (const std::exception&) {
        return;
    }
    require(false, message);
}
