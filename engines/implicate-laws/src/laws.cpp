// Laws from data. The reference is research-ai/cartesian_ai/hybrid.py: names, order of the operations and limits are the same, so
// that both programs choose the same laws. Differences are rounding errors of the elementary functions.
#include "cartesian/laws.h"

#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <map>
#include <memory>
#include <numbers>
#include <numeric>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace {

using Vector = std::vector<double>;

constexpr double kInfinity = std::numeric_limits<double>::infinity();
constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
constexpr double kPi = std::numbers::pi;

const double kRounding = 1e-5 / std::sqrt(12.0);
constexpr double kFloorFactor = 2.0;
constexpr double kOutside = 0.1;
constexpr double kShareOfTerms = 0.9;
constexpr double kMargin = 6.0;
constexpr double kPrune = 30.0;
constexpr int kStarts = 64;
constexpr int kRefined = 6;
constexpr int kPolished = 10;
constexpr int kSubsteps = 8;
constexpr std::array<double, 3> kStages{0.25, 0.5, 1.0};
constexpr int kTrajectoryIterations = 40;
constexpr double kFieldFloor = 1e-9;
constexpr int kMaxCombined = 3;
constexpr double kRound = 2e-4;
constexpr double kNearPole = 1e-3;
constexpr int kBumpPower = 6;
constexpr int kBumpHalfWidth = 14;
constexpr int kBumpStride = 4;
constexpr int kMaxPoints = 100000;
constexpr int kFewestTimes = 8;
constexpr size_t kSearched = 500;
constexpr double kExtreme = 1e60;
constexpr double kNegligible = 1e-10;
constexpr double kPoor = 0.9;
constexpr double kAlarm = 3.3;
constexpr size_t kFewestForSuspect = 10;
constexpr size_t kSuspected = 40;
constexpr size_t kFewPoints = 10;
constexpr double kSame = 1e-6;
constexpr int kMaxDepth = 32;

struct Cancelled : std::runtime_error {
    Cancelled() : std::runtime_error("cancelled") {}
};

// ---------------------------------------------------------------------------------------------------------------------
// Reading words and numbers
// ---------------------------------------------------------------------------------------------------------------------

class Words {
public:
    explicit Words(std::string_view text) : text_(text) {}

    bool more() {
        while (at_ < text_.size() && static_cast<unsigned char>(text_[at_]) <= ' ') ++at_;
        return at_ < text_.size();
    }

    std::string_view next() {
        if (!more()) throw std::runtime_error("the text ends too early");
        const size_t begin = at_;
        while (at_ < text_.size() && static_cast<unsigned char>(text_[at_]) > ' ') ++at_;
        return text_.substr(begin, at_ - begin);
    }

    void expect(std::string_view word) {
        const std::string_view found = next();
        if (found != word) throw std::runtime_error("expected " + std::string(word) + ", found " + std::string(found));
    }

    int integer(int lowest = 0, int highest = 1000000) {
        const std::string_view word = next();
        int value = 0;
        const auto [end, code] = std::from_chars(word.data(), word.data() + word.size(), value);
        if (code != std::errc() || end != word.data() + word.size() || value < lowest || value > highest)
            throw std::runtime_error("not an integer in the expected range: " + std::string(word));
        return value;
    }

    double number() {
        const std::string word(next());
        char* end = nullptr;
        const double value = std::strtod(word.c_str(), &end);
        if (end != word.c_str() + word.size()) throw std::runtime_error("not a number: " + word);
        return value;
    }

    Vector numbers(size_t count) {
        if (count > text_.size()) throw std::runtime_error("the text ends too early");
        Vector out(count);
        for (double& v : out) v = number();
        return out;
    }

private:
    std::string_view text_;
    size_t at_ = 0;
};

std::string shortest(double value, int digits = 6) {
    char buffer[40];
    std::snprintf(buffer, sizeof buffer, "%.*g", digits, value);
    return buffer;
}

std::string shorter(double value) {
    char buffer[40];
    std::snprintf(buffer, sizeof buffer, "%.3g", value);
    return buffer;
}

// As few digits as are needed, at least 6, until the text reads back to a number closer than `error`; to the same number for 0.
std::string lossless(double value, double error = 0.0) {
    char buffer[40];
    for (int digits = 6; digits <= 17; ++digits) {
        std::snprintf(buffer, sizeof buffer, "%.*g", digits, value);
        if (std::abs(std::strtod(buffer, nullptr) - value) <= error) break;
    }
    return buffer;
}

std::string exact(double value) {
    if (!std::isfinite(value)) return "null";
    char buffer[40];
    std::snprintf(buffer, sizeof buffer, "%.17g", value);
    return buffer;
}

// ---------------------------------------------------------------------------------------------------------------------
// Trees
// ---------------------------------------------------------------------------------------------------------------------

enum class Base { x, y, sum, sin, cos, exp, ln, sqrt, abs };

constexpr std::array<std::pair<std::string_view, Base>, 9> kBases{{{"x", Base::x}, {"y", Base::y}, {"sum", Base::sum}, {"sin", Base::sin},
    {"cos", Base::cos}, {"exp", Base::exp}, {"ln", Base::ln}, {"sqrt", Base::sqrt}, {"abs", Base::abs}}};

struct Term;
using Sum = std::vector<Term>;

struct Factor {
    Base base = Base::x;
    int exponent = 1;
    Sum inner;
};

struct Term {
    int index = -1;  // of its coefficient; -1: fixed at 1
    std::vector<Factor> factors;
};

struct Tree {
    Sum terms;
    int outer = 0;
    int count = 0;
    std::vector<int> phases;
    std::string name;
};

bool is_variable(Base b) { return b == Base::x || b == Base::y; }

int roots(const Sum& terms) {
    int n = 0;
    for (const Term& t : terms)
        for (const Factor& f : t.factors)
            if (!is_variable(f.base)) n += static_cast<int>(f.base == Base::sqrt && f.inner[0].index >= 0) + roots(f.inner);
    return n;
}

Sum read_terms(Words& words, int count, int depth = 0) {
    if (depth > kMaxDepth) throw std::runtime_error("a law is nested too deeply");
    Sum out(static_cast<size_t>(words.integer(1, 1000)));
    for (Term& t : out) {
        t.index = words.integer(-1, count - 1);
        t.factors.resize(static_cast<size_t>(words.integer(0, 1000)));
        for (Factor& f : t.factors) {
            const std::string_view name = words.next();
            const auto found = std::find_if(kBases.begin(), kBases.end(), [&](const auto& b) { return b.first == name; });
            if (found == kBases.end()) throw std::runtime_error("unknown function " + std::string(name));
            f.base = found->second;
            f.exponent = words.integer(-64, 64);
            if (f.exponent == 0) throw std::runtime_error("an exponent is 0");
            if (!is_variable(f.base)) f.inner = read_terms(words, count, depth + 1);
        }
    }
    return out;
}

// outer count phases terms, as in a state file
Tree read_tree_head(Words& words) {
    Tree tree;
    tree.outer = words.integer(0, 1000);
    tree.count = words.integer(tree.outer, 1000);
    tree.phases.resize(static_cast<size_t>(words.integer(0, 1000)));
    for (int& p : tree.phases) p = words.integer(0, tree.count - 1);
    tree.terms = read_terms(words, tree.count);
    return tree;
}

void shift(Sum& terms, int by) {
    for (Term& t : terms) {
        if (t.index >= 0) t.index += by;
        for (Factor& f : t.factors) shift(f.inner, by);
    }
}

bool only_x(const Sum& terms) {
    return std::all_of(terms.begin(), terms.end(), [](const Term& t) {
        return std::all_of(t.factors.begin(), t.factors.end(), [](const Factor& f) { return f.base != Base::y && only_x(f.inner); });
    });
}

double power(double u, int n) {
    double out = u;
    for (int i = 1; i < std::abs(n); ++i) out *= u;
    return n < 0 ? 1.0 / out : out;
}

// Constants with 6 digits or as many as are wanted, with all digits, or as {0}, {1} and so on, their places in the list of constants.
enum class Style { usual, precise, letters };

struct Pen {
    const double* c;
    Style style = Style::usual;
    int digits = 6;  // of the usual style

    std::string number(double value) const { return style == Style::precise ? lossless(value) : shortest(value, digits); }
    std::string constant(int index) const { return style == Style::letters ? "{" + std::to_string(index) + "}" : number(c[index]); }
};

// Printed law: text that the formula reader of the application accepts, if its constants are numbers.
std::string print_sum(const Sum& terms, const Pen& pen, const std::string& x);

// negative: the sign that a sine gives away, sin(-2*x) = -sin(2*x)
std::string print_factor(const Factor& f, const Pen& pen, const std::string& x, bool& negative) {
    const double* c = pen.c;
    if (is_variable(f.base)) return f.base == Base::x ? x : "y";
    if ((f.base == Base::sin || f.base == Base::cos) && pen.style != Style::letters) {
        const Term& first = f.inner[0];
        const bool flip = first.index >= 0 && c[first.index] < 0.0 && std::all_of(f.inner.begin(), f.inner.end(), [](const Term& t) { return t.index >= 0; });
        Vector turned;  // the coefficients of this sum; those further inside do not change
        for (const Term& t : f.inner) turned.push_back(t.index < 0 ? 1.0 : flip ? -c[t.index] : c[t.index]);
        if (flip && f.base == Base::sin && f.exponent % 2 != 0) negative = !negative;
        std::string text;
        for (size_t i = 0; i < f.inner.size(); ++i) {
            Term single = f.inner[i];
            single.index = -1;
            const std::string body = single.factors.empty() ? "" : print_sum({single}, pen, x);
            const std::string size = pen.number(std::abs(turned[i]));
            text += i ? (std::signbit(turned[i]) ? " - " : " + ") : (std::signbit(turned[i]) ? "-" : "");
            text += body.empty() ? size : f.inner[i].index < 0 ? body : size + "*" + body;
        }
        return (f.base == Base::sin ? "sin(" : "cos(") + text + ")";
    }
    if (f.base == Base::sum) return "(" + print_sum(f.inner, pen, x) + ")";
    if (f.base == Base::exp && f.inner.size() == 1 && f.inner[0].factors.size() == 1) {
        const Factor& g = f.inner[0].factors[0];  // exp(a*ln(x)) is x^a
        if (g.base == Base::ln && g.exponent == 1 && g.inner.size() == 1 && g.inner[0].index < 0 && f.inner[0].index >= 0 &&
            g.inner[0].factors.size() == 1 && g.inner[0].factors[0].base == Base::x && g.inner[0].factors[0].exponent == 1 && f.exponent == 1)
            return x + "^(" + pen.constant(f.inner[0].index) + ")";
    }
    std::string name;
    for (const auto& [text, base] : kBases)
        if (base == f.base) name = text;
    return name + "(" + print_sum(f.inner, pen, x) + ")";
}

std::string print_sum(const Sum& terms, const Pen& pen, const std::string& x) {
    std::string out;
    for (const Term& t : terms) {
        const bool letter = pen.style == Style::letters && t.index >= 0;
        const double value = t.index < 0 || letter ? 1.0 : pen.c[t.index];
        std::string above, below;
        int divisors = 0;
        bool negative = std::signbit(value);
        for (const Factor& f : t.factors) {
            std::string& side = f.exponent > 0 ? above : below;
            divisors += static_cast<int>(f.exponent < 0);
            if (!side.empty()) side += "*";
            side += print_factor(f, pen, x, negative);
            if (std::abs(f.exponent) != 1) side += "^" + std::to_string(std::abs(f.exponent));
        }
        const std::string size = letter ? pen.constant(t.index) : pen.number(std::abs(value));
        if (t.index >= 0 || above.empty()) above = above.empty() ? size : size + "*" + above;
        if (!below.empty()) above += divisors > 1 ? "/(" + below + ")" : "/" + below;
        if (out.empty()) {
            out = (negative ? "-" : "") + above;
        } else {
            out += (negative ? " - " : " + ") + above;
        }
    }
    return out;
}

// Constants inside the terms for f(x / sx) as a function of x. Returns the factor that each term loses.
Vector rescale(const Sum& terms, double* c, double sx) {
    Vector lost;
    for (const Term& t : terms) {
        double factor = 1.0;
        for (const Factor& f : t.factors) {
            if (is_variable(f.base)) {
                factor *= std::pow(sx, -f.exponent);
                continue;
            }
            const Vector inner = rescale(f.inner, c, sx);
            const double lead = f.inner[0].index < 0 ? inner[0] : 1.0;
            for (size_t i = 0; i < inner.size(); ++i)
                if (f.inner[i].index >= 0) c[f.inner[i].index] *= inner[i] / lead;
            const double given = f.base == Base::sum || f.base == Base::abs ? lead : f.base == Base::sqrt ? std::sqrt(lead) : 1.0;
            factor *= std::pow(given, f.exponent);
        }
        lost.push_back(factor);
    }
    return lost;
}

// ---------------------------------------------------------------------------------------------------------------------
// Values of a tree at all points, for one set of constants
// ---------------------------------------------------------------------------------------------------------------------

// Arrays of one length that are reused; `mark` and `release` make it a stack.
class Arena {
public:
    explicit Arena(size_t length) : length_(length) {}
    Arena(const Arena& other) : length_(other.length_) {}  // a copy has its own arrays
    Arena(Arena&&) = default;
    Arena& operator=(Arena&&) = default;

    double* take() {
        if (used_ == arrays_.size()) arrays_.push_back(std::make_unique<double[]>(length_));
        return arrays_[used_++].get();
    }

    size_t mark() const { return used_; }
    void release(size_t mark) { used_ = mark; }
    size_t length() const { return length_; }

private:
    size_t length_;
    size_t used_ = 0;
    std::vector<std::unique_ptr<double[]>> arrays_;
};

// u is replaced by f(u); slope, if not null, receives f'(u).
void apply(Base f, double* u, double* slope, size_t n) {
    for (size_t i = 0; i < n; ++i) {
        const double v = u[i];
        double value = 0.0, d = 0.0;
        switch (f) {
            case Base::sin: value = std::sin(v); if (slope) d = std::cos(v); break;
            case Base::cos: value = std::cos(v); if (slope) d = -std::sin(v); break;
            case Base::exp: value = v <= 30.0 ? std::exp(v) : kNaN; d = value; break;
            case Base::ln: value = std::log(v); d = 1.0 / v; break;
            case Base::sqrt: value = std::sqrt(v); d = 0.5 / value; break;
            default: value = std::abs(v); d = v > 0.0 ? 1.0 : v < 0.0 ? -1.0 : v; break;
        }
        u[i] = value;
        if (slope) slope[i] = d;
    }
}

