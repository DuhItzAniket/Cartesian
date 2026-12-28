#include "cartesian/surface_capi.hpp"

#include "cartesian/surface_mesh.hpp"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <limits>
#include <memory>
#include <new>
#include <optional>
#include <stdexcept>
#include <vector>

using namespace cartesian::applicate;

// The application has the same structs in Rust (app/shapes/src/ffi.rs).
static_assert(sizeof(CartesianSurfaceRequest) == 80 && sizeof(CartesianSurfaceError) == 256 && sizeof(CartesianSurfaceFacts) == 224 &&
              sizeof(CartesianCutFacts) == 32);

namespace {

constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
constexpr double kInfinity = std::numeric_limits<double>::infinity();

/// The job needs more memory than allowed.
struct TooLarge {
    double bytes;
};

void write_error(CartesianSurfaceError* out, int32_t status, double bytes, const char* message) noexcept {
    if (out == nullptr) {
        return;
    }
    *out = {};
    out->status = status;
    out->bytes = bytes;
    const size_t length = std::min(std::strlen(message), sizeof out->message - 1);
    std::memcpy(out->message, message, length);
}

/// Runs `body`, which returns a status, and translates exceptions into a status.
template <class F>
int32_t guarded(CartesianSurfaceError* error, F&& body) noexcept {
    write_error(error, CARTESIAN_SURFACE_OK, 0.0, "");
    try {
        const int32_t status = body();
        if (status != CARTESIAN_SURFACE_OK && error != nullptr) {
            error->status = status;
        }
        return status;
    } catch (const TooLarge& e) {
        write_error(error, CARTESIAN_SURFACE_TOO_LARGE, e.bytes, "the surface needs more memory than allowed");
        return CARTESIAN_SURFACE_TOO_LARGE;
    } catch (const std::invalid_argument& e) {
        write_error(error, CARTESIAN_SURFACE_INVALID_ARGUMENT, 0.0, e.what());
        return CARTESIAN_SURFACE_INVALID_ARGUMENT;
    } catch (const std::bad_alloc&) {
        write_error(error, CARTESIAN_SURFACE_OUT_OF_MEMORY, 0.0, "the system has not enough memory");
        return CARTESIAN_SURFACE_OUT_OF_MEMORY;
    } catch (const std::length_error&) {
        write_error(error, CARTESIAN_SURFACE_OUT_OF_MEMORY, 0.0, "the system has not enough memory");
        return CARTESIAN_SURFACE_OUT_OF_MEMORY;
    } catch (...) {
        write_error(error, CARTESIAN_SURFACE_INTERNAL_ERROR, 0.0, "unexpected error");
        return CARTESIAN_SURFACE_INTERNAL_ERROR;
    }
}

MeshExtractConfig implicit_config(const CartesianSurfaceRequest& r) noexcept {
    MeshExtractConfig c;
    c.x_min = r.low[0];
    c.x_max = r.high[0];
    c.y_min = r.low[1];
    c.y_max = r.high[1];
    c.z_min = r.low[2];
    c.z_max = r.high[2];
    c.nx = r.cells[0];
    c.ny = r.cells[1];
    c.nz = r.cells[2];
    c.drop_jumps = true;
    return c;
}

HeightMeshConfig height_config(const CartesianSurfaceRequest& r) noexcept {
    HeightMeshConfig c;
    c.x_min = r.low[0];
    c.x_max = r.high[0];
    c.y_min = r.low[1];
    c.y_max = r.high[1];
    c.z_min = r.low[2];
    c.z_max = r.high[2];
    c.nx = r.cells[0];
    c.ny = r.cells[1];
    return c;
}

double grid_bytes(const CartesianSurfaceRequest& r) noexcept {
    return r.form == CARTESIAN_SURFACE_HEIGHT ? HeightMesh::grid_bytes(height_config(r)) : MarchingTetrahedra::grid_bytes(implicit_config(r));
}

/// Mesh, its analysis, and the copy that is handed out.
double mesh_bytes(size_t vertices, size_t triangles) noexcept {
    return static_cast<double>(vertices) * (2.0 * sizeof(Vec3) + 6.0 * sizeof(float) + sizeof(uint32_t)) +
           static_cast<double>(triangles) * (2.0 * sizeof(Triangle) + 3.0 * sizeof(uint64_t));
}

struct OwnedTape {
    std::vector<CartesianInstr> instrs;
    std::vector<double> consts;
    CartesianTapeView view{};

