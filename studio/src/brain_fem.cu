// brain_fem.cu
// Tallinen (2014/2016) 3D Volumetric Neo-Hookean FEM + Tangential Cortical Growth
// + Exact Surface-Triangle Spatial-Hash Self-Contact on CUDA (RTX 5090 D / sm_120).
//
// Features:
//   - Built-in BCC tetrahedral mesh generator with analytic smooth SDF conforming
//     and quality-guarded Laplacian relaxation (zero slivers, zero external mesher).
//   - Two 100% smooth initial geometries (ZERO pre-carved gyri/sulci):
//       1) bilateral_brain: smooth lissencephalic fetal brain silhouette
//       2) smooth_ellipsoid: completely featureless triaxial ellipsoid (thickness matrix)
//   - Exact Tallinen sigmoid cortical layer grading & tangential growth tensor G
//   - Exact Neo-Hookean 1st Piola-Kirchhoff stress with cofactor formulation & J-guard
//   - GPU atomic linked-list spatial hash for exact point-to-triangle self-contact
//   - Exact tet-plane slicing exporter for surgical cutaway cross-sections (.ply)

#include <cuda_runtime.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <numeric>
#include <queue>
#include <random>
#include <sstream>
#include <string>
#include <sys/stat.h>
#include <tuple>
#include <unordered_map>
#include <vector>

#define CUDA_CHECK(call)                                                                     \
    do {                                                                                     \
        cudaError_t err__ = (call);                                                          \
        if (err__ != cudaSuccess) {                                                          \
            fprintf(stderr, "CUDA error %s:%d: %s\n", __FILE__, __LINE__,                    \
                    cudaGetErrorString(err__));                                              \
            exit(1);                                                                         \
        }                                                                                    \
    } while (0)

// ============================================================================
// Basic 3D Math Helpers (Host & Device)
// ============================================================================

struct Vec3d {
    double x, y, z;
    Vec3d() : x(0), y(0), z(0) {}
    Vec3d(double a, double b, double c) : x(a), y(b), z(c) {}
    Vec3d operator+(const Vec3d& o) const { return {x + o.x, y + o.y, z + o.z}; }
    Vec3d operator-(const Vec3d& o) const { return {x - o.x, y - o.y, z - o.z}; }
    Vec3d operator*(double s) const { return {x * s, y * s, z * s}; }
    Vec3d operator/(double s) const { return {x / s, y / s, z / s}; }
    Vec3d& operator+=(const Vec3d& o) { x += o.x; y += o.y; z += o.z; return *this; }
    Vec3d& operator-=(const Vec3d& o) { x -= o.x; y -= o.y; z -= o.z; return *this; }
};

