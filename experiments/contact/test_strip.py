import numpy as np
import pytest
from .strip import Strip


def test_chain_rule_and_curvature_input():
    s = Strip(segments=10)
    a = np.linspace(0.1, 2, 9)
    k = 4.0
    e, g = s.elastic(a, k)
    rng = np.random.default_rng(13)
    v = rng.normal(size=a.shape)
    h = 1e-6
    assert (s.elastic(a + h * v, k)[0] - s.elastic(a - h * v, k)[0]) / (
        2 * h
    ) == pytest.approx(g @ v, abs=1e-10)
    cg = rng.normal(size=s.positions(a).shape)
    diff = np.sum(cg * (s.positions(a + h * v) - s.positions(a - h * v))) / (2 * h)
    assert diff == pytest.approx(s.pullback(a, cg) @ v, abs=1e-9)
    optimum = np.arange(1, s.segments) * s.h * k
    assert s.elastic(optimum, k)[0] < 1e-29
    p = s.positions(optimum)
    for t in s.F:
        np.testing.assert_allclose(
            np.linalg.norm(p[t] - p[np.roll(t, 1)], axis=1),
            np.linalg.norm(s.X[t] - s.X[np.roll(t, 1)], axis=1),
            atol=1e-14,
        )


def test_solver_never_evaluates_or_accepts_an_uncertified_move():
    from folds.contact import PathGuard
    from .run import solve

    s = Strip(segments=4)

    class StopMoving(PathGuard):
        def certify(self, p, q):
            if np.array_equal(p, q):
                return super().certify(p, q)
            return dict(status="unknown", reason="test_rejection")

    class SpyResponse:
        calls = 0

        def evaluate(self, p):
            self.calls += 1
            return (
                0.0,
                np.zeros_like(p),
                dict(active_pairs=0, force_norm=0.0, energy=0.0),
            )

    response = SpyResponse()
    a, m = solve(s, StopMoving(s.F, len(s.X)), response, [1.0], maxiter=1)
    assert len(a["states"]) == 1
    assert len(m["trials"]) == 32
    assert all(
        not t["accepted"] and t["decision"] == "path_rejected" for t in m["trials"]
    )
    assert response.calls == 1
    assert m["frames"][0]["exit"] == "line_search_failed"


def test_exact_intersection_diagnostic_has_one_sided_semantics():
    from .intersection import proper_piercing

    a = np.array([[-1, -1, 0], [1, -1, 0], [0, 1, 0.0]])
    b = np.array([[0, 0, -1], [0, 0, 1], [2, 0, 1.0]])
    assert proper_piercing(a, b)["kind"] == "proper_segment_triangle_piercing"
    assert proper_piercing(a, b + [0, 0, 3]) is None
    assert proper_piercing(a, a) is None  # coplanarity is deliberately unresolved
