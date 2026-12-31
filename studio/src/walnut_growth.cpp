// walnut_growth.cpp - Stage 2: Walnut Kernel (Juglans regia) Constrained Differential Growth Solver
// Adapts the dynamic-remeshing + Bridson bending + 3D spatial-hash self-collision engine
// to bilateral cotyledons growing inside an analytic rigid walnut cavity (outer ovoid +
// primary longitudinal septum with central embryonic window + incomplete secondary transverse septa),
// with Nast (1941) developmental thickening and matching Marching-Tetrahedra cutaway shell export.
//
// Compile: g++ -O3 -fopenmp -march=native -std=c++17 walnut_growth.cpp -o walnut_growth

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
inline double smoothstep(double e0, double e1, double x) {
    double t = std::clamp((x - e0) / std::max(e1 - e0, 1e-9), 0.0, 1.0);
    return t * t * (3.0 - 2.0 * t);
}
inline double smin(double a, double b, double k) {
    if (k <= 1e-9) return std::min(a, b);
    double h = std::max(k - std::abs(a - b), 0.0) / k;
    return std::min(a, b) - h * h * k * 0.25;
}

inline uint64_t edge_key(int a, int b) {
    uint32_t u = static_cast<uint32_t>(std::min(a, b));
    uint32_t v = static_cast<uint32_t>(std::max(a, b));
    return (static_cast<uint64_t>(u) << 32) | static_cast<uint64_t>(v);
}

// ---------------- Analytic Rigid Walnut Shell Cavity + Internal Septa SDF ----------------

struct WalnutCavity {
    // Outer ovoid cavity semi-axes: X = bilateral (L/R), Y = base(-)/apex(+), Z = ventral(-)/dorsal(+)
    // Authentic Juglans regia proportion: slightly elongated along Y, subtly flatter along Z
    double rx = 0.96;
    double ry = 1.22;
    double rz = 0.68;
    double apex_taper = 0.11;      // gentle walnut taper toward apex (+Y)
    double waist_taper = 0.03;

    // Primary longitudinal septum along x = 0 with central embryonic bridge window
    double t_sep1 = 0.024;         // slim woody primary septum -> crisp deep bilateral cleft!
    double rnd_sep1 = 0.016;       // smooth rounding radius of window rim
    double win_y0 = 0.04;          // center Y of embryonic bridge window
    double win_z0 = 0.0;           // center Z of window
    double win_ry = 0.23;          // Y semi-axis of window opening
    double win_rz = 0.17;          // Z semi-axis of window opening

    // Incomplete secondary transverse septa / ribs along y = y_sec (four-chamber butterfly waist!)
    // Projects inward strongly from the left & right flanks (carving the classic butterfly waist),
    // while leaving the central dorsal/ventral dome organically continuous (NO knife-cut cross!)
    double y_sec = -0.05;          // transverse waist position
    double t_sep2 = 0.038;         // smooth plump lateral rib thickness along Y
    double rnd_sep2 = 0.036;       // generous rounding radius -> soft organic butterfly notch!
    double pass_rx_frac = 0.64;    // carves ~36% lateral butterfly waist on left & right flanks
    double pass_rz_frac = 1.18;    // open over dorsal/ventral dome so each half stays one continuous wing!

    double k_fillet = 0.048;       // smooth concave fillet where septa meet outer shell wall
    double shell_thick = 0.062;    // outer shell thickness for cutaway mesh export

    // Positive INSIDE open outer ovoid cavity, 0 on inner wall, negative outside
    double phi_outer(const Vec3& p) const {
        double yn = std::clamp(p.y / ry, -1.25, 1.25);
        double taper = std::max(0.68, 1.0 - apex_taper * yn - waist_taper * yn * yn);
        double ax = rx * taper;
        double az = rz * taper;
        double ux = p.x / ax;
        double uy = p.y / ry;
        double uz = p.z / az;
        double k0 = std::sqrt(ux * ux + uy * uy + uz * uz);
        if (k0 < 1e-6) return std::min({ax, ry, az});
        double gx = ux / ax;
        double gy = uy / ry;
        double gz = uz / az;
        double k1 = std::sqrt(gx * gx + gy * gy + gz * gz);
        return -k0 * (k0 - 1.0) / std::max(k1, 1e-6);
    }

    // Positive in open air / window, negative INSIDE solid primary septum wall
    double phi_sep1(const Vec3& p) const {
        double dy = (p.y - win_y0) / win_ry;
        double dz = (p.z - win_z0) / win_rz;
        double r_win = std::sqrt(dy * dy + dz * dz);
        double a = std::abs(p.x) - (t_sep1 - rnd_sep1);
        double b = (1.0 - r_win) * std::min(win_ry, win_rz) - rnd_sep1;
        double d_raw = (a > 0.0 && b > 0.0) ? std::hypot(a, b) : std::max(a, b);
        return d_raw - rnd_sep1;
    }

    // Positive in open passage / chamber, negative INSIDE solid secondary transverse ribs
    double phi_sep2(const Vec3& p) const {
        double yn = std::clamp(y_sec / ry, -1.0, 1.0);
        double taper = 1.0 - apex_taper * yn - waist_taper * yn * yn;
        double prx = pass_rx_frac * rx * taper;
        double prz = pass_rz_frac * rz * taper;
        double r_pass = std::hypot(p.x / prx, p.z / prz);
        double a = std::abs(p.y - y_sec) - (t_sep2 - rnd_sep2);
        double b = (1.0 - r_pass) * std::min(prx, prz) - rnd_sep2;
        double d_raw = (a > 0.0 && b > 0.0) ? std::hypot(a, b) : std::max(a, b);
        return d_raw - rnd_sep2;
    }

    // Combined cavity SDF: >0 in valid interior space for kernel, <=0 inside shell or septa
    double phi(const Vec3& p) const {
        double d_out = phi_outer(p);
        double d_s1 = phi_sep1(p);
        double d_s2 = phi_sep2(p);
        return smin(smin(d_out, d_s1, k_fillet), d_s2, k_fillet);
    }

    // Inward normal pointing into the open chamber (normalized gradient of phi)
    Vec3 inward_normal(const Vec3& p) const {
        const double eps = 1e-4;
        double gx = phi(Vec3(p.x + eps, p.y, p.z)) - phi(Vec3(p.x - eps, p.y, p.z));
        double gy = phi(Vec3(p.x, p.y + eps, p.z)) - phi(Vec3(p.x, p.y - eps, p.z));
        double gz = phi(Vec3(p.x, p.y, p.z + eps)) - phi(Vec3(p.x, p.y, p.z - eps));
        return normalize_safe(Vec3(gx, gy, gz));
    }
};

// ---------------- Mesh & Solver Data Structures ----------------

struct Vertex {
    Vec3 pos;
    Vec3 vel;
    bool fixed = false;
    bool boundary = false;
    bool alive = true;
    double geo_base = 0.0;
    double geo_bnd = 0.0;
    double growth_bias = 1.0;
    int comp = 0;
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
    std::string preset = "walnut_hero";
    std::string out_dir = "./out";
    int steps = 2800;
    int frames = 96;
    int max_tris = 48000;
    int remesh_every = 16;
    int seed = 42;
    bool export_shell = true;

    double L0 = 0.032;
    double split_ratio = 1.36;
    double collapse_ratio = 0.48;
    double max_rest_ratio = 1.56;

    double growth_rate = 0.025;
    double interior_growth = 0.64;
    double margin_growth = 0.52;
    double margin_width = 0.24;
    double base_fade = 0.14;
    double aniso_tangent = 0.12;
    double crowd_inhib = 0.30;
    double growth_taper_start = 0.80; // gently taper growth during final maturation/thickening
    double noise_amp = 0.14;

    double k_stretch = 20.0;
    double k_bend_start = 2.4;
    double k_bend_end = 5.4;
    double k_rim_smooth = 2.4;