static inline double dot(const Vec3d& a, const Vec3d& b) {
    return a.x * b.x + a.y * b.y + a.z * b.z;
}
static inline Vec3d cross(const Vec3d& a, const Vec3d& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
static inline double norm2(const Vec3d& a) { return dot(a, a); }
static inline double norm(const Vec3d& a) { return std::sqrt(norm2(a)); }
static inline Vec3d normalize(const Vec3d& a) {
    double l = norm(a);
    return (l > 1e-12) ? (a / l) : Vec3d(0, 0, 1);
}

__host__ __device__ static inline float3 f3_add(float3 a, float3 b) {
    return make_float3(a.x + b.x, a.y + b.y, a.z + b.z);
}
__host__ __device__ static inline float3 f3_sub(float3 a, float3 b) {
    return make_float3(a.x - b.x, a.y - b.y, a.z - b.z);
}
__host__ __device__ static inline float3 f3_mul(float3 a, float s) {
    return make_float3(a.x * s, a.y * s, a.z * s);
}
__host__ __device__ static inline float f3_dot(float3 a, float3 b) {
    return a.x * b.x + a.y * b.y + a.z * b.z;
}
__host__ __device__ static inline float3 f3_cross(float3 a, float3 b) {
    return make_float3(a.y * b.z - a.z * b.y,
                       a.z * b.x - a.x * b.z,
                       a.x * b.y - a.y * b.x);
}
__host__ __device__ static inline float f3_len2(float3 a) { return f3_dot(a, a); }
__host__ __device__ static inline float f3_len(float3 a) { return sqrtf(f3_len2(a)); }

// ============================================================================
// Smooth Analytic Signed Distance Fields (ZERO pre-carved sulci or gyri!)
// ============================================================================

static inline double smin_poly(double a, double b, double k) {
    double h = std::max(k - std::abs(a - b), 0.0) / k;
    return std::min(a, b) - h * h * k * 0.25;
}

static inline double smax_poly(double a, double b, double k) {
    return -smin_poly(-a, -b, k);
}

static inline double sd_ellipsoid(double x, double y, double z, double rx, double ry, double rz) {
    double px = x / rx, py = y / ry, pz = z / rz;
    double k0 = std::sqrt(px * px + py * py + pz * pz);
    if (k0 < 1e-12) return -std::min(rx, std::min(ry, rz));
    double qx = x / (rx * rx), qy = y / (ry * ry), qz = z / (rz * rz);
    double k1 = std::sqrt(qx * qx + qy * qy + qz * qz);
    return k0 * (k0 - 1.0) / k1;
}

enum class ShapeType { BilateralBrain, SmoothEllipsoid };

// 100% smooth lissencephalic (22-week fetal) bilateral brain SDF — ZERO pre-carved gyri or sulci!
// Proportions match real human cerebrum: width(X) ~ 2.16, length(Y) ~ 2.58, height(Z) ~ 1.62
// Coordinates: X = left/right, Y = posterior(-)/anterior(+), Z = ventral(-)/dorsal(+)
static double eval_sdf(const Vec3d& p, ShapeType shape) {
    if (shape == ShapeType::SmoothEllipsoid) {
        return sd_ellipsoid(p.x, p.y, p.z, 1.00, 1.32, 0.85);
    }

    double x = p.x, y = p.y, z = p.z;

    // Gentle dorsal arch & mild occipital under-lift (smooth macro anatomical silhouette)
    double z_lift = 0.12 * std::exp(-((y + 0.90) / 0.58) * ((y + 0.90) / 0.58))
                  - 0.05 * std::exp(-((y - 0.12) / 0.62) * ((y - 0.12) / 0.62));
    double z_adj = z - z_lift;

    // Subtle frontal narrowing: parietal region (y ~ -0.25) is broadest, frontal pole gently narrower
    double width_taper  = 1.0 - 0.11 * std::tanh((y + 0.18) * 1.15);
    double height_taper = 1.0 - 0.07 * std::tanh((y + 0.18) * 1.05);

    // Broad, plump cerebral dome (ratio W:L:H ~ 1.0 : 1.19 : 0.75)
    double d_main = sd_ellipsoid(x, y, z_adj - 0.03, 1.08 * width_taper, 1.29, 0.79 * height_taper);

    // Soft smooth ventral-lateral temporal fullness (blended with large smooth radius k=0.28)
    double d_temp_r = sd_ellipsoid(x - 0.56, y - 0.06, z + 0.27, 0.45, 0.62, 0.36);
    double d_temp_l = sd_ellipsoid(x + 0.56, y - 0.06, z + 0.27, 0.45, 0.62, 0.36);
    double d_brain = smin_poly(d_main, std::min(d_temp_r, d_temp_l), 0.28);

    // Anatomically proportioned smooth midline longitudinal fissure:
    // Clean, well-rounded dorsal/frontal/occipital cleft resting over a substantial
    // corpus callosum white-matter core (z_top ~ +0.44), preventing thin vertical medial flaps!
    double d_fissure_slab = std::abs(x) - 0.058;
    double d_callosum = sd_ellipsoid(x, y + 0.02, z + 0.02, 0.80, 0.84, 0.48);
    double d_slot = smax_poly(d_fissure_slab, -d_callosum, 0.12);

    // Smoothly indent the longitudinal fissure with plump rounded dorsal hemisphere crowns (k=0.10)
    double d_total = smax_poly(d_brain, -d_slot, 0.10);
    return d_total;
}

static Vec3d eval_sdf_grad(const Vec3d& p, ShapeType shape) {
    const double eps = 1e-4;
    double gx = eval_sdf({p.x + eps, p.y, p.z}, shape) - eval_sdf({p.x - eps, p.y, p.z}, shape);
    double gy = eval_sdf({p.x, p.y + eps, p.z}, shape) - eval_sdf({p.x, p.y - eps, p.z}, shape);
    double gz = eval_sdf({p.x, p.y, p.z + eps}, shape) - eval_sdf({p.x, p.y, p.z - eps}, shape);
    return normalize(Vec3d(gx, gy, gz));
}

// ============================================================================
// Exact Point-to-Triangle Closest Point (Host & Device, Ericson Algorithm)
// ============================================================================

__host__ __device__ static inline void closest_point_triangle(
    float3 p, float3 a, float3 b, float3 c,
    float3& q, float& wa, float& wb, float& wc)
{
    float3 ab = f3_sub(b, a);
    float3 ac = f3_sub(c, a);
    float3 ap = f3_sub(p, a);
    float d1 = f3_dot(ab, ap);
    float d2 = f3_dot(ac, ap);
    if (d1 <= 0.0f && d2 <= 0.0f) {
        q = a; wa = 1.0f; wb = 0.0f; wc = 0.0f;
        return;
    }

    float3 bp = f3_sub(p, b);
    float d3 = f3_dot(ab, bp);
    float d4 = f3_dot(ac, bp);
    if (d3 >= 0.0f && d4 <= d3) {
        q = b; wa = 0.0f; wb = 1.0f; wc = 0.0f;
        return;
    }

    float vc = d1 * d4 - d3 * d2;
    if (vc <= 0.0f && d1 >= 0.0f && d3 <= 0.0f) {
        float v = d1 / (d1 - d3);
        q = f3_add(a, f3_mul(ab, v));
        wa = 1.0f - v; wb = v; wc = 0.0f;
        return;
    }

    float3 cp = f3_sub(p, c);
    float d5 = f3_dot(ab, cp);
    float d6 = f3_dot(ac, cp);
    if (d6 >= 0.0f && d5 <= d6) {
        q = c; wa = 0.0f; wb = 0.0f; wc = 1.0f;
        return;
    }

    float vb = d5 * d2 - d1 * d6;
    if (vb <= 0.0f && d2 >= 0.0f && d6 <= 0.0f) {
        float w = d2 / (d2 - d6);
        q = f3_add(a, f3_mul(ac, w));
        wa = 1.0f - w; wb = 0.0f; wc = w;
        return;
    }

    float va = d3 * d6 - d5 * d4;
    if (va <= 0.0f && (d4 - d3) >= 0.0f && (d5 - d6) >= 0.0f) {
        float w = (d4 - d3) / ((d4 - d3) + (d5 - d6));
        q = f3_add(b, f3_mul(f3_sub(c, b), w));
        wa = 0.0f; wb = 1.0f - w; wc = w;
        return;
    }

    float denom = 1.0f / (va + vb + vc);
    float v = vb * denom;
    float w = vc * denom;
    wa = 1.0f - v - w;
    wb = v;
    wc = w;
    q = f3_add(a, f3_add(f3_mul(ab, v), f3_mul(ac, w)));
}

// ============================================================================
// BCC Tetrahedral Mesh Generator & Smooth Conforming
// ============================================================================

struct TetMesh {
    std::vector<Vec3d> X;                      // rest positions
    std::vector<std::array<int, 4>> tets;      // oriented positive volume
    std::vector<std::array<int, 3>> btris;     // outward-oriented boundary tris
    std::vector<int> bverts;                   // list of boundary vertex indices
    std::vector<uint8_t> is_bvert;             // per-vertex flag
    std::vector<double> d_node;                // exact rest distance to boundary
    std::vector<Vec3d> n_bvert;                // rest outward normal at boundary vertices
    std::vector<double> d_tet;                 // rest distance of tet centroid to boundary
    std::vector<Vec3d> n_tet;                  // rest outward surface normal for each tet
    double avg_bedge = 0.0;
    double min_alt = 0.0;
};

static inline double tet_signed_volume(const Vec3d& a, const Vec3d& b, const Vec3d& c, const Vec3d& d) {
    return dot(cross(b - a, c - a), d - a) / 6.0;
}

static inline double tet_quality(const Vec3d& a, const Vec3d& b, const Vec3d& c, const Vec3d& d) {
    double vol = tet_signed_volume(a, b, c, d);
    if (vol <= 0.0) return -1.0;
    double l2 = norm2(b - a) + norm2(c - a) + norm2(d - a)
              + norm2(c - b) + norm2(d - b) + norm2(d - c);
    double lrms = std::sqrt(l2 / 6.0);
    return 6.0 * std::sqrt(2.0) * vol / (lrms * lrms * lrms + 1e-18);
}

static inline double tet_min_altitude(const Vec3d& a, const Vec3d& b, const Vec3d& c, const Vec3d& d) {
    double vol = tet_signed_volume(a, b, c, d);
    double a0 = 0.5 * norm(cross(c - b, d - b));
    double a1 = 0.5 * norm(cross(c - a, d - a));
    double a2 = 0.5 * norm(cross(b - a, d - a));
    double a3 = 0.5 * norm(cross(b - a, c - a));
    double amax = std::max(std::max(a0, a1), std::max(a2, a3));
    return (amax > 1e-15) ? (3.0 * vol / amax) : 0.0;
}

struct TriKey {
    int a, b, c;
    TriKey(int i, int j, int k) {
        if (i > j) std::swap(i, j);
        if (j > k) std::swap(j, k);
        if (i > j) std::swap(i, j);
        a = i; b = j; c = k;
    }
    bool operator==(const TriKey& o) const { return a == o.a && b == o.b && c == o.c; }
};

struct TriKeyHash {
    size_t operator()(const TriKey& k) const {
        uint64_t h = (uint64_t)k.a * 73856093ULL ^ (uint64_t)k.b * 19349663ULL ^ (uint64_t)k.c * 83492791ULL;
        return (size_t)h;
    }
};

static TetMesh generate_bcc_mesh(ShapeType shape, double s) {
    // Bounding box with comfortable padding
    Vec3d bmin(-1.25, -1.55, -1.10);
    Vec3d bmax( 1.25,  1.55,  1.10);

    int nx = (int)std::ceil((bmax.x - bmin.x) / s) + 2;
    int ny = (int)std::ceil((bmax.y - bmin.y) / s) + 2;
    int nz = (int)std::ceil((bmax.z - bmin.z) / s) + 2;

    // Center grid symmetrically around origin so bilateral brain is symmetric on the lattice!
    Vec3d origin(-0.5 * (nx - 1) * s, -0.5 * (ny - 1) * s, -0.5 * (nz - 1) * s);

    int nA = nx * ny * nz;
    int nB = (nx - 1) * (ny - 1) * (nz - 1);
    std::vector<Vec3d> all_pts(nA + nB);

    auto idA = [&](int i, int j, int k) { return (i * ny + j) * nz + k; };
    auto idB = [&](int i, int j, int k) { return nA + (i * (ny - 1) + j) * (nz - 1) + k; };

    for (int i = 0; i < nx; ++i)
        for (int j = 0; j < ny; ++j)
            for (int k = 0; k < nz; ++k)
                all_pts[idA(i, j, k)] = {origin.x + i * s, origin.y + j * s, origin.z + k * s};

    for (int i = 0; i < nx - 1; ++i)
        for (int j = 0; j < ny - 1; ++j)
            for (int k = 0; k < nz - 1; ++k)
                all_pts[idB(i, j, k)] = {origin.x + (i + 0.5) * s,
                                         origin.y + (j + 0.5) * s,
                                         origin.z + (k + 0.5) * s};

    std::vector<std::array<int, 4>> raw_tets;
    raw_tets.reserve((size_t)nB * 12);

    auto maybe_add_tet = [&](int a, int b, int c, int d) {
        Vec3d cent = (all_pts[a] + all_pts[b] + all_pts[c] + all_pts[d]) * 0.25;
        if (eval_sdf(cent, shape) < 0.0) {
            if (tet_signed_volume(all_pts[a], all_pts[b], all_pts[c], all_pts[d]) < 0.0)
                std::swap(c, d);
            raw_tets.push_back({a, b, c, d});
        }
    };

    // X-faces between B(i-1, j, k) and B(i, j, k)
    for (int i = 1; i < nx - 1; ++i) {
        for (int j = 0; j < ny - 1; ++j) {
            for (int k = 0; k < nz - 1; ++k) {
                int b0 = idB(i - 1, j, k);
                int b1 = idB(i, j, k);
                int c0 = idA(i, j,     k);
                int c1 = idA(i, j + 1, k);
                int c2 = idA(i, j + 1, k + 1);
                int c3 = idA(i, j,     k + 1);
                maybe_add_tet(b0, b1, c0, c1);
                maybe_add_tet(b0, b1, c1, c2);
                maybe_add_tet(b0, b1, c2, c3);
                maybe_add_tet(b0, b1, c3, c0);
            }
        }
    }
    // Y-faces between B(i, j-1, k) and B(i, j, k)
    for (int i = 0; i < nx - 1; ++i) {
        for (int j = 1; j < ny - 1; ++j) {
            for (int k = 0; k < nz - 1; ++k) {
                int b0 = idB(i, j - 1, k);
                int b1 = idB(i, j, k);
                int c0 = idA(i,     j, k);
                int c1 = idA(i,     j, k + 1);
                int c2 = idA(i + 1, j, k + 1);
                int c3 = idA(i + 1, j, k);
                maybe_add_tet(b0, b1, c0, c1);
                maybe_add_tet(b0, b1, c1, c2);
                maybe_add_tet(b0, b1, c2, c3);
                maybe_add_tet(b0, b1, c3, c0);
            }
        }
    }
    // Z-faces between B(i, j, k-1) and B(i, j, k)
    for (int i = 0; i < nx - 1; ++i) {
        for (int j = 0; j < ny - 1; ++j) {
            for (int k = 1; k < nz - 1; ++k) {
                int b0 = idB(i, j, k - 1);
                int b1 = idB(i, j, k);
                int c0 = idA(i,     j,     k);
                int c1 = idA(i + 1, j,     k);
                int c2 = idA(i + 1, j + 1, k);
                int c3 = idA(i,     j + 1, k);
                maybe_add_tet(b0, b1, c0, c1);
                maybe_add_tet(b0, b1, c1, c2);
                maybe_add_tet(b0, b1, c2, c3);
                maybe_add_tet(b0, b1, c3, c0);
            }
        }
    }

    // Iteratively peel ear tets (>=3 exposed faces) and keep largest face-connected component
    static const int FIDX[4][3] = {{1, 2, 3}, {0, 3, 2}, {0, 1, 3}, {0, 2, 1}};
    std::vector<uint8_t> alive(raw_tets.size(), 1);
    for (int peel = 0; peel < 5; ++peel) {
        std::unordered_map<TriKey, int, TriKeyHash> fcount;
        fcount.reserve(raw_tets.size() * 2);
        for (size_t e = 0; e < raw_tets.size(); ++e) {
            if (!alive[e]) continue;
            for (int f = 0; f < 4; ++f) {
                TriKey tk(raw_tets[e][FIDX[f][0]], raw_tets[e][FIDX[f][1]], raw_tets[e][FIDX[f][2]]);
                fcount[tk]++;
            }
        }
        int peeled = 0;
        for (size_t e = 0; e < raw_tets.size(); ++e) {
            if (!alive[e]) continue;
            int exposed = 0;
            for (int f = 0; f < 4; ++f) {
                TriKey tk(raw_tets[e][FIDX[f][0]], raw_tets[e][FIDX[f][1]], raw_tets[e][FIDX[f][2]]);
                if (fcount[tk] == 1) exposed++;
            }
            if (exposed >= 3) {
                alive[e] = 0;
                peeled++;
            }
        }
        if (peeled == 0) break;
    }

    // Largest face-connected component
    std::unordered_map<TriKey, std::vector<int>, TriKeyHash> face_to_tets;
    face_to_tets.reserve(raw_tets.size() * 2);
    for (size_t e = 0; e < raw_tets.size(); ++e) {
        if (!alive[e]) continue;
        for (int f = 0; f < 4; ++f) {
            TriKey tk(raw_tets[e][FIDX[f][0]], raw_tets[e][FIDX[f][1]], raw_tets[e][FIDX[f][2]]);
            face_to_tets[tk].push_back((int)e);
        }
    }
    std::vector<int> comp(raw_tets.size(), -1);
    int best_comp = -1, best_size = 0, cid = 0;
    for (size_t e = 0; e < raw_tets.size(); ++e) {
        if (!alive[e] || comp[e] != -1) continue;
        std::queue<int> q;
        q.push((int)e);
        comp[e] = cid;
        int sz = 0;
        while (!q.empty()) {
            int cur = q.front(); q.pop();
            sz++;
            for (int f = 0; f < 4; ++f) {
                TriKey tk(raw_tets[cur][FIDX[f][0]], raw_tets[cur][FIDX[f][1]], raw_tets[cur][FIDX[f][2]]);
                for (int nb : face_to_tets[tk]) {
                    if (comp[nb] == -1) {
                        comp[nb] = cid;
                        q.push(nb);
                    }
                }
            }
        }
        if (sz > best_size) { best_size = sz; best_comp = cid; }
        cid++;
    }

    // Compact vertices and tets
    TetMesh mesh;
    std::vector<int> vmap(all_pts.size(), -1);
    for (size_t e = 0; e < raw_tets.size(); ++e) {
        if (!alive[e] || comp[e] != best_comp) continue;
        std::array<int, 4> t;
        for (int k = 0; k < 4; ++k) {
            int oldv = raw_tets[e][k];
            if (vmap[oldv] == -1) {
                vmap[oldv] = (int)mesh.X.size();
                mesh.X.push_back(all_pts[oldv]);
            }
            t[k] = vmap[oldv];
        }
        mesh.tets.push_back(t);
    }

    int nv = (int)mesh.X.size();
    int nt = (int)mesh.tets.size();

    // Extract outward-oriented boundary triangles
    std::unordered_map<TriKey, std::pair<int, int>, TriKeyHash> bmap;
    bmap.reserve(nt * 2);
    for (int e = 0; e < nt; ++e) {
        for (int f = 0; f < 4; ++f) {
            int i0 = mesh.tets[e][FIDX[f][0]];
            int i1 = mesh.tets[e][FIDX[f][1]];
            int i2 = mesh.tets[e][FIDX[f][2]];
            TriKey tk(i0, i1, i2);
            auto it = bmap.find(tk);
            if (it == bmap.end()) bmap[tk] = {e, f};
            else it->second.first = -1; // interior shared face
        }
    }
    mesh.is_bvert.assign(nv, 0);
    for (auto& kv : bmap) {
        if (kv.second.first >= 0) {
            int e = kv.second.first;
            int f = kv.second.second;
            int a = mesh.tets[e][FIDX[f][0]];
            int b = mesh.tets[e][FIDX[f][1]];
            int c = mesh.tets[e][FIDX[f][2]];
            int opp = mesh.tets[e][f];
            // Ensure cross(b-a, c-a) points OUTWARD (away from opposite vertex)
            Vec3d n = cross(mesh.X[b] - mesh.X[a], mesh.X[c] - mesh.X[a]);
            if (dot(n, mesh.X[opp] - mesh.X[a]) > 0.0) std::swap(b, c);
            mesh.btris.push_back({a, b, c});
            mesh.is_bvert[a] = mesh.is_bvert[b] = mesh.is_bvert[c] = 1;
        }
    }
    for (int v = 0; v < nv; ++v)
        if (mesh.is_bvert[v]) mesh.bverts.push_back(v);

    // Build adjacency lists for quality-guarded conforming & relaxation
    std::vector<std::vector<int>> v_tets(nv);
    std::vector<std::vector<int>> v_nbrs(nv);
    std::vector<std::vector<int>> bv_nbrs(nv);
    for (int e = 0; e < nt; ++e) {
        auto& t = mesh.tets[e];
        for (int k = 0; k < 4; ++k) {
            v_tets[t[k]].push_back(e);
            for (int m = 0; m < 4; ++m)
                if (m != k) v_nbrs[t[k]].push_back(t[m]);
        }
    }
    for (auto& tri : mesh.btris) {
        for (int k = 0; k < 3; ++k) {
            bv_nbrs[tri[k]].push_back(tri[(k + 1) % 3]);
            bv_nbrs[tri[k]].push_back(tri[(k + 2) % 3]);
        }
    }
    for (int v = 0; v < nv; ++v) {
        auto& nb = v_nbrs[v];
        std::sort(nb.begin(), nb.end());
        nb.erase(std::unique(nb.begin(), nb.end()), nb.end());
        auto& bnb = bv_nbrs[v];
        std::sort(bnb.begin(), bnb.end());
        bnb.erase(std::unique(bnb.begin(), bnb.end()), bnb.end());
    }

    const double v_bcc = (s * s * s) / 12.0;
    const double min_allowed_vol = 0.20 * v_bcc;
    const double min_allowed_qual = 0.24;

    auto check_vertex_ok = [&](int v) -> bool {
        for (int e : v_tets[v]) {
            auto& t = mesh.tets[e];
            double vol = tet_signed_volume(mesh.X[t[0]], mesh.X[t[1]], mesh.X[t[2]], mesh.X[t[3]]);
            if (vol < min_allowed_vol) return false;
            double q = tet_quality(mesh.X[t[0]], mesh.X[t[1]], mesh.X[t[2]], mesh.X[t[3]]);
            if (q < min_allowed_qual) return false;
        }
        return true;
    };

    // 24 passes of smooth SDF snapping + tangential smoothing + interior Laplacian relaxation
    for (int pass = 0; pass < 24; ++pass) {
        // 1) Boundary vertices: snap to phi=0 + tangential smoothing
        for (int v : mesh.bverts) {
            Vec3d oldp = mesh.X[v];
            double phi = eval_sdf(oldp, shape);
            Vec3d g = eval_sdf_grad(oldp, shape);

            double step_n = -0.60 * phi;
            step_n = std::max(-0.35 * s, std::min(0.35 * s, step_n));
            Vec3d dp = g * step_n;

            if (!bv_nbrs[v].empty()) {
                Vec3d avg(0, 0, 0);
                for (int nb : bv_nbrs[v]) avg += mesh.X[nb];
                avg = avg / (double)bv_nbrs[v].size();
                Vec3d diff = avg - oldp;
                Vec3d tang = diff - g * dot(diff, g);
                double w_tan = (pass < 18) ? 0.32 : 0.18;
                dp += tang * w_tan;
            }

            double scale = 1.0;
            bool accepted = false;
            for (int bt = 0; bt < 6; ++bt) {
                mesh.X[v] = oldp + dp * scale;
                if (check_vertex_ok(v)) { accepted = true; break; }
                scale *= 0.5;
            }
            if (!accepted) mesh.X[v] = oldp;
        }

        // 2) Interior vertices: Laplacian relaxation
        for (int v = 0; v < nv; ++v) {
            if (mesh.is_bvert[v] || v_nbrs[v].empty()) continue;
            Vec3d oldp = mesh.X[v];
            Vec3d avg(0, 0, 0);
            for (int nb : v_nbrs[v]) avg += mesh.X[nb];
            avg = avg / (double)v_nbrs[v].size();
            Vec3d dp = (avg - oldp) * 0.45;
            double scale = 1.0;
            bool accepted = false;
            for (int bt = 0; bt < 5; ++bt) {
                mesh.X[v] = oldp + dp * scale;
                if (check_vertex_ok(v)) { accepted = true; break; }
                scale *= 0.5;
            }
            if (!accepted) mesh.X[v] = oldp;
        }
    }

    // Final exact boundary snap pass (tiny residual cleanup)
    for (int pass = 0; pass < 4; ++pass) {
        for (int v : mesh.bverts) {
            Vec3d oldp = mesh.X[v];
            double phi = eval_sdf(oldp, shape);
            Vec3d g = eval_sdf_grad(oldp, shape);
            Vec3d dp = g * (-0.85 * phi);
            double scale = 1.0;
            bool accepted = false;
            for (int bt = 0; bt < 5; ++bt) {
                mesh.X[v] = oldp + dp * scale;
                if (check_vertex_ok(v)) { accepted = true; break; }
                scale *= 0.5;
            }
            if (!accepted) mesh.X[v] = oldp;
        }
    }

    // Compute mesh diagnostics
    double min_vol = 1e30, min_q = 1e30, min_alt = 1e30, max_phi = 0.0;
    for (int e = 0; e < nt; ++e) {
        auto& t = mesh.tets[e];
        double vol = tet_signed_volume(mesh.X[t[0]], mesh.X[t[1]], mesh.X[t[2]], mesh.X[t[3]]);
        double q   = tet_quality(mesh.X[t[0]], mesh.X[t[1]], mesh.X[t[2]], mesh.X[t[3]]);
        double alt = tet_min_altitude(mesh.X[t[0]], mesh.X[t[1]], mesh.X[t[2]], mesh.X[t[3]]);
        min_vol = std::min(min_vol, vol);
        min_q   = std::min(min_q, q);
        min_alt = std::min(min_alt, alt);
    }
    for (int v : mesh.bverts)
        max_phi = std::max(max_phi, std::abs(eval_sdf(mesh.X[v], shape)));

    // Compute average boundary edge length and rest boundary vertex normals
    mesh.n_bvert.assign(nv, Vec3d(0, 0, 0));
    double edge_sum = 0.0;
    for (auto& tri : mesh.btris) {
        Vec3d a = mesh.X[tri[0]], b = mesh.X[tri[1]], c = mesh.X[tri[2]];
        edge_sum += norm(b - a) + norm(c - b) + norm(a - c);
        Vec3d fn = cross(b - a, c - a);
        mesh.n_bvert[tri[0]] += fn;
        mesh.n_bvert[tri[1]] += fn;
        mesh.n_bvert[tri[2]] += fn;
    }
    mesh.avg_bedge = edge_sum / (3.0 * mesh.btris.size());
    mesh.min_alt = min_alt;
    for (int v : mesh.bverts) mesh.n_bvert[v] = normalize(mesh.n_bvert[v]);

    // Compute exact Euclidean distance from every node and every tet centroid to the boundary surface
    // using a uniform 3D grid over boundary triangles (fast & exact!)
    Vec3d gmin(1e9, 1e9, 1e9), gmax(-1e9, -1e9, -1e9);
    for (auto& p : mesh.X) {
        gmin.x = std::min(gmin.x, p.x); gmin.y = std::min(gmin.y, p.y); gmin.z = std::min(gmin.z, p.z);
        gmax.x = std::max(gmax.x, p.x); gmax.y = std::max(gmax.y, p.y); gmax.z = std::max(gmax.z, p.z);
    }
    double cs = std::max(0.12, 2.5 * s);
    int gx = (int)std::ceil((gmax.x - gmin.x) / cs) + 2;
    int gy = (int)std::ceil((gmax.y - gmin.y) / cs) + 2;
    int gz = (int)std::ceil((gmax.z - gmin.z) / cs) + 2;
    std::vector<std::vector<int>> grid(gx * gy * gz);
    auto gid = [&](int ix, int iy, int iz) { return (ix * gy + iy) * gz + iz; };

    std::vector<float3> bx(nv);
    for (int v = 0; v < nv; ++v)
        bx[v] = make_float3((float)mesh.X[v].x, (float)mesh.X[v].y, (float)mesh.X[v].z);

    std::vector<Vec3d> btri_n(mesh.btris.size());
    for (size_t ti = 0; ti < mesh.btris.size(); ++ti) {
        auto& tri = mesh.btris[ti];
        Vec3d a = mesh.X[tri[0]], b = mesh.X[tri[1]], c = mesh.X[tri[2]];
        btri_n[ti] = normalize(cross(b - a, c - a));
        Vec3d tc = (a + b + c) / 3.0;
        int ix = std::max(0, std::min(gx - 1, (int)((tc.x - gmin.x) / cs)));
        int iy = std::max(0, std::min(gy - 1, (int)((tc.y - gmin.y) / cs)));
        int iz = std::max(0, std::min(gz - 1, (int)((tc.z - gmin.z) / cs)));
        grid[gid(ix, iy, iz)].push_back((int)ti);
    }

    auto query_closest_boundary = [&](const Vec3d& p, double& out_dist, Vec3d& out_normal) {
        int cx = std::max(0, std::min(gx - 1, (int)((p.x - gmin.x) / cs)));
        int cy = std::max(0, std::min(gy - 1, (int)((p.y - gmin.y) / cs)));
        int cz = std::max(0, std::min(gz - 1, (int)((p.z - gmin.z) / cs)));
        float3 pf = make_float3((float)p.x, (float)p.y, (float)p.z);

        double best_d2 = 1e30;
        Vec3d best_q(0, 0, 0);
        int best_ti = -1;

        for (int r = 0; r <= std::max(gx, std::max(gy, gz)); ++r) {
            if (r > 0 && best_d2 < ((r - 1) * cs) * ((r - 1) * cs)) break;
            int x0 = std::max(0, cx - r), x1 = std::min(gx - 1, cx + r);
            int y0 = std::max(0, cy - r), y1 = std::min(gy - 1, cy + r);
            int z0 = std::max(0, cz - r), z1 = std::min(gz - 1, cz + r);
            for (int ix = x0; ix <= x1; ++ix) {
                for (int iy = y0; iy <= y1; ++iy) {
                    for (int iz = z0; iz <= z1; ++iz) {
                        if (r > 0 && ix > x0 && ix < x1 && iy > y0 && iy < y1 && iz > z0 && iz < z1)
                            continue;
                        for (int ti : grid[gid(ix, iy, iz)]) {
                            auto& tri = mesh.btris[ti];
                            float3 q; float wa, wb, wc;
                            closest_point_triangle(pf, bx[tri[0]], bx[tri[1]], bx[tri[2]], q, wa, wb, wc);
                            double dx = p.x - q.x, dy = p.y - q.y, dz = p.z - q.z;
                            double d2 = dx * dx + dy * dy + dz * dz;
                            if (d2 < best_d2) {
                                best_d2 = d2;
                                best_q = Vec3d(q.x, q.y, q.z);
                                best_ti = ti;
                            }
                        }
                    }
                }
            }
        }
        out_dist = std::sqrt(best_d2);
        if (out_dist > 1e-4) {
            out_normal = normalize(best_q - p);
        } else if (best_ti >= 0) {
            out_normal = btri_n[best_ti];
        } else {
            out_normal = eval_sdf_grad(p, shape);
        }
    };

    mesh.d_node.resize(nv, 0.0);
    for (int v = 0; v < nv; ++v) {
        if (mesh.is_bvert[v]) {
            mesh.d_node[v] = 0.0;
        } else {
            double d; Vec3d n;
            query_closest_boundary(mesh.X[v], d, n);
            mesh.d_node[v] = d;
        }
    }

    mesh.d_tet.resize(nt, 0.0);
    mesh.n_tet.resize(nt, Vec3d(0, 0, 1));
    for (int e = 0; e < nt; ++e) {
        auto& t = mesh.tets[e];
        Vec3d cent = (mesh.X[t[0]] + mesh.X[t[1]] + mesh.X[t[2]] + mesh.X[t[3]]) * 0.25;
        query_closest_boundary(cent, mesh.d_tet[e], mesh.n_tet[e]);
    }

    printf("[mesh] verts=%d tets=%d bverts=%zu btris=%zu avg_bedge=%.4f min_alt=%.5f "
           "min_vol=%.3e min_qual=%.3f max_b_phi=%.4f\n",
           nv, nt, mesh.bverts.size(), mesh.btris.size(),
           mesh.avg_bedge, mesh.min_alt, min_vol, min_q, max_phi);
    fflush(stdout);
    return mesh;
}

// ============================================================================
// CUDA Kernels: Exact Tallinen Neo-Hookean FEM + Spatial-Hash Self-Contact
// ============================================================================

static constexpr int HASH_SIZE = 131072; // 2^17

struct TetDataGPU {
    int4 idx;          // vertex indices (v0, v1, v2, v3)
    float Dm_inv[9];   // row-major 3x3 inverse of rest edge matrix Dm = [X1-X0, X2-X0, X3-X0]
    float V0;          // rest volume
    float cw;          // Tallinen sigmoid cortical weight in [0, 1]
    float mu;          // shear modulus
    float K;           // bulk modulus
    float3 n_out;      // unit rest outward surface normal
};

__device__ static inline void mat3_mul(const float A[9], const float B[9], float C[9]) {
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 3; ++c) {
            C[3 * r + c] = A[3 * r + 0] * B[0 + c]
                         + A[3 * r + 1] * B[3 + c]
                         + A[3 * r + 2] * B[6 + c];
        }
    }
}

