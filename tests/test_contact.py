"""Mechanism tests: legal endpoints do not suffice; incident faces are not skipped."""

import numpy as np
import pytest
from folds.contact import PathGuard, GuardOptions, ContactPenalty
from folds.contact_geometry import triangle_distance


def guard(f, n, **kw):
    return PathGuard(np.array(f), n, GuardOptions(clearance=0.01, max_depth=12, **kw))


def test_vf_tunneling_legal_endpoints_and_ee():
    f = [[0, 1, 2], [3, 4, 5]]
    p = np.array(
        [
            [-1, -1, 0],
            [1, -1, 0],
            [0, 1, 0],
            [-0.2, -0.2, 1],
            [0.2, -0.2, 1],
            [0, 0.2, 1.0],
        ]
    )
    q = p.copy()
    q[3:, 2] = -1
    g = guard(f, 6)
    assert g.certify(p, p)["status"] == g.certify(q, q)["status"] == "certified"
    assert g.certify(p, q)["status"] == "unknown"
    # Two long thin triangles crossing along edge interiors, no vertex near face.
    p = np.array(
        [[-1, 0, 0], [1, 0, 0], [1, 0.1, 0], [0, -1, 1], [0, 1, 1], [0.1, 1, 1.0]]
    )
    q = p.copy()
    q[3:, 2] = -1
    assert g.certify(p, p)["status"] == g.certify(q, q)["status"] == "certified"
    assert g.certify(p, q)["status"] == "unknown"


def test_piercing_witness_and_coplanar_overlap():
    a = np.array([[[-1, -1, 0], [1, -1, 0], [0, 1, 0.0]]])
    b = np.array([[[0, 0, -1], [0, 0, 1], [2, 0, 1.0]]])
    assert triangle_distance(a, b)[0][0] == 0
    g = guard([[0, 1, 2], [3, 4, 5]], 6)
    p = np.vstack((a[0], b[0]))
    assert g.certify(p, p)["status"] == "unknown"
    p[3:] = a[0] + [0.1, 0, 0]
    assert g.certify(p, p)["status"] == "unknown"


def test_topological_edge_foldover_and_collapse_midpath():
    g = guard([[0, 1, 2], [1, 0, 3]], 4)
    p = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0.0]])
    assert g.certify(p, p)["status"] == "certified"
    q = p.copy()
    q[3] = [0, 0.5, 0]
    assert g.certify(p, q)["status"] == "unknown"
    # Same triangle endpoints positive area in 3D, midpoint collapses.
    q = p.copy()
    q[[2, 3], 1] *= -1
    assert g.certify(q, q)["status"] == "certified"
    assert g.certify(p, q)["status"] == "unknown"


def test_shared_vertex_near_tangent_and_overlap():
    g = guard([[0, 1, 2], [0, 3, 4]], 5)
    p = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0.0]])
    assert g.certify(p, p)["status"] == "certified"
    p[3:] = [[0.5, 0.1, 0], [0.1, 0.5, 0]]
    assert g.certify(p, p)["status"] == "unknown"
    p[3:] = [[-1, 1e-13, 0], [1e-13, 1, 0]]
    assert g.certify(p, p)["status"] == "unknown"


def test_near_gap_large_offset_invalid_and_budget():
    p = np.array(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0.01], [1, 0, 0.01], [0, 1, 0.01]]
    )
    g = guard([[0, 1, 2], [3, 4, 5]], 6)
    assert g.certify(p, p)["status"] == "unknown"
    p[3:, 2] = 0.011
    cert = g.certify(p, p)
    assert cert["status"] == "certified"
    assert 0.01 < cert["minimum_gap_lower_bound"] <= 0.011
    assert g.certify(p + 1e10, p + 1e10)["status"] == "invalid"
    p[0, 0] = np.nan
    assert g.certify(p, p)["status"] == "invalid"
    with pytest.raises(ValueError):
        GuardOptions(clearance=-1)
    with pytest.raises(ValueError):
        guard([[0, 1, 2], [0, 1, 3]], 4)


def test_response_independent_parallel_triangles_and_difference():
    # A genuine VF interior witness with non-tied in-plane coordinates.
    p = np.array(
        [
            [-2, -2, 0],
            [2, -2, 0],
            [0, 2, 0],
            [-0.2, -0.1, 0.04],
            [0.3, -0.1, 0.045],
            [0, 0.3, 0.05],
        ]
    )
    g = PathGuard(np.array([[0, 1, 2], [3, 4, 5]]), 6, GuardOptions(clearance=0.001))
    response = ContactPenalty(g, activation=0.1, stiffness=7)
    e, grad, info = response.evaluate(p)
    assert e == pytest.approx(7 / 2 * (0.1 - 0.04) ** 2)
    assert grad[3, 2] == pytest.approx(-7 * (0.1 - 0.04))
    np.testing.assert_allclose(grad.sum(0), 0, atol=1e-14)
    rng = np.random.default_rng(81)
    v = rng.normal(size=p.shape)
    for h in [1e-5, 1e-6]:
        diff = (response.evaluate(p + h * v)[0] - response.evaluate(p - h * v)[0]) / (
            2 * h
        )
        assert diff == pytest.approx(np.sum(grad * v), abs=1e-8)
    assert info["active_pairs"] == 1


