"""Energy-independent conservative CCD and short-range triangle response.

Certificates concern linear vertex trajectories, NOT interpolation of solver
parameters. Unknown is always rejection. Outward-rounded interval inequalities
verify suggested separating planes; approximate witnesses never certify alone.
"""

from dataclasses import dataclass
import numpy as np
from .contact_geometry import triangle_distance


def _down(x):
    return np.nextafter(x, -np.inf)


def _up(x):
    return np.nextafter(x, np.inf)


def _point(x):
    return (x, x)


def _sub(a, b):
    return (_down(a[0] - b[1]), _up(a[1] - b[0]))


def _add(a, b):
    return (_down(a[0] + b[0]), _up(a[1] + b[1]))


def _mul(a, b):
    p = np.stack((a[0] * b[0], a[0] * b[1], a[1] * b[0], a[1] * b[1]))
    return _down(p.min(0)), _up(p.max(0))


def _cross(a, b):
    def component(i, j):
        return _sub(
            _mul((a[0][..., i], a[1][..., i]), (b[0][..., j], b[1][..., j])),
            _mul((a[0][..., j], a[1][..., j]), (b[0][..., i], b[1][..., i])),
        )

    c = [component(1, 2), component(2, 0), component(0, 1)]
    return np.stack([x[0] for x in c], -1), np.stack([x[1] for x in c], -1)


def _dot(a, axis):
    c = _mul(a, _point(axis))
    return _add(
        _add((c[0][..., 0], c[1][..., 0]), (c[0][..., 1], c[1][..., 1])),
        (c[0][..., 2], c[1][..., 2]),
    )


def _norm_upper(a):
    sq = _mul(_point(a), _point(a))
    s = _add(
        _add((sq[0][..., 0], sq[1][..., 0]), (sq[0][..., 1], sq[1][..., 1])),
        (sq[0][..., 2], sq[1][..., 2]),
    )
    return _up(np.sqrt(s[1]))


def _unit(x):
    n = np.linalg.norm(x, axis=-1, keepdims=True)
    return np.divide(x, n, out=np.zeros_like(x), where=n > 0)


@dataclass(frozen=True)
class GuardOptions:
    clearance: float = 0.002
    length_epsilon: float = 1e-10
    double_area_floor: float = 1e-12
    max_depth: int = 18
    max_nodes: int = 2048

    def __post_init__(self):
        # Validation must not leave NumPy arithmetic in certificate thresholds.
        # float32 values lift exactly to binary64; wider floats and non-scalars
        # are outside this interface, rather than silently rounded on entry.
        for name in ("clearance", "length_epsilon", "double_area_floor"):
            value = getattr(self, name)
            if (
                isinstance(value, (bool, np.bool_))
                or not isinstance(value, (int, float, np.integer, np.floating))
                or (isinstance(value, np.floating) and value.dtype.itemsize > 8)
                or (isinstance(value, (int, np.integer)) and abs(int(value)) > 2**53)
            ):
                raise ValueError(f"{name} requires a supported real binary64 scalar")
            object.__setattr__(self, name, float(value))
        if (
            not np.isfinite(
                [self.clearance, self.length_epsilon, self.double_area_floor]
            ).all()
            or self.clearance < 0
            or self.length_epsilon <= 0
            or self.double_area_floor <= 0
            or not isinstance(self.max_depth, int)
            or not 0 <= self.max_depth <= 40
            or not isinstance(self.max_nodes, int)
            or self.max_nodes < 1
        ):
            raise ValueError("invalid guard options")
        if not np.isfinite(self.gap_threshold):
            raise ValueError("clearance plus length_epsilon exceeds binary64 range")

    @property
    def gap_threshold(self):
        """Conservative upper bound of the configured strict clearance sum."""
        with np.errstate(over="ignore"):
            return float(_up(self.clearance + self.length_epsilon))