__device__ static inline void mat3_mul_Bt(const float A[9], const float B[9], float C[9]) {
    // C = A * B^T
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 3; ++c) {
            C[3 * r + c] = A[3 * r + 0] * B[3 * c + 0]
                         + A[3 * r + 1] * B[3 * c + 1]
                         + A[3 * r + 2] * B[3 * c + 2];
        }
    }
}

__global__ void zero_forces_kernel(float3* f, int nv) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < nv) f[i] = make_float3(0.0f, 0.0f, 0.0f);
}

__global__ void fem_forces_kernel(
    const float3* __restrict__ x,
    const TetDataGPU* __restrict__ tets,
    float3* __restrict__ forces,
    float* __restrict__ tet_J,
    float* __restrict__ tet_strain,
    int nt,
    float growth_progress,
    float g_max)
{
    int e = blockIdx.x * blockDim.x + threadIdx.x;
    if (e >= nt) return;

    const TetDataGPU& td = tets[e];
    int i0 = td.idx.x, i1 = td.idx.y, i2 = td.idx.z, i3 = td.idx.w;
    float3 x0 = x[i0], x1 = x[i1], x2 = x[i2], x3 = x[i3];

    // Ds = [x1-x0, x2-x0, x3-x0] (columns)
    float Ds[9];
    Ds[0] = x1.x - x0.x; Ds[1] = x2.x - x0.x; Ds[2] = x3.x - x0.x;
    Ds[3] = x1.y - x0.y; Ds[4] = x2.y - x0.y; Ds[5] = x3.y - x0.y;
    Ds[6] = x1.z - x0.z; Ds[7] = x2.z - x0.z; Ds[8] = x3.z - x0.z;

    // Tangential growth factor g = 1 + (g_max - 1) * progress * cw
    float g = 1.0f + (g_max - 1.0f) * growth_progress * td.cw;
    float inv_g = 1.0f / g;
    float detG = g * g;

    // G^{-1} = inv_g * I + (1 - inv_g) * (n n^T)
    float3 n = td.n_out;
    float c_nn = 1.0f - inv_g;
    float G_inv[9] = {
        inv_g + c_nn * n.x * n.x,         c_nn * n.x * n.y,         c_nn * n.x * n.z,
                c_nn * n.y * n.x, inv_g + c_nn * n.y * n.y,         c_nn * n.y * n.z,
                c_nn * n.z * n.x,         c_nn * n.z * n.y, inv_g + c_nn * n.z * n.z
    };

    // B = Dm^{-1} * G^{-1}  =>  F = Ds * B
    float B[9];
    mat3_mul(td.Dm_inv, G_inv, B);
    float F[9];
    mat3_mul(Ds, B, F);

    // Cofactor matrix cof(F) = J * F^{-T}
    float cof[9];
    cof[0] = F[4] * F[8] - F[5] * F[7];
    cof[1] = F[5] * F[6] - F[3] * F[8];
    cof[2] = F[3] * F[7] - F[4] * F[6];
    cof[3] = F[2] * F[7] - F[1] * F[8];
    cof[4] = F[0] * F[8] - F[2] * F[6];
    cof[5] = F[1] * F[6] - F[0] * F[7];
    cof[6] = F[1] * F[5] - F[2] * F[4];
    cof[7] = F[2] * F[3] - F[0] * F[5];
    cof[8] = F[0] * F[4] - F[1] * F[3];

    float J = F[0] * cof[0] + F[1] * cof[1] + F[2] * cof[2];
    tet_J[e] = J;

    float I1 = 0.0f;
    for (int k = 0; k < 9; ++k) I1 += F[k] * F[k];

    // Safe inversion guard for J^{-2/3} and J^{-5/3}
    float J_safe = fmaxf(J, 0.06f);
    float inv_J23 = powf(J_safe, -2.0f / 3.0f);
    float inv_J53 = inv_J23 / J_safe;

    // Deviatoric stretch proxy for visualization: sqrt(max(0, I1 * J^{-2/3} - 3))
    tet_strain[e] = sqrtf(fmaxf(0.0f, I1 * inv_J23 - 3.0f));

    // P = mu * J^{-2/3} * F + (K * (J - 1) - (mu/3) * I1 * J^{-5/3}) * cof(F)
    // Strong smooth log-like volumetric barrier below J < 0.28 guarantees zero inverted tets!
    float pressure = td.K * (J - 1.0f);
    if (J < 0.28f) {
        float pen = 0.28f - J;
        pressure -= 14.0f * td.K * pen * (1.0f + 4.0f * pen);
    }
    float cF   = td.mu * inv_J23;
    float cCof = pressure - (td.mu * (1.0f / 3.0f) * I1 * inv_J53);

    float P[9];
    for (int k = 0; k < 9; ++k) P[k] = cF * F[k] + cCof * cof[k];

    // H = -V0 * det(G) * P * B^T
    float H[9];
    mat3_mul_Bt(P, B, H);
    float scale = -td.V0 * detG;

    float3 f1 = make_float3(scale * H[0], scale * H[3], scale * H[6]);
    float3 f2 = make_float3(scale * H[1], scale * H[4], scale * H[7]);
    float3 f3 = make_float3(scale * H[2], scale * H[5], scale * H[8]);
    float3 f0 = make_float3(-(f1.x + f2.x + f3.x),
                            -(f1.y + f2.y + f3.y),
                            -(f1.z + f2.z + f3.z));

    atomicAdd(&forces[i0].x, f0.x); atomicAdd(&forces[i0].y, f0.y); atomicAdd(&forces[i0].z, f0.z);
    atomicAdd(&forces[i1].x, f1.x); atomicAdd(&forces[i1].y, f1.y); atomicAdd(&forces[i1].z, f1.z);
    atomicAdd(&forces[i2].x, f2.x); atomicAdd(&forces[i2].y, f2.y); atomicAdd(&forces[i2].z, f2.z);
    atomicAdd(&forces[i3].x, f3.x); atomicAdd(&forces[i3].y, f3.y); atomicAdd(&forces[i3].z, f3.z);
}