    // Nast 1941 developmental thickening schedule:
    // r_rep ramps from r_rep_start * L0 -> r_rep_end * L0 over u in [thicken_u0, thicken_u1]
    double r_rep_start = 2.05;
    double r_rep_end = 3.20;
    double thicken_u0 = 0.45;
    double thicken_u1 = 0.92;
    double k_rep = 28.0;
    int excl_hops = 3;

    // Cavity constraint
    bool use_cage = true;
    double wall_clear_frac = 0.52;  // wall clearance = wall_clear_frac * r_rep(u)
    double k_wall = 42.0;

    double dt = 0.024;
    double damping = 0.87;
    int tan_smooth_iters = 1;
    double tan_smooth_lambda = 0.16;
    int relax_tail = 120;

    WalnutCavity cav;

    double current_r_rep(double u) const {
        double s = smoothstep(thicken_u0, thicken_u1, u);
        return (r_rep_start + (r_rep_end - r_rep_start) * s) * L0;
    }

    double current_k_bend(double u) const {
        double s = smoothstep(thicken_u0, thicken_u1, u);
        return k_bend_start + (k_bend_end - k_bend_start) * s;
    }
};

struct Mesh {
    std::vector<Vertex> verts;
    std::vector<Tri> tris;
    std::unordered_map<uint64_t, EdgeRec> edges;
    std::vector<std::vector<int>> v_tris;

    struct ActiveEdge {
        int a, b;
        int opp0, opp1;
        double rest_len;
        bool is_boundary;
    };
    std::vector<ActiveEdge> active_edges;
    std::vector<std::pair<int, int>> bnd_neighbors;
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

    void compact(double default_L0) {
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
        rebuild_edge_map(default_L0, &new_rest);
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
                bnd_neighbors[a].second = b;
                bnd_neighbors[b].first = a;
            }
        }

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

// ---------------- Remeshing Operations (Manifold-Preserving) ----------------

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
        if (len > L_split) cands.push_back({len, kv.first});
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

        bool t0_ab = m.tri_has_directed_edge(t0, a, b);
        int c0 = m.opposite_vertex(t0, a, b);
        int c1 = (t1 != -1) ? m.opposite_vertex(t1, a, b) : -1;
        bool t1_ab = (t1 != -1) ? m.tri_has_directed_edge(t1, a, b) : false;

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
        if (len < L_col && er.rest_len < 0.85 * p.L0) cands.push_back(kv.first);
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
        if (a_bnd && b_bnd && !is_bnd_edge) continue;

        auto nbs_a = get_v_neighbors(m, a);
        auto nbs_b = get_v_neighbors(m, b);
        std::vector<int> common;
        std::set_intersection(nbs_a.begin(), nbs_a.end(), nbs_b.begin(), nbs_b.end(), std::back_inserter(common));
        int expected_common = is_bnd_edge ? 1 : 2;
        if ((int)common.size() != expected_common) continue;

        int keep = a, drop = b;
        Vec3 new_pos;
        if (a_bnd && !b_bnd) { keep = a; drop = b; new_pos = m.verts[a].pos; }
        else if (b_bnd && !a_bnd) { keep = b; drop = a; new_pos = m.verts[b].pos; }
        else { keep = a; drop = b; new_pos = 0.5 * (m.verts[a].pos + m.verts[b].pos); }

        std::vector<int> affected;
        for (int ti : m.v_tris[keep]) if (ti != er.t0 && ti != er.t1 && m.tris[ti].alive) affected.push_back(ti);
        for (int ti : m.v_tris[drop]) if (ti != er.t0 && ti != er.t1 && m.tris[ti].alive) affected.push_back(ti);

        bool ok = true;
        for (int ti : affected) {
            const auto& t = m.tris[ti];
            Vec3 p0 = m.verts[t.v[0]].pos, p1 = m.verts[t.v[1]].pos, p2 = m.verts[t.v[2]].pos;
            Vec3 old_n = cross(p1 - p0, p2 - p0);
            double old_a = old_n.norm();
            if (old_a < 1e-12) continue;

            Vec3 q[3] = {p0, p1, p2};
            for (int k = 0; k < 3; ++k) {
                if (t.v[k] == keep || t.v[k] == drop) q[k] = new_pos;
            }
            Vec3 new_n = cross(q[1] - q[0], q[2] - q[0]);
            double new_a = new_n.norm();
            if (new_a < 1e-10 || dot(old_n / old_a, new_n / new_a) < 0.4) { ok = false; break; }
            for (int k = 0; k < 3; ++k) {
                if ((q[k] - q[(k + 1) % 3]).norm() > 1.45 * p.split_ratio * p.L0) { ok = false; break; }
            }
            if (!ok) break;
        }
        if (!ok) continue;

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

        for (const auto& nv : new_tri_verts) add_tri_to_edges(m, nv[0], nv[1], nv[2], p.L0, hints);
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

        auto deg = [&](int v) { return (int)get_v_neighbors(m, v).size(); };
        auto target_deg = [&](int v) { return m.verts[v].boundary ? 4 : 6; };
        int da = deg(a), db = deg(b), dc = deg(c), dd = deg(d);
        int ta = target_deg(a), tb = target_deg(b), tc = target_deg(c), td = target_deg(d);
        int before = (da - ta)*(da - ta) + (db - tb)*(db - tb) + (dc - tc)*(dc - tc) + (dd - td)*(dd - td);
        int after = (da - 1 - ta)*(da - 1 - ta) + (db - 1 - tb)*(db - 1 - tb)
                  + (dc + 1 - tc)*(dc + 1 - tc) + (dd + 1 - td)*(dd + 1 - td);
        if (after >= before) continue;

        Vec3 pa = m.verts[a].pos, pb = m.verts[b].pos, pc = m.verts[c].pos, pd = m.verts[d].pos;
        Vec3 n0 = cross(pb - pa, pc - pa);
        Vec3 n1 = cross(pa - pb, pd - pb);
        double a0 = n0.norm(), a1 = n1.norm();
        if (a0 < 1e-12 || a1 < 1e-12) continue;
        n0 /= a0; n1 /= a1;
        if (dot(n0, n1) < 0.55) continue;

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
    m.compact(p.L0);
    m.build_physics_cache(p.excl_hops);
}

// ---------------- Spatial Hash for Self-Repulsion ----------------

