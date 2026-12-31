"""Cross-platform archive identity, roundoff readouts, and real tampering."""
import json
from pathlib import Path
import shutil
import numpy as np
import pytest
from . import inputs
from .audit import check
from .plot import load
from .seal import verify_display
from .study import write

V1 = Path(__file__).parent / 'data/v1'


def test_authenticated_material_and_strict_rebuild(monkeypatch):
    path = V1 / 'main'
    arrays, _ = load(path)
    config = (path / 'config.json').read_bytes()
    original = inputs.mesh_for

    def other_libm(**options):
        mesh = original(**options)
        mesh.X[-1, 0] = np.nextafter(mesh.X[-1, 0], np.inf)
        return mesh

    monkeypatch.setattr(inputs, 'mesh_for', other_libm)
    mesh, kap, historical = inputs.verified_inputs(config, arrays)
    assert historical and mesh.X.tobytes() == arrays['X'].tobytes()
    assert kap.tobytes() == arrays['kappa'].tobytes()
    with pytest.raises(ValueError, match='input X'):
        inputs.verified_inputs(config, arrays, strict_rebuild=True)
    # Same JSON values / historical id are not permission: config bytes matter.
    with pytest.raises(ValueError, match='input X'):
        inputs.verified_inputs(config + b'\n', arrays)


@pytest.mark.parametrize('key', ['X', 'kappa', 'lam', 'F', 'material_angles'])
def test_real_raw_input_tampering_rejected(tmp_path, key):
    path = tmp_path / 'main'
    shutil.copytree(V1 / 'main', path)
    arrays, _ = load(path)
    if arrays[key].dtype.kind == 'f':
        arrays[key].flat[-1] = np.nextafter(arrays[key].flat[-1], np.inf)
    else:
        arrays[key].flat[-1] += 1
    np.savez_compressed(path / 'history.npz', **arrays)
    with pytest.raises(ValueError, match='input ' + key):
        check(path)


@pytest.mark.parametrize('kind', ['roundoff', 'derived', 'peak', 'copy'])
def test_real_display_readout_boundary(tmp_path, kind):
    root = tmp_path / 'v1'
    shutil.copytree(V1, root)
    assert verify_display(root)
    p = root / 'display.json'
    display = json.loads(p.read_text())
    frame = next(r for r in display['runs'] if r['id'] == 'main')['frames'][3]
    if kind == 'copy':
        frame['P'][-1][0] = np.nextafter(frame['P'][-1][0], np.inf).item()
    elif kind == 'peak':
        frame['measurement']['residual_peak_ids'][0] += 1
    else:
        frame['measurement']['rim_segment_max'] += 8e-16 if kind == 'roundoff' else 1e-10
    write(p, display)
    if kind == 'roundoff':
        assert verify_display(root)
    else:
        with pytest.raises(ValueError, match='display P' if kind == 'copy' else 'display measurement'):
            verify_display(root)


def test_original_unknown_surface_is_withheld(tmp_path, monkeypatch):
    from .plot import surfaces
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    monkeypatch.setattr(Poly3DCollection, '__init__', lambda *a, **k: pytest.fail('unknown surface leaked'))
    out = tmp_path / 'unknown.png'
    surfaces([(V1 / 'main', 4, 'main')], out)
    selection = json.loads(out.with_suffix('.json').read_text())['selections'][0]
    assert selection['candidate'] is False and selection['surface_withheld'] is True


@pytest.mark.parametrize('entry', ['display', 'seal'])
@pytest.mark.parametrize('kind', ['F', 'frame', 'candidate', 'measurement', 'P'])
def test_json_boolean_replacements_rejected(tmp_path, converged_archive, entry, kind):
    from .report import export
    import subprocess, sys
    if entry == 'display':
        shutil.copytree(V1 / 'main', tmp_path / 'main')
        display = json.loads((V1 / 'display.json').read_text())
        display['runs'] = [r for r in display['runs'] if r['id'] == 'main']
        write(tmp_path / 'display.json', display)
    else:
        shutil.copytree(converged_archive, tmp_path / 'success')
        export(tmp_path)
    assert verify_display(tmp_path)
    p = tmp_path / 'display.json'
    display = json.loads(p.read_text()); run = display['runs'][0]; frame = run['frames'][0]
    if kind == 'F':run['F'][0][0] = False
    elif kind == 'frame':frame['frame'] = False
    elif kind == 'candidate':frame['candidate'] = 1
    elif kind == 'P':frame['P'][0][2] = False
    else:frame['measurement']['z_span'] = False
    write(p, display)
    with pytest.raises(ValueError, match='types'):verify_display(tmp_path)
    if entry == 'seal':
        result = subprocess.run([sys.executable, '-m', 'experiments.frond.seal', str(tmp_path), '--write'], capture_output=True, text=True)
        assert result.returncode != 0 and 'types' in result.stderr
        assert not (tmp_path / 'manifest.json').exists()


from .test_frond import converged_archive


@pytest.mark.parametrize('entry', ['audit', 'seal'])
@pytest.mark.parametrize('replacement', [1e-13, False])
def test_cluster_indices_require_exact_integers(tmp_path, converged_archive, entry, replacement):
    from .report import export
    import subprocess, sys
    p = tmp_path / 'success'; shutil.copytree(converged_archive, p)
    if entry == 'seal':export(tmp_path)
    m = json.loads((p / 'history.json').read_text())
    m['frames'][1]['perturbation']['cluster_indices'][0] = replacement
    write(p / 'history.json', m)
    with pytest.raises(ValueError, match='perturb cluster_indices'):check(p)
    if entry == 'seal':
        result = subprocess.run([sys.executable, '-m', 'experiments.frond.seal', str(tmp_path), '--write'], capture_output=True, text=True)
        assert result.returncode != 0 and 'perturb cluster_indices' in result.stderr
        assert not (tmp_path / 'manifest.json').exists()


from .test_frond import archive


@pytest.mark.parametrize('entry', ['audit', 'report', 'display', 'seal'])
@pytest.mark.parametrize('kind', ['force', 'g_edge', 'certificate_count'])
def test_history_type_forgery_cannot_be_exported_or_sealed(archive, entry, kind):
    from .report import export
    import subprocess, sys
    root = archive.parent
    if entry in ('display', 'seal'):export(root)
    p = archive / 'history.json'; meta = json.loads(p.read_text()); frame = meta['frames'][0]
    if kind == 'force':frame['solver']['free_gradient_inf'] = False
    elif kind == 'g_edge':frame['g_edge'] = False
    else:frame['geometry']['non_edge_pairs_checked'] = float(frame['geometry']['non_edge_pairs_checked'])
    write(p, meta)
    if entry == 'audit':
        with pytest.raises(ValueError, match='types'):check(archive)
    elif entry == 'report':
        with pytest.raises(ValueError, match='types'):export(root)
        assert not (root / 'display.json').exists()
    else:
        # Also align the copied value: shared bad history/display must not serve
        # as each other's type authority, even before a manifest exists.
        p = root / 'display.json'; display = json.loads(p.read_text()); f = display['runs'][0]['frames'][0]
        if kind == 'force':f['force'] = False
        elif kind == 'certificate_count':f['geometry'] = frame['geometry']
        write(p, display)
        with pytest.raises(ValueError, match='types'):verify_display(root)
        if entry == 'seal':
            result = subprocess.run([sys.executable, '-m', 'experiments.frond.seal', str(root), '--write'], capture_output=True, text=True)
            assert result.returncode != 0 and 'types' in result.stderr
            assert not (root / 'manifest.json').exists()
