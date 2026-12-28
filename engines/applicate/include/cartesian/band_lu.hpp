#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <numeric>
#include <span>
#include <utility>
#include <vector>

/// Linear algebra of the implicit integrator: a sparse row structure, an ordering that reduces its bandwidth,
/// and LU factorization with partial pivoting of a band matrix. A full matrix is the case of full bandwidth.
namespace cartesian::applicate {

/// Positions of the entries of a square matrix, row by row with increasing columns.
struct SparsePattern {
    std::vector<size_t> row_start; // size n + 1
    std::vector<uint32_t> column;

    [[nodiscard]] size_t size() const noexcept { return row_start.empty() ? 0 : row_start.size() - 1; }
    [[nodiscard]] size_t entries() const noexcept { return column.size(); }
};

/// Row i of the reordered matrix is row `order[i]` of the original, and likewise for columns; `position` is
/// the inverse. `lower` and `upper` are the bandwidths after reordering.
struct BandOrdering {
    std::vector<uint32_t> order;
    std::vector<uint32_t> position;
    size_t lower = 0;
    size_t upper = 0;
};

namespace detail {

inline void measure_band(const SparsePattern& a, BandOrdering& o) {
    o.position.resize(o.order.size());
    for (size_t i = 0; i < o.order.size(); ++i) {
        o.position[o.order[i]] = static_cast<uint32_t>(i);
    }
    o.lower = o.upper = 0;
    for (size_t r = 0; r < a.size(); ++r) {
        const size_t i = o.position[r];
        for (size_t e = a.row_start[r]; e < a.row_start[r + 1]; ++e) {
            const size_t j = o.position[a.column[e]];
            if (j < i) {
                o.lower = std::max(o.lower, i - j);
            } else {
                o.upper = std::max(o.upper, j - i);
            }
        }
    }
}

} // namespace detail

/// Reverse Cuthill-McKee ordering of the symmetrized structure, or the given order if that has the smaller band.
/// Ties are broken by the index, so the result depends on the structure alone.
[[nodiscard]] inline BandOrdering order_for_small_band(const SparsePattern& a) {
    const size_t n = a.size();
    BandOrdering natural;
    natural.order.resize(n);
    std::iota(natural.order.begin(), natural.order.end(), 0U);
    detail::measure_band(a, natural);
    if (natural.lower + natural.upper <= 2) {
        return natural;
    }

    // Neighbour lists of the undirected graph; a neighbour may occur twice, which does no harm.
    std::vector<size_t> start(n + 1, 0);
    for (size_t r = 0; r < n; ++r) {
        for (size_t e = a.row_start[r]; e < a.row_start[r + 1]; ++e) {
            if (a.column[e] != r) {
                ++start[r + 1];
                ++start[a.column[e] + size_t{1}];
            }
        }
    }
    std::partial_sum(start.begin(), start.end(), start.begin());
    std::vector<uint32_t> neighbour(start[n]);
    std::vector<size_t> fill(start.begin(), start.end() - 1);
    for (size_t r = 0; r < n; ++r) {
        for (size_t e = a.row_start[r]; e < a.row_start[r + 1]; ++e) {
            const uint32_t c = a.column[e];
            if (c != r) {
                neighbour[fill[r]++] = c;
                neighbour[fill[c]++] = static_cast<uint32_t>(r);
            }
        }
    }
    const auto degree = [&](uint32_t v) { return start[v + size_t{1}] - start[v]; };
    const auto by_degree = [&](uint32_t u, uint32_t v) {
        return degree(u) != degree(v) ? degree(u) < degree(v) : u < v;
    };
    for (size_t v = 0; v < n; ++v) {
        std::sort(neighbour.begin() + static_cast<std::ptrdiff_t>(start[v]),
                  neighbour.begin() + static_cast<std::ptrdiff_t>(start[v + 1]), by_degree);
    }

    std::vector<uint32_t> mark(n, 0);
    uint32_t stamp = 0;
    std::vector<uint32_t> queue;
    std::vector<uint8_t> numbered(n, 0);
    // Breadth-first order from `root` over vertices that are not yet numbered.
    const auto search = [&](uint32_t root) {
        ++stamp;
        queue.assign(1, root);
        mark[root] = stamp;
        for (size_t head = 0; head < queue.size(); ++head) {
            const uint32_t v = queue[head];
            for (size_t e = start[v]; e < start[v + size_t{1}]; ++e) {
                const uint32_t w = neighbour[e];
                if (mark[w] != stamp && numbered[w] == 0) {
                    mark[w] = stamp;
                    queue.push_back(w);
                }
            }
        }
    };
    BandOrdering rcm;
    rcm.order.reserve(n);
    std::vector<uint32_t> roots(n);
    std::iota(roots.begin(), roots.end(), 0U);
    std::sort(roots.begin(), roots.end(), by_degree);
    for (const uint32_t root : roots) {
        if (numbered[root] != 0) {
            continue;
        }
        // The last vertex reached is far from the start; a search from there gives long, narrow levels.
        search(root);
        search(queue.back());
        for (const uint32_t v : queue) {
            numbered[v] = 1;
            rcm.order.push_back(v);
        }
    }
    std::reverse(rcm.order.begin(), rcm.order.end());
    detail::measure_band(a, rcm);
    return (rcm.lower + rcm.upper < natural.lower + natural.upper) ? rcm : natural;
}

/// Complex number without the special cases for infinities that std::complex multiplication carries.
struct Complex {
    double re = 0.0;
    double im = 0.0;
    friend Complex operator-(Complex a, Complex b) noexcept { return {a.re - b.re, a.im - b.im}; }
    friend Complex operator*(Complex a, Complex b) noexcept {
        return {a.re * b.re - a.im * b.im, a.re * b.im + a.im * b.re};
    }
    /// Smith's algorithm: no overflow of |b|^2.
    friend Complex operator/(Complex a, Complex b) noexcept {
        if (std::abs(b.re) >= std::abs(b.im)) {
            const double r = b.im / b.re;
            const double d = b.re + b.im * r;
            return {(a.re + a.im * r) / d, (a.im - a.re * r) / d};
        }
        const double r = b.re / b.im;
        const double d = b.re * r + b.im;
        return {(a.re * r + a.im) / d, (a.im * r - a.re) / d};
    }
};

[[nodiscard]] inline double magnitude(double x) noexcept { return std::abs(x); }
[[nodiscard]] inline double magnitude(Complex x) noexcept { return std::abs(x.re) + std::abs(x.im); }

/// LU factorization with row pivoting. Row i holds the columns first(i) ... first(i) + width - 1, which leaves
/// room for the entries that pivoting adds.
template <class T>
class BandLU {
public:
    /// Entries per row for the given bandwidths.
    [[nodiscard]] static size_t row_width(size_t n, size_t lower, size_t upper) noexcept {
        return std::min(n, 2 * lower + upper + 1);
    }