struct SpatialHash {
    double inv_cell = 1.0;
    int table_size = 65536;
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

struct StepStats {
    int wall_contact_verts = 0;
    double min_phi = 1e9;
};

static StepStats physics_step(Mesh& m, const Params& p, SpatialHash& sh, double u_prog, bool do_growth) {
    int nv = (int)m.verts.size();
    int ne = (int)m.active_edges.size();
    m.compute_vertex_normals();

    std::vector<Vec3> forces(nv, Vec3(0, 0, 0));

    double cur_k_bend = p.current_k_bend(u_prog);
    double cur_r_rep = p.current_r_rep(u_prog);
    double kb_scaled = cur_k_bend * p.L0 * p.L0;
    double max_rest = p.max_rest_ratio * p.L0;
    double growth_taper = 1.0 - 0.85 * smoothstep(p.growth_taper_start, 1.0, u_prog);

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

            // --- Local growth of rest length ---
            if (do_growth && !(va.fixed && vb.fixed)) {
                double g_base_a = std::clamp(va.geo_base / std::max(p.base_fade, 1e-4), 0.0, 1.0);
                double g_base_b = std::clamp(vb.geo_base / std::max(p.base_fade, 1e-4), 0.0, 1.0);
                double g_base = 0.5 * (g_base_a + g_base_b);

                double d_bnd = 0.5 * (va.geo_bnd + vb.geo_bnd);
                double m_fac = std::exp(-d_bnd / std::max(p.margin_width, 1e-4));
                double g_zone = p.interior_growth + p.margin_growth * m_fac;

                double aniso_fac = 1.0;
                if (std::abs(p.aniso_tangent) > 1e-6 && d_bnd < 1.5 * p.margin_width) {
                    double d_geo = std::abs(vb.geo_base - va.geo_base) / std::max(len, 1e-6);
                    double rad_align = std::clamp(d_geo, 0.0, 1.0);
                    double tang_align = 1.0 - rad_align * rad_align;
                    aniso_fac = 1.0 + p.aniso_tangent * tang_align * m_fac;
                }

                double bias = 0.5 * (va.growth_bias + vb.growth_bias);
                double crowd = 0.5 * (m.v_crowd[a] + m.v_crowd[b]);
                double inhib = 1.0 / (1.0 + p.crowd_inhib * crowd);

                double g_eff = g_base * g_zone * aniso_fac * bias * inhib * growth_taper;
                ae.rest_len = std::min(ae.rest_len * (1.0 + p.growth_rate * g_eff * p.dt), max_rest);
            }

            // --- In-plane membrane spring force ---
            double f_mag = p.k_stretch * (len - ae.rest_len);
            Vec3 fs = edir * f_mag;
            lf[a] += fs;
            lf[b] -= fs;

            // --- Bridson Dihedral Hinge Bending Force ---
            if (!ae.is_boundary && ae.opp0 >= 0 && ae.opp1 >= 0 && kb_scaled > 0.0) {
                int c = ae.opp0;
                int d = ae.opp1;
                const Vec3& xa = va.pos;
                const Vec3& xb = vb.pos;
                const Vec3& xc = m.verts[c].pos;
                const Vec3& xd = m.verts[d].pos;

                Vec3 N1 = cross(evec, xc - xa);
                Vec3 N2 = cross(xd - xa, evec);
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
                    double dtheta = std::clamp(theta, -2.3, 2.3);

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

    #pragma omp parallel for schedule(static)
    for (int i = 0; i < nv; ++i) {
        Vec3 sum(0, 0, 0);
        for (int t = 0; t < nthreads; ++t) sum += tls_forces[t][i];
        forces[i] = sum;
    }

    // 2. Boundary curve smoothing (keeps folded lobe margins plump & silky smooth)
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

    // 3. 3D Spatial-Hash Self-Repulsion + Local Crowding
    if (p.k_rep > 0.0 || p.crowd_inhib > 0.0) {
        sh.build(m.verts, cur_r_rep);
        double r_rep2 = cur_r_rep * cur_r_rep;
        double r_inner = 0.58 * cur_r_rep;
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
                            if (m.verts[i].comp == m.verts[j].comp && m.is_excluded(i, j)) continue;

                            double d = std::sqrt(d2);
                            double q = 1.0 - d / cur_r_rep;
                            crowd += q;
                            if (p.k_rep > 0.0) {
                                double q_in = (d < r_inner) ? (1.0 - d / r_inner) : 0.0;
                                double mag = p.k_rep * p.L0 * (q * q + 4.5 * q_in * q_in);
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

    // 4. Unilateral Rigid Walnut Cavity Wall + Septum Contact Force & Integration
    double r_wall = p.wall_clear_frac * cur_r_rep;
    double r_hard = 0.55 * r_wall;
    double max_disp = 0.20 * p.L0;

    int contact_count = 0;
    double min_phi = 1e9;

    #pragma omp parallel for schedule(static) reduction(+:contact_count) reduction(min:min_phi)
    for (int i = 0; i < nv; ++i) {
        auto& v = m.verts[i];
        if (v.fixed) {
            v.vel = Vec3(0, 0, 0);
            continue;
        }
        Vec3 f = forces[i];

        if (p.use_cage) {
            double phi = p.cav.phi(v.pos);
            if (phi < min_phi) min_phi = phi;
            if (phi < r_wall) {
                ++contact_count;
                Vec3 n_in = p.cav.inward_normal(v.pos);
                double pen = r_wall - phi;
                double pen_n = pen / std::max(r_wall, 1e-6);
                f += n_in * (p.k_wall * pen * (1.0 + 3.5 * pen_n));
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

        // Hard safety projection against rigid walnut shell & septa
        if (p.use_cage) {
            double phi2 = p.cav.phi(v.pos);
            if (phi2 < r_hard) {
                Vec3 n_in = p.cav.inward_normal(v.pos);
                v.pos += n_in * (r_hard - phi2);
                double vn = dot(v.vel, n_in);
                if (vn < 0.0) v.vel -= n_in * vn;
            }
        }
    }

    return {contact_count, min_phi};
}

static void sync_rest_lens_to_map(Mesh& m) {
    for (const auto& ae : m.active_edges) {
        auto it = m.edges.find(edge_key(ae.a, ae.b));
        if (it != m.edges.end()) it->second.rest_len = ae.rest_len;
    }
}

// Measure actual non-excluded minimum & 5th-percentile self-contact distance for Solidify calibration
static std::pair<double, double> measure_self_clearance(const Mesh& m, double search_r) {
    SpatialHash sh;
    sh.build(m.verts, search_r);
    int nv = (int)m.verts.size();
    int mask = sh.table_size - 1;
    double r2 = search_r * search_r;
    std::vector<double> nearest(nv, search_r);

    #pragma omp parallel for schedule(dynamic, 128)
    for (int i = 0; i < nv; ++i) {
        const Vec3 pi = m.verts[i].pos;
        int ix = (int)std::floor(pi.x * sh.inv_cell);
        int iy = (int)std::floor(pi.y * sh.inv_cell);
        int iz = (int)std::floor(pi.z * sh.inv_cell);
        double best2 = r2;
        for (int dx = -1; dx <= 1; ++dx) {
            for (int dy = -1; dy <= 1; ++dy) {
                for (int dz = -1; dz <= 1; ++dz) {
                    uint32_t h = SpatialHash::hash_cell(ix + dx, iy + dy, iz + dz, mask);
                    for (int j = sh.head[h]; j != -1; j = sh.next[j]) {
                        if (j == i) continue;
                        Vec3 diff = pi - m.verts[j].pos;
                        double d2 = diff.norm2();
                        if (d2 >= best2 || d2 < 1e-14) continue;
                        if (m.verts[i].comp == m.verts[j].comp && m.is_excluded(i, j)) continue;
                        best2 = d2;
                    }
                }
            }
        }
        nearest[i] = std::sqrt(best2);
    }

    std::vector<double> active;
    active.reserve(nv);
    for (double d : nearest) if (d < search_r * 0.999) active.push_back(d);
    if (active.empty()) return {search_r, search_r};
    std::sort(active.begin(), active.end());
    double d_min = active.front();
    double d_p05 = active[(size_t)(0.05 * (active.size() - 1))];
    return {d_min, d_p05};
}

// ---------------- Bilateral Walnut Cotyledon Seed Generator ----------------

// 2D butterfly SDF (<0 inside compact smooth bilateral embryonic cotyledons + central bridge)
static double butterfly_mask_2d(double x, double y) {
    double ax = std::abs(x);
    // Compact embryonic bridge passing cleanly through primary septum window (around y=0.04)
    double d_bridge = (std::hypot(ax / 0.21, (y - 0.04) / 0.095) - 1.0) * 0.095;
    // Upper (apical) cotyledon lobe on each side (generous free space inside cavity!)
    double d_upper = (std::hypot((ax - 0.27) / 0.18, (y - 0.19) / 0.17) - 1.0) * 0.17;
    // Lower (basal) cotyledon lobe on each side
    double d_lower = (std::hypot((ax - 0.27) / 0.18, (y + 0.17) / 0.16) - 1.0) * 0.16;
    // Connecting lateral body between upper and lower lobes
    double d_mid = (std::hypot((ax - 0.24) / 0.15, (y - 0.01) / 0.20) - 1.0) * 0.15;

    double d_wing = smin(smin(d_upper, d_lower, 0.075), d_mid, 0.07);
    return smin(d_bridge, d_wing, 0.075);
}

static Mesh create_walnut_seed(const Params& p) {
    Mesh m;
    std::mt19937 rng(p.seed);
    std::uniform_real_distribution<double> udist(-1.0, 1.0);

    // Random phases for left and right wings (bilateral macro symmetry, organic local uniqueness!)
    double phL1 = udist(rng) * PI, phL2 = udist(rng) * PI, phL3 = udist(rng) * PI;
    double phR1 = udist(rng) * PI, phR2 = udist(rng) * PI, phR3 = udist(rng) * PI;

    // Build equilateral triangular lattice covering [-0.68, 0.68] x [-0.56, 0.58]
    double h = p.L0 * 1.02;
    double dy = h * std::sqrt(3.0) * 0.5;
    int ny = (int)std::ceil(1.24 / dy) + 2;
    int nx = (int)std::ceil(1.44 / h) + 2;

    double x0 = -0.5 * nx * h;
    double y0 = -0.5 * ny * dy;

    std::vector<std::vector<int>> grid_id(ny, std::vector<int>(nx, -1));
    std::vector<std::pair<double, double>> v_xy;

    for (int j = 0; j < ny; ++j) {
        double y = y0 + j * dy;
        double x_off = (j & 1) ? 0.5 * h : 0.0;
        for (int i = 0; i < nx; ++i) {
            double x = x0 + i * h + x_off;
            if (butterfly_mask_2d(x, y) <= 0.25 * h) {
                grid_id[j][i] = (int)v_xy.size();
                v_xy.push_back({x, y});
            }
        }
    }

    // Collect equilateral triangles where all 3 vertices exist and centroid is inside mask
    std::vector<std::array<int, 3>> raw_tris;
    auto try_tri = [&](int a, int b, int c) {
        if (a < 0 || b < 0 || c < 0) return;
        double cx = (v_xy[a].first + v_xy[b].first + v_xy[c].first) / 3.0;
        double cy = (v_xy[a].second + v_xy[b].second + v_xy[c].second) / 3.0;
        if (butterfly_mask_2d(cx, cy) <= 0.02 * h) {
            raw_tris.push_back({a, b, c});
        }
    };

    for (int j = 0; j + 1 < ny; ++j) {
        bool odd = (j & 1) != 0;
        for (int i = 0; i + 1 < nx; ++i) {
            int bl = grid_id[j][i];
            int br = grid_id[j][i + 1];
            int tl = grid_id[j + 1][i];
            int tr = grid_id[j + 1][i + 1];
            if (!odd) {
                // Row j at i*h, Row j+1 shifted +0.5*h -> tl is above midpoint of (bl, br)!
                try_tri(bl, br, tl);
                try_tri(br, tr, tl);
            } else {
                // Row j shifted +0.5*h, Row j+1 at i*h -> br is right of bl, tr is above midpoint!
                try_tri(bl, br, tr);
                try_tri(bl, tr, tl);
            }
        }
    }

    // Prune any non-manifold "pinch" vertices or isolated triangles (keep largest edge-connected component)
    std::vector<bool> tri_keep(raw_tris.size(), true);
    for (int iter = 0; iter < 5; ++iter) {
        // Remove triangles sharing only 1 edge? No, corner triangles with 1 interior edge are fine;
        // check vertex-fan manifoldness: each used vertex should have a single connected fan!
        std::vector<std::vector<int>> v2t(v_xy.size());
        for (int ti = 0; ti < (int)raw_tris.size(); ++ti) {
            if (!tri_keep[ti]) continue;
            for (int k = 0; k < 3; ++k) v2t[raw_tris[ti][k]].push_back(ti);
        }
        bool changed = false;
        for (int vi = 0; vi < (int)v_xy.size(); ++vi) {
            if (v2t[vi].size() <= 1) continue;
            // BFS over triangles incident to vi via shared edges incident to vi
            std::vector<bool> vis(v2t[vi].size(), false);
            std::queue<int> q;
            q.push(0);
            vis[0] = true;
            int cnt = 1;
            while (!q.empty()) {
                int u = q.front(); q.pop();
                auto tu = raw_tris[v2t[vi][u]];
                for (int w = 0; w < (int)v2t[vi].size(); ++w) {
                    if (vis[w]) continue;
                    auto tw = raw_tris[v2t[vi][w]];
                    int shared = 0;
                    for (int a = 0; a < 3; ++a)
                        for (int b = 0; b < 3; ++b)
                            if (tu[a] == tw[b]) ++shared;
                    if (shared >= 2) { vis[w] = true; q.push(w); ++cnt; }
                }
            }
            if (cnt < (int)v2t[vi].size()) {
                // Non-manifold pinch vertex: drop the smaller fan component
                for (int w = 0; w < (int)v2t[vi].size(); ++w) {
                    if (!vis[w]) { tri_keep[v2t[vi][w]] = false; changed = true; }
                }
            }
        }
        if (!changed) break;
    }

    // Build Mesh vertices & smooth 2D boundary contour onto butterfly_mask_2d = 0
    std::vector<int> used(v_xy.size(), -1);
    for (int ti = 0; ti < (int)raw_tris.size(); ++ti) {
        if (!tri_keep[ti]) continue;
        for (int k = 0; k < 3; ++k) {
            int ov = raw_tris[ti][k];
            if (used[ov] == -1) {
                used[ov] = (int)m.verts.size();
                Vertex v;
                v.pos = Vec3(v_xy[ov].first, v_xy[ov].second, 0.0);
                m.verts.push_back(v);
            }
        }
        m.tris.push_back({{used[raw_tris[ti][0]], used[raw_tris[ti][1]], used[raw_tris[ti][2]]}, true});
    }

    m.rebuild_edge_map(p.L0);

    // Light 2D boundary fairing + interior relaxation for super clean equilateral seed mesh
    int nv = (int)m.verts.size();
    std::vector<std::vector<int>> adj(nv);
    for (const auto& kv : m.edges) {
        adj[kv.second.a].push_back(kv.second.b);
        adj[kv.second.b].push_back(kv.second.a);
    }
    for (int it = 0; it < 4; ++it) {
        std::vector<Vec3> np(nv);
        for (int i = 0; i < nv; ++i) {
            np[i] = m.verts[i].pos;
            if (m.verts[i].boundary) {
                // Smooth along boundary neighbors then softly project onto mask=0
                Vec3 sum(0, 0, 0);
                int cnt = 0;
                for (int nb : adj[i]) {
                    if (m.verts[nb].boundary) { sum += m.verts[nb].pos; ++cnt; }
                }
                if (cnt == 2) {
                    Vec3 q = 0.65 * m.verts[i].pos + 0.35 * (sum * 0.5);
                    double eps = 1e-4;
                    double f = butterfly_mask_2d(q.x, q.y);
                    double gx = (butterfly_mask_2d(q.x + eps, q.y) - butterfly_mask_2d(q.x - eps, q.y)) / (2.0 * eps);
                    double gy = (butterfly_mask_2d(q.x, q.y + eps) - butterfly_mask_2d(q.x, q.y - eps)) / (2.0 * eps);
                    double gn2 = gx * gx + gy * gy;
                    if (gn2 > 1e-8) {
                        q.x -= 0.5 * f * gx / gn2;
                        q.y -= 0.5 * f * gy / gn2;
                    }
                    np[i] = q;
                }
            } else if (!adj[i].empty()) {
                Vec3 avg(0, 0, 0);
                for (int nb : adj[i]) avg += m.verts[nb].pos;
                avg /= (double)adj[i].size();
                np[i] = 0.7 * m.verts[i].pos + 0.3 * avg;
            }
        }
        for (int i = 0; i < nv; ++i) m.verts[i].pos = np[i];
    }

    // Apply smooth 3D organic buckling seed + bilateral embryonic anchor + growth bias
    for (int i = 0; i < nv; ++i) {
        auto& v = m.verts[i];
        double x = v.pos.x;
        double y = v.pos.y;

        // Smooth bridge attenuation so central embryonic bridge sits cleanly at z = 0 in the window!
        double bridge_w = smoothstep(0.08, 0.24, std::abs(x));
        bool is_left = (x < 0.0);
        double p1 = is_left ? phL1 : phR1;
        double p2 = is_left ? phL2 : phR2;
        double p3 = is_left ? phL3 : phR3;

        // Gentle, smooth low-frequency 3D symmetry-breaking undulation (NO pre-baked corrugation!)
        // In Cage OFF this lets the wings flare wide open into sweeping ruffled rosettes;
        // in Cage ON wall compression drives rich 3D folding inside all four chambers!
        double wave = 0.028 * std::sin(4.8 * y + p1) * std::cos(3.8 * x + p2)
                    + 0.014 * std::cos(6.5 * x - 4.0 * y + p3);
        v.pos.z = bridge_w * (wave + 0.003 * udist(rng));

        // Ensure seed starts strictly inside cavity with generous clearance
        if (p.use_cage) {
            double phi = p.cav.phi(v.pos);
            double safe_margin = 0.07;
            if (phi < safe_margin) {
                Vec3 n_in = p.cav.inward_normal(v.pos);
                v.pos += n_in * (safe_margin - phi);
            }
        }

        // Fix a compact embryonic axis core right at the center of the bridge
        double d_core = std::hypot(x / 0.075, (y - p.cav.win_y0) / 0.068);
        v.fixed = (d_core <= 1.0);
        v.comp = 0;

        // Smooth spatial growth bias (organic lobe-to-lobe richness, natural L/R slight asymmetry)
        double mod = 1.0 + p.noise_amp * (0.60 * std::sin(6.5 * y + p2) * std::cos(5.0 * x + p1)
                                        + 0.40 * std::cos(9.0 * x + 7.0 * y + p3));
        v.growth_bias = std::clamp(mod, 0.72, 1.32);
    }

    m.rebuild_edge_map(p.L0);
    m.build_physics_cache(p.excl_hops);
    return m;
}

// ---------------- Razor-Smooth Analytic Parametric Walnut Shell & Septa Exporter ----------------

struct SimpleMesh {
    std::vector<Vec3> verts;
    std::vector<std::array<int, 3>> tris;

    void append(const SimpleMesh& other) {
        int off = (int)verts.size();
        verts.insert(verts.end(), other.verts.begin(), other.verts.end());
        for (const auto& t : other.tris) {
            tris.push_back({t[0] + off, t[1] + off, t[2] + off});
        }
    }

    void save_obj(const std::string& path) const {
        std::ofstream out(path);
        if (!out) return;
        out << std::fixed << std::setprecision(6);
        for (const auto& v : verts) out << "v " << v.x << " " << v.y << " " << v.z << "\n";
        for (const auto& t : tris) out << "f " << (t[0] + 1) << " " << (t[1] + 1) << " " << (t[2] + 1) << "\n";
    }
};

// Project a point onto the exact isosurface { phi_outer(p) = target_phi } along radial ray / gradient
static Vec3 project_onto_outer_iso(const WalnutCavity& cav, Vec3 p, double target_phi) {
    const double eps = 1e-4;
    for (int it = 0; it < 6; ++it) {
        double f = cav.phi_outer(p) - target_phi;
        if (std::abs(f) < 1e-6) break;
        double gx = (cav.phi_outer(Vec3(p.x + eps, p.y, p.z)) - cav.phi_outer(Vec3(p.x - eps, p.y, p.z))) / (2.0 * eps);
        double gy = (cav.phi_outer(Vec3(p.x, p.y + eps, p.z)) - cav.phi_outer(Vec3(p.x, p.y - eps, p.z))) / (2.0 * eps);
        double gz = (cav.phi_outer(Vec3(p.x, p.y, p.z + eps)) - cav.phi_outer(Vec3(p.x, p.y, p.z - eps))) / (2.0 * eps);
        double gn2 = gx * gx + gy * gy + gz * gz;
        if (gn2 < 1e-10) break;
        p.x -= f * gx / gn2;
        p.y -= f * gy / gn2;
        p.z -= f * gz / gn2;
    }
    return p;
}

// Build a 100% smooth parametric cutaway ovoid shell cap (either lower cradle z <= z_cut or upper dome z >= z_cut)
// with zero voxel staircasing and a crisp bevelled equatorial rim!
static SimpleMesh build_parametric_shell_cap(
    const WalnutCavity& cav, bool is_lower, double z_cut, double wall_thick, int nu = 128, int nv = 40
) {
    SimpleMesh sm;
    // Polar parameter around Z axis: latitude alpha from pole (+-PI/2) to cut angle
    double pole_sign = is_lower ? -1.0 : 1.0;
    double a_pole = pole_sign * (0.5 * PI - 0.002);
    double a_cut = std::asin(std::clamp(z_cut / cav.rz, -0.95, 0.95));

    // Helper: evaluate exact point on iso-surface target_phi at (u, alpha), keeping z exact at rim!
    auto eval_surf = [&](double u, double alpha, double target_phi, bool clamp_z_rim) -> Vec3 {
        double ca = std::cos(alpha), sa = std::sin(alpha);
        double y0 = cav.ry * ca * std::sin(u);
        double yn = std::clamp(y0 / cav.ry, -1.0, 1.0);
        double taper = 1.0 - cav.apex_taper * yn - cav.waist_taper * yn * yn;
        double scale = 1.0 - target_phi / std::min({cav.rx, cav.ry, cav.rz});
        Vec3 q(cav.rx * taper * ca * std::cos(u) * scale,
               y0 * scale,
               cav.rz * taper * sa * scale);
        if (clamp_z_rim) {
            // Project onto phi_outer = target_phi while keeping z == z_cut cleanly!
            q.z = z_cut;
            const double eps = 1e-4;
            for (int it = 0; it < 8; ++it) {
                double f = cav.phi_outer(q) - target_phi;
                if (std::abs(f) < 1e-6) break;
                double gx = (cav.phi_outer(Vec3(q.x + eps, q.y, q.z)) - cav.phi_outer(Vec3(q.x - eps, q.y, q.z))) / (2.0 * eps);
                double gy = (cav.phi_outer(Vec3(q.x, q.y + eps, q.z)) - cav.phi_outer(Vec3(q.x, q.y - eps, q.z))) / (2.0 * eps);
                double gn2 = gx * gx + gy * gy;
                if (gn2 < 1e-10) break;
                q.x -= f * gx / gn2;
                q.y -= f * gy / gn2;
            }
            return q;
        }
        return project_onto_outer_iso(cav, q, target_phi);
    };

    // Build closed profile cross-section at every azimuth u:
    // Pole_out -> nv rings out -> bevel rim -> nv rings in -> Pole_in
    // Grid rings: j = 0 (outer pole), 1..nv (outer wall up to rim), nv+1 (rim outer bevel),
    // nv+2 (rim inner bevel), nv+3..2*nv+2 (inner wall down to pole), 2*nv+3 (inner pole).
    int v_pole_out = (int)sm.verts.size();
    sm.verts.push_back(project_onto_outer_iso(cav, Vec3(0, 0, pole_sign * (cav.rz + wall_thick)), -wall_thick));
    int v_pole_in = (int)sm.verts.size();
    sm.verts.push_back(project_onto_outer_iso(cav, Vec3(0, 0, pole_sign * cav.rz), 0.0));

    // Store ring vertex indices: out_ring[j][i] for j=0..nv-1, in_ring[j][i] for j=0..nv-1
    // plus 2 bevel rings on the cut rim for crisp specular highlight!
    std::vector<std::vector<int>> out_r(nv, std::vector<int>(nu));
    std::vector<std::vector<int>> in_r(nv, std::vector<int>(nu));
    std::vector<int> rim_mid_r(nu);

    double rim_bevel_z = z_cut - pole_sign * (0.18 * wall_thick);
    for (int j = 0; j < nv; ++j) {
        double frac = (double)(j + 1) / nv; // (0, 1]
        // Smooth spacing near pole and rim
        double alpha = a_pole + (a_cut - a_pole) * frac;
        bool at_rim = (j == nv - 1);
        for (int i = 0; i < nu; ++i) {
            double u = 2.0 * PI * i / nu;
            Vec3 po = eval_surf(u, alpha, -wall_thick, at_rim);
            Vec3 pi = eval_surf(u, alpha, 0.0, at_rim);
            if (at_rim) {
                po.z = z_cut - pole_sign * 0.004;
                pi.z = z_cut - pole_sign * 0.004;
            }
            out_r[j][i] = (int)sm.verts.size();
            sm.verts.push_back(po);
            in_r[j][i] = (int)sm.verts.size();
            sm.verts.push_back(pi);
        }
    }
    for (int i = 0; i < nu; ++i) {
        double u = 2.0 * PI * i / nu;
        Vec3 pm = eval_surf(u, a_cut, -0.5 * wall_thick, true);
        pm.z = z_cut + pole_sign * 0.003;
        rim_mid_r[i] = (int)sm.verts.size();
        sm.verts.push_back(pm);
    }

    auto add_tri = [&](int a, int b, int c, bool flip) {
        if (flip) std::swap(b, c);
        sm.tris.push_back({a, b, c});
    };

    // Outer pole fan (normal outward from cavity)
    bool flip_out = is_lower; // check orientation: at lower pole (-Z), +u is CCW from +Z so pole->r[0]->r[1] points +Z (inward), thus flip_out=true!
    for (int i = 0; i < nu; ++i) {
        int i1 = (i + 1) % nu;
        add_tri(v_pole_out, out_r[0][i], out_r[0][i1], flip_out);
        add_tri(v_pole_in, in_r[0][i], in_r[0][i1], !flip_out);
    }

    // Outer & inner wall quads
    for (int j = 0; j + 1 < nv; ++j) {
        for (int i = 0; i < nu; ++i) {
            int i1 = (i + 1) % nu;
            // Outer wall
            add_tri(out_r[j][i], out_r[j + 1][i], out_r[j + 1][i1], flip_out);
            add_tri(out_r[j][i], out_r[j + 1][i1], out_r[j][i1], flip_out);
            // Inner wall (opposite normal!)
            add_tri(in_r[j][i], in_r[j + 1][i], in_r[j + 1][i1], !flip_out);
            add_tri(in_r[j][i], in_r[j + 1][i1], in_r[j][i1], !flip_out);
        }
    }

    // Rounded bevel rim connecting outer top ring -> rim_mid -> inner top ring
    for (int i = 0; i < nu; ++i) {
        int i1 = (i + 1) % nu;
        int o0 = out_r[nv - 1][i], o1 = out_r[nv - 1][i1];
        int m0 = rim_mid_r[i], m1 = rim_mid_r[i1];
        int n0 = in_r[nv - 1][i], n1 = in_r[nv - 1][i1];
        add_tri(o0, m0, m1, flip_out);
        add_tri(o0, m1, o1, flip_out);
        add_tri(m0, n0, n1, flip_out);
        add_tri(m0, n1, m1, flip_out);
    }
    return sm;
}

// Build razor-smooth parametric internal septa (primary septum plate with elliptical central window
// + secondary transverse annular rib plate), both cleanly trimmed to phi_outer <= -0.008 and z <= z_clip!
static SimpleMesh build_parametric_septa(const WalnutCavity& cav, double z_clip = 0.28) {
    SimpleMesh sm;

    // Helper: extruded flat annular plate in a coordinate frame, with smooth bevelled rim edges
    // 1. Primary longitudinal septum in plane x in [-t, +t], spanned radially from window rim to outer cavity boundary
    {
        int nu = 128;
        int nr = 10;
        double t_half = cav.t_sep1 * 0.85;
        std::vector<std::vector<Vec3>> pts(nr + 1, std::vector<Vec3>(nu));

        for (int i = 0; i < nu; ++i) {
            double ang = 2.0 * PI * i / nu;
            double dy = std::cos(ang);
            double dz = std::sin(ang);
            // Inner boundary on elliptical window rim
            double y_in = cav.win_y0 + cav.win_ry * dy;
            double z_in = cav.win_z0 + cav.win_rz * dz;
            // Find outer boundary along ray from (win_y0, win_z0) hitting phi_outer(0, y, z) = -0.015 or z = z_clip
            double s_lo = 1.0, s_hi = 10.0;
            for (int it = 0; it < 28; ++it) {
                double s_mid = 0.5 * (s_lo + s_hi);
                double yy = cav.win_y0 + s_mid * cav.win_ry * dy;
                double zz = cav.win_z0 + s_mid * cav.win_rz * dz;
                bool inside = (cav.phi_outer(Vec3(0.0, yy, zz)) >= -0.015) && (zz <= z_clip);
                if (inside) s_lo = s_mid; else s_hi = s_mid;
            }
            double y_out = cav.win_y0 + s_lo * cav.win_ry * dy;
            double z_out = cav.win_z0 + s_lo * cav.win_rz * dz;
            for (int j = 0; j <= nr; ++j) {
                double f = (double)j / nr;
                pts[j][i] = Vec3(0.0, y_in + (y_out - y_in) * f, z_in + (z_out - z_in) * f);
            }
        }

        // Create +X face, -X face, inner window rim wall, and outer/top rim wall
        std::vector<std::vector<int>> vpos(nr + 1, std::vector<int>(nu));
        std::vector<std::vector<int>> vneg(nr + 1, std::vector<int>(nu));
        for (int j = 0; j <= nr; ++j) {
            for (int i = 0; i < nu; ++i) {
                Vec3 p = pts[j][i];
                vpos[j][i] = (int)sm.verts.size(); sm.verts.push_back(Vec3(+t_half, p.y, p.z));
                vneg[j][i] = (int)sm.verts.size(); sm.verts.push_back(Vec3(-t_half, p.y, p.z));
            }
        }
        for (int j = 0; j < nr; ++j) {
            for (int i = 0; i < nu; ++i) {
                int i1 = (i + 1) % nu;
                // +X face (outward normal +X)
                sm.tris.push_back({vpos[j][i], vpos[j + 1][i], vpos[j + 1][i1]});
                sm.tris.push_back({vpos[j][i], vpos[j + 1][i1], vpos[j][i1]});
                // -X face (outward normal -X)
                sm.tris.push_back({vneg[j][i], vneg[j + 1][i1], vneg[j + 1][i]});
                sm.tris.push_back({vneg[j][i], vneg[j][i1], vneg[j + 1][i1]});
            }
        }
        // Stitch inner window rim (j=0) and outer/top rim (j=nr)
        for (int i = 0; i < nu; ++i) {
            int i1 = (i + 1) % nu;
            sm.tris.push_back({vpos[0][i], vpos[0][i1], vneg[0][i1]});
            sm.tris.push_back({vpos[0][i], vneg[0][i1], vneg[0][i]});
            sm.tris.push_back({vpos[nr][i], vneg[nr][i1], vpos[nr][i1]});
            sm.tris.push_back({vpos[nr][i], vneg[nr][i], vneg[nr][i1]});
        }
    }

    // 2. Secondary transverse rib in plane y in [y_sec - t2, y_sec + t2], spanning from inner passage to outer shell
    // Only builds the real lateral inward-projecting butterfly ribs (where inner passage lies inside outer shell!)
    {
        int nu = 160;
        int nr = 8;
        double t_half = cav.t_sep2 * 0.78;
        double yn = std::clamp(cav.y_sec / cav.ry, -1.0, 1.0);
        double taper = 1.0 - cav.apex_taper * yn - cav.waist_taper * yn * yn;
        double prx = cav.pass_rx_frac * cav.rx * taper;
        double prz = cav.pass_rz_frac * cav.rz * taper;
        double z_clip_sec = std::min(z_clip, 0.16);

        std::vector<std::vector<Vec3>> pts(nr + 1, std::vector<Vec3>(nu));
        std::vector<bool> valid_u(nu, false);

        for (int i = 0; i < nu; ++i) {
            double ang = 2.0 * PI * i / nu;
            double dx = std::cos(ang), dz = std::sin(ang);
            double x_in = prx * dx, z_in = prz * dz;
            // Check if the inner passage rim actually lies inside the outer shell wall at this angle!
            double phi_in = cav.phi_outer(Vec3(x_in, cav.y_sec, z_in));
            if (phi_in > 0.005 && z_in <= z_clip_sec) {
                valid_u[i] = true;
                double s_lo = 1.0, s_hi = 3.0;
                for (int it = 0; it < 28; ++it) {
                    double s_mid = 0.5 * (s_lo + s_hi);
                    double xx = s_mid * prx * dx;
                    double zz = s_mid * prz * dz;
                    if (cav.phi_outer(Vec3(xx, cav.y_sec, zz)) >= -0.015) s_lo = s_mid;
                    else s_hi = s_mid;
                }
                double x_out = s_lo * prx * dx;
                double z_out = s_lo * prz * dz;
                for (int j = 0; j <= nr; ++j) {
                    double f = (double)j / nr;
                    double xx = x_in + (x_out - x_in) * f;
                    double zz = std::min(z_clip_sec, z_in + (z_out - z_in) * f);
                    pts[j][i] = Vec3(xx, cav.y_sec, zz);
                }
            } else {
                // Degenerate point on shell wall so boundary edges cap cleanly
                for (int j = 0; j <= nr; ++j) pts[j][i] = Vec3(x_in, cav.y_sec, std::min(z_clip_sec, z_in));
            }
        }

        std::vector<std::vector<int>> vpos(nr + 1, std::vector<int>(nu));
        std::vector<std::vector<int>> vneg(nr + 1, std::vector<int>(nu));
        for (int j = 0; j <= nr; ++j) {
            for (int i = 0; i < nu; ++i) {
                Vec3 p = pts[j][i];
                vpos[j][i] = (int)sm.verts.size(); sm.verts.push_back(Vec3(p.x, cav.y_sec + t_half, p.z));
                vneg[j][i] = (int)sm.verts.size(); sm.verts.push_back(Vec3(p.x, cav.y_sec - t_half, p.z));
            }
        }
        for (int i = 0; i < nu; ++i) {
            int i1 = (i + 1) % nu;
            if (!valid_u[i] || !valid_u[i1]) continue;
            for (int j = 0; j < nr; ++j) {
                sm.tris.push_back({vpos[j][i], vpos[j + 1][i1], vpos[j + 1][i]});
                sm.tris.push_back({vpos[j][i], vpos[j][i1], vpos[j + 1][i1]});
                sm.tris.push_back({vneg[j][i], vneg[j + 1][i], vneg[j + 1][i1]});
                sm.tris.push_back({vneg[j][i], vneg[j + 1][i1], vneg[j][i1]});
            }
            sm.tris.push_back({vpos[0][i], vneg[0][i1], vpos[0][i1]});
            sm.tris.push_back({vpos[0][i], vneg[0][i], vneg[0][i1]});
            sm.tris.push_back({vpos[nr][i], vpos[nr][i1], vneg[nr][i1]});
            sm.tris.push_back({vpos[nr][i], vneg[nr][i1], vneg[nr][i]});
        }
        // Cap open ends where valid_u transitions false <-> true
        for (int i = 0; i < nu; ++i) {
            int ip = (i + nu - 1) % nu;
            int in = (i + 1) % nu;
            if (valid_u[i] && !valid_u[ip]) {
                for (int j = 0; j < nr; ++j) {
                    sm.tris.push_back({vpos[j][i], vpos[j + 1][i], vneg[j + 1][i]});
                    sm.tris.push_back({vpos[j][i], vneg[j + 1][i], vneg[j][i]});
                }
            }
            if (valid_u[i] && !valid_u[in]) {
                for (int j = 0; j < nr; ++j) {
                    sm.tris.push_back({vpos[j][i], vneg[j + 1][i], vpos[j + 1][i]});
                    sm.tris.push_back({vpos[j][i], vneg[j][i], vneg[j + 1][i]});
                }
            }
        }
    }

    return sm;
}

static void export_matching_shell_meshes(const WalnutCavity& cav, const std::string& out_dir) {
    SimpleMesh cradle = build_parametric_shell_cap(cav, /*is_lower=*/true, /*z_cut=*/0.03, cav.shell_thick, 128, 40);
    cradle.save_obj((fs::path(out_dir) / "shell_cradle.obj").string());

    SimpleMesh upper = build_parametric_shell_cap(cav, /*is_lower=*/false, /*z_cut=*/0.03, 0.018, 128, 36);
    upper.save_obj((fs::path(out_dir) / "shell_upper_ghost.obj").string());

    SimpleMesh septa = build_parametric_septa(cav, /*z_clip=*/0.22);
    septa.save_obj((fs::path(out_dir) / "shell_septa.obj").string());

    std::cout << "[shell-export] parametric cradle=" << cradle.tris.size() << " tris, "
              << "upper=" << upper.tris.size() << " tris, "
              << "septa=" << septa.tris.size() << " tris\n" << std::flush;
}

// ---------------- Presets & CLI ----------------

static Params get_preset_params(const std::string& preset) {
    Params p;
    p.preset = preset;

    if (preset == "walnut_hero") {
        // Hero thin-then-thicken walnut kernel inside rigid 4-chamber walnut cavity (Nast 1941)
        // Compact smooth embryonic butterfly -> free early expansion & gentle buckling ->
        // rigid shell & septum compression -> dense 4-chamber folding -> late-stage plumping!
        p.L0 = 0.026;
        p.steps = 3800;
        p.frames = 108;
        p.max_tris = 72000;
        p.remesh_every = 18;

        p.growth_rate = 0.036;
        p.interior_growth = 0.56;
        p.margin_growth = 0.88;
        p.margin_width = 0.24;
        p.base_fade = 0.10;
        p.aniso_tangent = 0.22;
        p.crowd_inhib = 0.14;
        p.growth_taper_start = 0.85;
        p.noise_amp = 0.15;

        p.k_stretch = 24.0;
        p.k_bend_start = 1.90;
        p.k_bend_end = 3.60;
        p.k_rim_smooth = 2.6;

        p.r_rep_start = 2.05;
        p.r_rep_end = 3.35;
        p.thicken_u0 = 0.58;
        p.thicken_u1 = 0.94;
        p.k_rep = 30.0;
        p.excl_hops = 3;

        p.use_cage = true;
        p.wall_clear_frac = 0.42;
        p.k_wall = 48.0;
        p.relax_tail = 160;
    } else if (preset == "cage_off") {
        // EXACT same seed, growth law, and thickening schedule as walnut_hero -- ONLY cage OFF!
        p = get_preset_params("walnut_hero");
        p.preset = "cage_off";
        p.use_cage = false;
        p.frames = 1;
        p.export_shell = false;
    } else if (preset == "thick_from_start") {
        // Nast 1941 contrast: thick & stiff cotyledons from step 0 -> coarse, bulky, stubby folds!
        p = get_preset_params("walnut_hero");
        p.preset = "thick_from_start";
        p.r_rep_start = 4.25;
        p.r_rep_end = 4.25;
        p.k_bend_start = 14.5;
        p.k_bend_end = 14.5;
        p.frames = 1;
        p.export_shell = false;
    }
    return p;
}

static Params parse_cli(int argc, char** argv) {
    std::string preset = "walnut_hero";
    for (int i = 1; i + 1 < argc; ++i) {
        if (std::string(argv[i]) == "--preset") preset = argv[i + 1];
    }
    Params p = get_preset_params(preset);

    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto need = [&](const char* flag) -> std::string {
            if (i + 1 >= argc) { std::cerr << "Missing value for " << flag << "\n"; std::exit(1); }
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
        else if (a == "--crowd-inhib") p.crowd_inhib = std::stod(need("--crowd-inhib"));
        else if (a == "--k-bend-start") p.k_bend_start = std::stod(need("--k-bend-start"));
        else if (a == "--k-bend-end") p.k_bend_end = std::stod(need("--k-bend-end"));
        else if (a == "--r-rep-start") p.r_rep_start = std::stod(need("--r-rep-start"));
        else if (a == "--r-rep-end") p.r_rep_end = std::stod(need("--r-rep-end"));
        else if (a == "--k-rep") p.k_rep = std::stod(need("--k-rep"));
        else if (a == "--k-wall") p.k_wall = std::stod(need("--k-wall"));
        else if (a == "--t-sep1") p.cav.t_sep1 = std::stod(need("--t-sep1"));
        else if (a == "--pass-rx") p.cav.pass_rx_frac = std::stod(need("--pass-rx"));
        else if (a == "--no-cage") p.use_cage = false;
        else if (a == "--no-shell-export") p.export_shell = false;
        else if (a == "--shell-only") {
            fs::create_directories(p.out_dir);
            export_matching_shell_meshes(p.cav, p.out_dir);
            std::exit(0);
        } else {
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

    if (p.export_shell) {
        export_matching_shell_meshes(p.cav, p.out_dir);
    }

    Mesh mesh = create_walnut_seed(p);
    double init_area = mesh.total_area();
    int init_tris = mesh.alive_tri_count();
    int init_verts = (int)mesh.verts.size();

    std::cout << "[init] preset=" << p.preset
              << " use_cage=" << (p.use_cage ? 1 : 0)
              << " verts=" << init_verts << " tris=" << init_tris
              << " area=" << std::fixed << std::setprecision(4) << init_area
              << " L0=" << p.L0
              << " k_bend=" << p.k_bend_start << "->" << p.k_bend_end
              << " r_rep=" << (p.r_rep_start * p.L0) << "->" << (p.r_rep_end * p.L0)
              << "\n" << std::flush;

    std::vector<int> export_steps;
    if (p.frames > 1) {
        for (int f = 0; f < p.frames; ++f) {
            int s = (int)std::round((double)f * (p.steps + p.relax_tail) / (p.frames - 1));
            export_steps.push_back(s);
        }
    }
    int next_frame = 0;

    std::vector<double> frame_r_rep;
    std::vector<int> frame_step_rec;

    auto maybe_export = [&](int step, double u_prog) {
        while (next_frame < (int)export_steps.size() && export_steps[next_frame] == step) {
            char buf[64];
            std::snprintf(buf, sizeof(buf), "frame_%04d.obj", next_frame);
            mesh.save_obj((fs::path(p.out_dir) / buf).string());
            frame_r_rep.push_back(p.current_r_rep(u_prog));
            frame_step_rec.push_back(step);
            ++next_frame;
        }
    };

    maybe_export(0, 0.0);

    SpatialHash sh;
    int total_steps = p.steps + p.relax_tail;
    int first_contact_step = -1;

    for (int step = 1; step <= total_steps; ++step) {
        double u_prog = std::clamp((double)step / std::max(1, p.steps), 0.0, 1.0);
        bool do_growth = (step <= p.steps) && (mesh.alive_tri_count() < p.max_tris);

        StepStats st = physics_step(mesh, p, sh, u_prog, do_growth);
        if (p.use_cage && first_contact_step < 0 && st.wall_contact_verts > 0) {
            first_contact_step = step;
            std::cout << "[milestone] First shell/septum contact at step=" << step
                      << " (u=" << std::fixed << std::setprecision(3) << u_prog
                      << ", area_x=" << std::setprecision(2) << (mesh.total_area() / init_area)
                      << ", contact_verts=" << st.wall_contact_verts << ")\n" << std::flush;
        }

        if (step % p.remesh_every == 0 && step <= p.steps + 40) {
            sync_rest_lens_to_map(mesh);
            remesh(mesh, p);
        }

        maybe_export(step, u_prog);

        if (step % 300 == 0 || step == p.steps || step == total_steps) {
            bool has_nan = false;
            Vec3 bmin(1e9, 1e9, 1e9), bmax(-1e9, -1e9, -1e9);
            for (const auto& v : mesh.verts) {
                if (!std::isfinite(v.pos.x) || !std::isfinite(v.pos.y) || !std::isfinite(v.pos.z)) {
                    has_nan = true; break;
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
            double contact_pct = 100.0 * st.wall_contact_verts / std::max(1, (int)mesh.verts.size());
            std::cout << "[step " << std::setw(4) << step << "/" << total_steps << "]"
                      << " verts=" << std::setw(5) << mesh.verts.size()
                      << " tris=" << std::setw(5) << mesh.alive_tri_count()
                      << " area_x=" << std::fixed << std::setprecision(2) << (area / init_area)
                      << " wall_pct=" << std::setprecision(1) << contact_pct << "%"
                      << " r_rep=" << std::setprecision(4) << p.current_r_rep(u_prog)
                      << " bbox=(" << std::setprecision(2) << (bmax.x - bmin.x) << ","
                      << (bmax.y - bmin.y) << "," << (bmax.z - bmin.z) << ")"
                      << " t=" << std::setprecision(2) << elapsed << "s\n" << std::flush;
        }
    }

    // Save final.obj + measure self-clearance for Solidify calibration + write meta.json
    mesh.save_obj((fs::path(p.out_dir) / "final.obj").string());
    double final_r_rep = p.current_r_rep(1.0);
    auto [d_min, d_p05] = measure_self_clearance(mesh, final_r_rep * 1.4);

    double elapsed = 0.0;
#ifdef _OPENMP
    elapsed = omp_get_wtime() - t_start;
#endif
    double final_area = mesh.total_area();

    std::ofstream meta((fs::path(p.out_dir) / "meta.json").string());
    meta << "{\n";
    meta << "  \"preset\": \"" << p.preset << "\",\n";
    meta << "  \"use_cage\": " << (p.use_cage ? "true" : "false") << ",\n";
    meta << "  \"verts\": " << mesh.verts.size() << ",\n";
    meta << "  \"tris\": " << mesh.alive_tri_count() << ",\n";
    meta << "  \"area_ratio\": " << std::fixed << std::setprecision(4) << (final_area / init_area) << ",\n";
    meta << "  \"first_contact_step\": " << first_contact_step << ",\n";
    meta << "  \"r_rep_start\": " << (p.r_rep_start * p.L0) << ",\n";
    meta << "  \"r_rep_end\": " << final_r_rep << ",\n";
    meta << "  \"d_min\": " << d_min << ",\n";
    meta << "  \"d_p05\": " << d_p05 << ",\n";
    meta << "  \"elapsed_s\": " << std::setprecision(2) << elapsed << ",\n";
    meta << "  \"frame_r_rep\": [";
    for (size_t i = 0; i < frame_r_rep.size(); ++i) {
        if (i) meta << ", ";
        meta << std::setprecision(5) << frame_r_rep[i];
    }
    meta << "]\n}\n";

    std::cout << "[done] preset=" << p.preset
              << " verts=" << mesh.verts.size()
              << " tris=" << mesh.alive_tri_count()
              << " area_x=" << std::fixed << std::setprecision(2) << (final_area / init_area)
              << " r_rep_end=" << std::setprecision(4) << final_r_rep
              << " d_min=" << d_min << " d_p05=" << d_p05
              << " recommended_solidify=" << std::setprecision(4) << std::min(0.46 * final_r_rep, 0.85 * d_p05)
              << " elapsed=" << std::setprecision(2) << elapsed << "s\n" << std::flush;
    return 0;
}