    OwnedTape(const CartesianTapeView& tape, size_t inputs) {
        require_valid_tape(tape, inputs, "surface");
        instrs.assign(tape.instrs, tape.instrs + tape.num_instrs);
        consts.assign(tape.consts, tape.consts + tape.num_consts);
        view = {instrs.data(), instrs.size(), consts.data(), consts.size(), tape.num_regs, tape.output_reg};
    }
};

class Fingerprint {
public:
    /// The bytes of a number from the lowest to the highest, whatever the order in memory.
    void add(uint64_t bits, int bytes) noexcept {
        for (int i = 0; i < bytes; ++i) {
            hash_ = (hash_ ^ ((bits >> (8 * i)) & 0xffU)) * 0x100000001b3ULL;
        }
    }
    void add(double v) noexcept {
        uint64_t bits = 0;
        std::memcpy(&bits, &v, sizeof bits);
        add(bits, 8);
    }
    void add(const Vec3& v) noexcept {
        add(v.x);
        add(v.y);
        add(v.z);
    }
    [[nodiscard]] uint64_t value() const noexcept { return hash_; }

private:
    uint64_t hash_ = 0xcbf29ce484222325ULL;
};

} // namespace

struct CartesianSurface {
    CartesianSurface(const CartesianTapeView& view, const CartesianSurfaceRequest& r)
        : request(r), tape(view, r.form == CARTESIAN_SURFACE_HEIGHT ? 2 : 3) {
        if (r.form == CARTESIAN_SURFACE_HEIGHT) {
            heights.emplace(tape.view, height_config(r));
        } else {
            tetrahedra.emplace(tape.view, implicit_config(r));
        }
    }
    CartesianSurface(const CartesianSurface&) = delete;
    CartesianSurface& operator=(const CartesianSurface&) = delete;

    /// One step. Returns about how many evaluations of the formula it took.
    uint64_t step() {
        if (refused > 0.0) {
            throw TooLarge{refused};
        }
        switch (stage) {
            case Stage::Mesh: return heights ? mesh_step(*heights) : mesh_step(*tetrahedra);
            case Stage::Shape: return measure_shape();
            case Stage::Deviation: return measure_deviation();
            case Stage::Finished: break;
        }
        return 1;
    }

    CartesianSurfaceRequest request;
    OwnedTape tape;
    std::optional<HeightMesh> heights; // one of the two, until the mesh is made
    std::optional<MarchingTetrahedra> tetrahedra;
    std::optional<MeshDeviation> deviation;
    ImplicitMesh3D mesh;
    CartesianSurfaceFacts facts{};
    size_t tested = 0;
    enum class Stage { Mesh, Shape, Deviation, Finished } stage = Stage::Mesh;
    std::atomic<bool> stop{false};
    std::atomic<double> progress{0.0};

private:
    double refused = 0.0; // bytes, once the mesh was found to be too large

    [[nodiscard]] bool measures() const noexcept { return request.measure != 0; }

    template <class Mesher>
    uint64_t mesh_step(Mesher& mesher) {
        const bool was_sampled = mesher.sampled();
        mesher.advance();
        if (!was_sampled && mesher.sampled()) {
            // Known only now: how many vertices and triangles there will be. The analysis numbers edges with 32 bits.
            const bool countable = mesher.vertices() < 0xfffffff0U && mesher.triangles() < 0xffffffffU / 3;
            const double needed = countable ? grid_bytes(request) + mesh_bytes(mesher.vertices(), mesher.triangles()) : kInfinity;
            const double limit = request.memory_limit == 0 ? 0.9 * static_cast<double>(std::numeric_limits<size_t>::max())
                                                           : static_cast<double>(request.memory_limit);
            if (needed > limit) {
                refused = needed;
                throw TooLarge{needed};
            }
        }
        progress = mesher.progress() * (measures() ? 0.6 : 0.95);
        if (mesher.finished()) {
            facts.undefined_samples = mesher.undefined_samples();
            mesh = mesher.take();
            heights.reset();
            tetrahedra.reset();
            stage = Stage::Shape;
        }
        const uint64_t layer = (uint64_t{request.cells[0]} + 1) * (request.form == CARTESIAN_SURFACE_HEIGHT ? 1 : uint64_t{request.cells[1]} + 1);
        return layer;
    }

