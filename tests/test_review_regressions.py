import json
from pathlib import Path
import numpy as np
import pytest
from folds.mesh import Mesh
from folds.geometry import projection_certificate
from folds.runs import diagnose
from folds.provenance import legacy_inputs
from folds.verify import verify_history

ROOT = Path('data/results/v1')


def test_float32_intersection_cannot_be_certified():
    U = np.array([[0, 0], [1, 0], [0, 1], [.5, .5], [1, .7], [.7, 1.]])
    xy = (U @ [[-77, 245], [-215, 183]]).astype(np.float32)/512
    xy[3, 0] = np.nextafter(xy[3, 0], np.float32(0))
    F = [[0, 1, 2], [3, 4, 5]]
    m = Mesh(U, F, [], np.empty((0, 3)))
    p = np.c_[xy, np.zeros(6, dtype=np.float32)]
    # Independent barycentric containment of vertex 3 within triangle 0.
    weights = np.linalg.solve(np.c_[p[:3, :2].astype(float), np.ones(3)].T,
                              np.r_[p[3, :2].astype(float), 1.])
    assert np.min(weights) > 0
    for dtype in [np.float32, np.float64]:
        for scale in [1e-8, 1., 1e8]:
            assert projection_certificate(m, p.astype(dtype)*scale)['status'] == 'unknown'


def test_certificate_large_offset_is_conservative():
    U = np.array([[0, 0], [1, 0], [0, 1], [2, 0], [3, 0], [2, 1.]])
    m = Mesh(U, [[0, 1, 2], [3, 4, 5]], [], np.empty((0, 3)))
    assert projection_certificate(m, m.flat())['status'] == 'certified_no_intersection'
    p = m.flat()
    p[:, :2] += 1e15
    assert projection_certificate(m, p)['status'] == 'unknown'


def test_same_size_different_diagonal_rejected_before_solving(tmp_path, monkeypatch):
    config = json.loads(Path('configs/ring-v1.json').read_text())
    config['mesh']['diagonal'] = 'forward'
    def no_solve(*args, **kwargs):
        pytest.fail('incompatible source reached solver')
    monkeypatch.setattr('folds.runs.relax', no_solve)
    with pytest.raises(ValueError, match='incompatible legacy.*F'):
        diagnose(config, tmp_path/'diagnosis', ROOT/'legacy')
    assert not (tmp_path/'diagnosis').exists()


def test_legacy_source_is_retained():
    config = json.loads(Path('configs/ring-v1.json').read_text())
    sources = legacy_inputs(config, ROOT/'legacy')
    assert sources[.0002][2]['config']['beta'] == .0002
    assert set(sources[.0002][2]['history_sha256']) == {'history.json', 'history.npz'}


@pytest.mark.parametrize('corruption', ['truncated', 'rms', 'stability', 'nonplanar'])
def test_archive_declarations_rejected(tmp_path, corruption):
    import shutil
    source = ROOT/('improved/beta-0.0002' if corruption == 'nonplanar' else 'diagnosis/beta-0.0002')
    target = tmp_path/'corrupt'
    shutil.copytree(source, target)
    path = target/'history.json'
    meta = json.loads(path.read_text())
    if corruption == 'truncated':
        meta['frames'] = meta['frames'][:7]
    elif corruption == 'rms':
        meta['frames'][0]['observation']['rim_rms'] = 999
    else:
        f = meta['frames'][0 if corruption == 'nonplanar' else 6]
        f['stability'] = f['validity']['stability'] = 'positive_height_curvature'
    path.write_text(json.dumps(meta))
    with pytest.raises((ValueError, AssertionError)):
        verify_history(target)


@pytest.mark.parametrize('field', ['beta', 'fixed_positions', 'boundary_outer', 'material_angles', 'face_lambda', 'successor'])
def test_legacy_model_and_frame_mismatches_rejected(tmp_path, field):
    import shutil
    from folds.history import load
    config = json.loads(Path('configs/ring-v1.json').read_text())
    config['betas'] = [.0002]
    target = tmp_path/'legacy/beta-0.0002'
    shutil.copytree(ROOT/'legacy/beta-0.0002', target)
    arrays, meta = load(target)
    if field == 'beta':
        meta['config']['beta'] = .0008
    elif field == 'successor':
        meta['frames'] = meta['frames'][:1]
        meta['config']['growth'] = [.03]
        for key in ['P', 'initial', 'gradient', 'face_lambda']:
            arrays[key] = arrays[key][:1]
    else:
        arrays[field].flat[0] += 1
    (target/'history.json').write_text(json.dumps(meta))
    np.savez_compressed(target/'history.npz', **arrays)
    with pytest.raises(ValueError, match='incompatible legacy'):
        legacy_inputs(config, tmp_path/'legacy')
