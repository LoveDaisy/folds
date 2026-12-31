import numpy as np
import pytest
from folds.mesh import ring, Mesh
from folds.geometry import projection_certificate
from folds.history import History, load, rim_observation
from folds.energy import Sheet


def test_projection_certificate_and_arbitrary_heights():
    m = ring(12, 2)
    p = m.flat()
    p[:, 2] = np.random.default_rng(1).normal(size=len(p))*100
    assert projection_certificate(m, p)["status"] == "certified_no_intersection"
    # Projection is no longer a graph: inconclusive, even if surface may be fine.
    p[m.F[0, 1], :2] = p[m.F[0, 0], :2]
    assert projection_certificate(m, p)["status"] == "unknown"


def test_certificate_detects_disconnected_overlapping_triangles():
    X = np.array([[0, 0], [1, 0], [0, 1], [.1, .1], [1.1, .1], [.1, 1.1]])
    m = Mesh(X, [[0, 1, 2], [3, 4, 5]], [], np.empty((0, 3)))
    assert projection_certificate(m, m.flat())["status"] == "unknown"
    p = m.flat()
    p[3:, 0] += 2
    assert projection_certificate(m, p)["status"] == "certified_no_intersection"


def test_shared_vertex_overlap_is_unknown():
    X = np.array([[0, 0], [2, 0], [0, 2], [1, .1], [.1, 1]])
    m = Mesh(X, [[0, 1, 2], [0, 3, 4]], [], np.empty((0, 3)))
    assert projection_certificate(m, m.flat())["status"] == "unknown"


def test_low_amplitude_and_material_angles():
    m = ring(16, 2)
    p = m.flat()
    p[:, 2] = .0001*np.cos(5*m.material_angles)
    assert rim_observation(m, p)["visible_k"] is None
    p[:, 2] *= 100
    assert rim_observation(m, p)["visible_k"] == 5
    m.material_angles[-1] += .01
    assert rim_observation(m, p)["visible_k"] is None


def test_history_roundtrip_no_pickle(tmp_path):
    m = ring(12, 2)
    h = History(m, {"schema": "folds.config/1", "seed": 7})
    lam = np.ones(len(m.F))
    p = m.flat()
    es, eb, grad = Sheet(m, .01).evaluate(p, lam)
    h.append(p, p, lam, grad, {"g": 0, "energy": es+eb}, np.empty((0, 3)))
    h.save(tmp_path/"run")
    a, meta = load(tmp_path/"run")
    np.testing.assert_array_equal(a["X"], m.X)
    np.testing.assert_array_equal(a["P"][0], p)
    np.testing.assert_array_equal(a["fixed_positions"], m.fixed_positions)
    assert meta["schema"] == "folds.history/1"
    assert meta["frames"][0]["validity"]["contact"] == "not_modeled"
    with pytest.raises(FileExistsError):
        h.save(tmp_path/"run")