    /// Whether both ends of an edge lie on the same side of the box. The rim of a hemisphere that stands on the floor of the
    /// box ends there by itself and does not count.
    [[nodiscard]] bool on_box(uint32_t a, uint32_t b) const noexcept {
        const auto& ended = mesh.ended_vertices;
        if (std::binary_search(ended.begin(), ended.end(), a) && std::binary_search(ended.begin(), ended.end(), b)) {
            return false;
        }
        const std::array<double, 3> p = {mesh.vertices[a].x, mesh.vertices[a].y, mesh.vertices[a].z};
        const std::array<double, 3> q = {mesh.vertices[b].x, mesh.vertices[b].y, mesh.vertices[b].z};
        for (size_t d = 0; d < 3; ++d) {
            // Nodes are computed from the lower end, so the upper end is met up to rounding.
            const double room = 1e-9 * (request.high[d] - request.low[d]);
            for (const double side : {request.low[d], request.high[d]}) {
                if (std::abs(p[d] - side) <= room && std::abs(q[d] - side) <= room) {
                    return true;
                }
            }
        }
        return false;
    }

    uint64_t measure_shape() {
        uint64_t inner = 0;
        const MeshTopology t = mesh.analyze([&](uint32_t a, uint32_t b) { inner += on_box(a, b) ? 0U : 1U; });
        facts.vertices = mesh.vertices.size();
        facts.triangles = mesh.triangles.size();
        facts.edges = t.edges;
        facts.components = t.components;
        facts.euler_characteristic = t.euler_characteristic;
        facts.boundary_edges = t.boundary_edges;
        facts.inner_boundary_edges = inner;
        facts.nonmanifold_edges = t.nonmanifold_edges;
        facts.misoriented_edges = t.misoriented_edges;
        facts.degenerate_triangles = t.degenerate_triangles;
        facts.samples = (uint64_t{request.cells[0]} + 1) * (uint64_t{request.cells[1]} + 1) *
                        (request.form == CARTESIAN_SURFACE_HEIGHT ? 1 : uint64_t{request.cells[2]} + 1);
        facts.undefined_parts = mesh.skipped_nonfinite_tets;
        facts.jump_triangles = mesh.jump_triangles;
        facts.closed = (!mesh.triangles.empty() && t.closed_and_oriented()) ? 1 : 0;
        facts.area = mesh.surface_area();
        const auto middle = [&](size_t d) { return request.low[d] + 0.5 * (request.high[d] - request.low[d]); };
        facts.volume = facts.closed != 0 ? mesh.signed_volume({middle(0), middle(1), middle(2)}) : kNaN;
        facts.largest_deviation = kNaN;
        std::fill_n(facts.low, 3, mesh.vertices.empty() ? kNaN : kInfinity);
        std::fill_n(facts.high, 3, mesh.vertices.empty() ? kNaN : -kInfinity);
        Fingerprint print;
        for (const Vec3& v : mesh.vertices) {
            const std::array<double, 3> p = {v.x, v.y, v.z};
            for (size_t d = 0; d < 3; ++d) {
                facts.low[d] = std::min(facts.low[d], p[d]);
                facts.high[d] = std::max(facts.high[d], p[d]);
            }
            print.add(v);
        }
        for (const Vec3& n : mesh.normals) {
            print.add(n);
        }
        for (const Triangle& t3 : mesh.triangles) {
            print.add(t3.i0, 4);
            print.add(t3.i1, 4);
            print.add(t3.i2, 4);
        }
        facts.fingerprint = print.value();
        if (measures() && !mesh.triangles.empty()) {
            const bool height = request.form == CARTESIAN_SURFACE_HEIGHT;
            double diagonal = 0.0; // of a cell
            for (size_t d = 0; d < 3; ++d) {
                const double side = (request.high[d] - request.low[d]) / request.cells[d];
                diagonal = std::hypot(diagonal, side);
            }
            deviation.emplace(tape.view, height ? MeshDeviation::Form::Height : MeshDeviation::Form::Implicit, 0.0,
                              height ? request.high[2] - request.low[2] : diagonal);
            stage = Stage::Deviation;
        } else {
            finish();
        }
        return facts.triangles;
    }