// ============================================================================
// GPU Spatial-Hash Surface Self-Contact (Exact Point-to-Triangle)
// ============================================================================

__device__ static inline uint32_t hash_cell(int ix, int iy, int iz) {
    uint32_t h = ((uint32_t)ix * 73856093u) ^ ((uint32_t)iy * 19349663u) ^ ((uint32_t)iz * 83492791u);
    return h & (HASH_SIZE - 1);
}

__global__ void clear_hash_kernel(int* head, int* pool_cnt) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < HASH_SIZE) head[i] = -1;
    if (i == 0) *pool_cnt = 0;
}

__global__ void insert_btris_kernel(
    const float3* __restrict__ x,
    const int3* __restrict__ btris,
    int n_btris,
    float inv_cell_size,
    float margin,
    int* __restrict__ head,
    int* __restrict__ pool_tri,
    int* __restrict__ pool_next,
    int* __restrict__ pool_cnt,
    int max_pool)
{
    int ti = blockIdx.x * blockDim.x + threadIdx.x;
    if (ti >= n_btris) return;

    int3 tr = btris[ti];
    float3 a = x[tr.x], b = x[tr.y], c = x[tr.z];

    float minx = fminf(a.x, fminf(b.x, c.x)) - margin;
    float miny = fminf(a.y, fminf(b.y, c.y)) - margin;
    float minz = fminf(a.z, fminf(b.z, c.z)) - margin;
    float maxx = fmaxf(a.x, fmaxf(b.x, c.x)) + margin;
    float maxy = fmaxf(a.y, fmaxf(b.y, c.y)) + margin;
    float maxz = fmaxf(a.z, fmaxf(b.z, c.z)) + margin;

    int ix0 = (int)floorf(minx * inv_cell_size);
    int iy0 = (int)floorf(miny * inv_cell_size);
    int iz0 = (int)floorf(minz * inv_cell_size);
    int ix1 = (int)floorf(maxx * inv_cell_size);
    int iy1 = (int)floorf(maxy * inv_cell_size);
    int iz1 = (int)floorf(maxz * inv_cell_size);

    // Guard against pathological stretched triangle spanning too many cells
    if (ix1 - ix0 > 4) ix1 = ix0 + 4;
    if (iy1 - iy0 > 4) iy1 = iy0 + 4;
    if (iz1 - iz0 > 4) iz1 = iz0 + 4;

    for (int ix = ix0; ix <= ix1; ++ix) {
        for (int iy = iy0; iy <= iy1; ++iy) {
            for (int iz = iz0; iz <= iz1; ++iz) {
                uint32_t h = hash_cell(ix, iy, iz);
                int slot = atomicAdd(pool_cnt, 1);
                if (slot < max_pool) {
                    pool_tri[slot] = ti;
                    pool_next[slot] = atomicExch(&head[h], slot);
                }
            }
        }
    }
}