void add_scaled(double* total, const double* part, double scale, size_t n) {
    for (size_t i = 0; i < n; ++i) total[i] += scale * part[i];
}

void term_value(const Term& term, const double* c, const double* x, const double* y, bool integral, Arena& arena, double* out);

void sum_value(const Sum& terms, const double* c, const double* x, const double* y, bool integral, Arena& arena, double* out) {
    const size_t n = arena.length(), mark = arena.mark();
    double* part = arena.take();
    std::fill(out, out + n, 0.0);
    for (const Term& t : terms) {
        term_value(t, c, x, y, integral, arena, part);
        add_scaled(out, part, t.index < 0 ? 1.0 : c[t.index], n);
    }
    arena.release(mark);
}

// Without the coefficient of the term. A divisor may not change its sign between the points or come close to zero: a pole beside one
// point fits any value there. The divisor x itself may, because its pole cannot move, but not if the terms are integrated.
void term_value(const Term& term, const double* c, const double* x, const double* y, bool integral, Arena& arena, double* out) {
    const size_t n = arena.length(), mark = arena.mark();
    double* u = arena.take();
    std::fill(out, out + n, 1.0);
    for (const Factor& f : term.factors) {
        if (is_variable(f.base)) {
            std::copy_n(f.base == Base::x ? x : y, n, u);
        } else {
            sum_value(f.inner, c, x, y, integral, arena, u);
            if (f.base != Base::sum) apply(f.base, u, nullptr, n);
        }
        if (f.exponent < 0 && (integral || !is_variable(f.base))) {
            double low = u[0], high = u[0];
            bool valid = true;
            for (size_t i = 0; i < n; ++i) {
                low = std::min(low, u[i]);
                high = std::max(high, u[i]);
                valid = valid && !std::isnan(u[i]);
            }
            const double far = is_variable(f.base) ? 0.0 : kNearPole * std::max(std::abs(low), std::abs(high));
            if (!valid || !(low > far || high < -far)) std::fill(u, u + n, kNaN);
        }
        for (size_t i = 0; i < n; ++i) out[i] *= f.exponent == 1 ? u[i] : power(u[i], f.exponent);
    }
    arena.release(mark);
}

// Largest size of a coefficient of x inside a sine or cosine.
double highest_frequency(const Sum& terms, const double* c) {
    double out = 0.0;
    for (const Term& t : terms)
        for (const Factor& f : t.factors) {
            if (is_variable(f.base)) continue;
            out = std::max(out, highest_frequency(f.inner, c));
            if (f.base != Base::sin && f.base != Base::cos) continue;
            for (const Term& inside : f.inner)
                if (inside.factors.size() == 1 && inside.factors[0].base == Base::x && inside.factors[0].exponent == 1)
                    out = std::max(out, inside.index < 0 ? 1.0 : std::abs(c[inside.index]));
        }
    return out;
}

// F and its derivatives by x and y.
void sum_with_slopes(const Sum& terms, const double* c, const double* x, const double* y, Arena& arena, double* f, double* fx, double* fy) {
    const size_t n = arena.length(), mark = arena.mark();
    double *v = arena.take(), *vx = arena.take(), *vy = arena.take();
    double *u = arena.take(), *ux = arena.take(), *uy = arena.take(), *slope = arena.take();
    std::fill(f, f + n, 0.0);
    std::fill(fx, fx + n, 0.0);
    std::fill(fy, fy + n, 0.0);
    for (const Term& term : terms) {
        std::fill(v, v + n, 1.0);
        std::fill(vx, vx + n, 0.0);
        std::fill(vy, vy + n, 0.0);
        for (const Factor& factor : term.factors) {
            if (is_variable(factor.base)) {
                const bool first = factor.base == Base::x;
                std::copy_n(first ? x : y, n, u);
                std::fill(ux, ux + n, first ? 1.0 : 0.0);
                std::fill(uy, uy + n, first ? 0.0 : 1.0);
            } else {
                sum_with_slopes(factor.inner, c, x, y, arena, u, ux, uy);
                if (factor.base != Base::sum) {
                    apply(factor.base, u, slope, n);
                    for (size_t i = 0; i < n; ++i) {
                        ux[i] *= slope[i];
                        uy[i] *= slope[i];
                    }
                }
            }
            const int e = factor.exponent;
            for (size_t i = 0; i < n; ++i) {
                double w = u[i], wx = ux[i], wy = uy[i];
                if (e != 1) {
                    const double outer = static_cast<double>(e) * power(w, e - 1);
                    wx *= outer;
                    wy *= outer;
                    w = power(w, e);
                }
                vx[i] = vx[i] * w + v[i] * wx;
                vy[i] = vy[i] * w + v[i] * wy;
                v[i] *= w;
            }
        }
        const double k = term.index < 0 ? 1.0 : c[term.index];
        add_scaled(f, v, k, n);
        add_scaled(fx, vx, k, n);
        add_scaled(fy, vy, k, n);
    }
    arena.release(mark);
}

// ---------------------------------------------------------------------------------------------------------------------
// Dense linear algebra for a few unknowns; matrices are row by row
// ---------------------------------------------------------------------------------------------------------------------

double dot(const double* a, const double* b, size_t n) {
    double s = 0.0;
    for (size_t i = 0; i < n; ++i) s += a[i] * b[i];
    return s;
}

struct LeastSquares {
    Vector coefficients;
    bool usable = true;
};

// Modified Gram-Schmidt. `columns` (k rows of n) is overwritten, `residual` holds the target and then target - fit.
LeastSquares orthogonalize(Vector& columns, size_t k, size_t n, double* residual) {
    LeastSquares out;
    Vector r(k * k, 0.0);
    out.usable = std::all_of(columns.begin(), columns.end(), [](double v) { return std::isfinite(v); });
    if (!out.usable) std::fill(columns.begin(), columns.end(), 0.0);
    for (size_t j = 0; j < k; ++j) {
        double* q = &columns[j * n];
        const double before = std::sqrt(dot(q, q, n));
        for (size_t i = 0; i < j; ++i) {
            r[i * k + j] = dot(&columns[i * n], q, n);
            add_scaled(q, &columns[i * n], -r[i * k + j], n);
        }
        const double norm = std::sqrt(dot(q, q, n));
        const bool fine = norm > 1e-7 * before;
        out.usable = out.usable && fine;
        r[j * k + j] = fine ? norm : 1.0;
        for (size_t i = 0; i < n; ++i) q[i] = fine ? q[i] / norm : 0.0;
    }
    Vector z(k);
    for (size_t j = 0; j < k; ++j) {
        z[j] = dot(&columns[j * n], residual, n);
        add_scaled(residual, &columns[j * n], -z[j], n);
    }
    for (size_t j = k; j-- > 0;) {
        for (size_t i = j + 1; i < k; ++i) z[j] -= r[j * k + i] * z[i];
        z[j] /= r[j * k + j];
    }
    out.coefficients = std::move(z);
    return out;
}

// a x = b by elimination with row exchanges; false if a is singular. a and b are overwritten, b with x.
bool solve(Vector& a, Vector& b) {
    const size_t k = b.size();
    for (size_t col = 0; col < k; ++col) {
        size_t pivot = col;
        for (size_t row = col + 1; row < k; ++row)
            if (std::abs(a[row * k + col]) > std::abs(a[pivot * k + col])) pivot = row;
        if (!(std::abs(a[pivot * k + col]) > 0.0)) return false;
        if (pivot != col) {
            for (size_t j = 0; j < k; ++j) std::swap(a[pivot * k + j], a[col * k + j]);
            std::swap(b[pivot], b[col]);
        }
        for (size_t row = col + 1; row < k; ++row) {
            const double f = a[row * k + col] / a[col * k + col];
            for (size_t j = col; j < k; ++j) a[row * k + j] -= f * a[col * k + j];
            b[row] -= f * b[col];
        }
    }
    for (size_t row = k; row-- > 0;) {
        for (size_t j = row + 1; j < k; ++j) b[row] -= a[row * k + j] * b[j];
        b[row] /= a[row * k + row];
    }
    return true;
}

// Lower triangle of the Cholesky factor in place; false if a is not positive.
bool cholesky(Vector& a, size_t k) {
    for (size_t j = 0; j < k; ++j) {
        double d = a[j * k + j];
        for (size_t i = 0; i < j; ++i) d -= a[j * k + i] * a[j * k + i];
        if (!(d > 0.0)) return false;
        a[j * k + j] = std::sqrt(d);
        for (size_t row = j + 1; row < k; ++row) {
            double v = a[row * k + j];
            for (size_t i = 0; i < j; ++i) v -= a[row * k + i] * a[j * k + i];
            a[row * k + j] = v / a[j * k + j];
        }
    }
    return true;
}

// Inverse of the lower triangle.
Vector invert_triangle(const Vector& l, size_t k) {
    Vector out(k * k, 0.0);
    for (size_t col = 0; col < k; ++col) {
        for (size_t row = col; row < k; ++row) {
            double v = row == col ? 1.0 : 0.0;
            for (size_t i = col; i < row; ++i) v -= l[row * k + i] * out[i * k + col];
            out[row * k + col] = v / l[row * k + row];
        }
    }
    return out;
}

// ---------------------------------------------------------------------------------------------------------------------
// The trained state
// ---------------------------------------------------------------------------------------------------------------------

struct Rule {
    double kappa = 1.0, lam = 0.5, unseen = 0.3;
};

struct Density {
    size_t count = 0, size = 0;
    Vector centres, covariance;
};

struct LinearStructure {
    std::string lead;  // empty for a potential
    std::vector<int> columns;
    int count = 0;
    Density density;
};

struct LinearKind {
    Rule rule;
    std::vector<std::string> terms;
    int trained = 0;
    std::vector<LinearStructure> structures;
    std::vector<Density> densities;  // per training term, then of all together
};

struct TreeStructure {
    Tree tree;
    int count = 0;
    std::string origin;
    size_t rows = 0;
    Vector starts;  // rows x (tree.count - tree.outer)
    Vector round_shares;
};

struct TreeKind {
    Rule rule;
    bool equation = false;
    std::vector<TreeStructure> structures;  // training, combinations of training terms, library
    int total = 0;
};

constexpr std::array<std::string_view, 8> kPotentialTerms{"q", "q^2", "q^3", "q^4", "cos(q)", "sin(q)", "1/q", "1/q^2"};

struct FieldTerm {
    std::string_view name;
    double factor;
    int n, a, b;
};

constexpr std::array<FieldTerm, 12> kFieldTerms{{{"u", 1.0, 1, 0, 0}, {"u^2", 1.0, 2, 0, 0}, {"u^3", 1.0, 3, 0, 0}, {"u_x", 1.0, 1, 1, 0},
    {"u_xx", 1.0, 1, 2, 0}, {"u_xxx", 1.0, 1, 3, 0}, {"u_xxxx", 1.0, 1, 4, 0}, {"u*u_x", 1.0 / 2.0, 2, 1, 0}, {"u^2*u_x", 1.0 / 3.0, 3, 1, 0},
    {"u_t", 1.0, 1, 0, 1}, {"u_tt", 1.0, 1, 0, 2}, {"1", 1.0, 0, 0, 0}}};

int potential_index(std::string_view name) {
    const auto found = std::find(kPotentialTerms.begin(), kPotentialTerms.end(), name);
    if (found == kPotentialTerms.end()) throw std::runtime_error("unknown term " + std::string(name));
    return static_cast<int>(found - kPotentialTerms.begin());
}

const FieldTerm& field_term(std::string_view name) {
    const auto found = std::find_if(kFieldTerms.begin(), kFieldTerms.end(), [&](const FieldTerm& t) { return t.name == name; });
    if (found == kFieldTerms.end()) throw std::runtime_error("unknown term " + std::string(name));
    return *found;
}

Density read_density(Words& words, size_t k) {
    Density d;
    d.count = static_cast<size_t>(words.integer(1));
    d.size = k;
    d.centres = words.numbers(d.count * k);
    d.covariance = words.numbers(k * k);
    return d;
}

LinearKind read_linear(Words& words, bool trajectory) {
    LinearKind out;
    words.expect("terms");
    const int total = words.integer(1, 100);
    out.trained = words.integer(1, total);
    for (int i = 0; i < total; ++i) {
        out.terms.emplace_back(words.next());
        if (trajectory) potential_index(out.terms.back());
        else field_term(out.terms.back());
    }
    words.expect("structures");
    out.structures.resize(static_cast<size_t>(words.integer(1)));
    for (LinearStructure& s : out.structures) {
        s.lead = words.next();
        if (s.lead == "-") s.lead.clear();
        s.columns.resize(static_cast<size_t>(words.integer(1, total)));
        for (int& c : s.columns) c = words.integer(0, total - 1);
        s.count = words.integer(1, std::numeric_limits<int>::max());
        if (trajectory) s.density = read_density(words, s.columns.size());
    }
    words.expect("densities");
    const int densities = words.integer(0, 1000);
    if (trajectory && densities != out.trained + 1) throw std::runtime_error("the number of densities is wrong");
    for (int i = 0; i < densities; ++i) out.densities.push_back(read_density(words, 1));
    return out;
}

TreeStructure read_tree_structure(Words& words) {
    TreeStructure s;
    const std::string name(words.next());
    s.count = words.integer(0, std::numeric_limits<int>::max());
    s.tree = read_tree_head(words);
    s.tree.name = name;
    s.origin = "training";
    s.round_shares = words.numbers(static_cast<size_t>(s.tree.count));
    s.rows = static_cast<size_t>(words.integer(1));
    s.starts = words.numbers(s.rows * static_cast<size_t>(s.tree.count - s.tree.outer));
    return s;
}

TreeStructure combination(const std::string& name, const std::vector<const TreeStructure*>& atoms, const std::string& origin, bool equation) {
    TreeStructure out;
    const int outer = static_cast<int>(atoms.size()) - static_cast<int>(equation);
    int offset = outer;
    size_t slot = 0, inner = 0;
    std::vector<std::pair<const TreeStructure*, size_t>> moving;
    out.tree.name = name;
    out.origin = origin;
    out.tree.outer = outer;
    for (size_t i = 0; i < atoms.size(); ++i) {
        const Tree& tree = atoms[i]->tree;
        Sum part = tree.terms;
        shift(part, offset - tree.outer);
        part[0].index = static_cast<int>(i) - static_cast<int>(equation);
        out.tree.terms.push_back(std::move(part[0]));
        for (const int p : tree.phases) out.tree.phases.push_back(p + offset - tree.outer);
        const int own = tree.count - tree.outer;
        offset += own;
        inner += static_cast<size_t>(own);
        if (own > 0) moving.emplace_back(atoms[i], slot++);
        if (static_cast<int>(i) >= static_cast<int>(equation)) out.round_shares.push_back(equation ? 0.0 : atoms[i]->round_shares[0]);
    }
    for (const TreeStructure* a : atoms)
        out.round_shares.insert(out.round_shares.end(), a->round_shares.begin() + a->tree.outer, a->round_shares.end());
    out.tree.count = offset;
    out.rows = moving.empty() ? 1 : kStarts;
    out.starts.reserve(out.rows * inner);
    constexpr std::array<size_t, 4> stride{1, 37, 23, 51};
    if (moving.size() > stride.size()) throw std::runtime_error("too many terms with constants");
    for (size_t row = 0; row < out.rows; ++row)
        for (const auto& [atom, s] : moving) {
            const size_t k = static_cast<size_t>(atom->tree.count - atom->tree.outer);
            const size_t from = (row * stride[s] + 11 * s) % kStarts;
            if (atom->rows != kStarts) throw std::runtime_error("a term has the wrong number of starts");
            out.starts.insert(out.starts.end(), atom->starts.begin() + static_cast<std::ptrdiff_t>(from * k),
                              atom->starts.begin() + static_cast<std::ptrdiff_t>((from + 1) * k));
        }
    return out;
}