class PathGuard:
    """All face pairs, including topological neighbors; no elastic dependency.

    Nonincident faces require clearance. Shared edges/vertices instead require
    strict local separation away from exactly shared simplices (zero thickness).
    Thus clearance is NOT an offset-shell guarantee near adjacent material.
    Supports fixed triangulation, finite float64 XYZ with |coordinate|<=1e6.
    Bounds are conservative under IEEE-754 basic operations, no fast-math.
    """

    def __init__(self, faces, vertices, options=GuardOptions()):
        f = np.asarray(faces)
        if (
            f.ndim != 2
            or f.shape[1] != 3
            or not len(f)
            or not np.issubdtype(f.dtype, np.integer)
            or vertices < 3
            or f.min() < 0
            or f.max() >= vertices
            or np.any(np.diff(np.sort(f, axis=1), axis=1) == 0)
            or len(np.unique(np.sort(f, axis=1), axis=0)) != len(f)
        ):
            raise ValueError("invalid triangle topology")
        # Edge manifoldness/orientation is necessary for the local edge proof.
        edges = {}
        for i, t in enumerate(f):
            for a, b in zip(t, np.roll(t, -1)):
                key = tuple(sorted((int(a), int(b))))
                edges.setdefault(key, []).append((int(a), int(b)))
        if any(
            len(e) > 2 or (len(e) == 2 and e[0] != e[1][::-1]) for e in edges.values()
        ):
            raise ValueError("nonmanifold or inconsistent orientation")
        self.F = f.copy()
        self.vertices = vertices
        self.options = options
        disjoint = []
        shared_edge = []
        shared_vertex = []
        for i in range(len(f)):
            for j in range(i + 1, len(f)):
                common = np.intersect1d(f[i], f[j])
                if not len(common):
                    disjoint.append((i, j))
                elif len(common) == 2:
                    shared_edge.append((i, j))
                else:
                    c = int(common[0])
                    a = f[i][f[i] != c]
                    b = f[j][f[j] != c]
                    shared_vertex.append((c, *a, *b))
        self.pairs = np.array(disjoint, int).reshape(-1, 2)
        self.edge_pairs = np.array(shared_edge, int).reshape(-1, 2)
        self.vertex_pairs = np.array(shared_vertex, int).reshape(-1, 5)

    def positions(self, p):
        p = np.asarray(p, dtype=np.float64)
        if (
            p.shape != (self.vertices, 3)
            or not np.isfinite(p).all()
            or np.max(abs(p)) > 1e6
        ):
            raise ValueError("positions outside finite supported (V,3), |P|<=1e6")
        return p

    def _interval(self, p, q, ep=None, eq=None):
        """One interval, using fixed separating axes selected at its midpoint."""
        o = self.options
        F = self.F
        ep = _point(p) if ep is None else ep
        eq = _point(q) if eq is None else eq
        box = (np.minimum(ep[0], eq[0]), np.maximum(ep[1], eq[1]))
        tri = (box[0][F], box[1][F])
        e = _sub((tri[0][:, 1], tri[1][:, 1]), (tri[0][:, 0], tri[1][:, 0]))
        v = _sub((tri[0][:, 2], tri[1][:, 2]), (tri[0][:, 0], tri[1][:, 0]))
        normal = _cross(e, v)
        mid = p / 2 + q / 2
        t = mid[F]
        n = _unit(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]))
        area = _dot(normal, n)[0]
        if np.any(area <= o.double_area_floor * _norm_upper(n)) or np.any(
            _norm_upper(n) == 0
        ):
            return False, "face_degenerate_or_interval_unresolved", None
        # Two consistently oriented projected triangles cannot overlap away
        # from their common edge if both have positive projected double-area.
        if len(self.edge_pairs):
            i, j = self.edge_pairs.T
            axis = _unit(n[i] + n[j])
            s = _norm_upper(axis)
            a = _dot((normal[0][i], normal[1][i]), axis)[0]
            b = _dot((normal[0][j], normal[1][j]), axis)[0]
            if np.any(s == 0) or np.any(np.minimum(a, b) <= o.double_area_floor * s):
                return False, "shared_edge_unresolved", None
        if len(self.vertex_pairs):
            c, a, b, d, e = self.vertex_pairs.T
            ids = np.stack((a, b, d, e), 1)
            rays = mid[ids] - mid[c, None]
            signed = rays * np.array([1, 1, -1, -1])[None, :, None]
            axis = _unit(_unit(signed).sum(1))

            # Verify linear relative coordinates at BOTH interval endpoints;
            # these dot inequalities then hold throughout the interval.
            def separation(axis):
                lower = []
                for x in (ep, eq):
                    r = _sub((x[0][ids], x[1][ids]), (x[0][c, None], x[1][c, None]))
                    r = _mul(r, _point(np.array([1, 1, -1, -1])[None, :, None]))
                    lower.append(_dot(r, axis[:, None])[0].min(1))
                return np.minimum(*lower) > o.length_epsilon * _norm_upper(axis)

            ok = separation(axis)
            if not ok.all():
                # Feasibility is only a proposal. The same outward inequality
                # verifies the returned axis; solver success alone has no value.
                from scipy.optimize import linprog

                for k in np.flatnonzero(~ok):
                    r = _unit(signed[k])
                    sol = linprog(
                        np.zeros(3),
                        A_ub=-r,
                        b_ub=-np.ones(4),
                        bounds=[(None, None)] * 3,
                        method="highs",
                    )
                    if sol.success:
                        axis[k] = _unit(sol.x)
                if not separation(axis).all():
                    return False, "shared_vertex_unresolved", None
        bound = float("inf")
        if len(self.pairs):
            i, j = self.pairs.T
            lo, hi = tri[0].min(1), tri[1].max(1)
            gap = np.maximum(_down(lo[i] - hi[j]), _down(lo[j] - hi[i])).max(1)
            good = gap > o.gap_threshold
            if good.any():
                bound = float(gap[good].min())
            if not good.all():
                ids = np.flatnonzero(~good)
                a, b = i[ids], j[ids]
                _, wa, wb = triangle_distance(t[a], t[b])
                delta = (t[a] * wa[..., None]).sum(1) - (t[b] * wb[..., None]).sum(1)
                axis = _unit(delta)
                # Nine vertex-pair differences: a supporting plane with gap g
                # guarantees distance >=g, regardless of the witness accuracy.
                bounds = []
                for x in (ep, eq):
                    diff = _sub(
                        (x[0][F[a]][:, :, None], x[1][F[a]][:, :, None]),
                        (x[0][F[b]][:, None, :], x[1][F[b]][:, None, :]),
                    )
                    bounds.append(_dot(diff, axis[:, None, None])[0].min((1, 2)))
                norm = _norm_upper(axis)
                lower = _down(
                    np.divide(
                        np.minimum(*bounds),
                        norm,
                        out=np.full_like(norm, -np.inf),
                        where=norm > 0,
                    )
                )
                if not np.isfinite(lower).all() or np.any(lower <= o.gap_threshold):
                    return False, "nonincident_gap_unresolved", None
                bound = min(bound, float(lower.min()))
        return True, "separated", None if bound == float("inf") else bound

    def certify(self, start, end):
        """Certify the entire closed segment, or reject conservatively.

        Returns leaf time intervals and their clearance lower bounds. For a
        failure, certified leaves describe only a prefix, never a valid step.
        """
        try:
            p, q = self.positions(start), self.positions(end)
        except ValueError as e:
            return dict(
                status="invalid",
                reason=str(e),
                nodes=0,
                leaves=[],
                minimum_gap_lower_bound=None,
            )
        leaves = []
        nodes = 0
        reason = "budget_exhausted"
        failed = None

        def affine(t):
            return _add(_mul(_point(p), _point(1 - t)), _mul(_point(q), _point(t)))

        def visit(t0, t1, depth):
            nonlocal nodes, reason, failed
            if nodes >= self.options.max_nodes:
                reason = "node_budget_exhausted"
                failed = [t0, t1]
                return False
            nodes += 1
            ep, eq = affine(t0), affine(t1)
            a = p * (1 - t0) + q * t0
            b = p * (1 - t1) + q * t1
            ok, reason, bound = self._interval(a, b, ep, eq)
            if ok:
                leaves.append(dict(t=[t0, t1], gap_lower_bound=bound))
                return True
            if depth == self.options.max_depth:
                failed = [t0, t1]
                return False
            tm = (t0 + t1) / 2
            return visit(t0, tm, depth + 1) and visit(tm, t1, depth + 1)

        ok = visit(0.0, 1.0, 0)
        values = [
            x["gap_lower_bound"] for x in leaves if x["gap_lower_bound"] is not None
        ]
        return dict(
            status="certified" if ok else "unknown",
            reason="all_intervals_separated" if ok else reason,
            nodes=nodes,
            leaves=leaves,
            failed_interval=failed,
            minimum_gap_lower_bound=min(values) if ok and values else None,
            scope="linear_vertex_path_nonincident_clearance_and_incident_zero_thickness",
        )