__global__ void contact_forces_kernel(
    const float3* __restrict__ x,
    const float3* __restrict__ v,
    const float3* __restrict__ X0,
    const float3* __restrict__ N0_bvert,
    const float* __restrict__ A_bvert,
    const int* __restrict__ bverts,
    int n_bverts,
    const int3* __restrict__ btris,
    const float3* __restrict__ X0_btri_cent,
    const float3* __restrict__ N0_btri,
    const int* __restrict__ head,
    const int* __restrict__ pool_tri,
    const int* __restrict__ pool_next,
    float inv_cell_size,
    float d_contact,
    float r_excl,
    float k_contact,
    float c_contact,
    float3* __restrict__ forces,
    int* __restrict__ contact_count)
{
    int bi = blockIdx.x * blockDim.x + threadIdx.x;
    if (bi >= n_bverts) return;

    int vi = bverts[bi];
    float3 p = x[vi];
    float3 vp = v[vi];
    float3 p0 = X0[vi];
    float3 n0v = N0_bvert[bi];
    float Av = A_bvert[bi];

    int cx = (int)floorf(p.x * inv_cell_size);
    int cy = (int)floorf(p.y * inv_cell_size);
    int cz = (int)floorf(p.z * inv_cell_size);
    uint32_t h = hash_cell(cx, cy, cz);

    float3 fv_acc = make_float3(0.0f, 0.0f, 0.0f);
    int local_hits = 0;

    int cur = head[h];
    int steps = 0;
    const float r_excl2 = r_excl * r_excl;
    while (cur != -1 && steps < 96) {
        int ti = pool_tri[cur];
        cur = pool_next[cur];
        steps++;

        int3 tr = btris[ti];
        if (vi == tr.x || vi == tr.y || vi == tr.z) continue;

        // Rest-state exclusion: ignore adjacent triangles on the same smooth sheet,
        // while ALWAYS allowing contact across opposite walls (e.g. longitudinal fissure)!
        float3 d0 = f3_sub(p0, X0_btri_cent[ti]);
        if (f3_len2(d0) < r_excl2 && f3_dot(n0v, N0_btri[ti]) > 0.05f) continue;

        float3 a = x[tr.x], b = x[tr.y], c = x[tr.z];
        float3 q;
        float wa, wb, wc;
        closest_point_triangle(p, a, b, c, q, wa, wb, wc);

        float3 diff = f3_sub(p, q);
        float dist2 = f3_len2(diff);
        if (dist2 >= d_contact * d_contact) continue;

        float dist = sqrtf(dist2);
        float3 nt = f3_cross(f3_sub(b, a), f3_sub(c, a));
        float nt_len = f3_len(nt);
        if (nt_len < 1e-10f) continue;
        nt = f3_mul(nt, 1.0f / nt_len);

        float side = f3_dot(diff, nt);
        float pen = 0.0f;
        float3 dir;
        if (side >= 0.0f) {
            pen = d_contact - dist;
            dir = (dist > 1e-6f) ? f3_mul(diff, 1.0f / dist) : nt;
        } else {
            // Slight penetration behind triangle: only push back out if shallow
            if (dist < 0.55f * d_contact) {
                pen = d_contact + dist;
                dir = nt;
            } else {
                continue;
            }
        }

        // Relative velocity along separation normal (for smooth contact damping)
        float3 vq = f3_add(f3_mul(v[tr.x], wa), f3_add(f3_mul(v[tr.y], wb), f3_mul(v[tr.z], wc)));
        float rel_vn = f3_dot(f3_sub(vp, vq), dir);

        // Smooth stiffness: quadratic + linear ramp (scaled by vertex Voronoi area)
        float pen_norm = pen / d_contact;
        float fmag = k_contact * Av * (pen + 2.0f * pen * pen_norm);
        if (rel_vn < 0.0f) {
            fmag += (-c_contact * Av * rel_vn);
        }
        // Clamp extreme impulse for explicit stability
        float fmax = 6.0f * k_contact * Av * d_contact;
        if (fmag > fmax) fmag = fmax;

        float3 fc = f3_mul(dir, fmag);
        fv_acc = f3_add(fv_acc, fc);

        atomicAdd(&forces[tr.x].x, -wa * fc.x);
        atomicAdd(&forces[tr.x].y, -wa * fc.y);
        atomicAdd(&forces[tr.x].z, -wa * fc.z);
        atomicAdd(&forces[tr.y].x, -wb * fc.x);
        atomicAdd(&forces[tr.y].y, -wb * fc.y);
        atomicAdd(&forces[tr.y].z, -wb * fc.z);
        atomicAdd(&forces[tr.z].x, -wc * fc.x);
        atomicAdd(&forces[tr.z].y, -wc * fc.y);
        atomicAdd(&forces[tr.z].z, -wc * fc.z);
        local_hits++;
    }

    if (local_hits > 0) {
        atomicAdd(&forces[vi].x, fv_acc.x);
        atomicAdd(&forces[vi].y, fv_acc.y);
        atomicAdd(&forces[vi].z, fv_acc.z);
        atomicAdd(contact_count, local_hits);
    }
}

__global__ void integrate_kernel(
    float3* __restrict__ x,
    float3* __restrict__ v,
    const float3* __restrict__ f,
    const float* __restrict__ inv_mass,
    int nv,
    float dt,
    float damp_factor)
{
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= nv) return;

    float im = inv_mass[i];
    float3 vi = v[i];
    float3 fi = f[i];
    vi.x = vi.x * damp_factor + dt * im * fi.x;
    vi.y = vi.y * damp_factor + dt * im * fi.y;
    vi.z = vi.z * damp_factor + dt * im * fi.z;

    // Velocity safety clamp (prevents single-step numerical shock)
    float v2 = f3_len2(vi);
    const float vmax = 8.0f;
    if (v2 > vmax * vmax) {
        float s = vmax / sqrtf(v2);
        vi.x *= s; vi.y *= s; vi.z *= s;
    }

    v[i] = vi;
    float3 xi = x[i];
    xi.x += dt * vi.x;
    xi.y += dt * vi.y;
    xi.z += dt * vi.z;
    x[i] = xi;
}

// ============================================================================
// Exporters: Surface OBJ, Vertex-Colored PLY, & Exact Tet-Plane Cutaway PLY
// ============================================================================

static void ensure_dir(const std::string& dir) {
    std::string cur;
    for (size_t i = 0; i < dir.size(); ++i) {
        cur.push_back(dir[i]);
        if (dir[i] == '/' || i + 1 == dir.size()) {
            mkdir(cur.c_str(), 0755);
        }
    }
}

static void export_surface_obj(
    const std::string& path,
    const std::vector<float3>& x,
    const TetMesh& mesh)
{
    // Map only boundary vertices so OBJ files stay super compact!
    std::vector<int> bmap(x.size(), -1);
    std::ofstream out(path);
    out << "# brain_fem surface mesh\n";
    out << std::fixed << std::setprecision(6);
    int idx = 1;
    for (int v : mesh.bverts) {
        bmap[v] = idx++;
        out << "v " << x[v].x << " " << x[v].y << " " << x[v].z << "\n";
    }
    for (auto& tri : mesh.btris) {
        out << "f " << bmap[tri[0]] << " " << bmap[tri[1]] << " " << bmap[tri[2]] << "\n";
    }
}

static inline uint8_t to_u8(float val) {
    int v = (int)std::round(std::max(0.0f, std::min(1.0f, val)) * 255.0f);
    return (uint8_t)std::max(0, std::min(255, v));
}

