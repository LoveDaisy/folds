// diff_growth.cpp - Fast C++17 + OpenMP Dynamic-Remeshing Differential Growth Solver
// Stage 1 MVP for morphogenesis/folds Nature Showcase (Sparassis, Wood Ear, Collision Compare)
//
// Compile: g++ -O3 -fopenmp -march=native -std=c++17 diff_growth.cpp -o diff_growth

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numeric>
#include <queue>
#include <random>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

namespace fs = std::filesystem;

static constexpr double PI = 3.14159265358979323846;

struct Vec3 {
    double x = 0.0, y = 0.0, z = 0.0;
    Vec3() = default;
    Vec3(double x_, double y_, double z_) : x(x_), y(y_), z(z_) {}
    Vec3 operator+(const Vec3& o) const { return {x + o.x, y + o.y, z + o.z}; }
    Vec3 operator-(const Vec3& o) const { return {x - o.x, y - o.y, z - o.z}; }
    Vec3 operator*(double s) const { return {x * s, y * s, z * s}; }
    Vec3 operator/(double s) const { return {x / s, y / s, z / s}; }
    Vec3& operator+=(const Vec3& o) { x += o.x; y += o.y; z += o.z; return *this; }
    Vec3& operator-=(const Vec3& o) { x -= o.x; y -= o.y; z -= o.z; return *this; }
    Vec3& operator*=(double s) { x *= s; y *= s; z *= s; return *this; }
    Vec3& operator/=(double s) { x /= s; y /= s; z /= s; return *this; }
    double norm2() const { return x * x + y * y + z * z; }
    double norm() const { return std::sqrt(norm2()); }
};