TreeKind read_trees(Words& words, bool equation) {
    TreeKind out;
    out.equation = equation;
    words.expect("atoms");
    std::vector<TreeStructure> atoms(static_cast<size_t>(words.integer(1, 10000)));
    for (TreeStructure& a : atoms) {
        a = read_tree_structure(words);
        if (a.tree.terms.size() != 1) throw std::runtime_error("a term with several parts");
    }
    words.expect("structures");
    const int trained = words.integer(1, 10000);
    for (int i = 0; i < trained; ++i) {
        out.structures.push_back(read_tree_structure(words));
        out.total += out.structures.back().count;
    }
    for (const char* label : {"terms", "library"}) {
        words.expect(label);
        const int sets = words.integer(0, 100000);
        for (int i = 0; i < sets; ++i) {
            const std::string name(words.next());
            std::vector<const TreeStructure*> parts(static_cast<size_t>(words.integer(1, 10)));
            for (auto& p : parts) p = &atoms[static_cast<size_t>(words.integer(0, static_cast<int>(atoms.size()) - 1))];
            out.structures.push_back(combination(name, parts, label, equation));
        }
    }
    return out;
}

// ---------------------------------------------------------------------------------------------------------------------
// Results
// ---------------------------------------------------------------------------------------------------------------------

// Further texts of a law for measured pairs; cartesian_laws_text describes them.
struct Texts {
    std::string shown, precise, letters;
};

struct Law {
    std::string structure, origin, formula;
    double score = 0.0, misfit = 0.0, log_prior = 0.0, explained = kNaN, chi_squared = kNaN;
    Vector constants;
    bool proposed = false;
    double cost = 0.0;            // trees: sum of squares of the last fit
    const Tree* tree = nullptr;   // trees: only while the result is made
    std::vector<int> structure_terms;  // trajectories
    Vector fitted;                // the constants in the units of the fit; trajectories: q(0), p(0) and the constants
    Texts texts;
    Sum terms;                    // measured pairs: for the deviations of the points
};

struct Options {
    int keep = 10;
    double weight = 0.5, rounding = kRounding;
    std::string_view proposals;
    cartesian_laws_progress progress = nullptr;
    void* user = nullptr;

    void report(double done) const {
        if (progress && progress(std::clamp(done, 0.0, 1.0), user) == 0) throw Cancelled();
    }
};

double log_prior(double prior, double q, double w) {
    const double pi = (1.0 - w) * prior + w * q;
    return pi > 0.0 ? std::log(pi) : -kInfinity;
}

}  // namespace

struct cartesian_laws_state {
    LinearKind trajectory, field;
    std::map<std::string, TreeKind, std::less<>> trees;
};

struct cartesian_laws_result {
    std::string kind;
    std::vector<Law> laws;
    int fitted = 0, close = 0, unused = 0;
    double offset = 0.0;
    bool more_close = false;       // further laws were as close before their last fit
    double pattern = 0.0;          // standard normal deviate of the correlation between neighbouring deviations from the first law
    double excess = 0.0;           // the same for the size of the deviations, given uncertainties
    bool beyond_rounding = false;  // points of the corpora: the deviations are larger than the rounding
    size_t few_points = 0;
    int suspect = -1;              // measured pairs: the point without which another law or a much better fit would result
    double suspect_x = 0.0, suspect_y = 0.0;
    std::string suspect_structure, suspect_formula;
    Texts suspect_texts;
    bool described = false;
    std::string notice, json;
};

