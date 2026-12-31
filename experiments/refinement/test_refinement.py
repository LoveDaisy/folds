"""Negative tests exercise real upstream credentials and exact-q selection."""
import copy
import json
import shutil
import numpy as np
import pytest
from experiments.overfold.study import default_run, simulate, write, sha
from experiments.overfold.audit import replay, independent, check
from experiments.overfold.report import surfaces
from .compare import edge_scales, verified, matched, validate_pair, material_region, _material_detail


@pytest.fixture(scope='module')
def archive(tmp_path_factory):
    work = tmp_path_factory.mktemp('refinement')
    r = default_run()
    r['mesh'].update(n=8, m=4)
    r['loads'] = [0., .04]
    r['solver']['maxiter'] = 1
    simulate(r, work/'narrow', work/'native')
    replay(work/'narrow', work/'proof')
    independent(work/'narrow')
    return work/'narrow'


def test_real_failed_endpoint_has_no_substitute(archive, tmp_path):
    ar = verified(archive)
    assert ar[1][1]['frames'][0]['candidate']
    assert not ar[1][1]['frames'][1]['candidate']
    with pytest.raises(ValueError, match='no display substitute'):
        matched({archive: ar}, [archive], .04)
    with pytest.raises(ValueError, match='exact q'):
        matched({archive: ar}, [archive], .039)
    with pytest.raises(ValueError, match='unconverged surface'):
        surfaces([(archive, 1, 'failed')], tmp_path/'failed.png')
    assert not (tmp_path/'failed.png').exists()


@pytest.mark.parametrize('name', ['replay.json', 'audit.json', 'binding.json'])
def test_missing_credential_refused(archive, tmp_path, name):
    p = tmp_path/'missing'
    shutil.copytree(archive, p)
    (p/name).unlink()
    with pytest.raises(FileNotFoundError):
        verified(p)


def test_rebound_wrong_mesh_rejected_before_replay(archive, tmp_path):
    p = tmp_path/'wrong'
    shutil.copytree(archive, p)
    c = json.loads((p/'config.json').read_text())
    c['run']['mesh']['n'] = 10
    write(p/'config.json', c)
    b = json.loads((p/'binding.json').read_text())
    b['config'] = sha(p/'config.json')
    write(p/'binding.json', b)
    with pytest.raises(ValueError, match='origin must be actual flat sheet'):
        check(p, require_replay=False)


def test_stale_independent_report_refused(archive, tmp_path):
    p = tmp_path/'wrong'
    shutil.copytree(archive, p)
    r = json.loads((p/'audit.json').read_text())
    r['frames'][0]['gaps']['minimum_lower_bound'] = 0
    write(p/'audit.json', r)
    with pytest.raises(ValueError, match='stale independent audit'):
        verified(p)


def test_material_crop_is_actual_faces_and_rejects_failed_endpoint(archive, tmp_path):
    ar = verified(archive)
    region = material_region(ar, 0, np.array([0., 0.]), radius=2.)
    assert region['faces'] == list(range(len(ar[1][0]['F'])))
    assert region['down_reference_fraction'] == 0
    assert region['adjacent_angle_p95_max_deg'] == [0., 0.]
    with pytest.raises(ValueError, match='failed material detail'):
        _material_detail([(archive, 1, 'bad')], {archive:ar}, [0.,0.], tmp_path/'bad.png')
    assert not (tmp_path/'bad.png').exists()


def test_pairing_cannot_hide_input_or_resolution_change(archive):
    old = verified(archive)
    new = copy.deepcopy(old)
    new[1][2]['run']['mesh'].update(n=12, m=6)
    validate_pair(old, new)
    new[1][2]['run']['seed'] = 8
    with pytest.raises(ValueError, match='input mismatch'):
        validate_pair(old, new)
    with pytest.raises(ValueError, match='not a refined mesh'):
        validate_pair(old, old)


def test_edge_metric_uses_material_length_and_all_three_coordinates():
    # Same straight reference edge on two meshes; an affine 3D map has zero
    # chord offset regardless of the segmentation or global rigid rotation.
    for count in [17, 65]:
        x = np.linspace(0, 1, count)
        a = dict(X=np.c_[x, x*0], boundary_rim=np.arange(count))
        p = np.c_[x, 2*x, -3*x]
        r = edge_scales(a, p)
        assert r['material_rim_length'] == 1
        assert all(s['chord_offset_rms'] < 1e-15 for s in r['scales'])
    # A kink solely in y remains visible even with z==0.
    p = np.c_[x, abs(x-.5), x*0]
    assert edge_scales(a, p)['scales'][1]['chord_offset_rms'] > .01


