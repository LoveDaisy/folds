"""Platform identity and adversarial source checks; no optimized sign oracle."""
from dataclasses import replace
import json
from pathlib import Path
import shutil
import numpy as np
import pytest
from folds.history import load
from . import frozen, model, seal, verify


@pytest.mark.parametrize('name', list(model.roster()))
def test_registered_inputs_are_original_bits(name):
    c = model.roster()[name]
    mesh, fields = model.inputs(c)
    path = frozen.ROOT/'metric-data'/name
    a, m = load(path)
    assert c.dictionary()['kappa'] == m['config']['kappa']
    for key in ('X', 'F', 'fixed', 'fixed_positions'):
        assert np.array_equal(getattr(mesh, key), a[key])
    with np.load(path/'inputs.npz', allow_pickle=False) as z:
        assert set(fields) == set(z.files)
        assert all(np.array_equal(fields[k], z[k]) for k in fields)


@pytest.mark.parametrize('key', ['X', 'face_lambda', 'kappa'])
def test_one_ulp_candidate_change_rejected_without_relying_on_receipt(tmp_path, key):
    root = frozen.ROOT/'metric-data'; name = 'F05-G05-alt'
    spec = next(s for s in json.loads((root/'study.json').read_text())['runs'] if s['name'] == name)
    shutil.copytree(root/name, tmp_path/name)
    if key == 'kappa':
        spec['config']['kappa'] = float(np.nextafter(spec['config']['kappa'], np.inf))
        # Rebind metadata as well: self-consistency must not define registration.
        path = tmp_path/name/'history.json'
        meta = json.loads(path.read_text()); meta['config'] = spec['config']
        path.write_text(json.dumps(meta))
    else:
        path = tmp_path/name/'history.npz'
        with np.load(path, allow_pickle=False) as z:
            arrays = {k: z[k] for k in z.files}
        arrays[key].flat[-1] = np.nextafter(arrays[key].flat[-1], np.inf)
        np.savez_compressed(path, **arrays)
    with pytest.raises(ValueError, match='registered configuration| X|actual target'):
        verify.verify_run(tmp_path, spec, geometry=False)


@pytest.mark.parametrize('relative', ['metric-data/study.json', 'metric-data/F05-G05-alt/inputs.npz',
                                       'metric-data/F05-G05-alt/history.npz', 'manifest.json'])
def test_source_changes_cannot_be_self_signed(tmp_path, monkeypatch, relative):
    repo = tmp_path/'repo'; root = repo/'experiments/attachment_v2'; root.mkdir(parents=True)
    for rel in {'manifest.json', relative}:
        target = root/rel; target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(frozen.ROOT/rel, target)
    monkeypatch.setattr(frozen, 'ROOT', root); monkeypatch.setattr(frozen, 'REPO', repo)
    (root/relative).write_bytes((root/relative).read_bytes()+b' ')
    with pytest.raises(ValueError, match='historical manifest bytes|source bytes'):
        if relative == 'manifest.json':
            frozen.historical()
        else:
            frozen.source(relative)


@pytest.mark.parametrize('key', ['F', 'noise_full_z', 'face_lambda_schedule', 'face_distance'])
def test_independent_reconstruction_still_rejects_wrong_inputs(key):
    c = model.roster()['F05-G05-alt']
    mesh, fields = frozen.exact_inputs('F05-G05-alt')
    generated, rebuilt = model.old_inputs(c)
    if key == 'F':
        mesh.F[0] = mesh.F[0][::-1]
    else:
        fields[key].flat[-1] += 1e-5
    with pytest.raises(ValueError, match='frozen input'):
        frozen.check_reconstruction(c, mesh, fields, generated, rebuilt)


def test_seal_write_cannot_resign_historical_raw_or_dependency(tmp_path, monkeypatch):
    root = tmp_path/'delivery'; root.mkdir()
    monkeypatch.setattr(seal, 'ROOT', root); monkeypatch.setattr(seal, 'REPO', tmp_path)
    monkeypatch.setattr(seal, 'semantic_products', lambda: pytest.fail('must reject before products'))
    for label in ('raw.npz', 'solver.py'):
        (root/label).write_bytes(b'original')
    (tmp_path/'uv.lock').write_text('lock'); (tmp_path/'pyproject.toml').write_text('config')
    seal.write(root/'manifest.json', dict(schema='folds.attachment-v2.manifest/1', sha256=seal.inventory()))
    monkeypatch.setattr(seal, 'HISTORICAL_SHA256', seal.digest(root/'manifest.json'))
    for label in ('raw.npz', 'solver.py'):
        (root/label).write_bytes(b'changed')
        with pytest.raises(ValueError, match='historical delivery/dependency hash'):
            seal.seal(create=True)
        (root/label).write_bytes(b'original')
    assert not (root/'verifier-manifest.json').exists()


@pytest.mark.parametrize('field', ['status', 'relative_tolerance', 'non_edge_pairs_checked',
                                    'projection_scale', 'min_normalized_projected_double_area'])
def test_geometry_rounding_budget_does_not_relax_decisions(field):
    saved = dict(status='certified_no_intersection', relative_tolerance=1e-12,
                 non_edge_pairs_checked=4649, projection_scale=2.058568960078543,
                 min_normalized_projected_double_area=.0002324388671793442)
    rounded = {**saved, 'projection_scale':2.058568960078544,
               'min_normalized_projected_double_area':.0002324388671793441}
    verify.equal_geometry(saved, rounded, 'rounding')
    bad = dict(rounded)
    bad[field] = ('unknown' if field == 'status' else
                  np.nextafter(saved[field], np.inf) if field == 'relative_tolerance' else saved[field]+1e-8)
    with pytest.raises(ValueError):
        verify.equal_geometry(saved, bad, 'changed decision/summary')