namespace {

using Result = cartesian_laws_result;

std::string quoted(const std::string& text) {
    std::string out = "\"";
    for (const char ch : text) {
        if (ch == '"' || ch == '\\') out += '\\';
        out += static_cast<unsigned char>(ch) < ' ' ? ' ' : ch;
    }
    return out + "\"";
}

// Sorts and cuts the list; `conclude` writes the texts when the ranking has filled in the rest.
std::unique_ptr<Result> finish(std::string kind, std::vector<Law> laws, int fitted, int unused, const Options& options, double offset = 0.0) {
    auto out = std::make_unique<Result>();
    std::erase_if(laws, [](const Law& l) { return !std::isfinite(l.score); });
    std::sort(laws.begin(), laws.end(), [](const Law& a, const Law& b) { return std::tie(a.score, a.structure) < std::tie(b.score, b.structure); });
    for (const Law& l : laws) out->close += static_cast<int>(l.score - laws[0].score < kMargin);
    if (laws.size() > static_cast<size_t>(options.keep)) laws.resize(static_cast<size_t>(options.keep));
    out->kind = std::move(kind);
    out->laws = std::move(laws);
    out->fitted = fitted;
    out->unused = unused;
    out->offset = offset;
    return out;
}

std::string percent(double share) { return std::to_string(static_cast<int>(std::floor(100.0 * std::max(share, 0.0)))) + " %"; }

// Correlation of neighbouring deviations in units of its standard deviation for independent ones.
double deviate(const Vector& r) {
    const double square = dot(r.data(), r.data(), r.size());
    return square > 0.0 ? dot(r.data(), r.data() + 1, r.size() - 1) / square * std::sqrt(static_cast<double>(r.size())) : 0.0;
}

// Standard normal deviate of a sum of squares by the approximation of Wilson and Hilferty.
double excess_of(double chi_squared, double degrees) {
    const double spread = 2.0 / (9.0 * degrees);
    return (std::cbrt(chi_squared / degrees) - (1.0 - spread)) / std::sqrt(spread);
}

// Sentences for the user, the gravest first; empty if there is nothing to say.
void write_notice(Result& r) {
    std::string& out = r.notice;
    const auto say = [&](const std::string& sentence) { out += (out.empty() ? "" : " ") + sentence; };
    if (r.laws.empty()) return say("No law could be fitted.");
    const Law& first = r.laws[0];
    const bool measured = r.kind == "measured", trajectory = r.kind == "trajectory";
    r.described = !(r.excess > kAlarm || r.pattern > kAlarm || r.beyond_rounding) && (measured || !(first.explained < kPoor));
    if (r.excess > kAlarm)
        say("The first law does not describe the data: its deviations are " + shorter(std::sqrt(first.chi_squared)) +
            " times the given uncertainties. Either the uncertainties are too small, or the list has no law for these data.");
    else if (r.beyond_rounding)
        say("The list has no law for these data: the deviations from the first one are larger than the rounding of the points.");
    else if ((trajectory || r.kind == "field") && first.explained < kPoor)
        say("No law of the list describes these data: the first one explains " + percent(first.explained) + " of the variation." +
            (trajectory ? " The method expects p = dq/dt in the units of q and t, and no friction." : ""));
    else if (r.pattern > kAlarm)
        say("The deviations from the first law follow a pattern. The list may have no law for these data.");
    else if (measured && first.structure == "C")
        say("The data show no clear dependence on x.");
    if (measured && first.explained < kPoor && first.structure != "C") say("The first law explains " + percent(first.explained) + " of the variation of y.");
    if (r.suspect >= 0)
        say("Check the point (" + shortest(r.suspect_x) + ", " + shortest(r.suspect_y) + "). It " +
            (r.suspect_structure == first.structure ? "lies far from the first law." : "decides the choice: without it another law is first."));
    if (r.few_points)
        say(std::to_string(r.few_points) + " points are few. Another law can be the right one.");
    if (r.close > 1)
        say(std::string("The data do not separate ") + (r.more_close ? "at least " : "the first ") + std::to_string(r.close) + " laws." +
            (static_cast<size_t>(r.close) > r.laws.size() ? " The list has " + std::to_string(r.laws.size()) + "." : ""));
}

// The conditions of the sentences, each for itself: a later one is set although only the gravest is said.
unsigned signs_of(const Result& r) {
    if (r.laws.empty()) return CARTESIAN_LAWS_NONE;
    const Law& first = r.laws[0];
    const bool measured = r.kind == "measured", poor = first.explained < kPoor;
    const std::array<std::pair<bool, unsigned>, 11> all{{
        {r.excess > kAlarm, CARTESIAN_LAWS_EXCESS},
        {r.beyond_rounding, CARTESIAN_LAWS_BEYOND_ROUNDING},
        {!measured && poor, CARTESIAN_LAWS_UNEXPLAINED},
        {r.pattern > kAlarm, CARTESIAN_LAWS_PATTERN},
        {measured && first.structure == "C", CARTESIAN_LAWS_CONSTANT},
        {measured && first.structure != "C" && poor, CARTESIAN_LAWS_LITTLE_EXPLAINED},
        {r.few_points > 0, CARTESIAN_LAWS_FEW_POINTS},
        {r.close > 1, CARTESIAN_LAWS_NOT_SEPARATED},
        {r.close > 1 && r.more_close, CARTESIAN_LAWS_MORE_CLOSE},
        {r.suspect >= 0, CARTESIAN_LAWS_SUSPECT},
        {r.suspect >= 0 && r.suspect_structure == first.structure, CARTESIAN_LAWS_SUSPECT_SAME},
    }};
    unsigned out = 0;
    for (const auto& [holds, sign] : all) out |= holds ? sign : 0U;
    return out;
}

std::unique_ptr<Result> conclude(std::unique_ptr<Result> out) {
    write_notice(*out);
    std::string& j = out->json;
    j = "{\"kind\":" + quoted(out->kind) + ",\"fitted\":" + std::to_string(out->fitted) + ",\"close\":" + std::to_string(out->close) +
        ",\"unused_proposals\":" + std::to_string(out->unused) + ",\"offset\":" + exact(out->offset) + ",\"described\":" + (out->described ? "true" : "false") +
        ",\"notice\":" + quoted(out->notice);
    if (out->suspect >= 0)
        j += ",\"suspect\":{\"index\":" + std::to_string(out->suspect) + ",\"x\":" + exact(out->suspect_x) + ",\"y\":" + exact(out->suspect_y) +
             ",\"structure\":" + quoted(out->suspect_structure) + ",\"formula\":" + quoted(out->suspect_formula) + "}";
    j += ",\"laws\":[";
    for (size_t i = 0; i < out->laws.size(); ++i) {
        const Law& l = out->laws[i];
        j += (i ? "," : "") + std::string("{\"structure\":") + quoted(l.structure) + ",\"origin\":" + quoted(l.origin) + ",\"formula\":" +
             quoted(l.formula) + ",\"score\":" + exact(l.score) + ",\"misfit\":" + exact(l.misfit) + ",\"explained\":" + exact(l.explained) +
             ",\"chi_squared\":" + exact(l.chi_squared) + ",\"log_prior\":" + exact(l.log_prior) +
             ",\"proposed\":" + (l.proposed ? "true" : "false") + ",\"constants\":[";
        for (size_t k = 0; k < l.constants.size(); ++k) j += (k ? "," : "") + exact(l.constants[k]);
        j += "]}";
    }
    j += "]}";
    return out;
}

// ---------------------------------------------------------------------------------------------------------------------
// Sets of terms: priors
// ---------------------------------------------------------------------------------------------------------------------

using Key = std::pair<std::string, std::vector<int>>;

struct Entry {
    Key key;
    std::string origin;
    double prior = 0.0, q = 0.0;
    const Density* density = nullptr;
};

struct LinearProposals {
    std::map<Key, double> q;
    int unused = 0;
};

// Lines "S log_probability lead k terms" and "U".
LinearProposals read_linear_proposals(const LinearKind& data, std::string_view text) {
    LinearProposals out;
    Words words(text);
    while (words.more()) {
        const std::string_view tag = words.next();
        if (tag == "U") {
            ++out.unused;
            continue;
        }
        if (tag != "S") throw std::runtime_error("a proposal of another kind");
        const double log_probability = words.number();
        std::string lead(words.next());
        if (lead == "-") lead.clear();
        std::vector<int> columns(static_cast<size_t>(words.integer(1, 20)));
        bool known = true;
        for (int& c : columns) {
            const auto found = std::find(data.terms.begin(), data.terms.end(), words.next());
            known = known && found != data.terms.end();
            c = static_cast<int>(found - data.terms.begin());
        }
        if (!known) {
            ++out.unused;
            continue;
        }
        std::sort(columns.begin(), columns.end());
        out.q[{lead, columns}] += std::exp(std::min(log_probability, 0.0));
    }
    return out;
}

std::vector<Key> combinations(const LinearKind& data, const std::vector<std::string>& leads, int n) {
    std::vector<Key> out;
    for (const std::string& lead : leads) {
        std::vector<int> chosen;
        const auto extend = [&](const auto& self, int from) -> void {
            for (int j = from; j < n; ++j) {
                if (data.terms[static_cast<size_t>(j)] == lead) continue;
                chosen.push_back(j);
                out.emplace_back(lead, chosen);
                if (static_cast<int>(chosen.size()) < kMaxCombined) self(self, j + 1);
                chosen.pop_back();
            }
        };
        extend(extend, 0);
    }
    return out;
}

std::vector<Entry> linear_entries(const LinearKind& data, const std::vector<std::string>& leads, const std::map<Key, double>& proposed) {
    const double unseen = data.rule.unseen;
    const std::vector<Key> near = combinations(data, leads, data.trained), all = combinations(data, leads, static_cast<int>(data.terms.size()));
    const std::set<Key> near_set(near.begin(), near.end());
    const size_t far = all.size() - near.size();
    std::map<Key, const LinearStructure*> seen;
    std::set<Key> keys(all.begin(), all.end());
    int total = 0;
    for (const LinearStructure& s : data.structures) {
        seen[{s.lead, s.columns}] = &s;
        keys.insert({s.lead, s.columns});
        total += s.count;
    }
    for (const auto& [key, q] : proposed) keys.insert(key);
    std::vector<Entry> out;
    for (const Key& key : keys) {
        Entry e;
        e.key = key;
        const auto found = seen.find(key);
        const bool combined = near_set.contains(key);
        e.origin = found != seen.end() ? "training" : combined ? "terms" : "proposal";
        if (found != seen.end()) {
            e.prior = (1.0 - unseen) * found->second->count / total;
            if (found->second->density.count) e.density = &found->second->density;
        }
        if (combined) {
            e.prior += kShareOfTerms * unseen / static_cast<double>(near.size());
        } else if (found == seen.end() && key.second.back() >= data.trained && key.second.size() <= static_cast<size_t>(kMaxCombined)) {
            e.prior += (1.0 - kShareOfTerms) * unseen / static_cast<double>(far);
            e.origin = "library";
        }
        const auto q = proposed.find(key);
        e.q = q == proposed.end() ? 0.0 : q->second;
        out.push_back(std::move(e));
    }
    return out;
}

std::string joined(const LinearKind& data, const std::vector<int>& columns) {
    std::string out;
    for (const int c : columns) out += (out.empty() ? "" : " + ") + data.terms[static_cast<size_t>(c)];
    return out;
}

// ---------------------------------------------------------------------------------------------------------------------
// Fields
// ---------------------------------------------------------------------------------------------------------------------

// Samples of the derivative of (1 - s^2)^6, multiplied by (-1)^order / (half-width step)^order.
Vector bump(int order, double step) {
    Vector poly(2 * kBumpPower + 1, 0.0);
    double binomial = 1.0;
    for (int k = 0; k <= kBumpPower; ++k) {
        poly[static_cast<size_t>(2 * k)] = k % 2 ? -binomial : binomial;
        binomial = binomial * (kBumpPower - k) / (k + 1);
    }
    for (int d = 0; d < order; ++d) {
        for (size_t i = 1; i < poly.size(); ++i) poly[i - 1] = static_cast<double>(i) * poly[i];
        poly.pop_back();
    }
    const double scale = (order % 2 ? -1.0 : 1.0) / std::pow(kBumpHalfWidth * step, order);
    Vector out;
    for (int i = -kBumpHalfWidth; i <= kBumpHalfWidth; ++i) {
        const double s = static_cast<double>(i) / kBumpHalfWidth;
        double value = 0.0;
        for (size_t j = poly.size(); j-- > 0;) value = value * s + poly[j];
        out.push_back(value * scale);
    }
    return out;
}

Vector weak_column(const FieldTerm& term, const double* u, int nt, int nx, double dt, double dx) {
    const Vector wx = bump(term.a, dx), wt = bump(term.b, dt);
    std::vector<int> centres_x, centres_t;
    for (int c = kBumpHalfWidth; c < nx - kBumpHalfWidth; c += kBumpStride) centres_x.push_back(c);
    for (int c = kBumpHalfWidth; c < nt - kBumpHalfWidth; c += kBumpStride) centres_t.push_back(c);
    const size_t width = centres_x.size();
    Vector partial(static_cast<size_t>(nt) * width, 0.0);
    for (int row = 0; row < nt; ++row)
        for (size_t c = 0; c < width; ++c) {
            double s = 0.0;
            for (int i = -kBumpHalfWidth; i <= kBumpHalfWidth; ++i) {
                const double v = u[static_cast<size_t>(row) * static_cast<size_t>(nx) + static_cast<size_t>(centres_x[c] + i)];
                s += wx[static_cast<size_t>(i + kBumpHalfWidth)] * (term.n == 0 ? 1.0 : power(v, term.n));
            }
            partial[static_cast<size_t>(row) * width + c] = s;
        }
    Vector out;
    for (const int t : centres_t)
        for (size_t c = 0; c < width; ++c) {
            double s = 0.0;
            for (int i = -kBumpHalfWidth; i <= kBumpHalfWidth; ++i)
                s += wt[static_cast<size_t>(i + kBumpHalfWidth)] * partial[static_cast<size_t>(t + i) * width + c];
            out.push_back(term.factor * s);
        }
    return out;
}

std::unique_ptr<Result> rank_field(const LinearKind& data, int nt, int nx, double dt, double dx, const double* u, const Options& options) {
    if (nt < 33 || nx < 33) throw std::runtime_error("a field needs at least 33 values in each direction");
    if (nt > 10000 || nx > 10000) throw std::runtime_error("the field is too large");
    if (!(dt > 0.0) || !(dx > 0.0) || !std::isfinite(dt) || !std::isfinite(dx)) throw std::runtime_error("the steps of the grid have to be positive");
    if (!std::all_of(u, u + static_cast<size_t>(nt) * static_cast<size_t>(nx), [](double v) { return std::isfinite(v); }))
        throw std::runtime_error("a value of the field is not finite");
    const LinearProposals proposed = read_linear_proposals(data, options.proposals);
    const double w = options.proposals.empty() ? 0.0 : options.weight;
    std::vector<Vector> columns;
    for (size_t i = 0; i < data.terms.size(); ++i) {
        options.report(0.9 * static_cast<double>(i) / static_cast<double>(data.terms.size()));
        columns.push_back(weak_column(field_term(data.terms[i]), u, nt, nx, dt, dx));
    }
    const std::map<std::string, Vector> leads{{"u_t", weak_column(field_term("u_t"), u, nt, nx, dt, dx)}, {"u_tt", weak_column(field_term("u_tt"), u, nt, nx, dt, dx)}};
    const std::vector<Entry> entries = linear_entries(data, {"u_t", "u_tt"}, proposed.q);
    std::vector<Law> laws;
    for (const Entry& e : entries) {
        const Vector& y = leads.at(e.key.first);
        const size_t n = y.size(), k = e.key.second.size();
        const double mean = std::accumulate(y.begin(), y.end(), 0.0) / static_cast<double>(n);
        double total = 0.0;
        for (const double v : y) total += (v - mean) * (v - mean);
        Vector matrix, residual = y;
        for (const int c : e.key.second) matrix.insert(matrix.end(), columns[static_cast<size_t>(c)].begin(), columns[static_cast<size_t>(c)].end());
        LeastSquares fit = orthogonalize(matrix, k, n, residual.data());
        const double prior = log_prior(e.prior, e.q, w);
        if (!fit.usable || !(total > 0.0) || prior == -kInfinity) continue;
        Law law;
        law.misfit = dot(residual.data(), residual.data(), n) / total;
        law.explained = 1.0 - law.misfit;
        law.score = static_cast<double>(n) * std::log(std::max(law.misfit, kFieldFloor)) +
                    data.rule.kappa * std::log(static_cast<double>(n)) * static_cast<double>(k) - 2.0 * data.rule.lam * prior;
        law.structure = e.key.first + " = " + joined(data, e.key.second);
        law.origin = e.origin;
        law.log_prior = prior;
        law.proposed = e.q > 0.0;
        for (size_t i = 0; i < k; ++i) {
            const double c = fit.coefficients[i];
            const std::string& name = data.terms[static_cast<size_t>(e.key.second[i])];
            law.formula += (i ? (std::signbit(c) ? " - " : " + ") : (std::signbit(c) ? "-" : "")) + shortest(std::abs(c)) + (name == "1" ? "" : "*" + name);
        }
        law.formula = e.key.first + " = " + law.formula;
        law.constants = std::move(fit.coefficients);
        laws.push_back(std::move(law));
    }
    options.report(1.0);
    return conclude(finish("field", std::move(laws), static_cast<int>(entries.size()), proposed.unused, options));
}

// ---------------------------------------------------------------------------------------------------------------------
// Trajectories
// ---------------------------------------------------------------------------------------------------------------------

constexpr size_t kMostUnknowns = 2 + 20;

double potential_value(int term, double q) {
    switch (term) {
        case 0: return q;
        case 1: return q * q;
        case 2: return q * q * q;
        case 3: return (q * q) * (q * q);
        case 4: return std::cos(q);
        case 5: return std::sin(q);
        case 6: return 1.0 / q;
        default: return (1.0 / q) * (1.0 / q);
    }
}

struct TrajectoryData {
    const double *t, *q, *p;
    size_t n;
    Vector steps;
    double rounding;
};

Vector time_steps(const double* t, size_t n) {
    const double step = (t[n - 1] - t[0]) / static_cast<double>(n - 1);
    double largest = 0.0;
    Vector out(n - 1);
    for (size_t i = 0; i + 1 < n; ++i) {
        out[i] = t[i + 1] - t[i];
        if (!(out[i] > 0.0)) throw std::runtime_error("the times have to increase");
        largest = std::max(largest, std::abs(t[i + 1] - t[0] - step * static_cast<double>(i + 1)));
    }
    if (largest <= 1e-3 * step) std::fill(out.begin(), out.end(), step);
    return out;
}

struct Progress {
    double deviance = kInfinity, worst = 0.0;
    Vector normal, gradient;
};

// Deviance over the first `count` points with the Gauss-Newton matrix and gradient; constants of the terms follow q(0) and p(0) in theta.
// `deviations`, if not null, receives those of q and p.
Progress evaluate(const TrajectoryData& data, const std::vector<int>& terms, const Vector& theta, size_t count,
                  std::array<Vector, 2>* deviations = nullptr) {
    static const double cube = std::pow(2.0, 1.0 / 3.0);
    static const double w1 = 1.0 / (2.0 - cube), w0 = -cube / (2.0 - cube);
    static const std::array<double, 4> yoshida_c{0.5 * w1, 0.5 * (w0 + w1), 0.5 * (w0 + w1), 0.5 * w1};
    static const std::array<double, 4> yoshida_d{w1, w0, w1, 0.0};
    const size_t k = terms.size(), size = k + 2;
    std::array<double, kMostUnknowns> dq{}, dp{}, slope{};
    dq[0] = dp[1] = 1.0;
    double q = theta[0], p = theta[1];
    const bool waves = std::any_of(terms.begin(), terms.end(), [](int t) { return t == 4 || t == 5; });
    std::array<double, 2> square{};
    std::array<Vector, 2> normal{Vector(size * size, 0.0), Vector(size * size, 0.0)}, gradient{Vector(size, 0.0), Vector(size, 0.0)};
    for (size_t i = 0; i < count; ++i) {
        if (i) {
            const double h = data.steps[i - 1] / kSubsteps;
            for (int sub = 0; sub < kSubsteps; ++sub)
                for (size_t stage = 0; stage < 4; ++stage) {
                    const double a = yoshida_c[stage] * h;
                    q += a * p;
                    for (size_t j = 0; j < size; ++j) dq[j] += a * dp[j];
                    if (stage == 3) continue;
                    const double b = yoshida_d[stage] * h;
                    const double s = waves ? std::sin(q) : 0.0, c = waves ? std::cos(q) : 0.0;
                    double force = 0.0, stiffness = 0.0;
                    for (size_t j = 0; j < k; ++j) {
                        double first = 0.0, second = 0.0;
                        switch (terms[j]) {
                            case 0: first = 1.0; break;
                            case 1: first = 2.0 * q; second = 2.0; break;
                            case 2: first = 3.0 * q * q; second = 6.0 * q; break;
                            case 3: first = 4.0 * q * (q * q); second = 12.0 * (q * q); break;
                            case 4: first = -s; second = -c; break;
                            case 5: first = c; second = -s; break;
                            case 6: { const double r = 1.0 / q; first = -r * r; second = 2.0 * r * r * r; break; }
                            default: { const double r = 1.0 / q, r2 = r * r; first = -2.0 * r2 * r; second = 6.0 * r2 * r2; break; }
                        }
                        slope[j] = first;
                        force += theta[2 + j] * first;
                        stiffness += theta[2 + j] * second;
                    }
                    p -= b * force;
                    for (size_t j = 0; j < size; ++j) dp[j] -= b * stiffness * dq[j];
                    for (size_t j = 0; j < k; ++j) dp[2 + j] -= b * slope[j];
                }
        }
        const std::array<double, 2> r{q - data.q[i], p - data.p[i]};
        if (!std::isfinite(r[0]) || !std::isfinite(r[1])) return {};
        for (size_t channel = 0; channel < 2; ++channel) {
            const auto& d = channel ? dp : dq;
            square[channel] += r[channel] * r[channel];
            if (deviations) (*deviations)[channel].push_back(r[channel]);
            for (size_t a = 0; a < size; ++a) {
                gradient[channel][a] += d[a] * r[channel];
                for (size_t b = 0; b <= a; ++b) normal[channel][a * size + b] += d[a] * d[b];
            }
        }
    }
    Progress out;
    out.normal.assign(size * size, 0.0);
    out.gradient.assign(size, 0.0);
    out.deviance = 0.0;
    for (size_t channel = 0; channel < 2; ++channel) {
        const double mean = square[channel] / static_cast<double>(count);
        const double variance = mean + data.rounding * data.rounding;
        out.worst = std::max(out.worst, mean);
        out.deviance += static_cast<double>(count) * std::log(variance);
        for (size_t a = 0; a < size; ++a) {
            out.gradient[a] += gradient[channel][a] / variance;
            for (size_t b = 0; b <= a; ++b) out.normal[a * size + b] += normal[channel][a * size + b] / variance;
        }
    }
    for (size_t a = 0; a < size; ++a)
        for (size_t b = 0; b < a; ++b) out.normal[b * size + a] = out.normal[a * size + b];
    const auto finite = [](const Vector& v) { return std::all_of(v.begin(), v.end(), [](double x) { return std::isfinite(x); }); };
    if (!std::isfinite(out.deviance) || !finite(out.normal) || !finite(out.gradient)) return {};
    return out;
}

struct TrajectoryFit {
    Vector theta, constants, covariance;
    double deviance = kInfinity, log_volume = 0.0, misfit = 0.0;
};

bool fit_trajectory(const TrajectoryData& data, const std::vector<int>& terms, TrajectoryFit& out) {
    const size_t k = terms.size(), size = k + 2, n = data.n;
    Vector columns((k + 1) * n, 1.0), energy(n);
    for (size_t i = 0; i < n; ++i) {
        energy[i] = 0.5 * (data.p[i] * data.p[i]);
        for (size_t j = 0; j < k; ++j) columns[(j + 1) * n + i] = -potential_value(terms[j], data.q[i]);
    }
    const LeastSquares start = orthogonalize(columns, k + 1, n, energy.data());
    if (!start.usable) return false;
    Vector theta{data.q[0], data.p[0]};
    theta.insert(theta.end(), start.coefficients.begin() + 1, start.coefficients.end());
    Progress state;
    for (const double share : kStages) {
        const size_t count = std::min(n, std::max<size_t>(4, static_cast<size_t>(std::ceil(share * static_cast<double>(n)))));
        state = evaluate(data, terms, theta, count);
        double damping = 1e-3;
        int stalled = 0;
        bool active = std::isfinite(state.deviance);
        for (int iteration = 0; iteration < kTrajectoryIterations && active; ++iteration) {
            Vector a = state.normal, step(size);
            for (size_t j = 0; j < size; ++j) {
                a[j * size + j] += damping * (state.normal[j * size + j] + 1e-12);
                step[j] = -state.gradient[j];
            }
            Vector moved = theta;
            Progress fresh;
            if (solve(a, step)) {
                for (size_t j = 0; j < size; ++j) moved[j] += step[j];
                fresh = evaluate(data, terms, moved, count);
            }
            const bool better = fresh.deviance < state.deviance;
            const double gain = better ? state.deviance - fresh.deviance : 0.0;
            if (better) {
                theta = std::move(moved);
                state = std::move(fresh);
            }
            damping = better ? std::max(damping * 0.1, 1e-10) : damping * 10.0;
            stalled = gain > 1e-4 ? 0 : stalled + 1;
            active = stalled < 3 && damping < 1e8;
        }
    }
    if (!std::isfinite(state.deviance)) return false;
    Vector scale(size), factor(size * size);
    for (size_t j = 0; j < size; ++j) scale[j] = std::sqrt(state.normal[j * size + j]);
    for (size_t a = 0; a < size; ++a)
        for (size_t b = 0; b < size; ++b) factor[a * size + b] = state.normal[a * size + b] / (scale[a] * scale[b]);
    if (!cholesky(factor, size)) return false;
    const Vector inverse = invert_triangle(factor, size);
    out.log_volume = 0.0;
    for (size_t j = 0; j < size; ++j) out.log_volume -= std::log(factor[j * size + j]) + std::log(scale[j]);
    out.covariance.assign(k * k, 0.0);
    for (size_t a = 0; a < k; ++a)
        for (size_t b = 0; b < k; ++b) {
            double v = 0.0;
            for (size_t i = 0; i < size; ++i) v += inverse[i * size + a + 2] * inverse[i * size + b + 2];
            out.covariance[a * k + b] = v / (scale[a + 2] * scale[b + 2]);
        }
    out.theta = theta;
    out.constants.assign(theta.begin() + 2, theta.end());
    out.deviance = state.deviance;
    out.misfit = std::sqrt(state.worst);
    return true;
}

// ln of the mean over the centres of the normal density of x; -infinity if the covariance is not positive.
double log_mixture(const double* x, const Density& d, const Vector& extra) {
    const size_t k = d.size;
    Vector factor = d.covariance;
    for (size_t i = 0; i < k * k; ++i) factor[i] += extra[i];
    if (!cholesky(factor, k)) return -kInfinity;
    Vector exponents(d.count), z(k);
    double top = -kInfinity;
    for (size_t m = 0; m < d.count; ++m) {
        double e = 0.0;
        for (size_t i = 0; i < k; ++i) {
            double v = x[i] - d.centres[m * k + i];
            for (size_t j = 0; j < i; ++j) v -= factor[i * k + j] * z[j];
            z[i] = v / factor[i * k + i];
            e += z[i] * z[i];
        }
        exponents[m] = -0.5 * e;
        top = std::max(top, exponents[m]);
    }
    double sum = 0.0, diagonal = 0.0;
    for (const double e : exponents) sum += std::exp(e - top);
    for (size_t i = 0; i < k; ++i) diagonal += std::log(factor[i * k + i]);
    return top + std::log(sum / static_cast<double>(d.count)) - diagonal - 0.5 * static_cast<double>(k) * std::log(2.0 * kPi);
}

double occam(const LinearKind& data, const Entry& e, const TrajectoryFit& fit) {
    const size_t k = fit.constants.size();
    double density = 0.0;
    if (e.density) {
        density = log_mixture(fit.constants.data(), *e.density, fit.covariance);
    } else {
        for (size_t i = 0; i < k; ++i) {
            const int term = e.key.second[i];
            const Vector own{fit.covariance[i * k + i]};
            const double every = log_mixture(&fit.constants[i], data.densities.back(), own);
            if (term >= data.trained) {
                density += every;
                continue;
            }
            // in a new structure a term can have a sign or size that it never has in training
            const double a = std::log(1.0 - kOutside) + log_mixture(&fit.constants[i], data.densities[static_cast<size_t>(term)], own);
            const double b = std::log(kOutside) + every, top = std::max(a, b);
            density += top == -kInfinity ? top : top + std::log(std::exp(a - top) + std::exp(b - top));
        }
    }
    return -2.0 * (density + fit.log_volume + 0.5 * static_cast<double>(k) * std::log(2.0 * kPi));
}

// (unexplained share, pattern) of a law: the worse one of q, compared with its variance, and p, compared with its mean square, because a
// constant p is a motion. Deviations at the level of rounding count as 0, and so do those below kNegligible of the variation: in large units
// they are errors of the integration.
std::pair<double, double> unexplained(const TrajectoryData& data, const std::vector<int>& terms, const Vector& theta) {
    std::array<Vector, 2> deviations;
    evaluate(data, terms, theta, data.n, &deviations);
    double share = 0.0, pattern = 0.0;
    const double mean = std::accumulate(data.q, data.q + data.n, 0.0) / static_cast<double>(data.n);
    for (const size_t which : {size_t{0}, size_t{1}}) {
        const Vector& r = deviations[which];
        double total = 0.0;
        for (size_t i = 0; i < data.n; ++i) total += which ? data.p[i] * data.p[i] : (data.q[i] - mean) * (data.q[i] - mean);
        const double square = dot(r.data(), r.data(), data.n);
        if (square <= std::max(10.0 * (data.rounding * data.rounding) * static_cast<double>(data.n), kNegligible * total)) continue;
        share = std::max(share, total > 0.0 ? square / total : kInfinity);
        pattern = std::max(pattern, deviate(r));
    }
    return {share, pattern};
}

std::unique_ptr<Result> rank_trajectory(const LinearKind& kind, int count, const double* t, const double* q, const double* p, const Options& options) {
    if (count < kFewestTimes) throw std::runtime_error("a trajectory needs at least " + std::to_string(kFewestTimes) + " points");
    if (count > kMaxPoints) throw std::runtime_error("more than " + std::to_string(kMaxPoints) + " points");
    const size_t n = static_cast<size_t>(count);
    for (const double* column : {t, q, p})
        if (!std::all_of(column, column + n, [](double v) { return std::isfinite(v); })) throw std::runtime_error("a coordinate is not finite");
    const TrajectoryData data{t, q, p, n, time_steps(t, n), options.rounding};
    const LinearProposals proposed = read_linear_proposals(kind, options.proposals);
    const double w = options.proposals.empty() ? 0.0 : options.weight;
    const std::vector<Entry> entries = linear_entries(kind, {""}, proposed.q);
    const bool one_sign = std::all_of(q, q + n, [](double v) { return v > 0.0; }) || std::all_of(q, q + n, [](double v) { return v < 0.0; });
    std::vector<Law> laws;
    for (size_t i = 0; i < entries.size(); ++i) {
        options.report(static_cast<double>(i) / static_cast<double>(entries.size()));
        const Entry& e = entries[i];
        const double prior = log_prior(e.prior, e.q, w);
        std::vector<int> terms;
        for (const int c : e.key.second) terms.push_back(potential_index(kind.terms[static_cast<size_t>(c)]));
        if (prior == -kInfinity || (!one_sign && std::any_of(terms.begin(), terms.end(), [](int term) { return term >= 6; }))) continue;
        TrajectoryFit fit;
        if (!fit_trajectory(data, terms, fit)) continue;
        Law law;
        law.score = fit.deviance + kind.rule.kappa * occam(kind, e, fit) - 2.0 * kind.rule.lam * prior;
        law.misfit = fit.misfit;
        law.log_prior = prior;
        law.structure = "V = " + joined(kind, e.key.second);
        law.origin = e.origin;
        law.proposed = e.q > 0.0;
        law.formula = "H = 0.5*p^2";
        for (size_t j = 0; j < terms.size(); ++j) {
            const double c = fit.constants[j];
            const std::string& name = kind.terms[static_cast<size_t>(e.key.second[j])];
            law.formula += (std::signbit(c) ? " - " : " + ") + shortest(std::abs(c)) + (name[0] == '1' ? name.substr(1) : "*" + name);
        }
        law.constants = std::move(fit.constants);
        law.fitted = std::move(fit.theta);
        law.structure_terms = std::move(terms);
        laws.push_back(std::move(law));
    }
    options.report(1.0);
    auto out = finish("trajectory", std::move(laws), static_cast<int>(entries.size()), proposed.unused, options);
    for (Law& law : out->laws) {
        const auto [share, pattern] = unexplained(data, law.structure_terms, law.fitted);
        law.explained = 1.0 - share;
        if (&law == out->laws.data()) out->pattern = pattern;
    }
    return conclude(std::move(out));
}

// ---------------------------------------------------------------------------------------------------------------------
// Functions, derivatives, curves and measured pairs
// ---------------------------------------------------------------------------------------------------------------------

enum class Kind { function, derivative, curve, measured };

double squares(const Vector& r) {
    const double c = dot(r.data(), r.data(), r.size());
    return std::isfinite(c) ? c : kInfinity;
}

struct Lane {
    Vector p, r;
    double cost = kInfinity, lam = 1e-3;
    int stalled = 0;
    bool active = true;
};

// Levenberg-Marquardt from all starts in step, with central differences. A start that has reached `enough` rests; with first_only the
// first one ends the search.
template <class Residuals>
std::vector<Lane> descend(const Residuals& fn, const std::vector<Vector>& starts, double enough, int iterations, double typical, bool first_only) {
    std::vector<Lane> lanes;
    const size_t k = starts[0].size();
    double best = kInfinity;
    const auto smallest = [&] {
        best = kInfinity;
        for (const Lane& l : lanes) best = std::min(best, l.cost);
    };
    for (const Vector& s : starts) {
        Lane l;
        l.p = s;
        l.r = fn(s);
        l.cost = squares(l.r);
        l.active = std::isfinite(l.cost);
        lanes.push_back(std::move(l));
    }
    smallest();
    for (int iteration = 0; k > 0 && iteration < iterations; ++iteration) {
        if ((first_only && best <= enough) || std::none_of(lanes.begin(), lanes.end(), [&](const Lane& l) { return l.active && l.cost > enough; })) break;
        for (Lane& l : lanes) {
            if (!l.active || !(l.cost > enough)) continue;
            const size_t n = l.r.size();
            Vector jac(k * n);
            bool usable = true;
            for (size_t j = 0; j < k; ++j) {
                const double h = 1e-6 * std::max(typical, std::abs(l.p[j]));
                Vector up = l.p, down = l.p;
                up[j] += h;
                down[j] -= h;
                const Vector a = fn(up), b = fn(down);
                for (size_t i = 0; i < n; ++i) {
                    jac[j * n + i] = (a[i] - b[i]) / (2.0 * h);
                    usable = usable && std::isfinite(jac[j * n + i]);
                }
            }
            double fresh_cost = kInfinity;
            Vector moved = l.p, fresh;
            if (usable) {
                Vector normal(k * k), step(k);
                double largest = 0.0;
                for (size_t a = 0; a < k; ++a) {
                    step[a] = -dot(&jac[a * n], l.r.data(), n);
                    for (size_t b = 0; b < k; ++b) normal[a * k + b] = dot(&jac[a * n], &jac[b * n], n);
                    largest = std::max(largest, normal[a * k + a]);
                }
                for (size_t a = 0; a < k; ++a) normal[a * k + a] += l.lam * (normal[a * k + a] + 1e-9 * largest + 1e-300);
                if (solve(normal, step)) {
                    for (size_t a = 0; a < k; ++a) moved[a] += step[a];
                    fresh = fn(moved);
                    fresh_cost = squares(fresh);
                }
            }
            const bool better = fresh_cost < l.cost;
            const double gain = better ? l.cost - fresh_cost : 0.0;
            l.stalled = gain > 1e-5 * l.cost ? 0 : l.stalled + static_cast<int>(better);  // a refused step is no sign of the end
            if (better) {
                l.p = std::move(moved);
                l.r = std::move(fresh);
                l.cost = fresh_cost;
            }
            l.lam = better ? std::max(l.lam * 0.2, 1e-12) : l.lam * 6.0;
            l.active = usable && l.stalled < 3 && l.lam < 1e4;
        }
        smallest();
    }
    return lanes;
}

// The best end point. Of those within 0.1 % of the best, or below `enough`, the one with the smallest constants in units of `scale`.
template <class Residuals>
std::pair<Vector, double> refine(const Residuals& fn, const std::vector<Vector>& starts, const Vector& scale, double enough, int iterations, double typical) {
    const std::vector<Lane> lanes = descend(fn, starts, enough, iterations, typical, true);
    const size_t k = starts[0].size();
    double best = kInfinity;
    for (const Lane& l : lanes) best = std::min(best, l.cost);
    if (!std::isfinite(best)) return {lanes[0].p, kInfinity};
    const Lane* chosen = nullptr;
    double least = kInfinity;
    for (const Lane& l : lanes) {
        if (l.cost > std::max(enough, 1.001 * best)) continue;
        double size = 0.0;
        for (size_t j = 0; j < k; ++j) size += std::abs(l.p[j]) / scale[j];
        if (!chosen || size < least) {
            chosen = &l;
            least = size;
        }
    }
    return {chosen->p, chosen->cost};
}

class Fitter {
public:
    double sx = 1.0, sy = 1.0, offset = 0.0, floor = 0.0;
    size_t n;                   // points that count
    std::vector<size_t> order;  // place of each point in the input