@pytest.fixture(scope='module')
def spectral_archive(tmp_path_factory):
    work = tmp_path_factory.mktemp('spectral-refinement')
    r = default_run()
    r['mesh'].update(n=16, m=8)
    r['loads'] = [0., .04]
    simulate(r, work/'case', work/'native')
    replay(work/'case', work/'proof')
    independent(work/'case')
    return work/'case'


def test_complete_independent_report_is_recomputed_read_only(spectral_archive):
    before = {p.name:sha(p) for p in spectral_archive.iterdir()}
    ar = verified(spectral_archive)
    assert ar[0]['independent_audit_sha256'] == before['audit.json']
    assert before == {p.name:sha(p) for p in spectral_archive.iterdir()}
    assert matched({spectral_archive:ar}, [spectral_archive], .04)[0][1] == 1


@pytest.mark.parametrize('mutation', ['missing_force', 'wrong_force', 'wrong_energy',
                                      'missing_spectrum', 'wrong_spectrum', 'wrong_static'])
def test_incomplete_or_wrong_independent_results_cannot_replot(spectral_archive, tmp_path, monkeypatch, mutation):
    from . import compare
    p = tmp_path/'references'/'narrow'
    shutil.copytree(spectral_archive, p)
    r = json.loads((p/'audit.json').read_text())
    if mutation == 'missing_force':
        r['independent_energy_force'][-1] = {'frame':1}
    elif mutation == 'wrong_force':
        r['independent_energy_force'][-1]['force_directional'] = 100.
    elif mutation == 'wrong_energy':
        r['independent_energy_force'][-1]['dense_energy'] = [100., 100.]
    elif mutation == 'missing_spectrum':
        r['independent_planar_spectrum'][0] = {'frame':1}
    elif mutation == 'wrong_spectrum':
        r['independent_planar_spectrum'][0]['lowest_values'] = [100.]
    else:
        r['independent_static'][-1]['certificate']['status'] = 'unknown'
    write(p/'audit.json', r)
    before = sha(p/'audit.json')
    # Put the invalid archive at the first input gate: rejection must happen
    # before pairing, any renderer, or even creation of the output directory.
    monkeypatch.setattr(compare, 'OLD', p.parent)
    def no_render(*args, **kwargs):
        raise AssertionError('unverified report reached a renderer')
    monkeypatch.setattr(compare, '_raw_surfaces', no_render)
    monkeypatch.setattr(compare, '_material_detail', no_render)
    with pytest.raises(ValueError, match='independent report mismatch'):
        compare.generate(tmp_path/'other', tmp_path/'figures')
    assert not (tmp_path/'figures').exists()
    assert sha(p/'audit.json') == before  # The invalid source is never repaired.


@pytest.mark.parametrize('renderer', ['_surfaces', '_material_detail'])
def test_report_swap_after_verification_cannot_render(spectral_archive, tmp_path, renderer):
    from . import compare
    p = tmp_path/'case'
    shutil.copytree(spectral_archive, p)
    ar = verified(p)
    r = json.loads((p/'audit.json').read_text())
    r['independent_energy_force'][-1] = {'frame':1}
    write(p/'audit.json', r)
    sels = matched({p:ar}, [p], .04)
    with pytest.raises(ValueError, match='audit changed after verification'):
        if renderer == '_surfaces':
            compare._surfaces(sels, tmp_path/'bad.png', archives={p:ar})
        else:
            compare._material_detail(sels, {p:ar}, [0.,0.], tmp_path/'bad.png')
    assert not (tmp_path/'bad.png').exists()


def test_report_swap_during_independent_check_cannot_bind_new_digest(spectral_archive, tmp_path, monkeypatch):
    from . import compare
    p = tmp_path/'case'
    shutil.copytree(spectral_archive, p)
    original = compare.independent
    def swap(copy):
        result = original(copy)
        r = json.loads((p/'audit.json').read_text())
        r['independent_energy_force'][-1] = {'frame':1}
        write(p/'audit.json', r)
        return result
    monkeypatch.setattr(compare, 'independent', swap)
    with pytest.raises(ValueError, match='audit changed during read'):
        compare.verified(p)