inline Vec3 operator*(double s, const Vec3& v) { return {v.x * s, v.y * s, v.z * s}; }
inline double dot(const Vec3& a, const Vec3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3 cross(const Vec3& a, const Vec3& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline Vec3 normalize_safe(const Vec3& v) {
    double n = v.norm();
    return (n > 1e-12) ? (v / n) : Vec3(0.0, 0.0, 1.0);
}

inline uint64_t edge_key(int a, int b) {
    uint32_t u = static_cast<uint32_t>(std::min(a, b));
    uint32_t v = static_cast<uint32_t>(std::max(a, b));
    return (static_cast<uint64_t>(u) << 32) | static_cast<uint64_t>(v);
}

struct Vertex {
    Vec3 pos;
    Vec3 vel;
    bool fixed = false;
    bool boundary = false;
    bool alive = true;
    double geo_base = 0.0;     // geodesic distance along mesh from fixed anchor
    double geo_bnd = 0.0;      // geodesic distance along mesh from free boundary
    double growth_bias = 1.0;  // inherited organic modulation (e.g., lobe/vein pattern)
    int comp = 0;              // component id (for multi-ear clusters)
};

struct Tri {
    int v[3] = {0, 0, 0};
    bool alive = true;
};

struct EdgeRec {
    int a = -1, b = -1;
    int t0 = -1, t1 = -1;
    double rest_len = 0.0;
};

struct Params {
    std::string preset = "sparassis";
    std::string out_dir = "./out";
    int steps = 2600;
    int frames = 96;
    int max_tris = 45000;
    int remesh_every = 16;
    int seed = 42;

    double L0 = 0.032;              // target edge length
    double split_ratio = 1.36;      // split when actual_len > split_ratio * L0
    double collapse_ratio = 0.48;   // collapse when actual_len < collapse_ratio * L0
    double max_rest_ratio = 1.56;   // cap rest_len at max_rest_ratio * L0

    double growth_rate = 0.022;     // per physics-time unit growth rate
    double interior_growth = 0.42;  // baseline interior growth factor [0..1]
    double margin_growth = 1.0;     // extra margin growth weight
    double margin_width = 0.28;     // geodesic width of fast-growing margin
    double base_fade = 0.14;        // geodesic distance from base where growth ramps in
    double aniso_tangent = 0.0;     // tangential vs radial boost near boundary (>0 = hoop-dominated)
    double crowd_inhib = 0.22;      // ambient crowding growth inhibition
    double noise_amp = 0.12;        // mild organic spatial modulation

    double k_stretch = 18.0;        // in-plane spring stiffness
    double k_bend = 2.6;            // dimensionless bending stiffness (scaled internally by L0^2)
    double k_rim_smooth = 0.35;     // light boundary curve fairing (prevents jagged free rims)
    double H0 = 0.0;                // spontaneous mean curvature (+ cups toward +normal)

    double r_rep_mult = 2.5;        // repulsion radius in multiples of L0
    double k_rep = 20.0;            // self-collision repulsion stiffness (0 = collision OFF)
    int excl_hops = 3;              // topological hop exclusion radius for self-repulsion

    double gravity = 0.0;           // mild vertical force (-Z)
    double upward_tropism = 0.0;    // gentle upward growth bias (+Z) near free edges
    double floor_z = 0.0;           // substrate floor height
    bool use_floor = true;
    double k_floor = 24.0;

    double dt = 0.025;
    double damping = 0.88;          // per-step velocity damping factor
    int tan_smooth_iters = 1;
    double tan_smooth_lambda = 0.16;
};

struct Mesh {
    std::vector<Vertex> verts;
    std::vector<Tri> tris;
    std::unordered_map<uint64_t, EdgeRec> edges;
    std::vector<std::vector<int>> v_tris; // vertex -> incident tri indices

    // Cached fast flat structures for OpenMP physics loop
    struct ActiveEdge {
        int a, b;
        int opp0, opp1; // -1 if boundary
        double rest_len;
        bool is_boundary;
    };
    std::vector<ActiveEdge> active_edges;
    std::vector<std::pair<int, int>> bnd_neighbors; // for each vertex, (prev, next) if boundary
    std::vector<int> excl_offsets;
    std::vector<int> excl_data;
    std::vector<Vec3> v_normals;
    std::vector<double> v_crowd;

    void rebuild_edge_map(double default_L0, const std::unordered_map<uint64_t, double>* prev_rest = nullptr) {
        edges.clear();
        v_tris.assign(verts.size(), {});
        for (int ti = 0; ti < (int)tris.size(); ++ti) {
            if (!tris[ti].alive) continue;
            const auto& t = tris[ti];
            for (int k = 0; k < 3; ++k) {
                int a = t.v[k];
                int b = t.v[(k + 1) % 3];
                v_tris[a].push_back(ti);
                uint64_t key = edge_key(a, b);
                auto it = edges.find(key);
                if (it == edges.end()) {
                    EdgeRec er;
                    er.a = std::min(a, b);
                    er.b = std::max(a, b);
                    er.t0 = ti;
                    er.t1 = -1;
                    if (prev_rest) {
                        auto pit = prev_rest->find(key);
                        if (pit != prev_rest->end()) er.rest_len = pit->second;
                        else er.rest_len = std::clamp((verts[a].pos - verts[b].pos).norm(), 0.6 * default_L0, 1.35 * default_L0);
                    } else {
                        er.rest_len = (verts[a].pos - verts[b].pos).norm();
                    }
                    edges.emplace(key, er);
                } else {
                    if (it->second.t0 == -1) it->second.t0 = ti;
                    else if (it->second.t1 == -1) it->second.t1 = ti;
                }
            }
        }
        update_boundary_flags();
    }

    void update_boundary_flags() {
        for (auto& v : verts) v.boundary = false;
        for (const auto& kv : edges) {
            const auto& er = kv.second;
            if (er.t0 != -1 && er.t1 == -1) {
                verts[er.a].boundary = true;
                verts[er.b].boundary = true;
            }
        }
    }

    int opposite_vertex(int ti, int a, int b) const {
        const auto& t = tris[ti];
        for (int k = 0; k < 3; ++k) {
            if (t.v[k] != a && t.v[k] != b) return t.v[k];
        }
        return -1;
    }

    bool tri_has_directed_edge(int ti, int a, int b) const {
        const auto& t = tris[ti];
        for (int k = 0; k < 3; ++k) {
            if (t.v[k] == a && t.v[(k + 1) % 3] == b) return true;
        }
        return false;
    }

    int alive_tri_count() const {
        int c = 0;
        for (const auto& t : tris) if (t.alive) ++c;
        return c;
    }

    double total_area() const {
        double A = 0.0;
        for (const auto& t : tris) {
            if (!t.alive) continue;
            Vec3 e1 = verts[t.v[1]].pos - verts[t.v[0]].pos;
            Vec3 e2 = verts[t.v[2]].pos - verts[t.v[0]].pos;
            A += 0.5 * cross(e1, e2).norm();
        }
        return A;
    }

    void compact() {
        std::vector<int> vmap(verts.size(), -1);
        std::vector<Vertex> new_verts;
        new_verts.reserve(verts.size());
        for (int i = 0; i < (int)verts.size(); ++i) {
            if (verts[i].alive) {
                vmap[i] = (int)new_verts.size();
                new_verts.push_back(verts[i]);
            }
        }
        std::vector<Tri> new_tris;
        new_tris.reserve(tris.size());
        for (const auto& t : tris) {
            if (!t.alive) continue;
            int a = vmap[t.v[0]], b = vmap[t.v[1]], c = vmap[t.v[2]];
            if (a >= 0 && b >= 0 && c >= 0 && a != b && b != c && c != a) {
                new_tris.push_back({{a, b, c}, true});
            }
        }
        std::unordered_map<uint64_t, double> new_rest;
        new_rest.reserve(edges.size());
        for (const auto& kv : edges) {
            int na = vmap[kv.second.a];
            int nb = vmap[kv.second.b];
            if (na >= 0 && nb >= 0 && na != nb) {
                new_rest[edge_key(na, nb)] = kv.second.rest_len;
            }
        }
        verts.swap(new_verts);
        tris.swap(new_tris);
        rebuild_edge_map(0.03, &new_rest);
    }

    void build_physics_cache(int excl_hops) {
        int nv = (int)verts.size();
        active_edges.clear();
        active_edges.reserve(edges.size());
        bnd_neighbors.assign(nv, {-1, -1});

        std::vector<std::vector<int>> adj(nv);
        for (const auto& kv : edges) {
            const auto& er = kv.second;
            if (er.t0 == -1) continue;
            int a = er.a, b = er.b;
            // Orient edge (a -> b) to match t0's CCW winding so opp0 is left of (a->b) and opp1 is right!
            if (!tri_has_directed_edge(er.t0, a, b)) {
                std::swap(a, b);
            }
            ActiveEdge ae;
            ae.a = a;
            ae.b = b;
            ae.opp0 = opposite_vertex(er.t0, a, b);
            ae.opp1 = (er.t1 != -1) ? opposite_vertex(er.t1, a, b) : -1;
            ae.rest_len = er.rest_len;
            ae.is_boundary = (er.t1 == -1);
            active_edges.push_back(ae);

            adj[a].push_back(b);
            adj[b].push_back(a);

            if (ae.is_boundary) {
                // On CCW boundary edge a -> b: a's next is b, b's prev is a
                bnd_neighbors[a].second = b;
                bnd_neighbors[b].first = a;
            }
        }

        // Compute multi-source Dijkstra geodesic distance from fixed vertices (geo_base)
        // and from boundary vertices (geo_bnd)
        auto compute_geodesic = [&](bool from_fixed) {
            std::vector<double> dist(nv, 1e9);
            using PQ = std::pair<double, int>;
            std::priority_queue<PQ, std::vector<PQ>, std::greater<PQ>> pq;
            for (int i = 0; i < nv; ++i) {
                bool seed = from_fixed ? verts[i].fixed : verts[i].boundary;
                if (seed) {
                    dist[i] = 0.0;
                    pq.push({0.0, i});
                }
            }
            while (!pq.empty()) {
                auto [d, u] = pq.top();
                pq.pop();
                if (d > dist[u] + 1e-12) continue;
                for (int v : adj[u]) {
                    double w = (verts[v].pos - verts[u].pos).norm();
                    if (d + w < dist[v]) {
                        dist[v] = d + w;
                        pq.push({dist[v], v});
                    }
                }
            }
            for (int i = 0; i < nv; ++i) {
                if (from_fixed) verts[i].geo_base = dist[i];
                else verts[i].geo_bnd = dist[i];
            }
        };
        compute_geodesic(true);
        compute_geodesic(false);

        // Build H-hop topological exclusion list (OpenMP parallel!)
        std::vector<std::vector<int>> excl_lists(nv);
        #pragma omp parallel for schedule(dynamic, 128)
        for (int i = 0; i < nv; ++i) {
            std::vector<int> vis;
            vis.reserve(64);
            vis.push_back(i);
            std::vector<int> frontier = {i};
            std::vector<int> next_frontier;
            for (int h = 0; h < excl_hops; ++h) {
                next_frontier.clear();
                for (int u : frontier) {
                    for (int nb : adj[u]) {
                        if (std::find(vis.begin(), vis.end(), nb) == vis.end()) {
                            vis.push_back(nb);
                            next_frontier.push_back(nb);
                        }
                    }
                }
                frontier.swap(next_frontier);
                if (frontier.empty()) break;
            }
            std::sort(vis.begin(), vis.end());
            excl_lists[i] = std::move(vis);
        }

        excl_offsets.assign(nv + 1, 0);
        for (int i = 0; i < nv; ++i) excl_offsets[i + 1] = excl_offsets[i] + (int)excl_lists[i].size();
        excl_data.resize(excl_offsets[nv]);
        for (int i = 0; i < nv; ++i) {
            std::copy(excl_lists[i].begin(), excl_lists[i].end(), excl_data.begin() + excl_offsets[i]);
        }

        v_normals.assign(nv, Vec3(0, 0, 1));
        v_crowd.assign(nv, 0.0);
    }

    bool is_excluded(int i, int j) const {
        const int* beg = excl_data.data() + excl_offsets[i];
        const int* end = excl_data.data() + excl_offsets[i + 1];
        return std::binary_search(beg, end, j);
    }

    void compute_vertex_normals() {
        int nv = (int)verts.size();
        v_normals.assign(nv, Vec3(0, 0, 0));
        for (const auto& t : tris) {
            if (!t.alive) continue;
            Vec3 e1 = verts[t.v[1]].pos - verts[t.v[0]].pos;
            Vec3 e2 = verts[t.v[2]].pos - verts[t.v[0]].pos;
            Vec3 n = cross(e1, e2);
            v_normals[t.v[0]] += n;
            v_normals[t.v[1]] += n;
            v_normals[t.v[2]] += n;
        }
        #pragma omp parallel for schedule(static)
        for (int i = 0; i < nv; ++i) {
            v_normals[i] = normalize_safe(v_normals[i]);
        }
    }

    void save_obj(const std::string& path) const {
        std::ofstream out(path);
        if (!out) {
            std::cerr << "ERROR: cannot write " << path << "\n";
            return;
        }
        out << std::fixed << std::setprecision(6);
        for (const auto& v : verts) {
            out << "v " << v.pos.x << " " << v.pos.y << " " << v.pos.z << "\n";
        }
        for (const auto& t : tris) {
            if (!t.alive) continue;
            out << "f " << (t.v[0] + 1) << " " << (t.v[1] + 1) << " " << (t.v[2] + 1) << "\n";
        }
    }
};

// ---------------- Remeshing operations ----------------

static void remove_tri_from_edges(Mesh& m, int ti) {
    const auto& t = m.tris[ti];
    for (int k = 0; k < 3; ++k) {
        int a = t.v[k], b = t.v[(k + 1) % 3];
        uint64_t key = edge_key(a, b);
        auto it = m.edges.find(key);
        if (it != m.edges.end()) {
            if (it->second.t0 == ti) {
                it->second.t0 = it->second.t1;
                it->second.t1 = -1;
            } else if (it->second.t1 == ti) {
                it->second.t1 = -1;
            }
            if (it->second.t0 == -1 && it->second.t1 == -1) {
                m.edges.erase(it);
            }
        }
        auto& vt = m.v_tris[a];
        vt.erase(std::remove(vt.begin(), vt.end(), ti), vt.end());
    }
    m.tris[ti].alive = false;
}

static int add_tri_to_edges(Mesh& m, int v0, int v1, int v2, double default_L0,
                            const std::unordered_map<uint64_t, double>& rest_hints) {
    int ti = (int)m.tris.size();
    m.tris.push_back({{v0, v1, v2}, true});
    int vs[3] = {v0, v1, v2};
    for (int k = 0; k < 3; ++k) {
        int a = vs[k], b = vs[(k + 1) % 3];
        m.v_tris[a].push_back(ti);
        uint64_t key = edge_key(a, b);
        auto it = m.edges.find(key);
        if (it == m.edges.end()) {
            EdgeRec er;
            er.a = std::min(a, b);
            er.b = std::max(a, b);
            er.t0 = ti;
            er.t1 = -1;
            auto hit = rest_hints.find(key);
            if (hit != rest_hints.end()) {
                er.rest_len = hit->second;
            } else {
                er.rest_len = std::clamp((m.verts[a].pos - m.verts[b].pos).norm(), 0.60 * default_L0, 1.32 * default_L0);
            }
            m.edges.emplace(key, er);
        } else {
            if (it->second.t0 == -1) it->second.t0 = ti;
            else if (it->second.t1 == -1) it->second.t1 = ti;
        }
    }
    return ti;
}

static int remesh_split_pass(Mesh& m, const Params& p) {
    double L_split = p.split_ratio * p.L0;
    struct Cand { double len; uint64_t key; };
    std::vector<Cand> cands;
    cands.reserve(m.edges.size() / 4);

    for (const auto& kv : m.edges) {
        const auto& er = kv.second;
        if (er.t0 == -1) continue;
        double len = (m.verts[er.a].pos - m.verts[er.b].pos).norm();
        if (len > L_split) {
            cands.push_back({len, kv.first});
        }
    }
    std::sort(cands.begin(), cands.end(), [](const Cand& x, const Cand& y) { return x.len > y.len; });

    int cur_tris = m.alive_tri_count();
    int n_splits = 0;

    for (const auto& c : cands) {
        if (cur_tris >= p.max_tris) break;
        auto it = m.edges.find(c.key);
        if (it == m.edges.end()) continue;
        EdgeRec er = it->second;
        if (er.t0 == -1) continue;
        int a = er.a, b = er.b;
        double len = (m.verts[a].pos - m.verts[b].pos).norm();
        if (len <= L_split) continue;

        int t0 = er.t0;
        int t1 = er.t1;
        if (!m.tris[t0].alive) continue;
        if (t1 != -1 && !m.tris[t1].alive) continue;

        // Determine winding of t0 and t1 relative to (a, b)
        bool t0_ab = m.tri_has_directed_edge(t0, a, b);
        int c0 = m.opposite_vertex(t0, a, b);
        int c1 = (t1 != -1) ? m.opposite_vertex(t1, a, b) : -1;
        bool t1_ab = (t1 != -1) ? m.tri_has_directed_edge(t1, a, b) : false;

        // Create midpoint vertex
        int mid = (int)m.verts.size();
        Vertex vm;
        vm.pos = 0.5 * (m.verts[a].pos + m.verts[b].pos);
        vm.vel = 0.5 * (m.verts[a].vel + m.verts[b].vel);
        vm.fixed = m.verts[a].fixed && m.verts[b].fixed;
        vm.boundary = (t1 == -1);
        vm.alive = true;
        vm.geo_base = 0.5 * (m.verts[a].geo_base + m.verts[b].geo_base);
        vm.geo_bnd = 0.5 * (m.verts[a].geo_bnd + m.verts[b].geo_bnd);
        vm.growth_bias = 0.5 * (m.verts[a].growth_bias + m.verts[b].growth_bias);
        vm.comp = m.verts[a].comp;
        m.verts.push_back(vm);
        m.v_tris.emplace_back();

        // Save existing rest lengths of outer edges + hints for new edges
        std::unordered_map<uint64_t, double> hints;
        double half_r = std::clamp(0.5 * er.rest_len, 0.55 * p.L0, 1.05 * p.L0);
        hints[edge_key(a, mid)] = half_r;
        hints[edge_key(mid, b)] = half_r;
        hints[edge_key(mid, c0)] = std::clamp((vm.pos - m.verts[c0].pos).norm(), 0.65 * p.L0, 1.28 * p.L0);
        if (c1 != -1) {
            hints[edge_key(mid, c1)] = std::clamp((vm.pos - m.verts[c1].pos).norm(), 0.65 * p.L0, 1.28 * p.L0);
        }
        auto save_hint = [&](int u, int v) {
            auto eit = m.edges.find(edge_key(u, v));
            if (eit != m.edges.end()) hints[edge_key(u, v)] = eit->second.rest_len;
        };
        save_hint(a, c0); save_hint(b, c0);
        if (c1 != -1) { save_hint(a, c1); save_hint(b, c1); }

        remove_tri_from_edges(m, t0);
        if (t1 != -1) remove_tri_from_edges(m, t1);

        if (t0_ab) {
            add_tri_to_edges(m, a, mid, c0, p.L0, hints);
            add_tri_to_edges(m, mid, b, c0, p.L0, hints);
        } else {
            add_tri_to_edges(m, b, mid, c0, p.L0, hints);
            add_tri_to_edges(m, mid, a, c0, p.L0, hints);
        }
        if (t1 != -1) {
            if (t1_ab) {
                add_tri_to_edges(m, a, mid, c1, p.L0, hints);
                add_tri_to_edges(m, mid, b, c1, p.L0, hints);
            } else {
                add_tri_to_edges(m, b, mid, c1, p.L0, hints);
                add_tri_to_edges(m, mid, a, c1, p.L0, hints);
            }
            cur_tris += 2;
        } else {
            cur_tris += 1;
        }
        ++n_splits;
    }
    return n_splits;
}

static std::vector<int> get_v_neighbors(const Mesh& m, int v) {
    std::vector<int> nbs;
    for (int ti : m.v_tris[v]) {
        if (!m.tris[ti].alive) continue;
        const auto& t = m.tris[ti];
        for (int k = 0; k < 3; ++k) {
            if (t.v[k] != v) nbs.push_back(t.v[k]);
        }
    }
    std::sort(nbs.begin(), nbs.end());
    nbs.erase(std::unique(nbs.begin(), nbs.end()), nbs.end());
    return nbs;
}

static int remesh_collapse_pass(Mesh& m, const Params& p) {
    m.update_boundary_flags();
    double L_col = p.collapse_ratio * p.L0;
    std::vector<uint64_t> cands;
    for (const auto& kv : m.edges) {
        const auto& er = kv.second;
        if (er.t0 == -1) continue;
        double len = (m.verts[er.a].pos - m.verts[er.b].pos).norm();
        if (len < L_col && er.rest_len < 0.85 * p.L0) {
            cands.push_back(kv.first);
        }
    }

    int n_col = 0;
    for (uint64_t key : cands) {
        auto it = m.edges.find(key);
        if (it == m.edges.end()) continue;
        EdgeRec er = it->second;
        if (er.t0 == -1) continue;
        int a = er.a, b = er.b;
        if (!m.verts[a].alive || !m.verts[b].alive) continue;
        if (m.verts[a].fixed || m.verts[b].fixed) continue;

        double len = (m.verts[a].pos - m.verts[b].pos).norm();
        if (len >= L_col) continue;

        bool is_bnd_edge = (er.t1 == -1);
        bool a_bnd = m.verts[a].boundary;
        bool b_bnd = m.verts[b].boundary;
        // Never pinch two boundary vertices across an interior edge
        if (a_bnd && b_bnd && !is_bnd_edge) continue;

        // Link condition: common neighbors of a and b MUST be exactly the opposite vertices of t0 (and t1)
        auto nbs_a = get_v_neighbors(m, a);
        auto nbs_b = get_v_neighbors(m, b);
        std::vector<int> common;
        std::set_intersection(nbs_a.begin(), nbs_a.end(), nbs_b.begin(), nbs_b.end(), std::back_inserter(common));
        int expected_common = is_bnd_edge ? 1 : 2;
        if ((int)common.size() != expected_common) continue;

        // Check target vertex & position
        int keep = a, drop = b;
        Vec3 new_pos;
        if (a_bnd && !b_bnd) { keep = a; drop = b; new_pos = m.verts[a].pos; }
        else if (b_bnd && !a_bnd) { keep = b; drop = a; new_pos = m.verts[b].pos; }
        else { keep = a; drop = b; new_pos = 0.5 * (m.verts[a].pos + m.verts[b].pos); }

        // Gather all incident triangles of keep and drop (excluding t0, t1)
        std::vector<int> affected;
        for (int ti : m.v_tris[keep]) if (ti != er.t0 && ti != er.t1 && m.tris[ti].alive) affected.push_back(ti);
        for (int ti : m.v_tris[drop]) if (ti != er.t0 && ti != er.t1 && m.tris[ti].alive) affected.push_back(ti);

        // Verify no normal flip, no degeneracy, and no overly long edge created
        bool ok = true;
        for (int ti : affected) {
            const auto& t = m.tris[ti];
            Vec3 p0 = m.verts[t.v[0]].pos;
            Vec3 p1 = m.verts[t.v[1]].pos;
            Vec3 p2 = m.verts[t.v[2]].pos;
            Vec3 old_n = cross(p1 - p0, p2 - p0);
            double old_a = old_n.norm();
            if (old_a < 1e-12) continue;

            Vec3 q[3] = {p0, p1, p2};
            for (int k = 0; k < 3; ++k) {
                if (t.v[k] == keep || t.v[k] == drop) q[k] = new_pos;
            }
            Vec3 new_n = cross(q[1] - q[0], q[2] - q[0]);
            double new_a = new_n.norm();
            if (new_a < 1e-10 || dot(old_n / old_a, new_n / new_a) < 0.4) {
                ok = false;
                break;
            }
            for (int k = 0; k < 3; ++k) {
                if ((q[k] - q[(k + 1) % 3]).norm() > 1.45 * p.split_ratio * p.L0) {
                    ok = false;
                    break;
                }
            }
            if (!ok) break;
        }
        if (!ok) continue;

        // Save rest_len hints for edges incident to drop/keep
        std::unordered_map<uint64_t, double> hints;
        for (int ti : affected) {
            const auto& t = m.tris[ti];
            for (int k = 0; k < 3; ++k) {
                int u = t.v[k], v = t.v[(k + 1) % 3];
                auto eit = m.edges.find(edge_key(u, v));
                if (eit != m.edges.end()) {
                    int nu = (u == drop) ? keep : u;
                    int nv = (v == drop) ? keep : v;
                    if (nu != nv) hints[edge_key(nu, nv)] = eit->second.rest_len;
                }
            }
        }

        // Remove t0, t1 and all affected tris, then re-add affected with drop -> keep
        std::vector<std::array<int, 3>> new_tri_verts;
        new_tri_verts.reserve(affected.size());
        for (int ti : affected) {
            const auto& t = m.tris[ti];
            int nv0 = (t.v[0] == drop) ? keep : t.v[0];
            int nv1 = (t.v[1] == drop) ? keep : t.v[1];
            int nv2 = (t.v[2] == drop) ? keep : t.v[2];
            new_tri_verts.push_back({nv0, nv1, nv2});
        }

        remove_tri_from_edges(m, er.t0);
        if (er.t1 != -1) remove_tri_from_edges(m, er.t1);
        for (int ti : affected) remove_tri_from_edges(m, ti);

        m.verts[keep].pos = new_pos;
        m.verts[keep].vel = 0.5 * (m.verts[keep].vel + m.verts[drop].vel);
        m.verts[keep].growth_bias = 0.5 * (m.verts[keep].growth_bias + m.verts[drop].growth_bias);
        m.verts[drop].alive = false;

        for (const auto& nv : new_tri_verts) {
            add_tri_to_edges(m, nv[0], nv[1], nv[2], p.L0, hints);
        }
        ++n_col;
    }
    return n_col;
}

static int remesh_flip_pass(Mesh& m, const Params& p) {
    m.update_boundary_flags();
    std::vector<uint64_t> keys;
    keys.reserve(m.edges.size());
    for (const auto& kv : m.edges) {
        if (kv.second.t0 != -1 && kv.second.t1 != -1) keys.push_back(kv.first);
    }

    int n_flips = 0;
    for (uint64_t key : keys) {
        auto it = m.edges.find(key);
        if (it == m.edges.end()) continue;
        EdgeRec er = it->second;
        if (er.t0 == -1 || er.t1 == -1) continue;
        if (!m.tris[er.t0].alive || !m.tris[er.t1].alive) continue;

        int a = er.a, b = er.b;
        if (!m.tri_has_directed_edge(er.t0, a, b)) std::swap(a, b);
        int c = m.opposite_vertex(er.t0, a, b);
        int d = m.opposite_vertex(er.t1, a, b);
        if (c < 0 || d < 0 || c == d) continue;
        if (m.edges.find(edge_key(c, d)) != m.edges.end()) continue;

        // Check valence improvement
        auto deg = [&](int v) { return (int)get_v_neighbors(m, v).size(); };
        auto target_deg = [&](int v) { return m.verts[v].boundary ? 4 : 6; };
        int da = deg(a), db = deg(b), dc = deg(c), dd = deg(d);
        int ta = target_deg(a), tb = target_deg(b), tc = target_deg(c), td = target_deg(d);
        int before = (da - ta) * (da - ta) + (db - tb) * (db - tb) + (dc - tc) * (dc - tc) + (dd - td) * (dd - td);
        int after = (da - 1 - ta) * (da - 1 - ta) + (db - 1 - tb) * (db - 1 - tb)
                  + (dc + 1 - tc) * (dc + 1 - tc) + (dd + 1 - td) * (dd + 1 - td);
        if (after >= before) continue;

        // Check dihedral angle & normal consistency
        Vec3 pa = m.verts[a].pos, pb = m.verts[b].pos, pc = m.verts[c].pos, pd = m.verts[d].pos;
        Vec3 n0 = cross(pb - pa, pc - pa);
        Vec3 n1 = cross(pa - pb, pd - pb);
        double a0 = n0.norm(), a1 = n1.norm();
        if (a0 < 1e-12 || a1 < 1e-12) continue;
        n0 /= a0; n1 /= a1;
        if (dot(n0, n1) < 0.55) continue; // don't flip across a strong fold crease

        // New triangles: (a, d, c) and (b, c, d) -- verify winding matches (a,b,c) & (b,a,d)!
        // Old: (a,b,c) -> +Z, (b,a,d) -> +Z.
        // New: (a,d,c): (d-a)x(c-a) -> check with a=(0,0), b=(1,0), c=(0,1), d=(0,-1):
        // (d-a)x(c-a) = (0,-1)x(0,1) = 0; try a=(0,0), b=(1,0), c=(0.5,1), d=(0.5,-1):
        // (d-a)x(c-a) = (0.5,-1)x(0.5,1) = 0.5 + 0.5 = +1 (+Z)!
        // (b,c,d): (c-b)x(d-b) = (-0.5,1)x(-0.5,-1) = 0.5 + 0.5 = +1 (+Z)!
        Vec3 nn0 = cross(pd - pa, pc - pa);
        Vec3 nn1 = cross(pc - pb, pd - pb);
        double na0 = nn0.norm(), na1 = nn1.norm();
        if (na0 < 1e-10 || na1 < 1e-10) continue;
        nn0 /= na0; nn1 /= na1;
        Vec3 navg = normalize_safe(n0 + n1);
        if (dot(nn0, navg) < 0.65 || dot(nn1, navg) < 0.65) continue;

        double new_len = (pc - pd).norm();
        if (new_len > 1.35 * p.split_ratio * p.L0 || new_len < 0.55 * p.L0) continue;

        std::unordered_map<uint64_t, double> hints;
        auto save_h = [&](int u, int v) {
            auto eit = m.edges.find(edge_key(u, v));
            if (eit != m.edges.end()) hints[edge_key(u, v)] = eit->second.rest_len;
        };
        save_h(a, c); save_h(b, c); save_h(a, d); save_h(b, d);
        hints[edge_key(c, d)] = std::clamp(new_len, 0.65 * p.L0, 1.30 * p.L0);

        remove_tri_from_edges(m, er.t0);
        remove_tri_from_edges(m, er.t1);
        add_tri_to_edges(m, a, d, c, p.L0, hints);
        add_tri_to_edges(m, b, c, d, p.L0, hints);
        ++n_flips;
    }
    return n_flips;
}

static void conservative_rest_equalize_and_tan_smooth(Mesh& m, const Params& p) {
    // 1. Conservative rest-length equalization around each vertex (preserves total rest perimeter!)
    int nv = (int)m.verts.size();
    std::vector<double> r_sum(nv, 0.0);
    std::vector<int> r_cnt(nv, 0);
    for (const auto& kv : m.edges) {
        r_sum[kv.second.a] += kv.second.rest_len;
        r_cnt[kv.second.a] += 1;
        r_sum[kv.second.b] += kv.second.rest_len;
        r_cnt[kv.second.b] += 1;
    }
    for (auto& kv : m.edges) {
        int a = kv.second.a, b = kv.second.b;
        double ma = r_cnt[a] ? r_sum[a] / r_cnt[a] : kv.second.rest_len;
        double mb = r_cnt[b] ? r_sum[b] / r_cnt[b] : kv.second.rest_len;
        double target = 0.5 * (ma + mb);
        kv.second.rest_len = 0.80 * kv.second.rest_len + 0.20 * target;
    }

    // 2. Light tangential smoothing on interior vertices to keep triangles equilateral
    if (p.tan_smooth_iters <= 0 || p.tan_smooth_lambda <= 0.0) return;
    m.update_boundary_flags();
    m.compute_vertex_normals();

    std::vector<std::vector<int>> adj(nv);
    for (const auto& kv : m.edges) {
        adj[kv.second.a].push_back(kv.second.b);
        adj[kv.second.b].push_back(kv.second.a);
    }

    std::vector<Vec3> new_pos(nv);
    for (int it = 0; it < p.tan_smooth_iters; ++it) {
        for (int i = 0; i < nv; ++i) {
            new_pos[i] = m.verts[i].pos;
            if (!m.verts[i].alive || m.verts[i].fixed || m.verts[i].boundary || adj[i].empty()) continue;
            Vec3 avg(0, 0, 0);
            for (int nb : adj[i]) avg += m.verts[nb].pos;
            avg /= (double)adj[i].size();
            Vec3 diff = avg - m.verts[i].pos;
            // Project onto tangent plane orthogonal to vertex normal
            Vec3 n = m.v_normals[i];
            Vec3 tang = diff - n * dot(diff, n);
            new_pos[i] = m.verts[i].pos + tang * p.tan_smooth_lambda;
        }
        for (int i = 0; i < nv; ++i) m.verts[i].pos = new_pos[i];
    }
}

static void remesh(Mesh& m, const Params& p) {
    remesh_split_pass(m, p);
    remesh_collapse_pass(m, p);
    remesh_flip_pass(m, p);
    conservative_rest_equalize_and_tan_smooth(m, p);
    m.compact();
    m.build_physics_cache(p.excl_hops);
}

// ---------------- Spatial Hash for Self-Repulsion ----------------

struct SpatialHash {
    double inv_cell = 1.0;
    int table_size = 65536; // power of 2
    std::vector<int> head;
    std::vector<int> next;

    static inline uint32_t hash_cell(int ix, int iy, int iz, int mask) {
        uint32_t h = static_cast<uint32_t>(ix) * 73856093u
                   ^ static_cast<uint32_t>(iy) * 19349663u
                   ^ static_cast<uint32_t>(iz) * 83492791u;
        return h & static_cast<uint32_t>(mask);
    }

    void build(const std::vector<Vertex>& verts, double cell_size) {
        inv_cell = 1.0 / std::max(cell_size, 1e-6);
        int nv = (int)verts.size();
        int sz = 1;
        while (sz < nv * 4) sz <<= 1;
        table_size = std::max(sz, 16384);
        head.assign(table_size, -1);
        next.assign(nv, -1);
        int mask = table_size - 1;
        for (int i = 0; i < nv; ++i) {
            const auto& p = verts[i].pos;
            int ix = (int)std::floor(p.x * inv_cell);
            int iy = (int)std::floor(p.y * inv_cell);
            int iz = (int)std::floor(p.z * inv_cell);
            uint32_t h = hash_cell(ix, iy, iz, mask);
            next[i] = head[h];
            head[h] = i;
        }
    }
};

// ---------------- Physics Step (OpenMP Parallel) ----------------

static void physics_step(Mesh& m, const Params& p, SpatialHash& sh, bool do_growth) {
    int nv = (int)m.verts.size();
    int ne = (int)m.active_edges.size();
    m.compute_vertex_normals();

    std::vector<Vec3> forces(nv, Vec3(0, 0, 0));

    // 1. Growth update of edge rest_lens + Membrane stretch + Bridson Dihedral Bending
    double kb_scaled = p.k_bend * p.L0 * p.L0;
    double max_rest = p.max_rest_ratio * p.L0;

    // Use thread-local force accumulation to avoid atomic overhead on 32 threads
    int nthreads = 1;
#ifdef _OPENMP
    nthreads = omp_get_max_threads();
#endif
    static std::vector<std::vector<Vec3>> tls_forces;
    if ((int)tls_forces.size() != nthreads) tls_forces.resize(nthreads);
    for (int t = 0; t < nthreads; ++t) tls_forces[t].assign(nv, Vec3(0, 0, 0));

    #pragma omp parallel
    {
        int tid = 0;
#ifdef _OPENMP
        tid = omp_get_thread_num();
#endif
        auto& lf = tls_forces[tid];

        #pragma omp for schedule(static)
        for (int ei = 0; ei < ne; ++ei) {
            auto& ae = m.active_edges[ei];
            int a = ae.a, b = ae.b;
            const auto& va = m.verts[a];
            const auto& vb = m.verts[b];

            Vec3 evec = vb.pos - va.pos;
            double len = evec.norm();
            if (len < 1e-10) continue;
            Vec3 edir = evec / len;

            // --- Growth of rest length ---
            if (do_growth && !(va.fixed && vb.fixed)) {
                double g_base_a = std::clamp(va.geo_base / std::max(p.base_fade, 1e-4), 0.0, 1.0);
                double g_base_b = std::clamp(vb.geo_base / std::max(p.base_fade, 1e-4), 0.0, 1.0);
                double g_base = 0.5 * (g_base_a + g_base_b);

                double d_bnd = 0.5 * (va.geo_bnd + vb.geo_bnd);
                double m_fac = std::exp(-d_bnd / std::max(p.margin_width, 1e-4));
                double g_zone = p.interior_growth + p.margin_growth * m_fac;

                // Optional tangential anisotropy near boundary (boosts circumferential over radial growth)
                double aniso_fac = 1.0;
                if (std::abs(p.aniso_tangent) > 1e-6 && d_bnd < 1.5 * p.margin_width) {
                    // Approximate radial direction from geo_base gradient along this edge
                    double d_geo = std::abs(vb.geo_base - va.geo_base) / std::max(len, 1e-6);
                    double rad_align = std::clamp(d_geo, 0.0, 1.0);
                    double tang_align = 1.0 - rad_align * rad_align;
                    aniso_fac = 1.0 + p.aniso_tangent * tang_align * m_fac;
                }

                double bias = 0.5 * (va.growth_bias + vb.growth_bias);
                double crowd = 0.5 * (m.v_crowd[a] + m.v_crowd[b]);
                double inhib = 1.0 / (1.0 + p.crowd_inhib * crowd);

                double g_eff = g_base * g_zone * aniso_fac * bias * inhib;
                ae.rest_len = std::min(ae.rest_len * (1.0 + p.growth_rate * g_eff * p.dt), max_rest);
            }

            // --- In-plane membrane spring force ---
            double f_mag = p.k_stretch * (len - ae.rest_len);
            Vec3 fs = edir * f_mag;
            lf[a] += fs;
            lf[b] -= fs;

            // --- Exact Bridson Dihedral Hinge Bending Force ---
            if (!ae.is_boundary && ae.opp0 >= 0 && ae.opp1 >= 0 && kb_scaled > 0.0) {
                int c = ae.opp0;
                int d = ae.opp1;
                const Vec3& xa = va.pos;
                const Vec3& xb = vb.pos;
                const Vec3& xc = m.verts[c].pos;
                const Vec3& xd = m.verts[d].pos;

                Vec3 N1 = cross(evec, xc - xa);
                Vec3 N2 = cross(xd - xa, evec); // = cross(xa - xb, xd - xb)
                double lenN1 = N1.norm();
                double lenN2 = N2.norm();
                if (lenN1 > 1e-9 && lenN2 > 1e-9) {
                    Vec3 n1 = N1 / lenN1;
                    Vec3 n2 = N2 / lenN2;
                    double cos_t = std::clamp(dot(n1, n2), -1.0, 1.0);
                    double sin_t = dot(cross(n2, n1), edir);
                    double theta = std::atan2(sin_t, cos_t);

                    double A1 = 0.5 * lenN1;
                    double A2 = 0.5 * lenN2;
                    // Spontaneous dihedral angle for mean curvature H0
                    // Slightly stronger cupping near basal cup, flaring open gracefully toward outer margin
                    double g_base_e = 0.5 * (va.geo_base + vb.geo_base);
                    double cup_profile = 0.30 + 0.70 * std::exp(-g_base_e / 0.55);
                    double dual_len = (2.0 / 3.0) * (A1 + A2) / len;
                    double theta0 = p.H0 * cup_profile * dual_len;
                    double dtheta = std::clamp(theta - theta0, -2.2, 2.2);

                    double weight = (len * len) / std::max(A1 + A2, 1e-8);
                    double coeff = -2.0 * kb_scaled * weight * dtheta;

                    Vec3 gc = n1 * (len / lenN1);
                    Vec3 gd = n2 * (len / lenN2);
                    double uc = dot(xc - xa, evec) / (len * len);
                    double ud = dot(xd - xa, evec) / (len * len);
                    Vec3 ga = gc * (-(1.0 - uc)) + gd * (-(1.0 - ud));
                    Vec3 gb = gc * (-uc) + gd * (-ud);

                    lf[a] += ga * coeff;
                    lf[b] += gb * coeff;
                    lf[c] += gc * coeff;
                    lf[d] += gd * coeff;
                }
            }
        }
    }

    // Reduce thread-local forces
    #pragma omp parallel for schedule(static)
    for (int i = 0; i < nv; ++i) {
        Vec3 sum(0, 0, 0);
        for (int t = 0; t < nthreads; ++t) sum += tls_forces[t][i];
        forces[i] = sum;
    }

    // Sync updated rest_lens back to edge map only before remesh (we'll do that explicitly)

    // 2. Boundary curve smoothing (keeps free edges silky smooth, prevents sawtooth)
    if (p.k_rim_smooth > 0.0) {
        #pragma omp parallel for schedule(static)
        for (int i = 0; i < nv; ++i) {
            if (!m.verts[i].boundary || m.verts[i].fixed) continue;
            auto [pr, nx] = m.bnd_neighbors[i];
            if (pr >= 0 && nx >= 0) {
                Vec3 lap = 0.5 * (m.verts[pr].pos + m.verts[nx].pos) - m.verts[i].pos;
                forces[i] += lap * p.k_rim_smooth;
            }
        }
    }

    // 3. Watertight 3D Spatial-Hash Self-Repulsion + Ambient Crowding
    double r_rep = p.r_rep_mult * p.L0;
    if (p.k_rep > 0.0 || p.crowd_inhib > 0.0) {
        sh.build(m.verts, r_rep);
        double r_rep2 = r_rep * r_rep;
        double r_inner = 0.55 * r_rep;
        int mask = sh.table_size - 1;

        #pragma omp parallel for schedule(dynamic, 128)
        for (int i = 0; i < nv; ++i) {
            const Vec3 pi = m.verts[i].pos;
            int ix = (int)std::floor(pi.x * sh.inv_cell);
            int iy = (int)std::floor(pi.y * sh.inv_cell);
            int iz = (int)std::floor(pi.z * sh.inv_cell);

            Vec3 frep(0, 0, 0);
            double crowd = 0.0;

            for (int dx = -1; dx <= 1; ++dx) {
                for (int dy = -1; dy <= 1; ++dy) {
                    for (int dz = -1; dz <= 1; ++dz) {
                        uint32_t h = SpatialHash::hash_cell(ix + dx, iy + dy, iz + dz, mask);
                        for (int j = sh.head[h]; j != -1; j = sh.next[j]) {
                            if (j == i) continue;
                            Vec3 diff = pi - m.verts[j].pos;
                            double d2 = diff.norm2();
                            if (d2 >= r_rep2 || d2 < 1e-14) continue;
                            // Only exclude topologically close vertices in the SAME component
                            if (m.verts[i].comp == m.verts[j].comp && m.is_excluded(i, j)) continue;

                            double d = std::sqrt(d2);
                            double q = 1.0 - d / r_rep;
                            crowd += q;
                            if (p.k_rep > 0.0) {
                                double q_in = (d < r_inner) ? (1.0 - d / r_inner) : 0.0;
                                double mag = p.k_rep * p.L0 * (q * q + 3.5 * q_in * q_in);
                                frep += (diff / d) * mag;
                            }
                        }
                    }
                }
            }
            forces[i] += frep;
            m.v_crowd[i] = crowd;
        }
    }

    // 4. External forces (gravity, upward tropism, soft substrate floor) + Semi-implicit integration
    double max_disp = 0.22 * p.L0;
    double floor_margin = 0.55 * p.L0;

    #pragma omp parallel for schedule(static)
    for (int i = 0; i < nv; ++i) {
        auto& v = m.verts[i];
        if (v.fixed) {
            v.vel = Vec3(0, 0, 0);
            continue;
        }
        Vec3 f = forces[i];

        if (p.gravity != 0.0) {
            f.z -= p.gravity * p.L0;
        }
        if (p.upward_tropism != 0.0) {
            double m_fac = std::exp(-v.geo_bnd / std::max(p.margin_width, 1e-4));
            f.z += p.upward_tropism * p.L0 * m_fac;
        }
        if (p.use_floor) {
            double pen = (p.floor_z + floor_margin) - v.pos.z;
            if (pen > 0.0) {
                f.z += p.k_floor * pen;
            }
        }

        v.vel = (v.vel + f * p.dt) * p.damping;
        Vec3 disp = v.vel * p.dt;
        double dn = disp.norm();
        if (dn > max_disp) {
            disp *= (max_disp / dn);
            v.vel = disp / p.dt;
        }
        v.pos += disp;
        if (p.use_floor && v.pos.z < p.floor_z) {
            v.pos.z = p.floor_z;
            if (v.vel.z < 0.0) v.vel.z = 0.0;
        }
    }
}

static void sync_rest_lens_to_map(Mesh& m) {
    for (const auto& ae : m.active_edges) {
        auto it = m.edges.find(edge_key(ae.a, ae.b));
        if (it != m.edges.end()) {
            it->second.rest_len = ae.rest_len;
        }
    }
}

// ---------------- Seed Mesh Generators ----------------

static void append_disk_patch(
    Mesh& m,
    int rings,
    double radius,
    int comp_id,
    const Vec3& offset,
    double tilt_x,
    double tilt_y,
    double rot_z,
    double cup_height,
    int n_lobes,
    double lobe_amp,
    double ecc_x,       // eccentric shift of anchor (0 = centered, >0 = lateral stalk for wood ear)
    double aspect_y,    // >1 makes kidney/ear wider transversely
    double anchor_rad,
    double noise_amp,
    std::mt19937& rng
) {
    std::uniform_real_distribution<double> udist(-1.0, 1.0);
    double phase1 = udist(rng) * PI;
    double phase2 = udist(rng) * PI;

    int base_v = (int)m.verts.size();

    auto transform_pt = [&](Vec3 q) {
        // Rotate Z, then tilt X, tilt Y, then translate
        double cz = std::cos(rot_z), sz = std::sin(rot_z);
        Vec3 r1(q.x * cz - q.y * sz, q.x * sz + q.y * cz, q.z);
        double cx = std::cos(tilt_x), sx = std::sin(tilt_x);
        Vec3 r2(r1.x, r1.y * cx - r1.z * sx, r1.y * sx + r1.z * cx);
        double cy = std::cos(tilt_y), sy = std::sin(tilt_y);
        Vec3 r3(r2.x * cy + r2.z * sy, r2.y, -r2.x * sy + r2.z * cy);
        return r3 + offset;
    };

    // Ring 0: center vertex
    {
        Vertex v;
        Vec3 local(ecc_x * radius, 0.0, 0.0);
        v.pos = transform_pt(local);
        v.fixed = true;
        v.comp = comp_id;
        v.growth_bias = 1.0;
        m.verts.push_back(v);
    }

    std::vector<int> ring_start;
    std::vector<int> ring_count;
    ring_start.push_back(base_v);
    ring_count.push_back(1);

    for (int r = 1; r <= rings; ++r) {
        int n = 6 * r;
        double frac = (double)r / rings;
        ring_start.push_back((int)m.verts.size());
        ring_count.push_back(n);

        for (int k = 0; k < n; ++k) {
            double ang = 2.0 * PI * k / n;
            double lobe = 1.0 + lobe_amp * std::cos(n_lobes * ang + phase1)
                              + 0.45 * lobe_amp * std::cos((n_lobes + 2) * ang + phase2);
            // Smooth eccentric ear shape: pull in slightly near the stalk side (-X) if ecc_x > 0
            double ear_mod = 1.0;
            if (ecc_x > 0.0) {
                // Kidney-like notch on the basal (-X) side
                ear_mod = 1.0 + 0.28 * std::cos(ang) - 0.14 * std::cos(2.0 * ang);
            }
            double rad = radius * frac * lobe * ear_mod;
            double lx = rad * std::cos(ang) + ecc_x * radius * (1.0 - frac);
            double ly = rad * std::sin(ang) * aspect_y;

            // Cup upward + gentle organic wave to break planar symmetry cleanly
            double lz = cup_height * frac * frac * (0.85 + 0.30 * std::cos(n_lobes * ang + phase1))
                      + 0.015 * radius * frac * std::sin((n_lobes + 1) * ang + phase2)
                      + 0.004 * radius * frac * udist(rng);

            Vertex v;
            v.pos = transform_pt(Vec3(lx, ly, lz));
            // Anchor around basal stalk (near local (ecc_x*radius, 0) or shifted stalk)
            Vec3 stalk_local(ecc_x > 0.0 ? -0.58 * radius : 0.0, 0.0, 0.0);
            double d_stalk = std::hypot(lx - stalk_local.x, ly - stalk_local.y);
            if (ecc_x == 0.0) {
                v.fixed = (frac * radius <= anchor_rad);
            } else {
                v.fixed = (d_stalk <= anchor_rad);
            }
            v.comp = comp_id;
            double mod = 1.0 + noise_amp * (0.65 * std::cos(n_lobes * ang + phase1)
                                          + 0.35 * std::sin((n_lobes + 3) * ang + phase2));
            v.growth_bias = std::clamp(mod, 0.65, 1.35);
            m.verts.push_back(v);
        }
    }

    // Center fan (ring 0 -> ring 1)
    for (int k = 0; k < 6; ++k) {
        int v1 = ring_start[1] + k;
        int v2 = ring_start[1] + (k + 1) % 6;
        m.tris.push_back({{base_v, v1, v2}, true});
    }

    // Connect concentric hex rings cleanly (CCW outward +Z)
    for (int r = 1; r < rings; ++r) {
        int s_in = ring_start[r];
        int n_in = ring_count[r];
        int s_out = ring_start[r + 1];
        int n_out = ring_count[r + 1];

        for (int sec = 0; sec < 6; ++sec) {
            for (int j = 0; j < r; ++j) {
                int i0 = s_in + (sec * r + j) % n_in;
                int i1 = s_in + (sec * r + j + 1) % n_in;
                int o0 = s_out + (sec * (r + 1) + j) % n_out;
                int o1 = s_out + (sec * (r + 1) + j + 1) % n_out;
                int o2 = s_out + (sec * (r + 1) + j + 2) % n_out;

                m.tris.push_back({{i0, o0, o1}, true});
                m.tris.push_back({{i0, o1, i1}, true});
                if (j == r - 1) {
                    m.tris.push_back({{i1, o1, o2}, true});
                }
            }
        }
    }

    // For eccentric wood ear, ensure at least the stalk-nearest vertices are anchored and center is free!
    if (ecc_x > 0.0) {
        m.verts[base_v].fixed = false;
        int n_fixed = 0;
        for (int i = base_v; i < (int)m.verts.size(); ++i) {
            if (m.verts[i].fixed) ++n_fixed;
        }
        if (n_fixed < 3) {
            // Find 4 vertices nearest to local stalk point
            Vec3 stalk_world = transform_pt(Vec3(-0.62 * radius, 0.0, 0.0));
            std::vector<std::pair<double, int>> dists;
            for (int i = base_v; i < (int)m.verts.size(); ++i) {
                dists.push_back({(m.verts[i].pos - stalk_world).norm(), i});
            }
            std::sort(dists.begin(), dists.end());
            for (int k = 0; k < std::min(5, (int)dists.size()); ++k) {
                m.verts[dists[k].second].fixed = true;
            }
        }
    }
}

static Mesh create_seed_mesh(const Params& p) {
    Mesh m;
    std::mt19937 rng(p.seed);

    if (p.preset == "sparassis") {
        // Multi-lobed gently cupped rosette bud on a small central stalk
        append_disk_patch(
            m,
            /*rings=*/10,
            /*radius=*/0.24,
            /*comp_id=*/0,
            /*offset=*/Vec3(0, 0, 0.025),
            /*tilt_x=*/0.0, /*tilt_y=*/0.0, /*rot_z=*/0.0,
            /*cup_height=*/0.090,
            /*n_lobes=*/8,
            /*lobe_amp=*/0.15,
            /*ecc_x=*/0.0,
            /*aspect_y=*/1.0,
            /*anchor_rad=*/0.042,
            /*noise_amp=*/p.noise_amp,
            rng
        );
    } else if (p.preset == "wood_ear") {
        // Single open, gently cupped kidney/ear-shaped lobe anchored at one lateral stalk
        append_disk_patch(
            m,
            /*rings=*/12,
            /*radius=*/0.34,
            /*comp_id=*/0,
            /*offset=*/Vec3(0, 0, 0.06),
            /*tilt_x=*/0.10, /*tilt_y=*/-0.16, /*rot_z=*/0.0,
            /*cup_height=*/0.085,
            /*n_lobes=*/3,
            /*lobe_amp=*/0.09,
            /*ecc_x=*/0.28,
            /*aspect_y=*/1.24,
            /*anchor_rad=*/0.078,
            /*noise_amp=*/p.noise_amp,
            rng
        );
    } else if (p.preset == "wood_ear_cluster") {
        // Natural rosette cluster of 3 CLEANLY SEPARATED (zero initial overlap!) cupped wood-ear lobes
        // radiating outward from a shared basal stem area (near origin), tilted naturally!
        // Ear 0: large wide open lower ear extending toward +X
        append_disk_patch(
            m, 10, 0.30, 0, Vec3(0.18, 0.00, 0.05),
            0.06, -0.14, 0.05, 0.075, 3, 0.09, 0.28, 1.20, 0.075, p.noise_amp, rng
        );
        // Ear 1: medium tilted cupped ear extending toward -X, +Y (elevated cleanly above Ear 0)
        append_disk_patch(
            m, 9, 0.26, 1, Vec3(-0.10, 0.16, 0.16),
            -0.24, 0.14, 2.25, 0.080, 3, 0.09, 0.28, 1.15, 0.070, p.noise_amp, rng
        );
        // Ear 2: smaller nestled cupped ear extending toward -X, -Y (clean vertical & angular separation)
        append_disk_patch(
            m, 9, 0.24, 2, Vec3(-0.12, -0.15, 0.12),
            0.22, 0.16, -2.15, 0.078, 3, 0.08, 0.28, 1.14, 0.068, p.noise_amp, rng
        );
    } else {
        // collision_on / collision_off: clean symmetric cupped ruffled disk for A/B comparison
        append_disk_patch(
            m, 9, 0.26, 0, Vec3(0, 0, 0.04),
            0.0, 0.0, 0.0, 0.07, 6, 0.11, 0.0, 1.0, 0.05, 0.08, rng
        );
    }

    // Shift slightly so min z >= floor_z + 0.015
    double min_z = 1e9;
    for (const auto& v : m.verts) min_z = std::min(min_z, v.pos.z);
    if (min_z < p.floor_z + 0.02) {
        double dz = (p.floor_z + 0.02) - min_z;
        for (auto& v : m.verts) v.pos.z += dz;
    }

    m.rebuild_edge_map(p.L0);
    m.build_physics_cache(p.excl_hops);
    return m;
}

static Params get_preset_params(const std::string& preset) {
    Params p;
    p.preset = preset;

    if (preset == "sparassis") {
        // Lush, intricate, densely folded 3D cauliflower mushroom bouquet (multi-generation lacy ribbons!)
        p.L0 = 0.024;
        p.steps = 3400;
        p.frames = 96;
        p.max_tris = 68000;
        p.remesh_every = 16;

        p.growth_rate = 0.031;
        p.interior_growth = 0.28; // slightly less interior ballooning -> more upright lacy ribbon edges!
        p.margin_growth = 1.38;
        p.margin_width = 0.15;    // crisp multi-generation margin ruffling!
        p.base_fade = 0.08;
        p.aniso_tangent = 0.60;   // circumferential growth drives rich curly ribbon crests
        p.crowd_inhib = 0.22;
        p.noise_amp = 0.16;

        p.k_stretch = 18.0;
        p.k_bend = 1.50;          // delicate thin ribbons with high-frequency curly crests
        p.k_rim_smooth = 2.0;     // keeps ribbon edges silky-smooth
        p.H0 = 0.42;              // gentle upward cupping so ribbon edges face upward & outward!

        p.r_rep_mult = 2.20;      // ~0.053 separation (tightly layered lacy bouquet)
        p.k_rep = 24.0;
        p.excl_hops = 3;

        p.gravity = 0.0;
        p.upward_tropism = 0.36;  // lifts ruffled margins upward into unmistakable cauliflower head
        p.use_floor = true;
        p.floor_z = 0.0;
    } else if (preset == "wood_ear") {
        // High-res single open, gently cupped, broad-lobed, fleshy black wood ear
        p.L0 = 0.022;
        p.steps = 2800;
        p.frames = 96;
        p.max_tris = 36000;
        p.remesh_every = 16;

        p.growth_rate = 0.025;
        p.interior_growth = 0.42; // broad undulating ear bowl, zero flat plate!
        p.margin_growth = 0.80;
        p.margin_width = 0.36;    // broad margin zone -> soft sweeping ear-lobes
        p.base_fade = 0.11;
        p.aniso_tangent = 0.22;
        p.crowd_inhib = 0.10;
        p.noise_amp = 0.14;

        p.k_stretch = 18.0;
        p.k_bend = 7.4;           // broad soft sweeping fleshy ear waves
        p.k_rim_smooth = 4.2;     // ultra-smooth rounded ear margin!
        p.H0 = 0.58;              // gentle natural saucer/ear cupping that flares open gracefully!

        p.r_rep_mult = 2.60;
        p.k_rep = 24.0;
        p.excl_hops = 3;

        p.gravity = 0.07;
        p.upward_tropism = 0.0;
        p.use_floor = true;
        p.floor_z = 0.0;
    } else if (preset == "wood_ear_cluster") {
        // High-res natural open cluster of 3 overlapping gently cupped wood-ear lobes from shared basal stem
        p.L0 = 0.025;
        p.steps = 2500;
        p.frames = 96;
        p.max_tris = 46000;
        p.remesh_every = 16;

        p.growth_rate = 0.023;
        p.interior_growth = 0.40;
        p.margin_growth = 0.78;
        p.margin_width = 0.36;
        p.base_fade = 0.11;
        p.aniso_tangent = 0.20;
        p.crowd_inhib = 0.15;
        p.noise_amp = 0.15;

        p.k_stretch = 18.0;
        p.k_bend = 7.6;
        p.k_rim_smooth = 4.2;
        p.H0 = 0.56;

        p.r_rep_mult = 2.55;
        p.k_rep = 24.0;
        p.excl_hops = 3;

        p.gravity = 0.07;
        p.upward_tropism = 0.0;
        p.use_floor = true;
        p.floor_z = 0.0;
    } else if (preset == "collision_on" || preset == "collision_off") {
        p.L0 = 0.028;
        p.steps = 2800;
        p.frames = 1;
        p.max_tris = 38000;
        p.remesh_every = 16;

        p.growth_rate = 0.030;
        p.interior_growth = 0.34;
        p.margin_growth = 1.25;
        p.margin_width = 0.18;
        p.base_fade = 0.09;
        p.aniso_tangent = 0.50;
        p.crowd_inhib = 0.0;      // identical growth law for pure A/B comparison!
        p.noise_amp = 0.12;

        p.k_stretch = 18.0;
        p.k_bend = 1.85;
        p.k_rim_smooth = 1.8;
        p.H0 = 0.35;

        p.r_rep_mult = 2.35;
        p.k_rep = (preset == "collision_on") ? 24.0 : 0.0;
        p.excl_hops = 3;
        p.upward_tropism = 0.25;
        p.use_floor = true;
        p.floor_z = 0.0;
    }
    return p;
}

static Params parse_cli(int argc, char** argv) {
    std::string preset = "sparassis";
    for (int i = 1; i + 1 < argc; ++i) {
        if (std::string(argv[i]) == "--preset") preset = argv[i + 1];
    }
    Params p = get_preset_params(preset);

    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto need = [&](const char* flag) -> std::string {
            if (i + 1 >= argc) {
                std::cerr << "Missing value for " << flag << "\n";
                std::exit(1);
            }
            return argv[++i];
        };
        if (a == "--preset") { need("--preset"); }
        else if (a == "--out-dir") p.out_dir = need("--out-dir");
        else if (a == "--steps") p.steps = std::stoi(need("--steps"));
        else if (a == "--frames") p.frames = std::stoi(need("--frames"));
        else if (a == "--max-tris") p.max_tris = std::stoi(need("--max-tris"));
        else if (a == "--remesh-every") p.remesh_every = std::stoi(need("--remesh-every"));
        else if (a == "--seed") p.seed = std::stoi(need("--seed"));
        else if (a == "--L0") p.L0 = std::stod(need("--L0"));
        else if (a == "--growth-rate") p.growth_rate = std::stod(need("--growth-rate"));
        else if (a == "--interior-growth") p.interior_growth = std::stod(need("--interior-growth"));
        else if (a == "--margin-growth") p.margin_growth = std::stod(need("--margin-growth"));
        else if (a == "--margin-width") p.margin_width = std::stod(need("--margin-width"));
        else if (a == "--aniso") p.aniso_tangent = std::stod(need("--aniso"));
        else if (a == "--crowd-inhib") p.crowd_inhib = std::stod(need("--crowd-inhib"));
        else if (a == "--k-stretch") p.k_stretch = std::stod(need("--k-stretch"));
        else if (a == "--k-bend") p.k_bend = std::stod(need("--k-bend"));
        else if (a == "--k-rim") p.k_rim_smooth = std::stod(need("--k-rim"));
        else if (a == "--H0") p.H0 = std::stod(need("--H0"));
        else if (a == "--r-rep-mult") p.r_rep_mult = std::stod(need("--r-rep-mult"));
        else if (a == "--k-rep") p.k_rep = std::stod(need("--k-rep"));
        else if (a == "--gravity") p.gravity = std::stod(need("--gravity"));
        else if (a == "--tropism") p.upward_tropism = std::stod(need("--tropism"));
        else if (a == "--dt") p.dt = std::stod(need("--dt"));
        else if (a == "--damping") p.damping = std::stod(need("--damping"));
        else if (a == "--no-floor") p.use_floor = false;
        else {
            std::cerr << "Unknown arg: " << a << "\n";
            std::exit(1);
        }
    }
    return p;
}

int main(int argc, char** argv) {
    Params p = parse_cli(argc, argv);
    fs::create_directories(p.out_dir);

    double t_start = 0.0;
#ifdef _OPENMP
    t_start = omp_get_wtime();
#endif

    Mesh mesh = create_seed_mesh(p);
    double init_area = mesh.total_area();
    int init_tris = mesh.alive_tri_count();
    int init_verts = (int)mesh.verts.size();

    std::cout << "[init] preset=" << p.preset
              << " verts=" << init_verts << " tris=" << init_tris
              << " area=" << std::fixed << std::setprecision(4) << init_area
              << " L0=" << p.L0 << " k_bend=" << p.k_bend
              << " H0=" << p.H0 << " k_rep=" << p.k_rep
              << " r_rep=" << (p.r_rep_mult * p.L0) << "\n" << std::flush;

    // Schedule frame export steps cleanly across [0 .. p.steps]
    std::vector<int> export_steps;
    if (p.frames > 1) {
        for (int f = 0; f < p.frames; ++f) {
            int s = (int)std::round((double)f * p.steps / (p.frames - 1));
            export_steps.push_back(s);
        }
    }
    int next_frame = 0;

    auto maybe_export = [&](int step) {
        while (next_frame < (int)export_steps.size() && export_steps[next_frame] == step) {
            char buf[64];
            std::snprintf(buf, sizeof(buf), "frame_%04d.obj", next_frame);
            mesh.save_obj((fs::path(p.out_dir) / buf).string());
            ++next_frame;
        }
    };

    maybe_export(0);

    SpatialHash sh;
    int relax_tail = 80; // final relaxation steps without growth for silky equilibrium
    int total_steps = p.steps + relax_tail;

    for (int step = 1; step <= total_steps; ++step) {
        bool do_growth = (step <= p.steps) && (mesh.alive_tri_count() < p.max_tris);
        physics_step(mesh, p, sh, do_growth);

        if (step % p.remesh_every == 0 && step <= p.steps + 30) {
            sync_rest_lens_to_map(mesh);
            remesh(mesh, p);
        }

        if (step <= p.steps) {
            maybe_export(step);
        }

        if (step % 300 == 0 || step == p.steps || step == total_steps) {
            // Check for NaNs
            bool has_nan = false;
            Vec3 bmin(1e9, 1e9, 1e9), bmax(-1e9, -1e9, -1e9);
            for (const auto& v : mesh.verts) {
                if (!std::isfinite(v.pos.x) || !std::isfinite(v.pos.y) || !std::isfinite(v.pos.z)) {
                    has_nan = true;
                    break;
                }
                bmin.x = std::min(bmin.x, v.pos.x); bmax.x = std::max(bmax.x, v.pos.x);
                bmin.y = std::min(bmin.y, v.pos.y); bmax.y = std::max(bmax.y, v.pos.y);
                bmin.z = std::min(bmin.z, v.pos.z); bmax.z = std::max(bmax.z, v.pos.z);
            }
            if (has_nan) {
                std::cerr << "ERROR: NaN detected at step " << step << "!\n";
                return 2;
            }
            double area = mesh.total_area();
            double elapsed = 0.0;
#ifdef _OPENMP
            elapsed = omp_get_wtime() - t_start;
#endif
            std::cout << "[step " << step << "/" << total_steps << "]"
                      << " verts=" << mesh.verts.size()
                      << " tris=" << mesh.alive_tri_count()
                      << " area=" << std::setprecision(4) << area
                      << " (x" << std::setprecision(2) << (area / std::max(init_area, 1e-8)) << ")"
                      << " ext=(" << (bmax.x - bmin.x) << "," << (bmax.y - bmin.y) << "," << (bmax.z - bmin.z) << ")"
                      << " t=" << std::setprecision(2) << elapsed << "s\n" << std::flush;
        }
    }

    // Export final hero mesh
    std::string final_path = (fs::path(p.out_dir) / "final.obj").string();
    mesh.save_obj(final_path);

    double final_area = mesh.total_area();
    double elapsed = 0.0;
#ifdef _OPENMP
    elapsed = omp_get_wtime() - t_start;
#endif

    // Write summary stats
    std::ofstream sf((fs::path(p.out_dir) / "stats.txt").string());
    sf << "preset=" << p.preset << "\n"
       << "init_verts=" << init_verts << "\n"
       << "init_tris=" << init_tris << "\n"
       << "init_area=" << init_area << "\n"
       << "final_verts=" << mesh.verts.size() << "\n"
       << "final_tris=" << mesh.alive_tri_count() << "\n"
       << "final_area=" << final_area << "\n"
       << "area_ratio=" << (final_area / std::max(init_area, 1e-8)) << "\n"
       << "frames=" << next_frame << "\n"
       << "runtime_sec=" << elapsed << "\n";

    std::cout << "[done] preset=" << p.preset
              << " final_verts=" << mesh.verts.size()
              << " final_tris=" << mesh.alive_tri_count()
              << " area_ratio=" << std::setprecision(2) << (final_area / std::max(init_area, 1e-8)) << "x"
              << " runtime=" << elapsed << "s\n";
    return 0;
}