    // `scaled`: x in the range of the corpora. `thin`: of measured pairs, kSearched of them, spread evenly over their order in x.
    Fitter(Kind kind, size_t count, const double* px, const double* py, const double* sigma, double rounding, bool scaled, bool thin)
        : n(count), kind_(kind), scaled_(scaled), rounding_(rounding), arena_(0) {
        floor = kFloorFactor * (rounding * rounding);
        order.resize(n);
        std::iota(order.begin(), order.end(), size_t{0});
        Vector xs(px, px + n), ys(py, py + n), ws;
        if (kind == Kind::measured) {
            const auto [low, high] = std::minmax_element(xs.begin(), xs.end());
            double largest = std::max(std::abs(*low), std::abs(*high)), top = 0.0;
            if (*high - *low < 0.25 * largest) {
                offset = std::accumulate(xs.begin(), xs.end(), 0.0) / static_cast<double>(n);
                largest = 0.0;
                for (const double v : xs) largest = std::max(largest, std::abs(v - offset));
            }
            for (const double v : ys) top = std::max(top, std::abs(v));
            sx = largest / 4.0;
            sy = top / 2.0;
            for (double& v : xs) v = (v - offset) / (scaled ? sx : 1.0);
            for (double& v : ys) v /= sy;
            if (sigma)
                for (size_t i = 0; i < n; ++i) ws.push_back(sy / sigma[i]);
        }
        if (kind != Kind::curve) std::stable_sort(order.begin(), order.end(), [&](size_t a, size_t b) { return xs[a] < xs[b]; });
        if (thin && kind == Kind::measured && n > kSearched) {
            std::vector<size_t> chosen;
            for (size_t i = 0; i < kSearched; ++i) chosen.push_back(order[(2 * i + 1) * n / (2 * kSearched)]);
            order = std::move(chosen);
            n = kSearched;
        }
        for (const size_t i : order) {
            x_.push_back(xs[i]);
            y_.push_back(ys[i]);
            if (!ws.empty()) weights_.push_back(ws[i]);
        }
        target_ = y_;
        // Measured pairs: a wave with less than two points per period on average can pass through any few points.
        if (kind == Kind::measured) limit_ = kPi * static_cast<double>(n - 1) / (x_.back() - x_.front());
        if (kind == Kind::derivative) {
            const double a = std::sqrt(3.0 / 7.0 - 2.0 / 7.0 * std::sqrt(6.0 / 5.0)), b = std::sqrt(3.0 / 7.0 + 2.0 / 7.0 * std::sqrt(6.0 / 5.0));
            const std::array<double, 4> nodes{-b, -a, a, b};
            for (size_t i = 0; i + 1 < n; ++i) {
                half_.push_back(0.5 * (x_[i + 1] - x_[i]));
                for (const double node : nodes) inner_.push_back(0.5 * (x_[i + 1] + x_[i]) + half_[i] * node);
            }
            const double mean = std::accumulate(y_.begin(), y_.end(), 0.0) / static_cast<double>(n);
            for (double& v : target_) v -= mean;
        } else if (!weights_.empty()) {
            for (size_t i = 0; i < n; ++i) target_[i] *= weights_[i];
        }
        arena_ = Arena(kind == Kind::derivative ? inner_.size() : n);
    }

