import numpy as np
import pytest
from folds.mesh import Mesh, ring, ring_growth
from folds.energy import Sheet, DegenerateFace
from folds.stability import height_hessian, spectrum, energy_curvature, unstable_perturbation
from folds.solver import relax, SolverOptions


def test_free_uniform_growth_and_rigid_motion():
    bound = ring(n=12, m=2)
    m = Mesh(bound.X, bound.F, np.array([], dtype=int), np.empty((0, 3)))
    s = Sheet(m, 0.002)
    lam = np.full(len(m.F), 1.23)
    p = m.flat()*1.23
    es, eb, grad = s.evaluate(p, lam)
    assert es+eb < 1e-27
    assert np.max(np.abs(grad)) < 1e-12
    rng = np.random.default_rng(4)
    p[:, 2] += rng.normal(0, .03, len(p))
    es, eb, grad = s.evaluate(p, lam)
    q, _ = np.linalg.qr(rng.normal(size=(3, 3)))
    if np.linalg.det(q) < 0:
        q[:, 0] *= -1
    moved = p @ q + [2., -4., .7]
    a, b, rotated = s.evaluate(moved, lam)
    np.testing.assert_allclose(a+b, es+eb, atol=1e-14, rtol=1e-12)
    np.testing.assert_allclose(rotated, grad @ q, atol=1e-13, rtol=1e-11)
    np.testing.assert_allclose(grad.sum(0), 0, atol=1e-13)
    np.testing.assert_allclose(np.cross(p, grad).sum(0), 0, atol=1e-13)


@pytest.mark.parametrize("beta", [0, 2e-4, 8e-4])
def test_nonplanar_directional_derivatives(beta):
    mesh = ring(12, 3)
    sheet = Sheet(mesh, beta)
    rng = np.random.default_rng(91)
    p = mesh.flat()
    p[mesh.free] += rng.normal(0, .015, (len(mesh.free), 3))
    lam = ring_growth(mesh, .13)
    _, _, grad = sheet.evaluate(p, lam)
    for _ in range(3):
        d = rng.normal(size=p.shape)
        d[mesh.fixed] = 0
        d /= np.linalg.norm(d)
        analytic = np.sum(grad*d)
        errors = []
        for h in [1e-4, 1e-5, 1e-6]:
            a, b, _ = sheet.evaluate(p+h*d, lam)
            c, e, _ = sheet.evaluate(p-h*d, lam)
            errors.append(abs((a+b-c-e)/(2*h)-analytic))
        assert errors[-1] < 3e-10
        assert errors[-1] < max(errors[0]*.02, 2e-11)  # cancellation floor


def test_planar_height_hessian_against_gradient_and_energy():
    mesh = ring(16, 3)
    sheet = Sheet(mesh, 2e-4)
    lam = ring_growth(mesh, .08)
    p, _, stop, _ = relax(sheet, mesh.flat(), lam,
                           SolverOptions(ftol=0, gtol=1e-11, gradient_accept=1e-8), planar=True)
    assert stop["force_converged"]
    H = height_hessian(sheet, p, lam)
    np.testing.assert_allclose(H.toarray(), H.toarray().T, atol=1e-14)
    rng = np.random.default_rng(7)
    v = rng.normal(size=len(mesh.free))
    v /= np.linalg.norm(v)
    d = np.zeros_like(p)
    d[mesh.free, 2] = v
    h = 1e-6
    plus = sheet.evaluate(p+h*d, lam)[2][mesh.free, 2]
    minus = sheet.evaluate(p-h*d, lam)[2][mesh.free, 2]
    np.testing.assert_allclose((plus-minus)/(2*h), H @ v, atol=3e-10, rtol=3e-7)
    rows = energy_curvature(sheet, p, lam, v)
    expected = v @ H @ v
    assert abs(rows[-1]["curvature"]-expected) < 3e-7
    assert abs(rows[-1]["curvature"]-expected) < abs(rows[0]["curvature"]-expected)*.02
    values, vectors, residual = spectrum(sheet, p, lam)
    assert np.max(residual) < 1e-12
    assert values[0] < 0
    candidate, meta = unstable_perturbation(sheet, p, lam, values, vectors, rng)
    assert meta["status"] == "energy_descent"
    E0 = sum(sheet.evaluate(p, lam)[:2])
    assert sum(sheet.evaluate(candidate, lam)[:2]) < E0
    np.testing.assert_array_equal(candidate[:, :2], p[:, :2])


