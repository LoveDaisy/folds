from copy import deepcopy

import numpy as np
import pytest
from numpy.testing import assert_allclose

from folds.energy import Sheet
from folds.mesh import ring, ring_growth
from folds.stability import height_hessian
from .diagnostic import (
    analytic_hessian, assemble, coloring, curvature_checks, displacement,
    gradient, hessian, lowest, newton_polish, supports,
)


def test_local_analytic_hessian_all_xyz_against_uncolored_gradient():
    mesh = ring(12, 2)
    sheet = Sheet(mesh, .0002)
    P = mesh.flat()
    P[mesh.free] += np.random.default_rng(4).normal(0, .015, (len(mesh.free), 3))
    lam = ring_growth(mesh, .18)
    H = analytic_hessian(sheet, P, lam)
    assert_allclose(H, H.T, atol=3e-15)
    columns = []
    for j in range(len(H)):
        v = displacement(mesh, np.eye(len(H))[j])
        columns.append((gradient(sheet, P+1e-6*v, lam)-gradient(sheet, P-1e-6*v, lam))/2e-6)
    assert_allclose(H, np.array(columns).T, atol=2e-10, rtol=2e-7)
    Hfd, _ = assemble(sheet, P, lam)
    assert_allclose(H, Hfd, atol=1e-10)
    assert_allclose(H, hessian(sheet, P, lam, 1e-6), atol=2e-10)


def test_coloring_disjoint_rows():
    rows = supports(ring(12, 3))
    colors = coloring(rows)
    assert sorted(np.concatenate(colors)) == list(range(len(rows)))
    for columns in colors:
        all_rows = np.concatenate([rows[j] for j in columns])
        assert len(all_rows) == len(np.unique(all_rows))


def test_planar_exact_shared_height_hessian_and_controls():
    mesh = ring(16, 3)
    sheet = Sheet(mesh, .0002)
    P = mesh.flat()
    H = analytic_hessian(sheet, P, np.ones(len(mesh.F)))
    assert_allclose(H[2::3, 2::3], height_hessian(sheet, P, np.ones(len(mesh.F))).toarray(), atol=1e-14)
    assert lowest(H)[0][0] > 0  # unloaded constrained sheet: known positive
    # Flat imposed grown sheet has known negative height stress directions.
    lam = ring_growth(mesh, .18)
    H = analytic_hessian(sheet, P, lam)
    w, V, _ = lowest(H)
    assert w[0] < 0
    checks = curvature_checks(sheet, P, lam, H, V[:, :1], steps=(1e-5,))
    assert abs(checks[0]['steps'][-1]['gradient_curvature']-w[0]) < 1e-8
    assert checks[0]['steps'][-1]['energy_curvature'] < 0
    assert np.array_equal(displacement(mesh, V[:, 0])[mesh.fixed], np.zeros((len(mesh.fixed), 3)))


def test_polish_stationarity_not_scipy_success():
    mesh = ring(12, 2)
    sheet = Sheet(mesh, .001)
    P = mesh.flat()
    P[mesh.free] += np.random.default_rng(9).normal(0, 1e-4, (len(mesh.free), 3))
    Q, info = newton_polish(sheet, P, np.ones(len(mesh.F)))
    assert info['status'] == 'force_target'
    assert abs(gradient(sheet, Q, np.ones(len(mesh.F)))).max() < 2e-12
    assert np.array_equal(Q[mesh.fixed], mesh.fixed_positions)


def test_energy_descent_requires_negative_even_part():
    from .study import perturb
    mesh = ring(12, 2)
    sheet = Sheet(mesh, .0002)
    P = mesh.flat()
    lam = np.ones(len(mesh.F))
    # A displaced strictly convex neighborhood has a linear downhill direction,
    # but this must not be accepted as a negative-curvature perturbation.
    P[mesh.free[0], 0] += 1e-5
    g = gradient(sheet, P, lam)
    trial, record = perturb(sheet, P, lam, -g/np.linalg.norm(g), [.0001, .00001])
    assert trial is None
    assert record['status'] == 'no_resolved_energy_descent'


def test_independent_lowest_spectrum_rejects_omitted_negative_mode():
    from .study import audit_lowest
    H = np.diag([-2., -1., 3., 4.])
    # Perfect Ritz residuals can still omit the true minimum.
    fake_vectors = np.eye(4)[:, 1:3]
    fake_values = np.array([-1., 3.])
    assert_allclose(H@fake_vectors, fake_vectors*fake_values)
    with pytest.raises(ValueError, match='lowest spectrum'):
        audit_lowest(H, fake_values, fake_vectors)
    audit_lowest(H, np.array([-2., -1.]), np.eye(4)[:, :2])
    with pytest.raises(ValueError, match='orthonormality'):
        audit_lowest(H, np.array([-2., -1.]), np.zeros((4, 2)))