    // The same problem in the same units, but the point no longer counts.
    Fitter without(size_t point) const {
        Fitter out = *this;
        out.left_out_ = static_cast<std::ptrdiff_t>(point);
        out.target_[point] = 0.0;
        --out.n;
        return out;
    }

    double deviance(double cost) const { return weights_.empty() ? static_cast<double>(n) * std::log(std::max(cost / static_cast<double>(n), floor)) : cost; }

    double least_deviance() const { return deviance(0.0); }

    double misfit(double cost) const { return std::sqrt(cost / total_weight()) * sy; }

    bool weighted() const { return !weights_.empty(); }
    double weight(size_t point) const { return weights_[point]; }
    const Vector& x() const { return x_; }

    // Deviations from a law with all constants given, in the order of x, divided by the uncertainties if there are any.
    Vector residuals(const Tree& tree, const Vector& c) const {
        if (kind_ == Kind::curve) return distances(tree, c);
        Vector out = model(tree, c);
        for (size_t i = 0; i < out.size(); ++i) out[i] = target_[i] - out[i];
        return out;
    }

    // Share of the variation of the points that a law with this sum of squares explains; 1 if it fits them to the rounding.
    double explained(double cost) const {
        const double weight = total_weight();
        if (cost / weight <= floor) return 1.0;
        double total = 0.0;
        for (const Vector* column : {&y_, &x_}) {
            if (column == &x_ && kind_ != Kind::curve) continue;
            double mean = 0.0;
            for (size_t i = 0; i < column->size(); ++i) mean += square_weight(i) * (*column)[i];
            mean /= weight;
            for (size_t i = 0; i < column->size(); ++i) total += square_weight(i) * ((*column)[i] - mean) * ((*column)[i] - mean);
        }
        return total > 0.0 ? 1.0 - cost / total : 0.0;
    }

    double range_of_y() const {
        const auto [low, high] = std::minmax_element(y_.begin(), y_.end());
        return *high - *low;
    }

    // All constants and the sum of squares; infinite if there is no fit. `start`: improve these constants.
    std::pair<Vector, double> fit(const TreeStructure& s, const Vector* start) const {
        const Tree& tree = s.tree;
        const size_t outer = static_cast<size_t>(tree.outer), m = static_cast<size_t>(tree.count) - outer;
        const double enough = start || !weights_.empty() ? 0.0 : 0.5 * floor * static_cast<double>(n);
        const int iterations = start ? 60 : 25;
        const auto row = [&](size_t i) { return Vector(s.starts.begin() + static_cast<std::ptrdiff_t>(i * m), s.starts.begin() + static_cast<std::ptrdiff_t>((i + 1) * m)); };
        if (kind_ == Kind::curve) {
            const auto fn = [&](const Vector& c) { return distances(tree, c); };
            std::vector<Vector> every;
            if (start) {
                every.push_back(*start);
            } else {
                for (size_t i = 0; i < s.rows; ++i) {
                    const Vector inner = row(i);
                    Vector c = linear(tree, inner).first;
                    c.insert(c.end(), inner.begin(), inner.end());
                    every.push_back(std::move(c));
                }
                if (!screen(every, fn)) return {{}, kInfinity};
            }
            Vector scale(static_cast<size_t>(tree.count), 0.0);
            for (const Vector& c : every)
                for (size_t j = 0; j < c.size(); ++j) scale[j] = std::max(scale[j], std::abs(c[j]));
            for (double& v : scale) v += 1e-9;
            return refine(fn, every, scale, enough, iterations, 1.0);
        }
        const auto projected = [&](const Vector& inner) { return linear(tree, inner).second; };
        std::vector<Vector> inner;
        if (start) {
            inner.emplace_back(start->begin() + tree.outer, start->end());
        } else {
            for (size_t i = 0; i < s.rows; ++i) inner.push_back(row(i));
            if (!screen(inner, projected)) return {{}, kInfinity};
        }
        Vector scale(m, 0.0);
        for (size_t i = 0; i < s.rows * m; ++i) scale[i % m] = std::max(scale[i % m], std::abs(s.starts[i]));
        for (double& v : scale) v += 1e-9;
        auto [end, cost] = refine(projected, inner, scale, enough, iterations, scaled_ ? 1.0 : 1e-30);
        if (!std::isfinite(cost)) return {{}, kInfinity};
        Vector c = linear(tree, end).first;
        c.insert(c.end(), end.begin(), end.end());
        return {std::move(c), cost};
    }

    // All constants of every refined start that ends at the level of rounding: laws of one structure that fit equally well.
    std::vector<Vector> basins(const TreeStructure& s) const {
        const Tree& tree = s.tree;
        const size_t m = static_cast<size_t>(tree.count - tree.outer);
        const double enough = 0.5 * floor * static_cast<double>(n);
        const auto distance = [&](const Vector& c) { return distances(tree, c); };
        const auto projected = [&](const Vector& inner) { return linear(tree, inner).second; };
        std::vector<Vector> rows, out;
        for (size_t i = 0; i < s.rows; ++i) {
            const Vector inner(s.starts.begin() + static_cast<std::ptrdiff_t>(i * m), s.starts.begin() + static_cast<std::ptrdiff_t>((i + 1) * m));
            Vector c = kind_ == Kind::curve ? linear(tree, inner).first : Vector{};
            c.insert(c.end(), inner.begin(), inner.end());
            rows.push_back(std::move(c));
        }
        if (!(kind_ == Kind::curve ? screen(rows, distance) : screen(rows, projected))) return out;
        for (const Lane& l : kind_ == Kind::curve ? descend(distance, rows, enough, 25, 1.0, false) : descend(projected, rows, enough, 25, 1.0, false)) {
            if (!(l.cost <= 2.0 * enough)) continue;
            Vector c = kind_ == Kind::curve ? Vector{} : linear(tree, l.p).first;
            c.insert(c.end(), l.p.begin(), l.p.end());
            out.push_back(std::move(c));
        }
        return out;
    }

    // Standard errors of all constants from the residuals linearized at c; infinite if they are not determined.
    Vector errors(const Tree& tree, const Vector& c, double cost) const {
        const size_t k = c.size();
        Vector jac(k * n), size(k), out(k, kInfinity);
        for (size_t j = 0; j < k; ++j) {
            const double h = 1e-6 * std::max(1.0, std::abs(c[j]));
            Vector up = c, down = c;
            up[j] += h;
            down[j] -= h;
            const Vector a = model(tree, up), b = model(tree, down);
            for (size_t i = 0; i < n; ++i) jac[j * n + i] = (a[i] - b[i]) / (2.0 * h);
            size[j] = std::sqrt(dot(&jac[j * n], &jac[j * n], n));
            if (!std::isfinite(size[j]) || !(size[j] > 0.0)) return out;
        }
        Vector normal(k * k);
        for (size_t a = 0; a < k; ++a)
            for (size_t b = 0; b < k; ++b) normal[a * k + b] = dot(&jac[a * n], &jac[b * n], n) / (size[a] * size[b]) + (a == b ? 1e-13 : 0.0);
        if (!cholesky(normal, k)) return out;
        const Vector inverse = invert_triangle(normal, k);
        const double variance = std::max(cost / static_cast<double>(n), rounding_ * rounding_);
        for (size_t j = 0; j < k; ++j) {
            double v = 0.0;
            for (size_t i = 0; i < k; ++i) v += inverse[i * k + j] * inverse[i * k + j];
            out[j] = std::sqrt(v * variance) / size[j];
        }
        return out;
    }

private:
    double square_weight(size_t i) const { return weights_.empty() ? 1.0 : weights_[i] * weights_[i]; }
    double total_weight() const { return weights_.empty() ? static_cast<double>(n) : dot(weights_.data(), weights_.data(), weights_.size()); }

    // Values of the outermost terms, one row per term.
    Vector columns(const Tree& tree, const Vector& c) const {
        const size_t p = tree.terms.size(), length = arena_.length(), n = x_.size();
        Vector out(p * n);
        const bool integral = kind_ == Kind::derivative;
        const size_t mark = arena_.mark();
        double* value = arena_.take();
        for (size_t j = 0; j < p; ++j) {
            term_value(tree.terms[j], c.data(), integral ? inner_.data() : x_.data(), y_.data(), integral, arena_, value);
            double* row = &out[j * n];
            if (!integral) {
                for (size_t i = 0; i < length; ++i) row[i] = weights_.empty() ? value[i] : value[i] * weights_[i];
                continue;
            }
            static const double heavy = (18.0 + std::sqrt(30.0)) / 36.0, light = (18.0 - std::sqrt(30.0)) / 36.0;
            double total = 0.0, mean = 0.0;
            row[0] = 0.0;
            for (size_t i = 0; i + 1 < n; ++i) {
                const double* v = value + 4 * i;
                total += (light * v[0] + heavy * v[1] + heavy * v[2] + light * v[3]) * half_[i];
                row[i + 1] = total;
                mean += total;
            }
            mean /= static_cast<double>(n);
            for (size_t i = 0; i < n; ++i) row[i] -= mean;
        }
        arena_.release(mark);
        return out;
    }

    // Best outermost coefficients for given constants inside, and the residuals (for curves of F itself).
    std::pair<Vector, Vector> linear(const Tree& tree, const Vector& inner) const {
        Vector c(static_cast<size_t>(tree.outer), 0.0);
        c.insert(c.end(), inner.begin(), inner.end());
        Vector values = columns(tree, c), residual = target_;
        const size_t n = x_.size();
        if (kind_ == Kind::measured && !(highest_frequency(tree.terms, c.data()) <= limit_)) std::fill(values.begin(), values.end(), kNaN);
        size_t p = tree.terms.size();
        if (left_out_ >= 0)
            for (size_t j = 0; j < p; ++j) values[j * n + static_cast<size_t>(left_out_)] = 0.0;
        if (kind_ == Kind::curve) {
            residual.assign(values.begin(), values.begin() + static_cast<std::ptrdiff_t>(n));
            values.erase(values.begin(), values.begin() + static_cast<std::ptrdiff_t>(n));
            for (double& v : values) v = -v;
            --p;
        }
        LeastSquares fit = orthogonalize(values, p, n, residual.data());
        if (!fit.usable) std::fill(residual.begin(), residual.end(), kNaN);
        return {std::move(fit.coefficients), std::move(residual)};
    }

    // F / |grad F| at the points of a curve.
    Vector distances(const Tree& tree, const Vector& c) const {
        Vector f(n), fx(n), fy(n);
        sum_with_slopes(tree.terms, c.data(), x_.data(), y_.data(), arena_, f.data(), fx.data(), fy.data());
        for (size_t i = 0; i < n; ++i) {
            const double g = std::sqrt(fx[i] * fx[i] + fy[i] * fy[i]);
            f[i] = g > 1e-9 ? f[i] / g : kNaN;
        }
        return f;
    }

    Vector model(const Tree& tree, const Vector& c) const {
        if (kind_ == Kind::curve) return distances(tree, c);
        const Vector values = columns(tree, c);
        const size_t n = x_.size();
        Vector out(n, 0.0);
        for (size_t j = 0; j < tree.terms.size(); ++j) add_scaled(out.data(), &values[j * n], c[j], n);
        return out;
    }

    // Keeps the best starts; false if none has a value.
    template <class Residuals>
    static bool screen(std::vector<Vector>& rows, const Residuals& fn) {
        std::vector<std::pair<double, size_t>> order;
        for (size_t i = 0; i < rows.size(); ++i) {
            const double cost = squares(fn(rows[i]));
            if (std::isfinite(cost)) order.emplace_back(cost, i);
        }
        std::sort(order.begin(), order.end());
        if (order.size() > static_cast<size_t>(kRefined)) order.resize(kRefined);
        std::vector<Vector> kept;
        for (const auto& [cost, i] : order) kept.push_back(rows[i]);
        rows = std::move(kept);
        return !rows.empty();
    }

