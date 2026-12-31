"""Audit results, not a preferred outcome or a self-consistent subset of modes."""
import json
import shutil
from pathlib import Path
import numpy as np
import pytest
from scipy.linalg import eigh
from folds.energy import Sheet
from folds.mesh import Mesh
from folds.history import load
from folds.stability import height_hessian, energy_curvature, height_state
from folds.runs import baseline, diagnose
from folds.verify import verify_tree, verify_history

ROOT = Path('data/results/v1')


def test_coarse_ring_positive_probe_is_a_valid_result(tmp_path):
    config = json.loads(Path('configs/ring-v1.json').read_text())
    config['mesh'].update(n=12, m=2)
    config['betas'] = [.0008]
    baseline(config, tmp_path/'legacy')
    diagnose(config, tmp_path/'diagnosis', tmp_path/'legacy')
    report = verify_tree(tmp_path)
    assert report['numerical_audit'] == 'passed'
    probe, = report['owner_probes']
    assert probe['g'] == .06
    assert probe['recomputed_delta_energy'] > 0
    assert probe['energy_decreased'] is False
    _, meta = load(tmp_path/'diagnosis/beta-0.0008')
    f = next(f for f in meta['frames'] if f['g'] == .06)
    assert f['eigenvalues'][0] > 0
    np.testing.assert_allclose(f['eigenvalues'][0], .0013237211, rtol=1e-6)


def test_original_baseline_owner_probes_are_energy_decreasing():
    # These negative outcomes belong to the specified 80x9 seed-7 experiment,
    # not to the generic archive schema or alternative grids.
    for beta, g, expected in [(.0002, .03, -2.68e-8), (.0008, .06, -1.61e-8)]:
        _, meta = load(ROOT/'diagnosis'/f'restart-{beta:g}-{g:g}')
        config = meta['extra']['legacy_source']['config']
        assert config['mesh'] == dict(n=80, m=9, r0=.4, diagonal='alternating')
        assert config['seed'] == 7
        with np.load(ROOT/'diagnosis'/f'legacy-probe-{beta:g}-{g:g}.npz') as a:
            mesh = Mesh(a['X'], a['F'], [], np.empty((0, 3)))
            sheet = Sheet(mesh, beta)
            delta = sum(sheet.evaluate(a['after'], a['face_lambda'])[:2])-sum(sheet.evaluate(a['before'], a['face_lambda'])[:2])
        assert delta < 0
        np.testing.assert_allclose(delta, expected, atol=0, rtol=.005)


@pytest.mark.parametrize('corruption', ['omit_negative', 'unordered'])
def test_full_history_cannot_hide_negative_modes(tmp_path, corruption):
    path = tmp_path/'history'
    shutil.copytree(ROOT/'diagnosis/beta-0.0008', path)
    arrays, meta = load(path)
    with np.load(path/'spectrum.npz') as saved:
        spectra = {k: saved[k] for k in saved.files}
    mesh = Mesh(arrays['X'], arrays['F'], arrays['fixed'], arrays['fixed_positions'])
    sheet = Sheet(mesh, .0008)
    i = next(i for i, f in enumerate(meta['frames']) if f['g'] == .06)
    H = height_hessian(sheet, arrays['P'][i], arrays['face_lambda'][i])
    values, vectors = eigh(H.toarray(), driver='evd')
    assert values[0] < 0
    ids = np.flatnonzero(values > 0)[:12] if corruption == 'omit_negative' else np.r_[1, 0, np.arange(2, 12)]
    values, vectors = values[ids], vectors[:, ids]
    assert np.max(np.linalg.norm(H@vectors-vectors*values, axis=0)) < 1e-10
    np.testing.assert_allclose(vectors.T@vectors, np.eye(12), atol=1e-10)
    spectra['eigenvalues'][i], spectra['eigenvectors'][i] = values, vectors
    frame = meta['frames'][i]
    frame['eigenvalues'] = values.tolist()
    frame['residuals'] = np.linalg.norm(H@vectors-vectors*values, axis=0).tolist()
    frame['energy_curvature'] = energy_curvature(sheet, arrays['P'][i], arrays['face_lambda'][i], vectors[:, 0])
    frame['stability'] = frame['validity']['stability'] = height_state(values[0])
    assert len(meta['frames']) == 14  # retain the complete legitimate history
    (path/'history.json').write_text(json.dumps(meta))
    np.savez_compressed(path/'spectrum.npz', **spectra)
    message = 'not the lowest spectrum' if corruption == 'omit_negative' else 'unordered low spectrum'
    with pytest.raises(ValueError, match=message):
        verify_history(path)


def test_improved_is_not_legacy_protocol(tmp_path, monkeypatch):
    config = json.loads(Path('configs/ring-v1.json').read_text())
    def no_solve(*args, **kwargs):
        pytest.fail('wrong protocol reached solver')
    monkeypatch.setattr('folds.runs.relax', no_solve)
    with pytest.raises(ValueError, match='loading protocol'):
        diagnose(config, tmp_path/'out', ROOT/'improved')
    assert not (tmp_path/'out').exists()