    uint64_t measure_deviation() {
        const size_t end = std::min(mesh.triangles.size(), tested + 2048);
        const size_t points = (end - tested) * MeshDeviation::kPointsPerTriangle;
        deviation->test(mesh, tested, end);
        tested = end;
        progress = 0.7 + 0.3 * static_cast<double>(tested) / static_cast<double>(mesh.triangles.size());
        if (tested == mesh.triangles.size()) {
            facts.test_points = deviation->points();
            facts.unresolved_points = deviation->unresolved();
            facts.points_beyond_edge = deviation->beyond_edge();
            facts.largest_deviation = facts.unresolved_points + facts.points_beyond_edge < facts.test_points ? deviation->largest() : kNaN;
            deviation.reset();
            finish();
        }
        return points * (request.form == CARTESIAN_SURFACE_HEIGHT ? 1 : 6);
    }

    void finish() noexcept {
        stage = Stage::Finished;
        progress = 1.0;
    }
};

namespace {

bool finished(const CartesianSurface* s) noexcept { return s != nullptr && s->stage == CartesianSurface::Stage::Finished; }

/// Writes `per_item` numbers for each of `count` items, if there is room.
template <class T, class F>
int32_t write(const CartesianSurface* s, T* out, size_t capacity, size_t count, size_t per_item, const F& item) noexcept {
    if (s == nullptr) {
        return CARTESIAN_SURFACE_INVALID_ARGUMENT;
    }
    if (!finished(s)) {
        return CARTESIAN_SURFACE_NOT_FINISHED;
    }
    if (capacity / per_item < count || (out == nullptr && count != 0)) {
        return CARTESIAN_SURFACE_INVALID_ARGUMENT;
    }
    for (size_t i = 0; i < count; ++i) {
        item(i, out + per_item * i);
    }
    return CARTESIAN_SURFACE_OK;
}

/// The place as a share of the box.
void write_share(const CartesianSurfaceRequest& r, const Vec3& v, float* out) noexcept {
    const std::array<double, 3> p = {v.x, v.y, v.z};
    for (size_t d = 0; d < 3; ++d) {
        out[d] = static_cast<float>((p[d] - r.low[d]) / (r.high[d] - r.low[d]));
    }
}

} // namespace