static void export_cutaway_plys(
    const std::string& out_dir,
    const std::string& prefix,
    const std::vector<float3>& x,
    const std::vector<float>& node_strain,
    const TetMesh& mesh,
    Vec3d plane_n,
    double plane_d,
    double h_cortex)
{
    plane_n = normalize(plane_n);
    auto signed_dist = [&](int v) -> double {
        return plane_n.x * x[v].x + plane_n.y * x[v].y + plane_n.z * x[v].z - plane_d;
    };

    // Keep half-space s <= 0; clip boundary tris and slice straddling tets!
    struct PlyVert { float x, y, z; uint8_t r, g, b; };

    // 1) Clipped Outer Surface (cutaway_outer.ply)
    std::vector<PlyVert> outer_v;
    std::vector<std::array<int, 3>> outer_f;
    std::unordered_map<int, int> orig_to_outer;

    auto get_orig_outer = [&](int v) -> int {
        auto it = orig_to_outer.find(v);
        if (it != orig_to_outer.end()) return it->second;
        int id = (int)outer_v.size();
        orig_to_outer[v] = id;
        outer_v.push_back({x[v].x, x[v].y, x[v].z,
                           to_u8(0.0f), to_u8(node_strain[v] / 1.2f), to_u8(1.0f)});
        return id;
    };

    auto interp_outer = [&](int a, int b, double sa, double sb) -> int {
        double t = sa / (sa - sb);
        float px = (float)((1.0 - t) * x[a].x + t * x[b].x);
        float py = (float)((1.0 - t) * x[a].y + t * x[b].y);
        float pz = (float)((1.0 - t) * x[a].z + t * x[b].z);
        float st = (float)((1.0 - t) * node_strain[a] + t * node_strain[b]);
        int id = (int)outer_v.size();
        outer_v.push_back({px, py, pz, to_u8(0.0f), to_u8(st / 1.2f), to_u8(1.0f)});
        return id;
    };

    for (auto& tri : mesh.btris) {
        double s[3] = {signed_dist(tri[0]), signed_dist(tri[1]), signed_dist(tri[2])};
        int in_idx[3], out_idx[3];
        int nin = 0, nout = 0;
        for (int k = 0; k < 3; ++k) {
            if (s[k] <= 0.0) in_idx[nin++] = k;
            else out_idx[nout++] = k;
        }
        if (nin == 3) {
            outer_f.push_back({get_orig_outer(tri[0]), get_orig_outer(tri[1]), get_orig_outer(tri[2])});
        } else if (nin == 1) {
            int i0 = in_idx[0];
            int i1 = (i0 + 1) % 3;
            int i2 = (i0 + 2) % 3;
            int v0 = get_orig_outer(tri[i0]);
            int v01 = interp_outer(tri[i0], tri[i1], s[i0], s[i1]);
            int v02 = interp_outer(tri[i0], tri[i2], s[i0], s[i2]);
            outer_f.push_back({v0, v01, v02});
        } else if (nin == 2) {
            int o0 = out_idx[0];
            int i1 = (o0 + 1) % 3;
            int i2 = (o0 + 2) % 3;
            int v1 = get_orig_outer(tri[i1]);
            int v2 = get_orig_outer(tri[i2]);
            int v20 = interp_outer(tri[i2], tri[o0], s[i2], s[o0]);
            int v10 = interp_outer(tri[i1], tri[o0], s[i1], s[o0]);
            outer_f.push_back({v1, v2, v20});
            outer_f.push_back({v1, v20, v10});
        }
    }

    // 2) Exact Cut-Plane Interior Cap (cutaway_cap.ply)
    // Vertex color encoding:
    //   R = clamp(d_node / (2.5 * h_cortex), 0, 1)  -> exact depth (R = 0.40 is d == h!)
    //   G = clamp(node_strain / 1.2, 0, 1)          -> deviatoric elastic strain
    //   B = clamp(cortex_weight(d_node), 0, 1)      -> Tallinen sigmoid cortical weight
    std::vector<PlyVert> cap_v;
    std::vector<std::array<int, 3>> cap_f;
    std::map<std::pair<int, int>, int> edge_to_cap;

    auto get_cut_edge_vert = [&](int a, int b, double sa, double sb) -> int {
        auto key = (a < b) ? std::make_pair(a, b) : std::make_pair(b, a);
        auto it = edge_to_cap.find(key);
        if (it != edge_to_cap.end()) return it->second;
        double t = sa / (sa - sb);
        float px = (float)((1.0 - t) * x[a].x + t * x[b].x);
        float py = (float)((1.0 - t) * x[a].y + t * x[b].y);
        float pz = (float)((1.0 - t) * x[a].z + t * x[b].z);
        double d_surf = (1.0 - t) * mesh.d_node[a] + t * mesh.d_node[b];
        double cw = 1.0 / (1.0 + std::exp((d_surf - h_cortex) / (0.25 * h_cortex)));
        float st = (float)((1.0 - t) * node_strain[a] + t * node_strain[b]);
        int id = (int)cap_v.size();
        edge_to_cap[key] = id;
        cap_v.push_back({px, py, pz,
                         to_u8((float)(d_surf / (2.5 * h_cortex))),
                         to_u8(st / 1.2f),
                         to_u8((float)cw)});
        return id;
    };

    auto emit_cap_tri = [&](int i0, int i1, int i2) {
        Vec3d p0(cap_v[i0].x, cap_v[i0].y, cap_v[i0].z);
        Vec3d p1(cap_v[i1].x, cap_v[i1].y, cap_v[i1].z);
        Vec3d p2(cap_v[i2].x, cap_v[i2].y, cap_v[i2].z);
        Vec3d n = cross(p1 - p0, p2 - p0);
        if (norm2(n) < 1e-18) return;
        if (dot(n, plane_n) < 0.0) std::swap(i1, i2);
        cap_f.push_back({i0, i1, i2});
    };

    for (auto& tet : mesh.tets) {
        double s[4] = {signed_dist(tet[0]), signed_dist(tet[1]),
                       signed_dist(tet[2]), signed_dist(tet[3])};
        int neg[4], pos[4];
        int nneg = 0, npos = 0;
        for (int k = 0; k < 4; ++k) {
            if (s[k] <= 0.0) neg[nneg++] = k;
            else pos[npos++] = k;
        }
        if (nneg == 0 || npos == 0) continue;

        if (nneg == 1 && npos == 3) {
            int a = neg[0];
            int v0 = get_cut_edge_vert(tet[a], tet[pos[0]], s[a], s[pos[0]]);
            int v1 = get_cut_edge_vert(tet[a], tet[pos[1]], s[a], s[pos[1]]);
            int v2 = get_cut_edge_vert(tet[a], tet[pos[2]], s[a], s[pos[2]]);
            emit_cap_tri(v0, v1, v2);
        } else if (nneg == 3 && npos == 1) {
            int a = pos[0];
            int v0 = get_cut_edge_vert(tet[neg[0]], tet[a], s[neg[0]], s[a]);
            int v1 = get_cut_edge_vert(tet[neg[1]], tet[a], s[neg[1]], s[a]);
            int v2 = get_cut_edge_vert(tet[neg[2]], tet[a], s[neg[2]], s[a]);
            emit_cap_tri(v0, v1, v2);
        } else if (nneg == 2 && npos == 2) {
            int a0 = neg[0], a1 = neg[1];
            int b0 = pos[0], b1 = pos[1];
            int v00 = get_cut_edge_vert(tet[a0], tet[b0], s[a0], s[b0]);
            int v01 = get_cut_edge_vert(tet[a0], tet[b1], s[a0], s[b1]);
            int v11 = get_cut_edge_vert(tet[a1], tet[b1], s[a1], s[b1]);
            int v10 = get_cut_edge_vert(tet[a1], tet[b0], s[a1], s[b0]);
            emit_cap_tri(v00, v01, v11);
            emit_cap_tri(v00, v11, v10);
        }
    }

    auto write_ply = [](const std::string& p, const std::vector<PlyVert>& vs,
                        const std::vector<std::array<int, 3>>& fs) {
        std::ofstream out(p);
        out << "ply\nformat ascii 1.0\n";
        out << "element vertex " << vs.size() << "\n";
        out << "property float x\nproperty float y\nproperty float z\n";
        out << "property uchar red\nproperty uchar green\nproperty uchar blue\n";
        out << "element face " << fs.size() << "\n";
        out << "property list uchar int vertex_indices\nend_header\n";
        out << std::fixed << std::setprecision(6);
        for (auto& v : vs) {
            out << v.x << " " << v.y << " " << v.z << " "
                << (int)v.r << " " << (int)v.g << " " << (int)v.b << "\n";
        }
        for (auto& f : fs) {
            out << "3 " << f[0] << " " << f[1] << " " << f[2] << "\n";
        }
    };

    write_ply(out_dir + "/" + prefix + "_outer.ply", outer_v, outer_f);
    write_ply(out_dir + "/" + prefix + "_cap.ply",   cap_v,   cap_f);
    printf("[cutaway] prefix=%s outer_tris=%zu cap_tris=%zu plane=(%.2f,%.2f,%.2f, d=%.3f)\n",
           prefix.c_str(), outer_f.size(), cap_f.size(),
           plane_n.x, plane_n.y, plane_n.z, plane_d);
    fflush(stdout);
}

// ============================================================================
// Main Driver
// ============================================================================

struct Config {
    std::string shape = "bilateral_brain";
    double spacing = 0.055;
    double thickness = 0.085;
    double g_max = 1.90;
    double mu_core = 1.0;
    double mu_ratio = 1.25;
    double k_ratio = 5.0;
    double contact_k = 45.0;
    double contact_c = 1.5;
    double contact_d = 0.0; // auto = 0.35 * avg_bedge if <= 0
    double t_grow = 16.0;
    double t_relax = 2.5;
    double damping = 6.0;
    double cfl = 0.25;
    int seed = 42;
    int frames = 100;
    std::string out_dir = "out_brain";
    bool do_cutaway = false;
    std::string cut_spec = "0,1,0,0.05"; // nx,ny,nz,d
};

static Config parse_args(int argc, char** argv) {
    Config cfg;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto need = [&]() -> std::string {
            if (i + 1 >= argc) { fprintf(stderr, "Missing value for %s\n", a.c_str()); exit(1); }
            return argv[++i];
        };
        if (a == "--shape") cfg.shape = need();
        else if (a == "--spacing") cfg.spacing = std::stod(need());
        else if (a == "--thickness") cfg.thickness = std::stod(need());
        else if (a == "--gmax") cfg.g_max = std::stod(need());
        else if (a == "--mu-ratio") cfg.mu_ratio = std::stod(need());
        else if (a == "--k-ratio") cfg.k_ratio = std::stod(need());
        else if (a == "--contact-k") cfg.contact_k = std::stod(need());
        else if (a == "--contact-c") cfg.contact_c = std::stod(need());
        else if (a == "--contact-d") cfg.contact_d = std::stod(need());
        else if (a == "--t-grow") cfg.t_grow = std::stod(need());
        else if (a == "--t-relax") cfg.t_relax = std::stod(need());
        else if (a == "--damping") cfg.damping = std::stod(need());
        else if (a == "--cfl") cfg.cfl = std::stod(need());
        else if (a == "--seed") cfg.seed = std::stoi(need());
        else if (a == "--frames") cfg.frames = std::stoi(need());
        else if (a == "--out-dir") cfg.out_dir = need();
        else if (a == "--cut-plane") { cfg.do_cutaway = true; cfg.cut_spec = need(); }
        else { fprintf(stderr, "Unknown arg: %s\n", a.c_str()); exit(1); }
    }
    return cfg;
}