def test_near_null_newton_gauge_still_requires_all_forces(monkeypatch):
    from types import SimpleNamespace
    from . import diagnostic
    H = np.diag([1e-14, 1., 2.])
    def evaluate(P, lam):
        x = P.ravel()
        return float(x@H@x/2+1e-15*x[0]), 0., (H@x+np.array([1e-15,0.,0.])).reshape(1,3)
    sheet = SimpleNamespace(mesh=SimpleNamespace(free=np.array([0]), X=np.zeros((1,2))), evaluate=evaluate)
    monkeypatch.setattr(diagnostic, 'analytic_hessian', lambda *_: H)
    P, info = newton_polish(sheet, np.array([[0., .001, .001]]), np.ones(1))
    assert info['status'] == 'force_target'
    assert info['trace'][0]['deflated_correction']
    assert abs(gradient(sheet, P, np.ones(1))).max() < 2e-12
    # A resolved force along the soft direction prevents that gauge.
    P, info = newton_polish(sheet, np.array([[1000., .001, .001]]), np.ones(1), maxiter=1)
    assert not info['trace'][0]['deflated_correction']


def test_degenerate_ritz_basis_can_rotate_but_wrong_eigenpairs_fail():
    from .study import audit_lowest
    H = np.diag([-2., -1., -1., 4., 8.])
    V = np.eye(5)[:, :3]
    angle = .73
    R = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    V[:, 1:3] = V[:, 1:3]@R
    audit_lowest(H, np.array([-2., -1., -1.]), V)
    damaged = V.copy()
    damaged[4, 0] = .01
    damaged[:, 0] /= np.linalg.norm(damaged[:, 0])
    with pytest.raises(ValueError, match='lowest spectrum / vectors'):
        audit_lowest(H, np.array([-2., -1., -1.]), damaged)
    with pytest.raises(ValueError, match='lowest spectrum'):
        audit_lowest(H, np.array([-2., -1., -.99]), V)


def test_directional_record_replay_uses_archived_basis(monkeypatch):
    from . import study
    mesh = ring(12, 2)
    sheet = Sheet(mesh, .0002)
    P, lam = mesh.flat(), np.ones(len(mesh.F))
    cfg = dict(eigenpairs=8, matrix_steps=[2e-5, 1e-5, 5e-6],
               direction_steps=[.003, .0015, .00075, .000375],
               random_check_seed=2931, energy_steps=[.001, .0003])
    record, V = study.diagnose(sheet, P, lam, cfg)
    original = study.lowest

    def rotated(*args, **kwargs):
        w, W, residual = original(*args, **kwargs)
        assert abs(w[1]-w[2]) < 1e-13
        angle = .62
        R = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
        W[:, 1:3] = W[:, 1:3]@R
        W[:, 0] *= -1
        return w, W, residual

    monkeypatch.setattr(study, 'lowest', rotated)
    fresh, _ = study.diagnose(sheet, P, lam, cfg)
    # Finite-amplitude directional energies need not be rotation invariant in a
    # degenerate *quadratic* eigenspace. Signs also exchange plus and minus.
    assert fresh['independent_curvature'] != record['independent_curvature']
    replay, _ = study.diagnose(sheet, P, lam, cfg, vectors=V)
    study.compare(replay, record, 'replay')
    for field, value in [('phase_overlap', [1.]*8),
                         ('curvature_status', 'resolved_negative_direction')]:
        forged = deepcopy(record)
        forged[field] = value
        with pytest.raises(ValueError, match=field):
            study.compare(replay, forged, 'replay')
    forged = deepcopy(record)
    forged['directional_resolution'][0]['analytic_rayleigh'] += .001
    with pytest.raises(ValueError, match='analytic_rayleigh'):
        study.compare(replay, forged, 'replay')


def test_polish_trace_orientation_is_not_physical():
    from .study import compare_polish
    a = dict(status='force_target', trace=[dict(soft_force=1e-5, energy=.1)])
    b = dict(status='force_target', trace=[dict(soft_force=-1e-5, energy=.1)])
    compare_polish(a, b)
    b['trace'][0]['soft_force'] = -2e-5
    with pytest.raises(ValueError, match='soft_force'):
        compare_polish(a, b)