    Kind kind_;
    bool scaled_;
    double rounding_, limit_ = kInfinity;
    std::ptrdiff_t left_out_ = -1;  // a point that does not count, for the search of a wrong one
    Vector x_, y_, weights_, target_, half_, inner_;
    mutable Arena arena_;
};

// Without laws that are an earlier one in another notation or with a term that does nothing: they agree at the points and half-way
// between them, as |x| and x do for x > 0, or x and x + 1e-9 x^3; or they have equally many constants and the same misfit to seven digits,
// as a sine and a shifted cosine have.
std::vector<Law> different(std::vector<Law> laws, const Fitter& fitter) {
    Vector grid;
    const size_t n = fitter.x().size(), m = std::min(n, kSearched);
    for (size_t i = 0; i < m; ++i) grid.push_back(fitter.x()[n > kSearched ? (2 * i + 1) * n / (2 * kSearched) : i]);
    for (size_t i = 0; i + 1 < m; ++i) grid.push_back(0.5 * (grid[i + 1] + grid[i]));
    const double exact = 2.0 * std::sqrt(fitter.floor) * fitter.sy;
    Arena arena(grid.size());
    std::vector<Law> out;
    std::vector<Vector> values;
    for (Law& l : laws) {
        Vector value(grid.size());
        sum_value(l.tree->terms, l.fitted.data(), grid.data(), nullptr, false, arena, value.data());
        const bool same = std::any_of(values.begin(), values.end(), [&](const Vector& v) {
            double largest = 0.0;
            for (size_t i = 0; i < v.size(); ++i)
                if (!(std::abs(value[i] - v[i]) <= largest)) largest = std::isnan(value[i] - v[i]) ? kInfinity : std::abs(value[i] - v[i]);
            return largest <= 2.0 * kSame;
        });
        const bool repeated = l.misfit > exact && std::any_of(out.begin(), out.end(), [&](const Law& o) {
            return l.constants.size() == o.constants.size() && std::abs(l.misfit - o.misfit) <= 1e-7 * o.misfit;
        });
        if (same || repeated) continue;
        out.push_back(std::move(l));
        values.push_back(std::move(value));
    }
    return out;
}

// -2 ln of the probability of the last decimals of the constants under the training shares.
double round_term(const TreeStructure& s, const Vector& c, const Vector& errors) {
    double out = 0.0;
    for (size_t i = 0; i < c.size(); ++i) {
        const double q = s.round_shares[i];
        if (q <= 0.0) continue;
        const double width = std::isnan(errors[i]) ? 0.005 : std::min(std::max(kRound, 3.0 * errors[i]), 0.005);
        const auto near = [width](double v) { return std::abs(v - std::floor(100.0 * v + 0.5) / 100.0) <= width; };
        bool found = near(c[i]);
        if (std::find(s.tree.phases.begin(), s.tree.phases.end(), static_cast<int>(i)) != s.tree.phases.end())
            found = found || near(c[i] - kPi) || near(c[i] + kPi);
        out -= 2.0 * std::log(1.0 - q + (found ? q * 0.005 / width : 0.0));
    }
    return out;
}

double least_round_term(const TreeStructure& s) {
    double out = 0.0;
    for (const double q : s.round_shares)
        if (q > 0.0) out += std::log(1.0 - q + q * 0.005 / kRound);
    return -2.0 * out;
}

// Lines "T log_probability name outer count phases terms constants" and "U".
int read_tree_proposals(const TreeKind& data, std::string_view text, const std::set<std::string>& known, std::map<std::string, double>& q,
                        std::vector<TreeStructure>& added) {
    int unused = 0;
    Words words(text);
    std::set<std::string> names;
    while (words.more()) {
        const std::string_view tag = words.next();
        if (tag == "U") {
            ++unused;
            continue;
        }
        if (tag != "T") throw std::runtime_error("a proposal of another kind");
        const double log_probability = words.number();
        const std::string name(words.next());
        TreeStructure s;
        s.tree = read_tree_head(words);
        s.tree.name = name;
        s.origin = "proposal";
        const Vector c = words.numbers(static_cast<size_t>(s.tree.count));
        if (s.tree.terms.size() != static_cast<size_t>(s.tree.outer + static_cast<int>(data.equation)) || (!data.equation && !only_x(s.tree.terms)))
            throw std::runtime_error("a proposal of another kind");
        q[name] += std::exp(std::min(log_probability, 0.0));
        if (known.contains(name) || !names.insert(name).second) continue;
        const size_t k = static_cast<size_t>(s.tree.count - s.tree.outer);
        s.rows = k ? kStarts : 1;
        s.round_shares.assign(static_cast<size_t>(s.tree.count), 0.0);
        for (size_t i = 0; i < s.rows; ++i)
            for (size_t j = 0; j < k; ++j) {
                const double golden = std::fmod(static_cast<double>(j + 1) * 0.6180339887498949, 1.0);
                const double phase = std::fmod(0.5 + static_cast<double>(i) * golden + 0.13 * static_cast<double>(j), 1.0);
                s.starts.push_back(c[static_cast<size_t>(s.tree.outer) + j] * (i ? std::pow(2.0, 2.0 * phase - 1.0) : 1.0));
            }
        added.push_back(std::move(s));
    }
    return unused;
}

std::unique_ptr<Result> rank_trees(const TreeKind& data, Kind kind, const std::string& kind_name, int count, const double* x, const double* y,
                                   const double* sigma, const Options& options) {
    if (count < 5) throw std::runtime_error("at least 5 points are needed");
    if (count > kMaxPoints) throw std::runtime_error("more than " + std::to_string(kMaxPoints) + " points");
    const size_t n = static_cast<size_t>(count);
    for (const double* column : {x, y, sigma})
        if (column && !std::all_of(column, column + n, [](double v) { return std::isfinite(v); })) throw std::runtime_error("a coordinate is not finite");
    if (sigma && !std::all_of(sigma, sigma + n, [](double v) { return v > 0.0; })) throw std::runtime_error("every uncertainty has to be a positive number");
    if (kind != Kind::curve && (*std::max_element(x, x + n) <= *std::min_element(x, x + n) || std::all_of(y, y + n, [](double v) { return v == 0.0; })))
        throw std::runtime_error("x has to vary and y must not be zero everywhere");
    const bool benchmark = kind != Kind::measured;
    if (!benchmark) {
        const auto largest = [n](const double* v) { return std::abs(*std::max_element(v, v + n, [](double a, double b) { return std::abs(a) < std::abs(b); })); };
        const auto usual = [](double v) { return v >= 1.0 / kExtreme && v <= kExtreme; };
        if (!usual(*std::max_element(x, x + n) - *std::min_element(x, x + n)) || !usual(largest(x)) || !usual(largest(y)) ||
            (sigma && (!usual(largest(sigma)) || !usual(*std::min_element(sigma, sigma + n)))))
            throw std::runtime_error("the numbers are too large or too small; choose other units");
    }
    const Fitter fitter(kind, n, x, y, sigma, options.rounding, true, true);

    std::set<std::string> known, trained, near;
    size_t far = 0;
    for (const TreeStructure& s : data.structures) {
        known.insert(s.tree.name);
        if (s.origin == "training") trained.insert(s.tree.name);
        if (s.origin == "terms") near.insert(s.tree.name);
        far += static_cast<size_t>(s.origin == "library");
    }
    std::map<std::string, double> q;
    std::vector<TreeStructure> added;
    const int unused = read_tree_proposals(data, options.proposals, known, q, added);
    const double w = options.proposals.empty() ? 0.0 : options.weight;

    struct Job {
        double bound;
        const TreeStructure* s;
        double prior;
        int free;
    };
    const auto penalty = [&](const Fitter& f, int free, double prior) {
        return data.rule.kappa * std::log(static_cast<double>(f.n)) * free - 2.0 * data.rule.lam * prior;
    };
    std::vector<Job> jobs;
    const auto consider = [&](const TreeStructure& s) {
        const std::string& name = s.tree.name;
        if (s.origin == "terms" && trained.contains(name)) return;
        double prior = s.count ? (1.0 - data.rule.unseen) * s.count / data.total : 0.0;
        if (near.contains(name)) prior += kShareOfTerms * data.rule.unseen / static_cast<double>(near.size());
        else if (s.origin == "library") prior += (1.0 - kShareOfTerms) * data.rule.unseen / static_cast<double>(far);
        const auto found = q.find(name);
        const double total = log_prior(prior, found == q.end() ? 0.0 : found->second, w);
        if (total == -kInfinity) return;
        const int free = s.tree.count - roots(s.tree.terms);
        jobs.push_back({fitter.least_deviance() + penalty(fitter, free, total) + (benchmark ? least_round_term(s) : 0.0), &s, total, free});
    };
    for (const TreeStructure& s : data.structures) consider(s);
    for (const TreeStructure& s : added) consider(s);
    std::sort(jobs.begin(), jobs.end(), [](const Job& a, const Job& b) { return std::tie(a.bound, a.s->tree.name) < std::tie(b.bound, b.s->tree.name); });

    struct Found {
        double score;
        const Job* job;
        Vector c;
        double cost;
    };
    const auto judged = [&](const Fitter& f, const Job& job, const Vector& c, double cost) {
        double score = f.deviance(cost) + penalty(f, job.free, job.prior);
        if (benchmark && cost / static_cast<double>(n) <= 10.0 * (options.rounding * options.rounding)) score += round_term(*job.s, c, f.errors(job.s->tree, c, cost));
        return score;
    };
    std::vector<Found> found;
    double best = kInfinity;
    int fitted = 0;
    for (size_t i = 0; i < jobs.size(); ++i) {
        options.report(0.9 * static_cast<double>(i) / static_cast<double>(jobs.size()));
        const Job& job = jobs[i];
        if (job.bound > best + kPrune) break;
        if (static_cast<size_t>(job.s->tree.count) + 1 >= fitter.n) continue;
        ++fitted;
        auto [c, cost] = fitter.fit(*job.s, nullptr);
        if (!std::isfinite(cost)) continue;
        const double score = judged(fitter, job, c, cost);
        found.push_back({score, &job, std::move(c), cost});
        best = std::min(best, score);
    }
    std::set<const Job*> simple;
    for (size_t i = 0; i < std::min(found.size(), kSuspected); ++i) simple.insert(found[i].job);
    std::sort(found.begin(), found.end(), [](const Found& a, const Found& b) { return std::tie(a.score, a.job->s->tree.name) < std::tie(b.score, b.job->s->tree.name); });

    // A point is suspected if a law without its worst point is better than all laws with all points. The point is then drawn from an even
    // distribution over the range of y, which costs 2 ln(range), and any of the points could have been the one, which costs 2 ln n. The right
    // law can be far down in the list with the point, so the simplest laws are tried beside the best.
    struct {
        const Job* job = nullptr;
        size_t point = 0;
        Vector c;
    } suspect;
    if (!benchmark && fitter.n >= kFewestForSuspect && fitter.n < kSearched && !found.empty()) {
        const double range = fitter.range_of_y();
        const double price = 2.0 * std::log(range > 0.0 ? range : 1.0) + 2.0 * std::log(static_cast<double>(fitter.n)) - (1.0 + std::log(2.0 * kPi));
        double least = found[0].score - kMargin;
        for (size_t i = 0; i < found.size(); ++i) {
            const Found& f = found[i];
            if (i >= kSuspected && !simple.contains(f.job)) continue;
            options.report(0.9 + 0.05 * static_cast<double>(i) / static_cast<double>(found.size()));
            if (static_cast<size_t>(f.job->s->tree.count) + 2 >= fitter.n) continue;
            const Vector r = fitter.residuals(f.job->s->tree, f.c);
            const size_t point = static_cast<size_t>(std::max_element(r.begin(), r.end(), [](double a, double b) { return std::abs(a) < std::abs(b); }) - r.begin());
            const Fitter less = fitter.without(point);
            auto [c, cost] = less.fit(*f.job->s, &f.c);
            if (!std::isfinite(cost)) continue;
            // with uncertainties the density of the point under the law is known: ln(2 pi sigma^2) in the place of 1 + ln(2 pi)
            const double known = fitter.weighted() ? 1.0 + 2.0 * std::log(fitter.weight(point)) : 0.0;
            const double score = f.score - fitter.deviance(f.cost) + less.deviance(cost) + price + known;
            if (score < least) {
                least = score;
                suspect = {f.job, point, std::move(c)};
            }
        }
    }
    const size_t polished = static_cast<size_t>(std::max(kPolished, options.keep));
    const bool more = found.size() > polished && found[polished].score - found[0].score < kMargin;
    if (found.size() > polished) found.resize(polished);

    const Fitter last(kind, n, x, y, sigma, options.rounding, benchmark, false);  // measured pairs: all points, in the units of the data
    std::string variable = "x";
    if (fitter.offset != 0.0) variable = std::string("(x ") + (fitter.offset < 0.0 ? "+ " : "- ") + shortest(std::abs(fitter.offset)) + ")";
    const bool positive = !benchmark && fitter.offset == 0.0 && *std::min_element(x, x + n) >= 0.0;
    const auto in_units = [&](const Tree& tree, Vector c) {
        for (int i = 0; i < tree.outer; ++i) c[static_cast<size_t>(i)] *= last.sy;
        return c;
    };
    const auto in_x = [&](std::string text) {  // |x| is x for data without a negative x
        if (positive)
            for (size_t at; (at = text.find("abs(x)")) != std::string::npos;) text.replace(at, 6, "x");
        return text;
    };
    const auto printed = [&](const Tree& tree, const Vector& constants) {
        return in_x(print_sum(tree.terms, {constants.data()}, variable) + (kind == Kind::curve ? " = 0" : ""));
    };
    // The same with enough digits for a curve that does not move. Six are too few for a small change of a large y, as 10000123 + 2*sin(x),
    // and where large terms cancel: more are taken until no point of the curve moves by more than a tenth of the misfit or 1e-5 of the range of y.
    const auto further_texts = [&](const Tree& tree, const Vector& constants, double misfit) {
        const double size = std::abs(fitter.offset);
        const auto shifted = [&](double error) {
            return size == 0.0 ? "x" : std::string("(x ") + (fitter.offset < 0.0 ? "+ " : "- ") + lossless(size, error) + ")";
        };
        Arena arena(last.n);
        const auto values = [&](const Vector& c, const Vector& at) {
            Vector out(at.size());
            sum_value(tree.terms, c.data(), at.data(), nullptr, false, arena, out.data());
            return out;
        };
        const Vector wanted = values(constants, last.x());
        const double range = last.range_of_y() * last.sy;
        const double allowed = std::max(0.1 * misfit, range > 0.0 ? 1e-5 * range : 1e-6 * std::abs(wanted[0]));
        int digits = 6;
        double error = 1e-6 * fitter.sx;
        for (; digits < 17; ++digits, error *= 0.1) {
            Vector c = constants, at = last.x();
            for (double& v : c) v = std::strtod(shortest(v, digits).c_str(), nullptr);
            const double moved = (fitter.offset < 0.0 ? -1.0 : 1.0) * (size - std::strtod(lossless(size, error).c_str(), nullptr));
            for (double& v : at) v += moved;
            const Vector found = values(c, at);
            if (std::equal(found.begin(), found.end(), wanted.begin(), [&](double a, double b) { return std::abs(a - b) <= allowed; })) break;
        }
        const std::string near = shifted(error), same = shifted(0.0);
        return Texts{in_x(print_sum(tree.terms, {constants.data(), Style::usual, digits}, near)), in_x(print_sum(tree.terms, {constants.data(), Style::precise}, same)),
                     in_x(print_sum(tree.terms, {constants.data(), Style::letters}, same))};
    };
    std::vector<Law> laws;
    for (Found& f : found) {
        options.report(0.95 + 0.05 * static_cast<double>(&f - found.data()) / static_cast<double>(found.size()));
        const Tree& tree = f.job->s->tree;
        if (!benchmark) rescale(tree.terms, f.c.data(), fitter.sx);
        // Several sets of constants can fit to the level of rounding; the decimals of the constants decide between them.
        std::vector<Vector> starts{f.c};
        if (benchmark && tree.count > tree.outer)
            for (Vector& c : last.basins(*f.job->s)) starts.push_back(std::move(c));
        bool improved = false;
        for (const Vector& start : starts) {
            auto [c, cost] = last.fit(*f.job->s, &start);
            if (!std::isfinite(cost)) continue;
            const double score = judged(last, *f.job, c, cost);
            if (improved && !(score < f.score)) continue;
            improved = true;
            f.c = std::move(c);
            f.cost = cost;
            f.score = score;
        }
        if (!improved && !benchmark) continue;
        Law law;
        law.score = f.score;
        law.cost = f.cost;
        law.misfit = last.misfit(f.cost);
        law.structure = tree.name;
        law.origin = f.job->s->origin;
        law.log_prior = f.job->prior;
        law.proposed = q.contains(tree.name);
        law.constants = in_units(tree, f.c);
        law.formula = printed(tree, law.constants);
        law.fitted = std::move(f.c);
        law.tree = &tree;
        law.explained = last.explained(f.cost);
        if (last.weighted()) law.chi_squared = f.cost / static_cast<double>(last.n - static_cast<size_t>(f.job->free));
        laws.push_back(std::move(law));
    }
    std::sort(laws.begin(), laws.end(), [](const Law& a, const Law& b) { return std::tie(a.score, a.structure) < std::tie(b.score, b.structure); });
    if (!benchmark) laws = different(std::move(laws), last);
    options.report(1.0);

    auto out = finish(kind_name, std::move(laws), fitted, unused, options, fitter.offset);
    out->more_close = more;
    if (!out->laws.empty()) {
        const Law& first = out->laws[0];
        const size_t free = static_cast<size_t>(first.tree->count - roots(first.tree->terms));
        if (benchmark) {
            out->beyond_rounding = first.cost / static_cast<double>(n) > 10.0 * (options.rounding * options.rounding);
        } else {
            if (last.weighted()) out->excess = excess_of(first.cost, static_cast<double>(n - free));
            if (first.explained < 1.0) out->pattern = deviate(last.residuals(*first.tree, first.fitted));
            const bool exact = first.explained == 1.0 && n >= 2 * free + 2;
            if ((n <= kFewPoints || n < 3 * free) && !exact) out->few_points = n;
        }
        if (suspect.job) {
            const Tree& tree = suspect.job->s->tree;
            rescale(tree.terms, suspect.c.data(), fitter.sx);
            const Fitter less = last.without(suspect.point);
            const auto [c, cost] = less.fit(*suspect.job->s, &suspect.c);
            Vector rest;
            if (std::isfinite(cost)) rest = less.residuals(tree, c);
            if (!rest.empty()) rest.erase(rest.begin() + static_cast<std::ptrdiff_t>(suspect.point));
            const double degrees = static_cast<double>(less.n) - (tree.count - roots(tree.terms));
            // not if the law does not describe the other points either
            if (!rest.empty() && deviate(rest) <= kAlarm && !(less.weighted() && excess_of(cost, degrees) > kAlarm)) {
                const size_t index = last.order[suspect.point];
                out->suspect = static_cast<int>(index);
                out->suspect_x = x[index];
                out->suspect_y = y[index];
                out->suspect_structure = tree.name;
                out->suspect_formula = printed(tree, in_units(tree, c));
                out->suspect_texts = further_texts(tree, in_units(tree, c), 0.0);
                out->suspect_texts.letters.clear();  // its constants are not part of the result
            }
        }
        for (Law& law : out->laws) {
            if (!benchmark) {
                law.texts = further_texts(*law.tree, law.constants, law.misfit);
                law.terms = law.tree->terms;
            }
            law.tree = nullptr;
        }
    }
    return conclude(std::move(out));
}

// ---------------------------------------------------------------------------------------------------------------------
// The interface
// ---------------------------------------------------------------------------------------------------------------------

Options checked(const cartesian_laws_options* given) {
    Options out;
    if (!given) return out;
    if (given->keep < 0 || given->keep > 1000) throw std::runtime_error("keep must be between 0 and 1000");
    if (!(given->weight >= 0.0 && given->weight < 1.0)) throw std::runtime_error("the weight of the proposals must be in [0, 1)");
    if (!(given->rounding >= 0.0) || !std::isfinite(given->rounding)) throw std::runtime_error("the rounding must not be negative");
    if (given->keep) out.keep = given->keep;
    if (given->rounding > 0.0) out.rounding = given->rounding;
    out.weight = given->weight;
    if (given->proposals) out.proposals = given->proposals;
    if (!Words(out.proposals).more()) out.proposals = {};
    out.progress = given->progress;
    out.user = given->user;
    return out;
}

template <class Work>
auto guarded(char* error, size_t error_size, const Work& work) -> decltype(work().release()) {
    if (error && error_size) error[0] = '\0';
    try {
        return work().release();
    } catch (const std::exception& e) {
        if (error && error_size) std::snprintf(error, error_size, "%s", e.what());
    }
    return nullptr;
}

template <class T>
T required(T pointer) {
    if (!pointer) throw std::runtime_error("an argument is missing");
    return pointer;
}

}  // namespace