class ContactPenalty:
    """Discrete face-pair soft repulsion, independent of any elastic energy.

    E=stiffness/2 sum max(activation-distance,0)^2 on nonincident faces.
    No physical pressure, thickness or mesh-invariant coefficient is implied.
    The penalty is finite and MUST be combined with PathGuard for hard safety.
    """

    def __init__(self, guard, activation=0.03, stiffness=10.0):
        if (
            not np.isfinite([activation, stiffness]).all()
            or activation <= guard.options.clearance
            or stiffness <= 0
        ):
            raise ValueError("activation must exceed clearance; positive stiffness")
        self.guard = guard
        self.activation = float(activation)
        self.stiffness = float(stiffness)

    def evaluate(self, positions):
        p = self.guard.positions(positions)
        f = self.guard.F
        i, j = self.guard.pairs.T
        grad = np.zeros_like(p)
        # AABB separation provides a conservative active-set broad phase.
        t = p[f]
        if np.any(
            np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
            <= self.guard.options.double_area_floor
        ):
            raise ValueError("response requires nondegenerate faces")
        lo, hi = t.min(1), t.max(1)
        gap = np.maximum(_down(lo[i] - hi[j]), _down(lo[j] - hi[i]))
        select = gap.max(1) <= self.activation
        i, j = i[select], j[select]
        if not len(i):
            return 0.0, grad, dict(active_pairs=0, force_norm=0.0, energy=0.0)
        d, wa, wb = triangle_distance(t[i], t[j])
        active = d < self.activation
        i, j, d, wa, wb = [x[active] for x in (i, j, d, wa, wb)]
        if np.any(d <= self.guard.options.length_epsilon):
            raise ValueError(
                "response undefined at intersection/unresolved zero distance"
            )
        delta = (t[i] * wa[..., None]).sum(1) - (t[j] * wb[..., None]).sum(1)
        force = self.stiffness * (d - self.activation)[:, None] * delta / d[:, None]
        for k in range(3):
            np.add.at(grad, f[i, k], wa[:, k, None] * force)
            np.add.at(grad, f[j, k], -wb[:, k, None] * force)
        energy = float(self.stiffness / 2 * np.sum((self.activation - d) ** 2))
        return (
            energy,
            grad,
            dict(
                active_pairs=len(d),
                force_norm=float(np.linalg.norm(grad)),
                energy=energy,
            ),
        )