def test_fixed_positions_and_degeneracy():
    mesh = ring(12, 2)
    sheet = Sheet(mesh, 2e-4)
    p = mesh.flat()
    initial = p.copy()
    initial[mesh.fixed] += 1  # constrained solver restores exact positions
    q, _, _, _ = relax(sheet, initial, ring_growth(mesh, .01))
    np.testing.assert_array_equal(q[mesh.fixed], mesh.fixed_positions)
    np.testing.assert_array_equal(mesh.X, p[:, :2])
    bad = p.copy()
    bad[mesh.F[0]] = 0
    with pytest.raises(DegenerateFace):
        sheet.evaluate(bad, ring_growth(mesh, .01))
    with pytest.raises(ValueError, match="positive"):
        sheet.evaluate(p, np.zeros(len(mesh.F)))


def test_general_mesh_fixed_set_and_face_growth():
    X = np.array([[0., 0], [1., 0], [0., 1], [1., 1]])
    mesh = Mesh(X, [[0, 1, 2], [1, 3, 2]], [0, 2], [[0, 0, 0], [0, 1, 0]])
    sheet = Sheet(mesh, .01)
    p, grad, stop, trace = relax(sheet, mesh.flat(), np.array([1.03, 1.1]))
    np.testing.assert_array_equal(p[mesh.fixed], mesh.fixed_positions)
    assert grad.shape == (4, 3)
    assert trace.shape[1] == 3
    assert stop["force_converged"]


def test_ftol_success_does_not_imply_force_convergence():
    mesh = ring(12, 2)
    sheet = Sheet(mesh, .0002)
    _, _, stop, _ = relax(sheet, mesh.flat(), ring_growth(mesh, .1),
                           SolverOptions(ftol=1., gtol=1e-15, gradient_accept=1e-12))
    assert stop["success"]
    assert not stop["force_converged"]
    assert stop["equilibrium_claim"] == "unverified"


def test_invalid_material_topology():
    X = [[0, 0], [1, 0], [0, 1]]
    with pytest.raises(ValueError):
        Mesh(X, [[0, 2, 1]], [], np.empty((0, 3)))
    with pytest.raises(ValueError, match="duplicate"):
        Mesh(X, [[0, 1, 2], [0, 1, 2]], [], np.empty((0, 3)))


def test_free_sheet_relaxes_to_uniform_expansion():
    bounded = ring(12, 2)
    m = Mesh(bounded.X, bounded.F, [], np.empty((0, 3)))
    sheet = Sheet(m, .0002)
    q, _, stop, _ = relax(sheet, m.flat(), np.full(len(m.F), 1.1),
                           SolverOptions(ftol=0, gtol=1e-10, gradient_accept=1e-8))
    assert stop["force_converged"]
    assert stop["energy_stretch"]+stop["energy_bend"] < 1e-14
    # Compare material edge lengths, independent of the free rigid gauge.
    edges = m.F[:, 1:]
    actual = np.linalg.norm(q[edges]-q[m.F[:, :1]], axis=-1)
    natural = 1.1*np.linalg.norm(m.X[edges]-m.X[m.F[:, :1]], axis=-1)
    np.testing.assert_allclose(actual, natural, atol=3e-7)


def test_degenerate_lowest_eigenspace_cannot_be_silently_truncated():
    mesh = ring(12, 2)
    sheet = Sheet(mesh, .0002)
    lam = ring_growth(mesh, .1)
    p, _, _, _ = relax(sheet, mesh.flat(), lam, planar=True)
    values, vectors, _ = spectrum(sheet, p, lam, count=1)
    assert values[0] < -1e-9
    with pytest.raises(ValueError, match="truncated"):
        unstable_perturbation(sheet, p, lam, values, vectors, np.random.default_rng(7))
    bad = p.copy()
    bad[mesh.free[0], 2] = 1e-3
    with pytest.raises(ValueError, match="z=0"):
        height_hessian(sheet, bad, lam)