static bool invert_3x3(const double m[9], double inv[9]) {
    double c00 = m[4] * m[8] - m[5] * m[7];
    double c01 = m[5] * m[6] - m[3] * m[8];
    double c02 = m[3] * m[7] - m[4] * m[6];
    double det = m[0] * c00 + m[1] * c01 + m[2] * c02;
    if (std::abs(det) < 1e-18) return false;
    double id = 1.0 / det;
    inv[0] = c00 * id;
    inv[1] = (m[2] * m[7] - m[1] * m[8]) * id;
    inv[2] = (m[1] * m[5] - m[2] * m[4]) * id;
    inv[3] = c01 * id;
    inv[4] = (m[0] * m[8] - m[2] * m[6]) * id;
    inv[5] = (m[2] * m[3] - m[0] * m[5]) * id;
    inv[6] = c02 * id;
    inv[7] = (m[1] * m[6] - m[0] * m[7]) * id;
    inv[8] = (m[0] * m[4] - m[1] * m[3]) * id;
    return true;
}

int main(int argc, char** argv) {
    Config cfg = parse_args(argc, argv);
    ensure_dir(cfg.out_dir);

    ShapeType shape = (cfg.shape == "smooth_ellipsoid")
        ? ShapeType::SmoothEllipsoid
        : ShapeType::BilateralBrain;

    cudaEvent_t ev_start, ev_stop;
    CUDA_CHECK(cudaEventCreate(&ev_start));
    CUDA_CHECK(cudaEventCreate(&ev_stop));

    printf("[config] shape=%s spacing=%.4f h=%.4f gmax=%.3f mu_ratio=%.2f k_ratio=%.1f "
           "t_grow=%.1f t_relax=%.1f damp=%.1f frames=%d seed=%d\n",
           cfg.shape.c_str(), cfg.spacing, cfg.thickness, cfg.g_max,
           cfg.mu_ratio, cfg.k_ratio, cfg.t_grow, cfg.t_relax, cfg.damping,
           cfg.frames, cfg.seed);
    fflush(stdout);

    // 1. Generate high-quality BCC volumetric tet mesh
    TetMesh mesh = generate_bcc_mesh(shape, cfg.spacing);
    const int nv = (int)mesh.X.size();
    const int nt = (int)mesh.tets.size();
    const int n_bverts = (int)mesh.bverts.size();
    const int n_btris = (int)mesh.btris.size();

    // 2. Precompute per-tet FEM data & lumped nodal masses
    std::vector<TetDataGPU> h_tets(nt);
    std::vector<double> mass(nv, 0.0);
    double total_vol = 0.0;
    double cortex_vol = 0.0;

    for (int e = 0; e < nt; ++e) {
        auto& t = mesh.tets[e];
        Vec3d x0 = mesh.X[t[0]], x1 = mesh.X[t[1]], x2 = mesh.X[t[2]], x3 = mesh.X[t[3]];
        double Dm[9] = {
            x1.x - x0.x, x2.x - x0.x, x3.x - x0.x,
            x1.y - x0.y, x2.y - x0.y, x3.y - x0.y,
            x1.z - x0.z, x2.z - x0.z, x3.z - x0.z
        };
        double Dm_inv[9];
        if (!invert_3x3(Dm, Dm_inv)) {
            fprintf(stderr, "Singular tet %d!\n", e);
            return 1;
        }
        double V0 = tet_signed_volume(x0, x1, x2, x3);
        total_vol += V0;

        // Tallinen 2016 Eq. 1 smooth cortical weight
        double cw = 1.0 / (1.0 + std::exp((mesh.d_tet[e] - cfg.thickness) / (0.25 * cfg.thickness)));
        // In bilateral brain, the deep floor of the longitudinal fissure is the corpus callosum
        // (white-matter commissure, NOT expanding gray-matter cortex!), keeping dorsal medial gyri
        // at full cortical growth while preventing unnatural upward callosal extrusion.
        if (shape == ShapeType::BilateralBrain) {
            Vec3d cent = (x0 + x1 + x2 + x3) * 0.25;
            double r_mid = std::abs(cent.x) / 0.09;
            double r_z = (cent.z - 0.36) / 0.10;
            double callosal_mask = std::exp(-r_mid * r_mid) * (1.0 / (1.0 + std::exp(r_z * 3.0)));
            cw *= std::max(0.0, 1.0 - 0.90 * callosal_mask);
        }
        if (cw > 0.5) cortex_vol += V0;

        double mu_e = cfg.mu_core * (1.0 + (cfg.mu_ratio - 1.0) * cw);
        double K_e  = cfg.k_ratio * mu_e;

        TetDataGPU td;
        td.idx = make_int4(t[0], t[1], t[2], t[3]);
        for (int k = 0; k < 9; ++k) td.Dm_inv[k] = (float)Dm_inv[k];
        td.V0 = (float)V0;
        td.cw = (float)cw;
        td.mu = (float)mu_e;
        td.K  = (float)K_e;
        td.n_out = make_float3((float)mesh.n_tet[e].x, (float)mesh.n_tet[e].y, (float)mesh.n_tet[e].z);
        h_tets[e] = td;

        for (int k = 0; k < 4; ++k) mass[t[k]] += 0.25 * V0;
    }

    std::vector<float> h_inv_mass(nv);
    for (int v = 0; v < nv; ++v) h_inv_mass[v] = (float)(1.0 / std::max(mass[v], 1e-12));

    // Boundary vertex Voronoi areas, rest normals, boundary tri centroids & normals
    std::vector<float> h_A_bvert(n_bverts, 0.0f);
    std::vector<int> v_to_bi(nv, -1);
    for (int bi = 0; bi < n_bverts; ++bi) v_to_bi[mesh.bverts[bi]] = bi;

    std::vector<int3> h_btris(n_btris);
    std::vector<float3> h_X0_btri_cent(n_btris);
    std::vector<float3> h_N0_btri(n_btris);
    for (int ti = 0; ti < n_btris; ++ti) {
        auto& tr = mesh.btris[ti];
        h_btris[ti] = make_int3(tr[0], tr[1], tr[2]);
        Vec3d a = mesh.X[tr[0]], b = mesh.X[tr[1]], c = mesh.X[tr[2]];
        Vec3d cr = cross(b - a, c - a);
        double area = 0.5 * norm(cr);
        Vec3d un = normalize(cr);
        Vec3d cent = (a + b + c) / 3.0;
        h_X0_btri_cent[ti] = make_float3((float)cent.x, (float)cent.y, (float)cent.z);
        h_N0_btri[ti] = make_float3((float)un.x, (float)un.y, (float)un.z);
        h_A_bvert[v_to_bi[tr[0]]] += (float)(area / 3.0);
        h_A_bvert[v_to_bi[tr[1]]] += (float)(area / 3.0);
        h_A_bvert[v_to_bi[tr[2]]] += (float)(area / 3.0);
    }

    std::vector<float3> h_N0_bvert(n_bverts);
    for (int bi = 0; bi < n_bverts; ++bi) {
        Vec3d n = mesh.n_bvert[mesh.bverts[bi]];
        h_N0_bvert[bi] = make_float3((float)n.x, (float)n.y, (float)n.z);
    }

    // Initial deformed state = rest state + tiny smooth multi-mode symmetry-breaking perturbation
    // (~0.3% of radius: invisible to the eye on frame 0, ensures uniform buckling across all domes!)
    std::mt19937 rng(cfg.seed);
    std::uniform_real_distribution<double> udist(-1.0, 1.0);
    std::uniform_real_distribution<double> pdist(0.0, 6.283185307);
    struct Wave { double kx, ky, kz, phase; };
    std::vector<Wave> waves(16);
    double k_scale = 2.0 * 3.14159265 / std::max(0.18, 5.0 * cfg.thickness);
    for (int w = 0; w < 16; ++w) {
        Vec3d dir = normalize(Vec3d(udist(rng), udist(rng), udist(rng)));
        double km = k_scale * (0.75 + 0.5 * (w / 16.0));
        waves[w] = {dir.x * km, dir.y * km, dir.z * km, pdist(rng)};
    }
    double pert_white = 2.0e-3 * cfg.spacing;
    double pert_wave  = 3.0e-3;
    std::vector<float3> h_X0(nv), h_x(nv), h_v(nv, make_float3(0, 0, 0));
    for (int v = 0; v < nv; ++v) {
        const Vec3d& p = mesh.X[v];
        h_X0[v] = make_float3((float)p.x, (float)p.y, (float)p.z);
        double sw = 0.0;
        for (const auto& w : waves)
            sw += std::sin(w.kx * p.x + w.ky * p.y + w.kz * p.z + w.phase);
        sw /= 16.0;
        Vec3d n_dir = mesh.is_bvert[v] ? mesh.n_bvert[v] : Vec3d(0, 0, 0);
        double dx = pert_wave * sw * n_dir.x + pert_white * udist(rng);
        double dy = pert_wave * sw * n_dir.y + pert_white * udist(rng);
        double dz = pert_wave * sw * n_dir.z + pert_white * udist(rng);
        h_x[v] = make_float3((float)(p.x + dx), (float)(p.y + dy), (float)(p.z + dz));
    }

    // CFL-safe timestep
    double mu_max = cfg.mu_core * std::max(1.0, cfg.mu_ratio);
    double K_max = cfg.k_ratio * mu_max;
    double c_wave = std::sqrt(K_max + (4.0 / 3.0) * mu_max);
    double dt = cfg.cfl * mesh.min_alt / c_wave;
    double t_total = cfg.t_grow + cfg.t_relax;
    int total_steps = (int)std::ceil(t_total / dt);

    float d_contact = (cfg.contact_d > 0.0) ? (float)cfg.contact_d : (float)(0.35 * mesh.avg_bedge);
    float r_excl = (float)(2.6 * mesh.avg_bedge);
    float cell_size = std::max(d_contact * 1.4f, (float)(1.8 * mesh.avg_bedge));
    float inv_cell_size = 1.0f / cell_size;

    printf("[sim] total_vol=%.3f cortex_frac=%.1f%% dt=%.6f steps=%d d_contact=%.4f cell_size=%.4f\n",
           total_vol, 100.0 * cortex_vol / total_vol, dt, total_steps, d_contact, cell_size);
    fflush(stdout);

    // 3. Allocate & upload GPU buffers
    float3 *d_x, *d_v, *d_f, *d_X0, *d_N0_bvert, *d_X0_btri_cent, *d_N0_btri;
    float *d_inv_mass, *d_A_bvert, *d_tet_J, *d_tet_strain;
    int *d_bverts, *d_head, *d_pool_tri, *d_pool_next, *d_pool_cnt, *d_contact_cnt;
    int3 *d_btris;
    TetDataGPU *d_tets;

    const int max_pool = n_btris * 24;

    CUDA_CHECK(cudaMalloc(&d_x, nv * sizeof(float3)));
    CUDA_CHECK(cudaMalloc(&d_v, nv * sizeof(float3)));
    CUDA_CHECK(cudaMalloc(&d_f, nv * sizeof(float3)));
    CUDA_CHECK(cudaMalloc(&d_X0, nv * sizeof(float3)));
    CUDA_CHECK(cudaMalloc(&d_inv_mass, nv * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&d_tets, nt * sizeof(TetDataGPU)));
    CUDA_CHECK(cudaMalloc(&d_tet_J, nt * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&d_tet_strain, nt * sizeof(float)));

    CUDA_CHECK(cudaMalloc(&d_bverts, n_bverts * sizeof(int)));
    CUDA_CHECK(cudaMalloc(&d_N0_bvert, n_bverts * sizeof(float3)));
    CUDA_CHECK(cudaMalloc(&d_A_bvert, n_bverts * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&d_btris, n_btris * sizeof(int3)));
    CUDA_CHECK(cudaMalloc(&d_X0_btri_cent, n_btris * sizeof(float3)));
    CUDA_CHECK(cudaMalloc(&d_N0_btri, n_btris * sizeof(float3)));

    CUDA_CHECK(cudaMalloc(&d_head, HASH_SIZE * sizeof(int)));
    CUDA_CHECK(cudaMalloc(&d_pool_tri, max_pool * sizeof(int)));
    CUDA_CHECK(cudaMalloc(&d_pool_next, max_pool * sizeof(int)));
    CUDA_CHECK(cudaMalloc(&d_pool_cnt, sizeof(int)));
    CUDA_CHECK(cudaMalloc(&d_contact_cnt, sizeof(int)));

    CUDA_CHECK(cudaMemcpy(d_x, h_x.data(), nv * sizeof(float3), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_v, h_v.data(), nv * sizeof(float3), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_X0, h_X0.data(), nv * sizeof(float3), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_inv_mass, h_inv_mass.data(), nv * sizeof(float), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_tets, h_tets.data(), nt * sizeof(TetDataGPU), cudaMemcpyHostToDevice));

    CUDA_CHECK(cudaMemcpy(d_bverts, mesh.bverts.data(), n_bverts * sizeof(int), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_N0_bvert, h_N0_bvert.data(), n_bverts * sizeof(float3), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_A_bvert, h_A_bvert.data(), n_bverts * sizeof(float), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_btris, h_btris.data(), n_btris * sizeof(int3), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_X0_btri_cent, h_X0_btri_cent.data(), n_btris * sizeof(float3), cudaMemcpyHostToDevice));
    CUDA_CHECK(cudaMemcpy(d_N0_btri, h_N0_btri.data(), n_btris * sizeof(float3), cudaMemcpyHostToDevice));

    // Export frame 0 (initial smooth geometry)
    if (cfg.frames > 0) {
        export_surface_obj(cfg.out_dir + "/frame_0000.obj", h_x, mesh);
    }

    const int blk = 256;
    const int grid_v = (nv + blk - 1) / blk;
    const int grid_t = (nt + blk - 1) / blk;
    const int grid_bv = (n_bverts + blk - 1) / blk;
    const int grid_bt = (n_btris + blk - 1) / blk;
    const int grid_h = (HASH_SIZE + blk - 1) / blk;

    float damp_factor = (float)std::exp(-cfg.damping * dt);
    int next_frame = 1;
    std::vector<float> h_J(nt), h_strain(nt);
    float global_min_J = 1e9f;

    CUDA_CHECK(cudaEventRecord(ev_start));

    for (int step = 1; step <= total_steps; ++step) {
        double t_cur = step * dt;
        // Smooth C1 ramp (smoothstep-like soft start/end) from 0 -> 1 over [0, t_grow]
        double u = std::min(1.0, t_cur / cfg.t_grow);
        float progress = (float)(u * u * (3.0 - 2.0 * u));

        zero_forces_kernel<<<grid_v, blk>>>(d_f, nv);
        fem_forces_kernel<<<grid_t, blk>>>(d_x, d_tets, d_f, d_tet_J, d_tet_strain,
                                           nt, progress, (float)cfg.g_max);

        // Rebuild spatial hash every 2 steps (or every step when growth > 0.25)
        if (step % 2 == 1 || progress > 0.25f) {
            clear_hash_kernel<<<grid_h, blk>>>(d_head, d_pool_cnt);
            insert_btris_kernel<<<grid_bt, blk>>>(
                d_x, d_btris, n_btris, inv_cell_size, d_contact,
                d_head, d_pool_tri, d_pool_next, d_pool_cnt, max_pool);
        }

        // Reset per-step contact counter cleanly right before diagnostic steps
        if (step % 1500 == 0 || step == total_steps) {
            int zero = 0;
            CUDA_CHECK(cudaMemcpy(d_contact_cnt, &zero, sizeof(int), cudaMemcpyHostToDevice));
        }

        contact_forces_kernel<<<grid_bv, blk>>>(
            d_x, d_v, d_X0, d_N0_bvert, d_A_bvert, d_bverts, n_bverts,
            d_btris, d_X0_btri_cent, d_N0_btri,
            d_head, d_pool_tri, d_pool_next,
            inv_cell_size, d_contact, r_excl,
            (float)cfg.contact_k, (float)cfg.contact_c,
            d_f, d_contact_cnt);

        integrate_kernel<<<grid_v, blk>>>(d_x, d_v, d_f, d_inv_mass, nv, (float)dt, damp_factor);

        // Frame export schedule
        if (cfg.frames > 1 && next_frame < cfg.frames) {
            int target_step = (int)std::round((double)next_frame * total_steps / (cfg.frames - 1));
            if (step >= target_step) {
                CUDA_CHECK(cudaMemcpy(h_x.data(), d_x, nv * sizeof(float3), cudaMemcpyDeviceToHost));
                char buf[64];
                snprintf(buf, sizeof(buf), "/frame_%04d.obj", next_frame);
                export_surface_obj(cfg.out_dir + buf, h_x, mesh);
                next_frame++;
            }
        }

        // Diagnostics every 1500 steps
        if (step % 1500 == 0 || step == total_steps) {
            CUDA_CHECK(cudaMemcpy(h_J.data(), d_tet_J, nt * sizeof(float), cudaMemcpyDeviceToHost));
            int ccnt = 0, pcnt = 0;
            CUDA_CHECK(cudaMemcpy(&ccnt, d_contact_cnt, sizeof(int), cudaMemcpyDeviceToHost));
            CUDA_CHECK(cudaMemcpy(&pcnt, d_pool_cnt, sizeof(int), cudaMemcpyDeviceToHost));
            float minJ = 1e9f, maxJ = -1e9f;
            int inv_cnt = 0, nan_cnt = 0;
            for (int e = 0; e < nt; ++e) {
                float jv = h_J[e];
                if (!std::isfinite(jv)) { nan_cnt++; continue; }
                if (jv <= 0.0f) inv_cnt++;
                minJ = std::min(minJ, jv);
                maxJ = std::max(maxJ, jv);
            }
            global_min_J = std::min(global_min_J, minJ);
            printf("[step %6d/%6d] prog=%.3f g=%.3f minJ=%.4f maxJ=%.3f inv=%d nan=%d contacts=%d hash_pool=%d/%d\n",
                   step, total_steps, progress, 1.0 + (cfg.g_max - 1.0) * progress,
                   minJ, maxJ, inv_cnt, nan_cnt, ccnt, pcnt, max_pool);
            fflush(stdout);
            if (nan_cnt > 0) {
                fprintf(stderr, "ERROR: NaN detected at step %d!\n", step);
                return 2;
            }
        }
    }

    CUDA_CHECK(cudaEventRecord(ev_stop));
    CUDA_CHECK(cudaEventSynchronize(ev_stop));
    float elapsed_ms = 0.0f;
    CUDA_CHECK(cudaEventElapsedTime(&elapsed_ms, ev_start, ev_stop));

    CUDA_CHECK(cudaMemcpy(h_x.data(), d_x, nv * sizeof(float3), cudaMemcpyDeviceToHost));
    CUDA_CHECK(cudaMemcpy(h_strain.data(), d_tet_strain, nt * sizeof(float), cudaMemcpyDeviceToHost));

    // Export final surface mesh
    export_surface_obj(cfg.out_dir + "/final.obj", h_x, mesh);

    // Volume-weighted nodal strain for cutaway visualization
    std::vector<float> node_strain(nv, 0.0f), node_w(nv, 0.0f);
    for (int e = 0; e < nt; ++e) {
        auto& t = mesh.tets[e];
        float w = h_tets[e].V0;
        float s_e = h_strain[e];
        for (int k = 0; k < 4; ++k) {
            node_strain[t[k]] += w * s_e;
            node_w[t[k]] += w;
        }
    }
    for (int v = 0; v < nv; ++v)
        if (node_w[v] > 0.0f) node_strain[v] /= node_w[v];

    // Cutaway exports if requested
    if (cfg.do_cutaway) {
        double nx = 0, ny = 1, nz = 0, pd = 0.05;
        sscanf(cfg.cut_spec.c_str(), "%lf,%lf,%lf,%lf", &nx, &ny, &nz, &pd);
        export_cutaway_plys(cfg.out_dir, "cutaway", h_x, node_strain, mesh, {nx, ny, nz}, pd, cfg.thickness);
        export_cutaway_plys(cfg.out_dir, "cutaway_mid", h_x, node_strain, mesh, {0.0, 1.0, 0.0}, -0.10, cfg.thickness);
        export_cutaway_plys(cfg.out_dir, "cutaway_ant", h_x, node_strain, mesh, {0.0, 1.0, 0.0},  0.18, cfg.thickness);
    }

    printf("[done] solve_time=%.2fs (%.3f ms/step) global_min_J=%.4f out=%s\n",
           elapsed_ms * 1e-3f, elapsed_ms / total_steps, global_min_J, cfg.out_dir.c_str());

    cudaFree(d_x); cudaFree(d_v); cudaFree(d_f); cudaFree(d_X0);
    cudaFree(d_inv_mass); cudaFree(d_tets); cudaFree(d_tet_J); cudaFree(d_tet_strain);
    cudaFree(d_bverts); cudaFree(d_N0_bvert); cudaFree(d_A_bvert);
    cudaFree(d_btris); cudaFree(d_X0_btri_cent); cudaFree(d_N0_btri);
    cudaFree(d_head); cudaFree(d_pool_tri); cudaFree(d_pool_next);
    cudaFree(d_pool_cnt); cudaFree(d_contact_cnt);
    return 0;
}