extern "C" {

double cartesian_surface_memory(const CartesianSurfaceRequest* request) { return request == nullptr ? kNaN : grid_bytes(*request); }

int32_t cartesian_surface_create(const CartesianTapeView* tape, const CartesianSurfaceRequest* request, CartesianSurface** out,
                                 CartesianSurfaceError* error) {
    if (out != nullptr) {
        *out = nullptr;
    }
    return guarded(error, [&] {
        if (tape == nullptr || request == nullptr || out == nullptr) {
            throw std::invalid_argument("formula, request and a place for the result are needed");
        }
        if ((request->form != CARTESIAN_SURFACE_IMPLICIT && request->form != CARTESIAN_SURFACE_HEIGHT) || request->measure > 1 ||
            request->reserved != 0) {
            throw std::invalid_argument("unknown form of the surface");
        }
        const double bytes = grid_bytes(*request);
        if (std::isinf(bytes) || (request->memory_limit != 0 && bytes > static_cast<double>(request->memory_limit))) {
            throw TooLarge{bytes};
        }
        CartesianSurfaceRequest r = *request;
        if (r.form == CARTESIAN_SURFACE_HEIGHT) {
            r.cells[2] = 1;
        }
        *out = new CartesianSurface(*tape, r);
        return CARTESIAN_SURFACE_OK;
    });
}

void cartesian_surface_destroy(CartesianSurface* surface) { delete surface; }

int32_t cartesian_surface_run(CartesianSurface* surface, uint64_t max_evaluations, int32_t* finished_out, CartesianSurfaceError* error) {
    if (finished_out != nullptr) {
        *finished_out = 0;
    }
    return guarded(error, [&]() -> int32_t {
        if (surface == nullptr || finished_out == nullptr) {
            throw std::invalid_argument("a surface and a place for the state are needed");
        }
        for (uint64_t done = 0; !finished(surface);) {
            if (surface->stop.exchange(false)) {
                return CARTESIAN_SURFACE_CANCELLED;
            }
            done += surface->step();
            if (done >= max_evaluations) {
                break;
            }
        }
        *finished_out = finished(surface) ? 1 : 0;
        return CARTESIAN_SURFACE_OK;
    });
}

void cartesian_surface_cancel(CartesianSurface* surface) {
    if (surface != nullptr) {
        surface->stop = true;
    }
}

double cartesian_surface_progress(const CartesianSurface* surface) { return surface == nullptr ? kNaN : surface->progress.load(); }

int32_t cartesian_surface_facts(const CartesianSurface* surface, CartesianSurfaceFacts* out) {
    if (surface == nullptr || out == nullptr) {
        return CARTESIAN_SURFACE_INVALID_ARGUMENT;
    }
    if (!finished(surface)) {
        return CARTESIAN_SURFACE_NOT_FINISHED;
    }
    *out = surface->facts;
    return CARTESIAN_SURFACE_OK;
}

int32_t cartesian_surface_positions(const CartesianSurface* surface, float* out, size_t capacity) {
    return write(surface, out, capacity, surface == nullptr ? 0 : surface->mesh.vertices.size(), 3,
                 [&](size_t i, float* to) { write_share(surface->request, surface->mesh.vertices[i], to); });
}

int32_t cartesian_surface_normals(const CartesianSurface* surface, float* out, size_t capacity) {
    return write(surface, out, capacity, surface == nullptr ? 0 : surface->mesh.normals.size(), 3, [&](size_t i, float* to) {
        const Vec3& n = surface->mesh.normals[i];
        to[0] = static_cast<float>(n.x);
        to[1] = static_cast<float>(n.y);
        to[2] = static_cast<float>(n.z);
    });
}

int32_t cartesian_surface_triangles(const CartesianSurface* surface, uint32_t* out, size_t capacity) {
    return write(surface, out, capacity, surface == nullptr ? 0 : surface->mesh.triangles.size(), 3, [&](size_t i, uint32_t* to) {
        const Triangle& t = surface->mesh.triangles[i];
        to[0] = t.i0;
        to[1] = t.i1;
        to[2] = t.i2;
    });
}

int32_t cartesian_surface_vertices(const CartesianSurface* surface, double* out, size_t capacity) {
    return write(surface, out, capacity, surface == nullptr ? 0 : surface->mesh.vertices.size(), 3, [&](size_t i, double* to) {
        const Vec3& v = surface->mesh.vertices[i];
        to[0] = v.x;
        to[1] = v.y;
        to[2] = v.z;
    });
}

int32_t cartesian_surface_cut(const CartesianSurface* surface, const double* normal, double offset, float* out, size_t capacity,
                              CartesianCutFacts* facts) {
    return guarded(nullptr, [&]() -> int32_t {
        if (surface == nullptr || normal == nullptr || facts == nullptr) {
            return CARTESIAN_SURFACE_INVALID_ARGUMENT;
        }
        *facts = {};
        if (!finished(surface)) {
            return CARTESIAN_SURFACE_NOT_FINISHED;
        }
        const MeshCut cut = cut_mesh(surface->mesh, {normal[0], normal[1], normal[2]}, offset);
        facts->segments = cut.segments.size();
        facts->coplanar_triangles = cut.coplanar;
        facts->length = cut.length;
        facts->area = surface->facts.closed != 0 ? cut.area : kNaN;
        if (out == nullptr) {
            return CARTESIAN_SURFACE_OK;
        }
        return write(surface, out, capacity, cut.segments.size(), 6, [&](size_t i, float* to) {
            write_share(surface->request, cut.segments[i][0], to);
            write_share(surface->request, cut.segments[i][1], to + 3);
        });
    });
}

} // extern "C"