def test_producer_lineage_binds_original_and_current_code(tmp_path, monkeypatch):
    from . import study
    snapshot = tmp_path/'old.py'
    snapshot.write_text('producer source\n')
    manifest = dict(code_sha256={'study.py': study.digest(snapshot)})
    study.write_json(tmp_path/'manifest.json', manifest)
    monkeypatch.setattr(study, 'HERE', tmp_path)
    monkeypatch.setattr(study, 'provenance', lambda: {'study.py': 'new'})
    lineage = dict(schema='folds.nonplanar-stability-verifier/1',
                   producer_manifest_sha256=study.digest(tmp_path/'manifest.json'),
                   verifier_code_sha256={'study.py': 'new'}, source_evolution={'study.py': 'old.py'})
    study.write_json(tmp_path/'verification-lineage.json', lineage)
    study.audit_provenance(tmp_path, manifest)
    monkeypatch.setattr(study, 'provenance', lambda: {'study.py': 'unrecorded change'})
    with pytest.raises(ValueError, match='verifier code'):
        study.audit_provenance(tmp_path, manifest)
    monkeypatch.setattr(study, 'provenance', lambda: {'study.py': 'new'})
    snapshot.write_text('rewritten producer\n')
    with pytest.raises(ValueError, match='producer source snapshot'):
        study.audit_provenance(tmp_path, manifest)


@pytest.fixture
def tiny_archive(tmp_path, monkeypatch):
    """Real energy/gradient/Hessians and file verification, at cheap mesh size."""
    import json
    from . import study
    mesh = ring(12, 2)
    sheet = Sheet(mesh, .0002)
    P, lam = mesh.flat(), np.ones(len(mesh.F))
    ref = dict(path='test-fixture', frame_index=0, g=0., beta=.0002, seed=0, files={})
    monkeypatch.setattr(study, 'source', lambda *_: (sheet, P.copy(), lam.copy(), ref))
    cfg = json.loads((study.HERE/'config.json').read_text())
    cfg.update(cases=['fixture'], g=0., eigenpairs=8)
    out = tmp_path/'archive'
    study.build(out, cfg)
    return out, sheet, P, lam


def test_full_archive_verify_preserves_producer_evidence(tiny_archive):
    from . import study
    out, *_ = tiny_archive
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    assert study.verify(out)['status'] == 'passed'
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before


@pytest.mark.parametrize('damage', ['vector', 'omitted', 'projection', 'curvature', 'conclusion'])
def test_full_archive_rejects_semantic_damage_even_with_updated_hash(tiny_archive, damage):
    import json
    from . import study
    out, sheet, P, lam = tiny_archive
    record_path = out/'fixture.json'
    record = json.loads(record_path.read_text())
    name = 'fixture.json'
    if damage in ('vector', 'omitted'):
        name = 'fixture.npz'
        with np.load(out/name) as arrays:
            a = dict(arrays)
        if damage == 'vector':
            a['source_vectors'][:, 0] = np.roll(a['source_vectors'][:, 0], 1)
        else:
            # Supply exact Ritz pairs 2..9, omitting the real lowest mode.
            w, V, _ = lowest(analytic_hessian(sheet, P, lam), count=9)
            a['source_vectors'] = V[:, 1:]
            record['source_diagnostic']['eigenvalues'] = w[1:].tolist()
        np.savez_compressed(out/name, **a)
    elif damage == 'projection':
        record['source_diagnostic']['phase_overlap'][0] = .75
    elif damage == 'curvature':
        record['source_diagnostic']['independent_curvature'][0]['steps'][0]['energy_curvature'] += .01
    else:
        record['source_diagnostic']['curvature_status'] = 'resolved_negative_direction'
    study.write_json(record_path, record)
    manifest = json.loads((out/'manifest.json').read_text())
    for changed in (name, 'fixture.json'):
        manifest['files'][changed] = study.digest(out/changed)
    study.write_json(out/'manifest.json', manifest)
    with pytest.raises(ValueError):
        study.verify(out)


def test_full_verify_replays_archive_after_fresh_basis_rotation(tiny_archive, monkeypatch):
    from . import study
    out, *_ = tiny_archive
    original = study.lowest

    def rotate(*args, **kwargs):
        w, V, residuals = original(*args, **kwargs)
        V[:, 0] *= -1
        if len(w) >= 3 and abs(w[1]-w[2]) < 1e-13:
            theta = .71
            V[:, 1:3] = V[:, 1:3]@np.array([[np.cos(theta), -np.sin(theta)],
                                           [np.sin(theta), np.cos(theta)]])
        return w, V, residuals

    monkeypatch.setattr(study, 'lowest', rotate)
    assert study.verify(out)['status'] == 'passed'