    void resize(size_t n, size_t lower, size_t upper) {
        n_ = n;
        lower_ = lower;
        upper_ = upper;
        width_ = row_width(n, lower, upper);
        a_.assign(n * width_, T{});
        pivot_.assign(n, 0);
    }
    void clear() noexcept { std::fill(a_.begin(), a_.end(), T{}); }
    [[nodiscard]] T& at(size_t i, size_t j) noexcept { return a_[i * width_ + j - first(i)]; }

    /// Factorize in place. Returns false if a pivot is zero or not finite, or as soon as `stop()` is true.
    template <class Stop>
    [[nodiscard]] bool factor(const Stop& stop) {
        for (size_t k = 0; k < n_; ++k) {
            if (stop()) {
                return false;
            }
            const size_t last_row = std::min(n_ - 1, k + lower_);
            const size_t last_col = std::min(n_ - 1, k + lower_ + upper_);
            size_t p = k;
            double best = magnitude(at(k, k));
            for (size_t i = k + 1; i <= last_row; ++i) {
                const double m = magnitude(at(i, k));
                if (m > best) {
                    best = m;
                    p = i;
                }
            }
            if (!(best > 0.0) || !std::isfinite(best)) {
                return false;
            }
            pivot_[k] = p;
            T* const row_k = &at(k, k);
            const size_t count = last_col - k;
            if (p != k) {
                std::swap_ranges(row_k, row_k + count + 1, &at(p, k));
            }
            for (size_t i = k + 1; i <= last_row; ++i) {
                T* const row_i = &at(i, k);
                if (magnitude(row_i[0]) == 0.0) {
                    continue;
                }
                const T m = row_i[0] / row_k[0];
                row_i[0] = m;
                for (size_t j = 1; j <= count; ++j) {
                    row_i[j] = row_i[j] - m * row_k[j];
                }
            }
        }
        return true;
    }

    void solve(std::span<T> b) noexcept {
        for (size_t k = 0; k < n_; ++k) {
            std::swap(b[k], b[pivot_[k]]);
            for (size_t i = k + 1; i <= std::min(n_ - 1, k + lower_); ++i) {
                b[i] = b[i] - at(i, k) * b[k];
            }
        }
        for (size_t i = n_; i-- > 0;) {
            const T* const row = &at(i, i);
            const size_t count = std::min(n_ - 1, i + lower_ + upper_) - i;
            T sum = b[i];
            for (size_t j = 1; j <= count; ++j) {
                sum = sum - row[j] * b[i + j];
            }
            b[i] = sum / row[0];
        }
    }

private:
    [[nodiscard]] size_t first(size_t i) const noexcept { return std::min(i - std::min(i, lower_), n_ - width_); }

    size_t n_ = 0;
    size_t lower_ = 0;
    size_t upper_ = 0;
    size_t width_ = 0;
    std::vector<T> a_;
    std::vector<size_t> pivot_;
};

} // namespace cartesian::applicate