def test_edge_edge_force_and_normal_rigid_invariance():
    # Unique interior/interior closest edges: distance from origin to z=.04-.1y.
    p = np.array(
        [
            [-1, 0, 0],
            [1, 0, 0],
            [1, -0.1, 0],
            [0, -1, 0.14],
            [0, 1, -0.06],
            [0.1, 1, 1.0],
        ]
    )
    f = np.array([[0, 1, 2], [3, 4, 5]])
    g = PathGuard(f, 6, GuardOptions(clearance=0.001))
    r = ContactPenalty(g, 0.1, 3.0)
    e, cg, _ = r.evaluate(p)
    d = 0.04 / np.sqrt(1.01)
    assert e == pytest.approx(1.5 * (0.1 - d) ** 2)
    assert np.linalg.norm(cg[:3].sum(0)) == pytest.approx(3 * (0.1 - d))
    v = np.random.default_rng(19).normal(size=p.shape)
    h = 1e-6
    fd = (r.evaluate(p + h * v)[0] - r.evaluate(p - h * v)[0]) / (2 * h)
    assert fd == pytest.approx(np.sum(cg * v), abs=1e-9)
    Q, _ = np.linalg.qr(np.random.default_rng(8).normal(size=(3, 3)))
    moved = p @ Q + [1, -2, 3]
    ee, gg, _ = r.evaluate(moved)
    assert ee == pytest.approx(e, abs=1e-14)
    np.testing.assert_allclose(gg, cg @ Q, atol=1e-12)
    assert g.certify(moved, moved)["status"] == "certified"


def test_clearance_sampling_bound_and_budget_failure():
    p = np.array(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 0.2], [1, 0, 0.2], [0, 1, 0.2]]
    )
    q = p.copy()
    q[3:] += [0.3, 0.1, 0.1]
    g = guard([[0, 1, 2], [3, 4, 5]], 6)
    cert = g.certify(p, q)
    assert cert["status"] == "certified"
    for t in np.linspace(0, 1, 51):
        x = (1 - t) * p + t * q
        d, _, _ = triangle_distance(x[None, :3], x[None, 3:])
        assert d[0] >= cert["minimum_gap_lower_bound"]
    # A rotating triangle needs subdivisions; a zero-depth guard must fail.
    f = np.array([[0, 1, 2]])
    p = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0.0]])
    q = np.array([[0, 0, 0], [0, 1, 0], [-1, 0, 0.0]])
    fine = PathGuard(f, 3, GuardOptions(max_depth=8))
    assert fine.certify(p, q)["status"] == "certified"
    budget = PathGuard(f, 3, GuardOptions(max_nodes=1))
    c = budget.certify(p, q)
    assert c["status"] == "unknown" and c["reason"] == "node_budget_exhausted"


def test_bad_witness_cannot_certify_overlap(monkeypatch):
    import folds.contact as contact

    def false_witness(a, b):
        n = len(a)
        return (
            np.full(n, 100.0),
            np.tile([1.0, 0, 0], (n, 1)),
            np.tile([0.0, 1, 0], (n, 1)),
        )

    monkeypatch.setattr(contact, "triangle_distance", false_witness)
    p = np.array(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0.1, 0.1, 0], [1.1, 0.1, 0], [0.1, 1.1, 0]]
    )
    g = guard([[0, 1, 2], [3, 4, 5]], 6)
    assert g.certify(p, p)["status"] == "unknown"


def test_near_parallel_response_and_unknown_is_rejected():
    p = np.array(
        [
            [0, 0, 0],
            [1, 0, 0],
            [0, 1, 0],
            [0, 0, 0.05],
            [1, 0, 0.05 + 1e-12],
            [0, 1, 0.05],
        ]
    )
    g = guard([[0, 1, 2], [3, 4, 5]], 6)
    r = ContactPenalty(g, 0.1, 2.0)
    e, grad, _ = r.evaluate(p)
    assert e == pytest.approx((0.1 - 0.05) ** 2, abs=1e-13)
    assert g.certify(p, p)["status"] == "certified"
    p[3:, 2] = 0
    with pytest.raises(ValueError, match="zero distance"):
        r.evaluate(p)


@pytest.mark.parametrize("oblique", [False, True])
def test_numpy_scalar_threshold_regressions(oblique):
    # Axis-aligned boxes and overlapping boxes with an oblique separator must
    # apply exactly the same binary64, upward-rounded strict gap threshold.
    f = np.array([[0, 1, 2], [3, 4, 5]])
    base = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]])
    q, _ = np.linalg.qr(np.array([[1.0, 2, 3], [2, -1, 1], [1, 1, -1]]))
    for clearance, epsilon, gap in [
        (np.int8(127), np.int8(1), 0.0),
        (np.float32(0.002), np.float32(1e-10), 0.00200000014),
    ]:
        o = GuardOptions(clearance=clearance, length_epsilon=epsilon, max_depth=0)
        assert (
            type(o.clearance)
            is type(o.length_epsilon)
            is type(o.double_area_floor)
            is float
        )
        from fractions import Fraction

        exact = Fraction(float(clearance)) + Fraction(float(epsilon))
        assert Fraction(o.gap_threshold) >= exact
        p = np.vstack((base, base + [0, 0, gap]))
        if oblique:
            p = p @ q
        g = PathGuard(f, 6, o)
        assert g.certify(p, p)["status"] == "unknown"
        p = np.vstack((base, base + [0, 0, float(clearance) + float(epsilon) + 0.01]))
        # The integer case exceeds the supported gap scale but is still a
        # legal coordinate domain and should certify once actually separated.
        if oblique:
            p = p @ q
        assert g.certify(p, p)["status"] == "certified"


@pytest.mark.parametrize(
    "value",
    [
        True,
        np.bool_(False),
        [1.0],
        np.array(1.0),
        "1",
        1 + 0j,
        2**54,
        float("nan"),
        float("inf"),
    ],
)
def test_guard_rejects_unsupported_scalar_domains(value):
    with pytest.raises(ValueError):
        GuardOptions(clearance=value)


def test_guard_rejects_overflowing_binary64_threshold():
    with pytest.raises(ValueError):
        GuardOptions(clearance=np.finfo(float).max, length_epsilon=np.finfo(float).max)