def test_old_source_resigning_cannot_replace_frozen_solution(tmp_path):
    from .provenance import cross_identity, validate_cross
    from .run import source_ref
    name = 'F05-G10-alt-cross-old-alt'
    _, _, _, relative = cross_identity(name)
    original = frozen.REPO/relative
    for filename in ('history.json', 'history.npz', 'inputs.npz'):
        shutil.copyfile(original/filename, tmp_path/filename)
    a, m = load(tmp_path)
    ref = source_ref(frozen.REPO, 'repository', relative, len(m['frames'])-1, 'cross')
    validate_cross(name, ref, tmp_path, a, m)
    # Valid JSON, unchanged physical state, but a changed original source byte.
    path = tmp_path/'history.json'; path.write_bytes(path.read_bytes()+b' ')
    from .integrity import digest
    ref['sha256']['history.json'] = digest(path)
    with pytest.raises(ValueError, match='cross source historical bytes'):
        validate_cross(name, ref, tmp_path, a, m)


def test_refined_gradient_corruption_still_rejected(tmp_path):
    name = 'F05-G10-alt-refined'; root = frozen.ROOT/'metric-data'
    spec = next(s for s in json.loads((root/'study.json').read_text())['runs'] if s['name'] == name)
    shutil.copytree(root/name, tmp_path/name)
    path = tmp_path/name/'history.npz'
    with np.load(path, allow_pickle=False) as z:
        arrays = {k:z[k] for k in z.files}
    arrays['gradient'][1, -1, -1] += 1e-10
    np.savez_compressed(path, **arrays)
    with pytest.raises(ValueError, match='full gradient'):
        verify.verify_run(tmp_path, spec, geometry=False)


@pytest.mark.parametrize('geometry', [False, True])
def test_plan_calibration_one_ulp_is_rejected(tmp_path, geometry):
    root = frozen.ROOT/'cross-data'; name = 'F05-G10-alt-cross-old-alt'
    plan = json.loads((root/'study.json').read_text())
    plan['runs'] = [s for s in plan['runs'] if s['name'] == name]
    shutil.copytree(root/name, tmp_path/name)
    plan['calibration']['kappa'] = float(np.nextafter(plan['calibration']['kappa'], np.inf))
    (tmp_path/'study.json').write_text(json.dumps(plan))
    with pytest.raises(ValueError, match='exact calibration identity'):
        verify.verify(tmp_path, geometry=geometry)


@pytest.mark.parametrize('field,mode', [('X','zero'), ('X','dtype'), ('initial','zero'),
                                       ('initial','dtype'), ('face_lambda','dtype'), ('noise_applied_z','zero')])
def test_candidate_array_identity_requires_exact_representation(tmp_path, field, mode):
    root = frozen.ROOT/'cross-data'; name = 'F05-G10-alt-cross-old-alt'
    spec = next(s for s in json.loads((root/'study.json').read_text())['runs'] if s['name'] == name)
    shutil.copytree(root/name, tmp_path/name)
    path = tmp_path/name/('inputs.npz' if field == 'noise_applied_z' else 'history.npz')
    with np.load(path, allow_pickle=False) as z:
        arrays = {k:z[k] for k in z.files}
    original = arrays[field].copy()
    if mode == 'zero':
        index = np.flatnonzero(arrays[field].ravel() == 0)[0]
        arrays[field].flat[index] = -0.0 if not np.signbit(original.flat[index]) else 0.0
    else:
        arrays[field] = arrays[field].astype('>f8')
    assert np.array_equal(original, arrays[field])  # demonstrate old comparison's blind spot
    np.savez_compressed(path, **arrays)
    with pytest.raises(ValueError, match=' X|actual initialization|actual target|input noise_applied_z'):
        verify.verify_run(tmp_path, spec, geometry=True)


@pytest.mark.parametrize('field', ['geometry_threshold', 'solver_threshold'])
def test_seal_recomputed_report_threshold_drift_rejected(monkeypatch, field):
    from copy import deepcopy
    from . import plot
    def diagnostic(name):
        return json.loads((frozen.ROOT/'diagnostics'/name).read_text())
    monkeypatch.setattr(seal, 'probes', lambda: diagnostic('calibration.json'))
    monkeypatch.setattr(seal, 'legacy_sources', lambda: diagnostic('legacy.json'))
    monkeypatch.setattr(seal, 'operator_readings', lambda: diagnostic('operator.json'))
    reports = {d:diagnostic(l+'-report.json') for d,l in [('data','scipy'),('metric-data','metric'),('cross-data','cross')]}
    monkeypatch.setattr(seal, 'summarize', lambda root: deepcopy(reports[Path(root).name]))
    panels = json.loads((frozen.ROOT/'figures/provenance.json').read_text())['panels']
    monkeypatch.setattr(plot, 'panel_data', lambda root:(deepcopy(panels), []))
    seal.semantic_products()  # all other gates pass before changing the recomputed side
    row = reports['metric-data']['rows'][0]
    if field == 'geometry_threshold':
        row['aligned_projection']['relative_tolerance'] *= 2
    else:
        row['solver']['options']['gradient_accept'] = float(np.nextafter(row['solver']['options']['gradient_accept'], np.inf))
    with pytest.raises(ValueError, match='relative_tolerance|solver'):
        seal.semantic_products()
