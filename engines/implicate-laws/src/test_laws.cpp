// Tests of the engine without Python: laws of known problems, limits of the interface, damaged input.
// The comparison with the reference in Python is research-ai/tests/test_hybrid_native.py.
#include "cartesian/laws.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <functional>
#include <limits>
#include <memory>
#include <numbers>
#include <random>
#include <sstream>
#include <string>
#include <vector>

namespace {

int failures = 0;

void check(bool ok, const char* what, int line) {
    if (ok) return;
    ++failures;
    std::printf("FAILED line %d: %s\n", line, what);
}
#define CHECK(x) check((x), #x, __LINE__)

using State = std::unique_ptr<cartesian_laws_state, decltype(&cartesian_laws_state_free)>;
using Result = std::unique_ptr<cartesian_laws_result, decltype(&cartesian_laws_result_free)>;

// Every result of this file comes through here: the bits say the same as `described` and the sentences.
Result owned(cartesian_laws_result* r) {
    if (r) {
        const unsigned signs = cartesian_laws_signs(r);
        const std::string notice = cartesian_laws_notice(r);
        const auto says = [&](const char* words) { return notice.find(words) != std::string::npos; };
        CHECK((cartesian_laws_described(r) == 1) == !(signs & (CARTESIAN_LAWS_NONE | CARTESIAN_LAWS_EXCESS | CARTESIAN_LAWS_BEYOND_ROUNDING |
                                                               CARTESIAN_LAWS_UNEXPLAINED | CARTESIAN_LAWS_PATTERN)));
        CHECK(notice.empty() == (signs == 0));
        CHECK(!(signs & CARTESIAN_LAWS_EXCESS) == !says("times the given uncertainties"));
        CHECK(!(signs & CARTESIAN_LAWS_LITTLE_EXPLAINED) == !says("of the variation of y."));
        CHECK(!(signs & CARTESIAN_LAWS_FEW_POINTS) == !says("points are few"));
        CHECK(!(signs & CARTESIAN_LAWS_NOT_SEPARATED) == !says("do not separate"));
        CHECK(!(signs & CARTESIAN_LAWS_MORE_CLOSE) == !says("do not separate at least"));
        CHECK(!(signs & CARTESIAN_LAWS_SUSPECT) == !says("Check the point"));
        CHECK(!(signs & CARTESIAN_LAWS_SUSPECT_SAME) == !says("lies far from the first law"));
    }
    return Result(r, cartesian_laws_result_free);
}

cartesian_law law(const Result& r, int i = 0) {
    cartesian_law out{};
    if (!cartesian_laws_get(r.get(), i, &out)) out.structure = out.origin = out.formula = "";
    return out;
}

double rounded(double v) { return std::round(v * 1e5) / 1e5; }

struct Path {
    std::vector<double> t, q, p;
};

// q'' = -V'(q) by classical Runge-Kutta with small steps, not by the scheme of the engine.
Path trajectory(const std::function<double(double)>& slope, double q, double p, const std::vector<double>& times, double noise = 0.0) {
    Path out;
    std::mt19937 random(7);
    std::normal_distribution<double> gauss(0.0, 1.0);
    double now = times[0];
    for (const double t : times) {
        const int steps = 200;
        const double h = (t - now) / steps;
        for (int i = 0; i < steps; ++i) {
            const double k1 = p, l1 = -slope(q), k2 = p + 0.5 * h * l1, l2 = -slope(q + 0.5 * h * k1);
            const double k3 = p + 0.5 * h * l2, l3 = -slope(q + 0.5 * h * k2), k4 = p + h * l3, l4 = -slope(q + h * k3);
            q += h / 6.0 * (k1 + 2.0 * k2 + 2.0 * k3 + k4);
            p += h / 6.0 * (l1 + 2.0 * l2 + 2.0 * l3 + l4);
        }
        now = t;
        out.t.push_back(rounded(t));
        out.q.push_back(rounded(q + noise * gauss(random)));
        out.p.push_back(rounded(p + noise * gauss(random)));
    }
    return out;
}

Result rank(const cartesian_laws_state* s, const Path& d, const cartesian_laws_options* o = nullptr) {
    return owned(cartesian_laws_trajectory(s, static_cast<int>(d.t.size()), d.t.data(), d.q.data(), d.p.data(), o, nullptr, 0));
}

void trajectories(const cartesian_laws_state* s) {
    std::vector<double> even, uneven;
    for (int i = 0; i < 64; ++i) {
        even.push_back(0.1 * i);
        uneven.push_back(0.1 * i + 0.03 * std::sin(1.7 * i));
    }
    for (const auto& times : {even, uneven}) {
        const Result r = rank(s, trajectory([](double q) { return 4.0 * std::sin(q); }, 1.8, 0.4, times));
        CHECK(std::string(law(r).structure) == "V = cos(q)");
        CHECK(std::abs(law(r).constants[0] + 4.0) < 1e-3);
        CHECK(law(r).misfit < 1e-4);
        CHECK(std::string(cartesian_laws_notice(r.get())).empty());
    }
    const Result noisy = rank(s, trajectory([](double q) { return 3.0 * q + 4.0 * q * q * q; }, 1.3, 0.2, even, 0.02));
    CHECK(std::string(law(noisy).structure) == "V = q^2 + q^4");
    // 1/q and 1/q^2 occur in no training record
    const Result kepler = rank(s, trajectory([](double q) { return 3.0 / (q * q) - 4.0 / (q * q * q); }, 0.9, 0.0, even));
    CHECK(std::string(law(kepler).structure) == "V = 1/q + 1/q^2");
    CHECK(std::string(law(kepler).origin) == "library");
    CHECK(std::abs(law(kepler).constants[0] + 3.0) < 1e-2 && std::abs(law(kepler).constants[1] - 2.0) < 1e-2);
}

bool says(const Result& r, const char* words) { return std::string(cartesian_laws_notice(r.get())).find(words) != std::string::npos; }

// A trajectory that no law p^2/2 + V(q) describes may not come back as a result.
void trajectories_without_a_law(const cartesian_laws_state* s) {
    std::vector<double> times;
    for (int i = 0; i < 64; ++i) times.push_back(0.1 * i);
    const Path right = trajectory([](double q) { return 3.0 * q; }, 1.0, 0.0, times);
    const Result good = rank(s, right);
    CHECK(cartesian_laws_described(good.get()) == 1 && law(good).explained > 0.999999 && std::isnan(law(good).chi_squared));
    Path milliseconds = right, heavy = right, damped = right;
    for (size_t i = 0; i < 64; ++i) {
        milliseconds.t[i] *= 1000.0;
        heavy.p[i] = 2.0 * right.p[i];  // p = m v with m = 2
        damped.q[i] *= std::exp(-0.3 * right.t[i]);
        damped.p[i] *= std::exp(-0.3 * right.t[i]);
    }
    for (const Path& d : {milliseconds, heavy}) {
        const Result r = rank(s, d);
        CHECK(cartesian_laws_described(r.get()) == 0 && law(r).explained < 0.8);
        CHECK(says(r, "No law of the list describes these data") && says(r, "p = dq/dt"));
        CHECK(std::string(cartesian_laws_json(r.get())).find("\"described\":false") != std::string::npos);
    }
    CHECK(cartesian_laws_described(rank(s, damped).get()) == 0);
    Path large = right;  // other units of length
    for (size_t i = 0; i < 64; ++i) {
        large.q[i] *= 1e6;
        large.p[i] *= 1e6;
    }
    CHECK(cartesian_laws_described(rank(s, large).get()) == 1);
    // motion without a force, with noise: nothing is wrong, although p does not vary
    const Result free_motion = rank(s, trajectory([](double) { return 0.0; }, 0.2, 0.5, times, 0.005));
    CHECK(cartesian_laws_described(free_motion.get()) == 1);
}

void fields(const cartesian_laws_state* s) {
    const int n = 64;
    const double dx = 2.0 * std::numbers::pi / n, dt = 1.0 / (n - 1);
    std::vector<double> u;
    for (int j = 0; j < n; ++j)
        for (int i = 0; i < n; ++i) {
            double v = 0.0;
            for (int k = 1; k <= 3; ++k) v += 1.0 / k * std::exp(-0.4 * k * k * j * dt) * std::cos(k * (i * dx - 1.5 * j * dt) + k);
            u.push_back(v);
        }
    const Result r = owned(cartesian_laws_field(s, n, n, dt, dx, u.data(), nullptr, nullptr, 0));
    CHECK(std::string(law(r).structure) == "u_t = u_x + u_xx");
    CHECK(std::abs(law(r).constants[0] + 1.5) < 1e-3 && std::abs(law(r).constants[1] - 0.4) < 1e-3);
    CHECK(owned(cartesian_laws_field(s, 32, n, dt, dx, u.data(), nullptr, nullptr, 0)) == nullptr);
    CHECK(owned(cartesian_laws_field(s, n, n, 0.0, dx, u.data(), nullptr, nullptr, 0)) == nullptr);
}

void points(const cartesian_laws_state* s) {
    std::vector<double> x, f, g;
    for (int i = 0; i < 64; ++i) {
        x.push_back(-4.0 + 8.0 * (i + 0.5) / 64.0);
        f.push_back(rounded(1.7 * std::sin(1.3 * x.back() + 0.4) - 0.6));
        g.push_back(rounded(2.1 * std::exp(-0.45 * x.back() * x.back())));
    }
    const Result r = owned(cartesian_laws_points(s, "function", 64, x.data(), f.data(), nullptr, nullptr, 0));
    CHECK(std::string(law(r).structure) == "C*sin(C*x+C)+C");
    CHECK(law(r).misfit < 1e-5 && law(r).constant_count == 4);
    const Result d = owned(cartesian_laws_points(s, "derivative", 64, x.data(), g.data(), nullptr, nullptr, 0));
    CHECK(std::string(law(d).structure) == "C*exp(C*x^2)*x");
    CHECK(std::abs(law(d).constants[0] + 2.0 * 2.1 * 0.45) < 1e-3 && std::abs(law(d).constants[1] + 0.45) < 1e-3);
    std::vector<double> a, b;
    for (int i = 0; i < 64; ++i) {
        const double w = 0.1 * i;
        a.push_back(rounded(0.7 + 1.9 * std::cos(w)));
        b.push_back(rounded(-0.35 + 1.9 * std::sin(w)));
    }
    const Result c = owned(cartesian_laws_points(s, "curve", 64, a.data(), b.data(), nullptr, nullptr, 0));
    CHECK(std::string(law(c).structure) == "C*(C*x+C)^2+C*(C*y+C)^2+C");
    char error[64];
    CHECK(cartesian_laws_points(s, "surface", 64, a.data(), b.data(), nullptr, error, sizeof error) == nullptr);
    CHECK(std::string(error).find("surface") != std::string::npos);
}

void measured(const cartesian_laws_state* s) {
    // Boyle 1662: volume and pressure of the enclosed air, in his units
    std::vector<double> v, p{29.125, 30.5625, 31.9375, 33.5, 35.3125, 37, 39.3125, 41.625, 44.1875, 47.0625, 50.3125, 54.3125, 58.8125,
                             61.3125, 64.0625, 67.0625, 70.6875, 74.125, 77.875, 82.75, 87.875, 93.0625, 100.4375, 107.8125, 117.5625};
    for (int i = 48; i >= 24; i -= 2) v.push_back(i);
    for (int i = 23; i >= 12; --i) v.push_back(i);
    const int n = static_cast<int>(v.size());
    CHECK(v.size() == p.size());
    const Result r = owned(cartesian_laws_measured(s, n, v.data(), p.data(), nullptr, nullptr, nullptr, 0));
    CHECK(std::string(law(r).structure) == "C*x^-1");
    CHECK(std::abs(law(r).constants[0] - 1407.0) < 2.0);
    CHECK(std::string(law(r).formula).ends_with("/x"));
    // the law does not depend on the units; its constant does
    std::vector<double> v2, p2;
    for (int i = 0; i < n; ++i) {
        v2.push_back(1e-6 * v[static_cast<size_t>(i)]);
        p2.push_back(3386.39 * p[static_cast<size_t>(i)]);
    }
    const Result si = owned(cartesian_laws_measured(s, n, v2.data(), p2.data(), nullptr, nullptr, nullptr, 0));
    CHECK(std::string(law(si).structure) == "C*x^-1");
    CHECK(std::abs(law(si).constants[0] / law(r).constants[0] / (1e-6 * 3386.39) - 1.0) < 1e-9);
    // large uncertainties for two wrong points make them harmless
    std::vector<double> x, y, sigma;
    for (int i = 0; i < 30; ++i) {
        x.push_back(0.2 + 0.11 * i);
        y.push_back(5.0 * std::exp(-0.8 * x.back()) + 0.002 * std::cos(37.0 * i));
        sigma.push_back(0.002);
    }
    for (const size_t i : {size_t{4}, size_t{20}}) {
        y[i] += 1.0;
        sigma[i] = 3.0;
    }
    const Result weighted = owned(cartesian_laws_measured(s, 30, x.data(), y.data(), sigma.data(), nullptr, nullptr, 0));
    CHECK(std::string(law(weighted).structure) == "C*exp(C*x)");
    CHECK(std::abs(law(weighted).constants[1] + 0.8) < 0.01);
    // years: the laws are written in x - offset
    std::vector<double> year, level;
    for (int i = 0; i < 40; ++i) {
        year.push_back(1980 + i);
        level.push_back(300.0 + 1.6 * i);
    }
    const Result line = owned(cartesian_laws_measured(s, 40, year.data(), level.data(), nullptr, nullptr, nullptr, 0));
    CHECK(std::abs(cartesian_laws_offset(line.get()) - 1999.5) < 1e-9);
    CHECK(std::string(law(line).structure) == "C*x+C");
    CHECK(std::string(law(line).formula).find("(x - 1999.5)") != std::string::npos);
    // refused input
    CHECK(owned(cartesian_laws_measured(s, 4, x.data(), y.data(), nullptr, nullptr, nullptr, 0)) == nullptr);
    CHECK(owned(cartesian_laws_measured(s, 30, y.data(), nullptr, nullptr, nullptr, nullptr, 0)) == nullptr);
    sigma[3] = 0.0;
    CHECK(owned(cartesian_laws_measured(s, 30, x.data(), y.data(), sigma.data(), nullptr, nullptr, 0)) == nullptr);
    y[2] = std::numeric_limits<double>::quiet_NaN();
    CHECK(owned(cartesian_laws_measured(s, 30, x.data(), y.data(), nullptr, nullptr, nullptr, 0)) == nullptr);
}

std::vector<double> even(double low, double high, int n) {
    std::vector<double> out;
    for (int i = 0; i < n; ++i) out.push_back(low + (high - low) * i / (n - 1));
    return out;
}

Result pairs(const cartesian_laws_state* s, const std::vector<double>& x, const std::vector<double>& y, double sigma = 0.0) {
    const std::vector<double> u(x.size(), sigma);
    return owned(cartesian_laws_measured(s, static_cast<int>(x.size()), x.data(), y.data(), sigma > 0.0 ? u.data() : nullptr, nullptr, nullptr, 0));
}

void what_the_notice_says(const cartesian_laws_state* s) {
    std::mt19937 random(11);
    std::normal_distribution<double> gauss(0.0, 1.0);
    const auto noisy = [&](const std::vector<double>& x, auto&& f, double noise) {
        std::vector<double> y;
        for (const double v : x) y.push_back(f(v) + noise * gauss(random));
        return y;
    };
    const auto line = [](double v) { return 2.0 * v + 1.0; };
    const std::vector<double> x = even(0.2, 6.0, 25);

    const Result fine = pairs(s, x, noisy(x, line, 0.05), 0.05);
    CHECK(std::string(cartesian_laws_notice(fine.get())).empty() && cartesian_laws_described(fine.get()) == 1);
    CHECK(law(fine).chi_squared > 0.3 && law(fine).chi_squared < 2.0 && law(fine).explained > 0.99);
    cartesian_laws_point point;
    CHECK(cartesian_laws_suspect(fine.get(), &point) == 0);

    // no law of the list, and uncertainties that are too small
    const std::vector<double> w = even(-3.0, 3.0, 40);
    const Result none = pairs(s, w, noisy(w, [](double v) { return std::sin(v * v) * std::tanh(v); }, 0.0), 0.001);
    CHECK(cartesian_laws_described(none.get()) == 0 && says(none, "does not describe the data") && law(none).chi_squared > 100.0);
    CHECK(!says(none, "Check the point"));
    const std::vector<double> dense = even(-3.0, 3.0, 100);
    const Result unknown = pairs(s, dense, noisy(dense, [](double v) { return 1.0 / (1.0 + 9.0 * (v - 0.7) * (v - 0.7)); }, 0.0));
    CHECK(cartesian_laws_described(unknown.get()) == 0 && says(unknown, "follow a pattern"));
    CHECK(cartesian_laws_described(pairs(s, x, noisy(x, line, 0.05), 5e-5).get()) == 0);
    // points of the corpora are exact to 5 decimals
    std::vector<double> wrong = even(-4.0, 4.0, 64), values;
    for (const double v : wrong) values.push_back(rounded(std::sin(v * v) * std::tanh(v)));
    const Result corpus = owned(cartesian_laws_points(s, "function", 64, wrong.data(), values.data(), nullptr, nullptr, 0));
    CHECK(cartesian_laws_described(corpus.get()) == 0 && says(corpus, "larger than the rounding"));

    // a constant
    for (const double sigma : {0.0, 0.02}) {
        const Result flat = pairs(s, x, noisy(x, [](double) { return 9.81; }, sigma), sigma);
        CHECK(std::string(law(flat).structure) == "C" && std::abs(law(flat).constants[0] - 9.81) < 0.02);
        CHECK(says(flat, "no clear dependence on x"));
    }

    // one wrong point: the first law is not the line, and the notice names the point and the line
    std::vector<double> y = noisy(x, line, 0.05);
    y[12] += 15.0;
    const Result spoiled = pairs(s, x, y);
    CHECK(cartesian_laws_suspect(spoiled.get(), &point) == 1 && point.index == 12 && point.y == y[12]);
    CHECK(std::string(point.structure) == "C*x+C" && std::string(point.formula).find("*x + ") != std::string::npos);
    CHECK(says(spoiled, "Check the point"));
    CHECK(std::string(cartesian_laws_json(spoiled.get())).find("\"suspect\":{\"index\":12") != std::string::npos);

    // few points
    const std::vector<double> few = even(0.5, 5.0, 7);
    CHECK(says(pairs(s, few, noisy(few, [](double v) { return 3.0 * std::exp(-0.7 * v) + 0.4; }, 0.0)), "points are few"));

    // exact data: no law twice, and none with a term that does nothing
    const Result parabola = pairs(s, x, noisy(x, [](double v) { return v * v - 3.0 * v + 1.0; }, 0.0));
    for (int i = 1; i < cartesian_laws_count(parabola.get()); ++i) CHECK(law(parabola, i).misfit > 1e-9);

    // the count of laws that are not separated does not end with the list
    const std::vector<double> five = even(0.0, 1.0, 12);
    const std::vector<double> vague = noisy(five, [](double v) { return 1.0 + 0.2 * v; }, 0.1);
    cartesian_laws_options o;
    cartesian_laws_defaults(&o);
    const Result all = owned(cartesian_laws_measured(s, 12, five.data(), vague.data(), nullptr, &o, nullptr, 0));
    o.keep = 1;
    const Result one = owned(cartesian_laws_measured(s, 12, five.data(), vague.data(), nullptr, &o, nullptr, 0));
    CHECK(cartesian_laws_close(all.get()) > 1 && cartesian_laws_close(all.get()) == cartesian_laws_close(one.get()));
    CHECK(says(one, "The list has 1."));

    // more points than are searched, and sizes that no unit has
    const std::vector<double> many = even(0.1, 9.0, 3000);
    const Result big = pairs(s, many, noisy(many, [](double v) { return 4.0 * std::exp(-0.6 * v) + 1.0; }, 0.05));
    CHECK(std::string(law(big).structure) == "C*exp(C*x)+C" && std::abs(law(big).constants[2] + 0.6) < 0.01);
    char error[100];
    std::vector<double> huge = x;
    for (double& v : huge) v *= 1e100;
    CHECK(cartesian_laws_measured(s, 25, huge.data(), y.data(), nullptr, nullptr, error, sizeof error) == nullptr);
    CHECK(std::string(error).find("units") != std::string::npos);
    for (const double factor : {1e30, 1e-30}) {
        std::vector<double> z, u;
        for (const double v : x) {
            z.push_back(factor * v);
            u.push_back((3.0 * v * v + 1.0) / factor);
        }
        CHECK(std::string(law(pairs(s, z, u)).structure) == "C*x^2+C");
    }
}

// What an application draws: texts in full precision, and the deviation of every point.
void texts_and_deviations(const cartesian_laws_state* s) {
    std::mt19937 random(5);
    std::normal_distribution<double> gauss(0.0, 1.0);
    const std::vector<double> x = even(0.2, 6.0, 25);
    std::vector<double> y, sigma;
    for (size_t i = 0; i < x.size(); ++i) {
        sigma.push_back(0.02 + 0.01 * static_cast<double>(i % 3));
        y.push_back(2.0 * x[i] + 1.0 + sigma[i] * gauss(random));
    }
    const int n = static_cast<int>(x.size());
    for (const double* u : {static_cast<const double*>(nullptr), static_cast<const double*>(sigma.data())}) {
        cartesian_laws_options o;
        cartesian_laws_defaults(&o);
        o.keep = 1000;
        const Result r = owned(cartesian_laws_measured(s, n, x.data(), y.data(), u, &o, nullptr, 0));
        CHECK(cartesian_laws_count(r.get()) > 100);
        for (int k = 0; k < cartesian_laws_count(r.get()); ++k) {
            std::vector<double> rest(x.size());
            CHECK(cartesian_laws_residuals(r.get(), k, n, x.data(), y.data(), u, rest.data()) == 1);
            // misfit^2 = sum (r/sigma)^2 / sum 1/sigma^2
            double square = 0.0, weight = 0.0;
            for (size_t i = 0; i < x.size(); ++i) {
                square += rest[i] * rest[i];
                weight += u ? 1.0 / (sigma[i] * sigma[i]) : 1.0;
            }
            CHECK(std::abs(std::sqrt(square / weight) - law(r, k).misfit) < 1e-9);
        }
        const std::string precise = cartesian_laws_text(r.get(), 0, CARTESIAN_LAWS_PRECISE);
        CHECK(std::string(cartesian_laws_text(r.get(), 0, CARTESIAN_LAWS_LETTERS)) == "{0}*x + {1}");
        CHECK(std::string(cartesian_laws_text(r.get(), 0, CARTESIAN_LAWS_SHOWN)) == law(r).formula);
        char* end = nullptr;
        CHECK(std::strtod(precise.c_str(), &end) == law(r).constants[0]);
        CHECK(std::string(end).starts_with("*x + ") && std::strtod(end + 5, nullptr) == law(r).constants[1]);
    }
    // far from zero: six digits of the offset would be another law
    std::vector<double> seconds, heights;
    for (int i = 0; i < 40; ++i) {
        seconds.push_back(1.7e9 + 10.0 * i);
        heights.push_back(5.0 + 0.3 * i);
    }
    const Result late = pairs(s, seconds, heights);
    CHECK(cartesian_laws_offset(late.get()) == 1700000195.0);
    CHECK(std::string(law(late).formula).find("(x - 1.7e+09)") != std::string::npos);
    for (const int text : {CARTESIAN_LAWS_SHOWN, CARTESIAN_LAWS_PRECISE, CARTESIAN_LAWS_LETTERS})
        CHECK(std::string(cartesian_laws_text(late.get(), 0, text)).find("(x - 1700000195)") != std::string::npos);
    // a small change of a large y: six digits of the level would move the curve by more than the change
    std::vector<double> level, known(x.size(), 0.01);
    for (size_t i = 0; i < x.size(); ++i) level.push_back(10000123.4 + 2.0 * std::sin(x[i]) + 0.01 * gauss(random));
    const Result high = owned(cartesian_laws_measured(s, n, x.data(), level.data(), known.data(), nullptr, nullptr, 0));
    CHECK(law(high).structure == std::string("C*sin(C*x)+C"));
    const std::string level_shown = cartesian_laws_text(high.get(), 0, CARTESIAN_LAWS_SHOWN);
    CHECK(std::string(law(high).formula).ends_with(" + 1.00001e+07"));
    CHECK(level_shown.rfind(" + ") != std::string::npos && std::abs(std::strtod(level_shown.c_str() + level_shown.rfind(" + ") + 3, nullptr) - 10000123.4) < 0.02);
    // without the suspected point
    std::vector<double> wrong = y;
    wrong[12] += 15.0;
    const Result spoiled = pairs(s, x, wrong);
    cartesian_laws_point point;
    CHECK(cartesian_laws_suspect(spoiled.get(), &point) == 1);
    CHECK(std::string(cartesian_laws_text(spoiled.get(), -1, CARTESIAN_LAWS_SHOWN)) == point.formula);
    CHECK(std::string(cartesian_laws_text(spoiled.get(), -1, CARTESIAN_LAWS_PRECISE)).size() > std::strlen(point.formula));
    CHECK(!*cartesian_laws_text(spoiled.get(), -1, CARTESIAN_LAWS_LETTERS) && !*cartesian_laws_text(late.get(), -1, CARTESIAN_LAWS_SHOWN));
    // nothing for other indices, other kinds and missing arguments
    double rest[25];
    CHECK(!*cartesian_laws_text(late.get(), 1000, 0) && !*cartesian_laws_text(late.get(), 0, 3) && !*cartesian_laws_text(nullptr, 0, 0));
    CHECK(cartesian_laws_residuals(late.get(), 1000, n, x.data(), y.data(), nullptr, rest) == 0);
    CHECK(cartesian_laws_residuals(late.get(), -1, n, x.data(), y.data(), nullptr, rest) == 0);
    CHECK(cartesian_laws_residuals(late.get(), 0, n, x.data(), nullptr, nullptr, rest) == 0);
    CHECK(cartesian_laws_residuals(nullptr, 0, n, x.data(), y.data(), nullptr, rest) == 0);
    CHECK(cartesian_laws_signs(nullptr) == CARTESIAN_LAWS_NONE);
    const Result other = owned(cartesian_laws_points(s, "function", n, x.data(), y.data(), nullptr, nullptr, 0));
    CHECK(!*cartesian_laws_text(other.get(), 0, 0) && cartesian_laws_residuals(other.get(), 0, n, x.data(), y.data(), nullptr, rest) == 0);
}

struct Calls {
    int count = 0, stop_after = 1 << 30;
    double last = 0.0;
    bool ordered = true;
};

int on_progress(double done, void* user) {
    Calls& c = *static_cast<Calls*>(user);
    c.ordered = c.ordered && done >= c.last && done <= 1.0;
    c.last = done;
    return ++c.count <= c.stop_after;
}

void interface(const cartesian_laws_state* s) {
    std::vector<double> x, y;
    for (int i = 0; i < 40; ++i) {
        x.push_back(0.1 * (i + 1));
        y.push_back(std::sqrt(x.back()) + 0.01 * std::sin(91.0 * i));
    }
    cartesian_laws_options o;
    cartesian_laws_defaults(&o);
    Calls calls;
    o.progress = on_progress;
    o.user = &calls;
    o.keep = 3;
    const Result r = owned(cartesian_laws_measured(s, 40, x.data(), y.data(), nullptr, &o, nullptr, 0));
    CHECK(cartesian_laws_count(r.get()) == 3);
    CHECK(calls.count > 10 && calls.ordered && calls.last == 1.0);
    CHECK(law(r, 0).score <= law(r, 1).score && law(r, 1).score <= law(r, 2).score);
    cartesian_law none;
    CHECK(!cartesian_laws_get(r.get(), 3, &none) && !cartesian_laws_get(r.get(), -1, &none) && !cartesian_laws_get(nullptr, 0, &none));
    const std::string json = cartesian_laws_json(r.get());
    CHECK(json.starts_with("{\"kind\":\"measured\"") && json.ends_with("]}"));

    Calls stopped;
    stopped.stop_after = 5;
    o.user = &stopped;
    char error[32];
    CHECK(cartesian_laws_measured(s, 40, x.data(), y.data(), nullptr, &o, error, sizeof error) == nullptr);
    CHECK(std::strcmp(error, "cancelled") == 0 && stopped.count == 6);

    o.progress = nullptr;
    o.weight = 1.0;
    CHECK(owned(cartesian_laws_measured(s, 40, x.data(), y.data(), nullptr, &o, nullptr, 0)) == nullptr);
    char tiny[4];
    CHECK(cartesian_laws_measured(nullptr, 40, x.data(), y.data(), nullptr, nullptr, tiny, sizeof tiny) == nullptr);
    CHECK(std::strlen(tiny) == 3);
}

void proposals(const cartesian_laws_state* s) {
    std::vector<double> x, y;
    for (int i = 0; i < 64; ++i) {
        x.push_back(-4.0 + 8.0 * (i + 0.5) / 64.0);
        y.push_back(rounded(1.4 * std::exp(0.6 * std::sin(1.1 * x.back()))));  // not in any list
    }
    cartesian_laws_options o;
    cartesian_laws_defaults(&o);
    const Result without = owned(cartesian_laws_points(s, "function", 64, x.data(), y.data(), &o, nullptr, 0));
    CHECK(law(without).misfit > 1e-4);
    // a exp(b sin(c x)), with rough constants
    o.proposals = "T -1.5 C*exp(C*sin(C*x)) 1 3 0 1 0 1 exp 1 1 1 1 sin 1 1 2 1 x 1 1.0 0.5 1.0\nU\n";
    const Result with = owned(cartesian_laws_points(s, "function", 64, x.data(), y.data(), &o, nullptr, 0));
    CHECK(std::string(law(with).origin) == "proposal" && law(with).proposed == 1);
    CHECK(law(with).misfit < 1e-5 && std::abs(law(with).constants[1] - 0.6) < 1e-3);
    CHECK(cartesian_laws_unused_proposals(with.get()) == 1);
    for (const char* bad : {"T -1", "T -1.5 name 1 1 0 1 0 1 tan 1 1 0 0 1.0", "T -1.5 name 1 1 0 1 7 0 1.0", "S -1 - 1 q", "T -1.5 name 1 1 0 1 0 1 y 1 1.0", "Q"}) {
        o.proposals = bad;
        CHECK(owned(cartesian_laws_points(s, "function", 64, x.data(), y.data(), &o, nullptr, 0)) == nullptr);
    }
    // the same data for a set of terms: a proposal raises the prior of its structure
    std::vector<double> times;
    for (int i = 0; i < 64; ++i) times.push_back(0.1 * i);
    const Path path = trajectory([](double q) { return 5.0 * q + 2.0 * std::cos(q); }, 1.1, 0.3, times, 0.01);
    cartesian_laws_defaults(&o);
    const auto prior = [&](const char* text) {
        o.proposals = text;
        o.keep = 100;
        const Result r = rank(s, path, &o);
        for (int i = 0; i < cartesian_laws_count(r.get()); ++i)
            if (std::string(law(r, i).structure) == "V = q^2 + sin(q)") return law(r, i).log_prior;
        return -1e9;
    };
    CHECK(prior("S -0.1 - 2 sin(q) q^2") > prior(nullptr) + 2.0);
}

// A damaged state must be refused or work; it must not crash or hang.
void damaged_states(const std::string& text) {
    char error[200];
    std::mt19937 random(3);
    std::vector<double> x, y;
    for (int i = 0; i < 12; ++i) {
        x.push_back(i + 1.0);
        y.push_back(2.0 / x.back());
    }
    int refused = 0;
    for (int trial = 0; trial < 60; ++trial) {
        std::string broken = text;
        const size_t at = std::uniform_int_distribution<size_t>(0, text.size() - 1)(random);
        if (trial % 3 == 0) broken.resize(at);
        else if (trial % 3 == 1) broken[at] = "0123456789-x "[random() % 13];
        else broken.erase(at, 1 + random() % 40);
        const State s(cartesian_laws_state_read(broken.data(), broken.size(), error, sizeof error), cartesian_laws_state_free);
        refused += static_cast<int>(!s);
        CHECK(static_cast<bool>(s) || std::strlen(error) > 0);
    }
    CHECK(refused >= 20);
    CHECK(cartesian_laws_state_read("", 0, error, sizeof error) == nullptr);
    CHECK(cartesian_laws_state_read(nullptr, 0, error, sizeof error) == nullptr);
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        std::printf("usage: test_implicate_laws STATE\n");
        return 2;
    }
    std::ifstream in(argv[1], std::ios::binary);
    std::ostringstream content;
    content << in.rdbuf();
    const std::string text = content.str();
    char error[200];
    const State state(cartesian_laws_state_read(text.data(), text.size(), error, sizeof error), cartesian_laws_state_free);
    if (!state) {
        std::printf("%s: %s\n", argv[1], error);
        return 2;
    }
    trajectories(state.get());
    trajectories_without_a_law(state.get());
    fields(state.get());
    points(state.get());
    measured(state.get());
    what_the_notice_says(state.get());
    texts_and_deviations(state.get());
    interface(state.get());
    proposals(state.get());
    damaged_states(text);
    std::printf(failures ? "%d checks failed\n" : "implicate-laws: all checks passed\n", failures);
    return failures ? 1 : 0;
}