extern "C" {

void cartesian_laws_defaults(cartesian_laws_options* options) {
    if (options) *options = {10, 0.5, 0.0, nullptr, nullptr, nullptr};
}

cartesian_laws_state* cartesian_laws_state_read(const char* text, size_t size, char* error, size_t error_size) {
    return guarded(error, error_size, [&] {
        Words words(std::string_view(required(text), size));
        auto state = std::make_unique<cartesian_laws_state>();
        words.expect("cartesian-hybrid-state");
        if (words.integer() != 1) throw std::runtime_error("another version of the format");
        words.expect("source");
        words.next();
        words.expect("kinds");
        const int kinds = words.integer(1, 100);
        for (int i = 0; i < kinds; ++i) {
            words.expect("kind");
            const std::string kind(words.next());
            Rule rule;
            rule.kappa = words.number();
            rule.lam = words.number();
            rule.unseen = words.number();
            if (kind == "trajectory" || kind == "field") {
                LinearKind& data = kind == "field" ? state->field : state->trajectory;
                data = read_linear(words, kind == "trajectory");
                data.rule = rule;
            } else {
                TreeKind& data = state->trees[kind];
                data = read_trees(words, kind == "curve");
                data.rule = rule;
            }
        }
        words.expect("end");
        return state;
    });
}

void cartesian_laws_state_free(cartesian_laws_state* state) { delete state; }

cartesian_laws_result* cartesian_laws_trajectory(const cartesian_laws_state* state, int n, const double* t, const double* q, const double* p,
                                                 const cartesian_laws_options* options, char* error, size_t error_size) {
    return guarded(error, error_size, [&] {
        if (required(state)->trajectory.terms.empty()) throw std::runtime_error("the state knows no trajectories");
        return rank_trajectory(state->trajectory, n, required(t), required(q), required(p), checked(options));
    });
}

cartesian_laws_result* cartesian_laws_field(const cartesian_laws_state* state, int nt, int nx, double dt, double dx, const double* values,
                                            const cartesian_laws_options* options, char* error, size_t error_size) {
    return guarded(error, error_size, [&] {
        if (required(state)->field.terms.empty()) throw std::runtime_error("the state knows no fields");
        return rank_field(state->field, nt, nx, dt, dx, required(values), checked(options));
    });
}

cartesian_laws_result* cartesian_laws_raster_field(const cartesian_laws_state* state, int nt, int nx, const unsigned char* raster, int n,
                                                   const double* xtu, const cartesian_laws_options* options, char* error, size_t error_size) {
    return guarded(error, error_size, [&] {
        if (required(state)->field.terms.empty()) throw std::runtime_error("the state knows no fields");
        required(raster);
        required(xtu);
        if (nt < 2 || nx < 2 || n < 2) throw std::runtime_error("the field is too small");
        if (nt > 10000 || nx > 10000 || n > kMaxPoints) throw std::runtime_error("the field is too large");
        if (!std::all_of(xtu, xtu + 3 * static_cast<size_t>(n), [](double v) { return std::isfinite(v); })) throw std::runtime_error("a coordinate is not finite");
        const auto point = [&](int i, int c) { return xtu[3 * i + c]; };
        double low[2], high[2];
        for (int c = 0; c < 2; ++c) {
            low[c] = high[c] = point(0, c);
            for (int i = 1; i < n; ++i) {
                low[c] = std::min(low[c], point(i, c));
                high[c] = std::max(high[c], point(i, c));
            }
        }
        const double dx = (high[0] - low[0]) / (nx - 1), dt = (high[1] - low[1]) / (nt - 1);
        if (!(dx > 0.0) || !(dt > 0.0)) throw std::runtime_error("the points do not span a window");
        // u = level + gain * pixel, by least squares over the points
        Vector columns(2 * static_cast<size_t>(n), 1.0), u(static_cast<size_t>(n));
        for (int i = 0; i < n; ++i) {
            const long column = std::lrint((point(i, 0) - low[0]) / dx), row = std::lrint((point(i, 1) - low[1]) / dt);
            columns[static_cast<size_t>(n + i)] = raster[row * nx + column];
            u[static_cast<size_t>(i)] = point(i, 2);
        }
        const LeastSquares fit = orthogonalize(columns, 2, static_cast<size_t>(n), u.data());
        if (!fit.usable) throw std::runtime_error("the field is constant");
        Vector values(static_cast<size_t>(nt) * static_cast<size_t>(nx));
        for (size_t i = 0; i < values.size(); ++i) values[i] = fit.coefficients[0] + fit.coefficients[1] * raster[i];
        return rank_field(state->field, nt, nx, dt, dx, values.data(), checked(options));
    });
}

cartesian_laws_result* cartesian_laws_points(const cartesian_laws_state* state, const char* kind, int n, const double* x, const double* y,
                                             const cartesian_laws_options* options, char* error, size_t error_size) {
    return guarded(error, error_size, [&] {
        const std::string name(required(kind));
        const auto found = required(state)->trees.find(name);
        if (found == state->trees.end() || name == "measured") throw std::runtime_error("the state does not know the kind " + name);
        const Kind which = name == "curve" ? Kind::curve : name == "derivative" ? Kind::derivative : Kind::function;
        return rank_trees(found->second, which, name, n, required(x), required(y), nullptr, checked(options));
    });
}

cartesian_laws_result* cartesian_laws_measured(const cartesian_laws_state* state, int n, const double* x, const double* y, const double* sigma,
                                               const cartesian_laws_options* options, char* error, size_t error_size) {
    return guarded(error, error_size, [&] {
        const auto found = required(state)->trees.find("measured");
        if (found == state->trees.end()) throw std::runtime_error("the state does not know measured points");
        return rank_trees(found->second, Kind::measured, "measured", n, required(x), required(y), sigma, checked(options));
    });
}

int cartesian_laws_count(const cartesian_laws_result* result) { return result ? static_cast<int>(result->laws.size()) : 0; }

int cartesian_laws_get(const cartesian_laws_result* result, int index, cartesian_law* law) {
    if (!law || index < 0 || index >= cartesian_laws_count(result)) return 0;
    const Law& l = result->laws[static_cast<size_t>(index)];
    *law = {l.structure.c_str(), l.origin.c_str(), l.formula.c_str(), l.score, l.misfit, l.log_prior, l.constants.data(),
            static_cast<int>(l.constants.size()), l.proposed ? 1 : 0, l.explained, l.chi_squared};
    return 1;
}

int cartesian_laws_close(const cartesian_laws_result* result) { return result ? result->close : 0; }
int cartesian_laws_described(const cartesian_laws_result* result) { return result && result->described ? 1 : 0; }

int cartesian_laws_suspect(const cartesian_laws_result* result, cartesian_laws_point* point) {
    if (!result || !point || result->suspect < 0) return 0;
    *point = {result->suspect, result->suspect_x, result->suspect_y, result->suspect_structure.c_str(), result->suspect_formula.c_str()};
    return 1;
}

const char* cartesian_laws_notice(const cartesian_laws_result* result) { return result ? result->notice.c_str() : ""; }
double cartesian_laws_offset(const cartesian_laws_result* result) { return result ? result->offset : 0.0; }
int cartesian_laws_fitted(const cartesian_laws_result* result) { return result ? result->fitted : 0; }
int cartesian_laws_unused_proposals(const cartesian_laws_result* result) { return result ? result->unused : 0; }

unsigned cartesian_laws_signs(const cartesian_laws_result* result) {
    if (!result) return CARTESIAN_LAWS_NONE;
    return signs_of(*result);
}

const char* cartesian_laws_text(const cartesian_laws_result* result, int index, int text) {
    if (!result || index < -1 || index >= cartesian_laws_count(result)) return "";
    const Texts& texts = index < 0 ? result->suspect_texts : result->laws[static_cast<size_t>(index)].texts;
    switch (text) {
        case CARTESIAN_LAWS_SHOWN: return texts.shown.c_str();
        case CARTESIAN_LAWS_PRECISE: return texts.precise.c_str();
        case CARTESIAN_LAWS_LETTERS: return texts.letters.c_str();
        default: return "";
    }
}

int cartesian_laws_residuals(const cartesian_laws_result* result, int index, int n, const double* x, const double* y, const double* sigma, double* residuals) {
    if (!x || !y || !residuals || n < 1 || n > kMaxPoints || index < 0 || index >= cartesian_laws_count(result)) return 0;
    const Law& law = result->laws[static_cast<size_t>(index)];
    if (law.terms.empty()) return 0;
    try {
        const size_t count = static_cast<size_t>(n);
        Vector shifted(x, x + count), value(count);
        for (double& v : shifted) v -= result->offset;
        Arena arena(count);
        sum_value(law.terms, law.constants.data(), shifted.data(), nullptr, false, arena, value.data());
        for (size_t i = 0; i < count; ++i) residuals[i] = (y[i] - value[i]) / (sigma ? sigma[i] : 1.0);
        return 1;
    } catch (const std::exception&) {  // no memory
        return 0;
    }
}

const char* cartesian_laws_json(const cartesian_laws_result* result) { return result ? result->json.c_str() : "null"; }
void cartesian_laws_result_free(cartesian_laws_result* result) { delete result; }

}  // extern "C"
