"""Material meshes; fixed *positions* do not clamp adjacent face normals."""
from dataclasses import dataclass, field
import numpy as np


@dataclass
class Mesh:
    X: np.ndarray
    F: np.ndarray
    fixed: np.ndarray
    fixed_positions: np.ndarray
    boundaries: dict[str, np.ndarray] = field(default_factory=dict)
    material_angles: np.ndarray | None = None

    def __post_init__(self):
        self.X = np.array(self.X, dtype=float, copy=True)
        raw_faces, raw_fixed = np.asarray(self.F), np.asarray(self.fixed)
        self.F = np.array(self.F, dtype=int, copy=True)
        self.fixed = np.array(self.fixed, dtype=int, copy=True)
        if not np.array_equal(raw_faces, self.F) or not np.array_equal(raw_fixed, self.fixed):
            raise ValueError("vertex indices must be integers")
        self.fixed_positions = np.array(self.fixed_positions, dtype=float, copy=True)
        if self.X.ndim != 2 or self.X.shape[1] != 2 or not np.isfinite(self.X).all():
            raise ValueError("X must be finite material coordinates (V,2)")
        if self.F.ndim != 2 or self.F.shape[1] != 3 or not len(self.F):
            raise ValueError("F must contain triangles")
        if self.F.min() < 0 or self.F.max() >= len(self.X):
            raise ValueError("face index out of range")
        if (len(np.unique(self.fixed)) != len(self.fixed) or
                np.any(self.fixed < 0) or np.any(self.fixed >= len(self.X))):
            raise ValueError("invalid fixed vertex IDs")
        if self.fixed_positions.shape != (len(self.fixed), 3) or not np.isfinite(self.fixed_positions).all():
            raise ValueError("fixed positions must be finite (Nfixed,3)")
        d = self.X[self.F[:, 1:]] - self.X[self.F[:, :1]]
        if np.any(np.linalg.det(d) <= 1e-14):
            raise ValueError("material triangles must be nondegenerate and CCW")
        if len(np.unique(np.sort(self.F, axis=1), axis=0)) != len(self.F):
            raise ValueError("duplicate triangle")
        self.pairs = self._pairs()
        self.free = np.setdiff1d(np.arange(len(self.X)), self.fixed)
        for ids in self.boundaries.values():
            if np.any(np.asarray(ids) < 0) or np.any(np.asarray(ids) >= len(self.X)):
                raise ValueError("boundary index out of range")
        if self.material_angles is not None:
            self.material_angles = np.asarray(self.material_angles, dtype=float)
            if self.material_angles.shape != (len(self.X),) or not np.isfinite(self.material_angles).all():
                raise ValueError("material angles require one value per vertex")

    def _pairs(self):
        edges, pairs = {}, []
        for i, tri in enumerate(self.F):
            for u, v in zip(tri, np.roll(tri, -1)):
                key = tuple(sorted((int(u), int(v))))
                if key in edges:
                    j, a, b, count = edges[key]
                    if count != 1 or (a, b) != (v, u):
                        raise ValueError("nonmanifold or inconsistently oriented mesh")
                    pairs.append((j, i))
                    edges[key] = (j, a, b, 2)
                else:
                    edges[key] = (i, int(u), int(v), 1)
        return np.asarray(pairs, dtype=int).reshape(-1, 2)

    def flat(self):
        p = np.c_[self.X, np.zeros(len(self.X))]
        p[self.fixed] = self.fixed_positions
        return p


def ring(n=80, m=9, r0=0.4, diagonal="alternating"):
    if n < 6 or m < 1 or not 0 < r0 < 1 or diagonal not in {"alternating", "forward", "backward"}:
        raise ValueError("invalid ring mesh")
    r = np.linspace(r0, 1., m+1)[:, None]
    t = 2*np.pi*np.arange(n)/n
    X = np.stack([r*np.cos(t), r*np.sin(t)], axis=-1).reshape(-1, 2)
    faces = []
    for i in range(m):
        for j in range(n):
            a, b = i*n+j, i*n+(j+1) % n
            c, d = a+n, b+n
            flip = (i+j) % 2 if diagonal == "alternating" else diagonal == "backward"
            faces.extend([(a, c, d), (a, d, b)] if flip else [(a, c, b), (b, c, d)])
    return Mesh(X, np.array(faces), np.arange(n), np.c_[X[:n], np.zeros(n)],
                {"inner": np.arange(n), "outer": np.arange(m*n, (m+1)*n)},
                np.tile(t, m+1))


def ring_growth(mesh, g, r0=0.4):
    """Face-centroid isotropic natural length multiplier, not area multiplier."""
    rho = (np.linalg.norm(mesh.X[mesh.F].mean(1), axis=1)-r0)/(1-r0)
    return np.exp(g*np.clip(rho, 0, 1)**3)
