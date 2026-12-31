"""Checks test the experiment contract, never a desired optimized shape sign."""
from dataclasses import replace
import json
import subprocess
import sys
import numpy as np
import pytest
from folds.history import load
from .model import Config, inputs, calibration, roster
from .run import run_case, write
from . import verify as audit
from .diagnose import probes


def test_anchor_and_nonuniversal_conversion():
    result = calibration()
    assert result['unit_patch_energy'] == pytest.approx(result['independent_quadratic_formula'], rel=1e-12)
    rows = probes()['probes']
    assert all(r['patch_bending'] == pytest.approx(r['quadratic_formula'], rel=1e-10, abs=1e-15) for r in rows)
    # This is a property of the operators on prescribed curves, not of preferred shape.
    ratios = [r['matching_kappa'] for r in rows]
    assert max(ratios)/min(ratios) > 1.1


def test_common_material_noise_and_independent_inputs():
    configs = roster()
    for suffix in ['alt', 'back']:
        fields = {n: inputs(configs[n+'-'+suffix]) for n in ['F05-G05', 'F05-G10', 'F10-G05', 'F10-G10']}
        for g in ['G05', 'G10']:
            a, b = [fields[f+'-'+g][1] for f in ['F05', 'F10']]
            for k in ['noise_full_z', 'face_distance', 'face_lambda_schedule', 'growth_reference_fixed_mask']:
                assert np.array_equal(a[k], b[k])
            common = ~a['fixed_mask'] & ~b['fixed_mask']
            assert np.array_equal(a['noise_applied_z'][common], b['noise_applied_z'][common])
        for f in ['F05', 'F10']:
            a, b = [fields[f+'-'+g][1] for g in ['G05', 'G10']]
            assert np.array_equal(a['noise_applied_z'], b['noise_applied_z'])
        c = configs['F05-G10-'+suffix]
        mesh, fields = inputs(c); fine, ff = inputs(replace(c, n=80, m=16))
        for i, x in enumerate(mesh.X):
            j = np.flatnonzero(np.linalg.norm(fine.X-x, axis=1) < 1e-13)
            assert len(j) == 1 and ff['noise_full_z'][j[0]] == fields['noise_full_z'][i]
        area, d, _, _, lam, *_ = audit.independent_fields(c, mesh)
        assert np.allclose(d, fields['face_distance'], atol=3e-16, rtol=2e-14)
        assert np.allclose(lam, fields['face_lambda_schedule'], atol=3e-14, rtol=1e-14)
        assert np.allclose(lam**2@area/area.sum(), 1+np.array(c.area_excess), atol=1e-13)
    a, fa = inputs(configs['F05-G10-alt']); b, fb = inputs(configs['F05-G10-back'])
    assert np.array_equal(a.X, b.X) and np.array_equal(fa['noise_applied_z'], fb['noise_applied_z'])
    assert not np.array_equal(a.F, b.F)


@pytest.fixture
def tiny(tmp_path, monkeypatch):
    c = Config(n=8, m=4, growth_attachment=.5, area_excess=(0., .01), kappa=calibration()['kappa'])
    spec = dict(name='tiny', config=json.loads(json.dumps(c.dictionary())), algorithm='coordinate-block-gn-lbfgs-v3')
    monkeypatch.setattr(audit, 'roster', lambda: {'tiny': c})
    run_case('tiny', c, tmp_path, algorithm=spec['algorithm'])
    return tmp_path, spec


def test_real_solve_and_independent_replay(tiny):
    root, spec = tiny
    report = audit.verify_run(root, spec)
    assert report['frames'] > 0 and report['geometry_recomputed']
    a, m = load(root/'tiny'); c = Config(**spec['config']); mesh, _ = inputs(c)
    for P, r in zip(a['P'], m['frames']):
        independent, aligned = audit.independent_readout(c, mesh, P)
        for key, value in independent.items():
            audit.equal(r['ear_observation'][key], value, key, atol=1e-7)
        assert np.allclose(np.linalg.norm(P[:, None]-P, axis=2),
                           np.linalg.norm(aligned[:, None]-aligned, axis=2), atol=1e-12)
        # The display restriction adds conditions and never promotes a failed solve.
        policy = audit.shallow_policy(mesh, P, r)
        assert not policy['shallow_candidate'] or r['display_valid']


@pytest.mark.parametrize('field', ['P', 'initial', 'gradient', 'face_lambda'])
def test_coordinate_target_gradient_corruption_is_rejected(tiny, field):
    root, spec = tiny; path = root/'tiny'/'history.npz'
    with np.load(path, allow_pickle=False) as z:
        a = {k:z[k] for k in z.files}
    a[field].flat[-1] += .01
    np.savez_compressed(path, **a)
    with pytest.raises(ValueError):
        audit.verify_run(root, spec)


@pytest.mark.parametrize('field', ['force', 'metric', 'source', 'algorithm', 'noise'])
def test_readout_provenance_and_noise_corruption_is_rejected(tiny, field):
    root, spec = tiny; path = root/'tiny'/'history.json'
    m = json.loads(path.read_text())
    if field == 'force':
        m['frames'][-1]['solver']['free_gradient_inf'] += .001
    elif field == 'metric':
        m['frames'][-1]['ear_observation']['cup_depth'] += .001
    elif field == 'source':
        m['extra']['source'] = {'mode': 'cross'}
    elif field == 'algorithm':
        m['extra']['algorithm'] = 'scipy-lbfgsb'
    else:
        p = root/'tiny'/'inputs.npz'
        with np.load(p, allow_pickle=False) as z:
            a = {k:z[k] for k in z.files}
        a['noise_applied_z'][-2] += .001
        np.savez_compressed(p, **a)
    write(path, m)
    with pytest.raises(ValueError):
        audit.verify_run(root, spec)


def test_optimized_python_does_not_remove_checks():
    result = subprocess.run([sys.executable, '-O', '-c',
                             'from experiments.attachment_v2.verify import require; require(False,"sentinel")'],
                            capture_output=True, text=True)
    assert result.returncode != 0 and 'sentinel' in result.stderr


def test_seal_rejects_changed_bytes_and_unlisted_files(tmp_path, monkeypatch):
    from . import seal
    root = tmp_path/'delivery'; root.mkdir()
    (root/'data.txt').write_text('raw evidence\n')
    (tmp_path/'uv.lock').write_text('lock')
    (tmp_path/'pyproject.toml').write_text('config')
    monkeypatch.setattr(seal, 'ROOT', root); monkeypatch.setattr(seal, 'REPO', tmp_path)
    write(root/'manifest.json', dict(schema='folds.attachment-v2.manifest/1', sha256=seal.inventory()))
    monkeypatch.setattr(seal, 'HISTORICAL_SHA256', seal.digest(root/'manifest.json'))
    monkeypatch.setattr(seal, 'semantic_products', lambda: None)
    assert seal.seal(create=True)['checked']
    assert seal.seal()['checked']
    (root/'data.txt').write_text('changed evidence\n')
    with pytest.raises(ValueError, match='hash'):
        seal.seal()
    (root/'data.txt').write_text('raw evidence\n')
    (root/'extra.txt').write_text('unexpected')
    with pytest.raises(ValueError, match='inventory'):
        seal.seal()


def test_cross_initialization_replays_source_and_rejects_source_changes(tmp_path):
    import shutil
    from pathlib import Path
    root = Path(__file__).parent/'cross-data'
    spec = json.loads((root/'study.json').read_text())['runs'][0]
    shutil.copytree(root/spec['name'], tmp_path/spec['name'])
    audit.verify_run(tmp_path, spec, geometry=False)
    path = tmp_path/spec['name']/'history.json'
    m = json.loads(path.read_text()); m['extra']['source']['sha256']['history.json'] = 'bad'
    spec['source'] = m['extra']['source']; write(path, m)
    with pytest.raises(ValueError, match='source hashes'):
        audit.verify_run(tmp_path, spec, geometry=False)


def test_case_label_cannot_be_rebound_to_another_registered_input(tiny, monkeypatch):
    import shutil
    root, spec = tiny
    c = Config(**spec['config'])
    monkeypatch.setattr(audit, 'roster', lambda: {'tiny': c, 'other': replace(c, seed=43)})
    shutil.copytree(root/'tiny', root/'other')
    wrong = {**spec, 'name': 'other'}
    with pytest.raises(ValueError, match='registered configuration'):
        audit.verify_run(root, wrong)


@pytest.mark.parametrize('field,value', [('status',2), ('success',False), ('message','evaluation limit'), ('iterations',24000), ('evaluations',0)])
def test_metric_exit_single_field_corruption(tiny, field, value):
    root, spec = tiny; path = root/'tiny'/'history.json'
    m = json.loads(path.read_text()); m['frames'][-1]['solver'][field] = value; write(path,m)
    with pytest.raises(ValueError):
        audit.verify_run(root,spec,geometry=False)


def test_scipy_exit_and_force_acceptance_are_independent():
    from pathlib import Path
    from .exit_contract import check_exit
    m = json.loads((Path(__file__).parent/'data/F05-G05-alt/history.json').read_text())
    s = m['frames'][-1]['solver']; check_exit(s,'scipy-lbfgsb',s['free_gradient_inf'])
    for field,value in [('success',True), ('status',0), ('message','CONVERGENCE: NORM OF PROJECTED GRADIENT <= PGTOL'), ('iterations',23999), ('evaluations',0)]:
        with pytest.raises(ValueError):
            check_exit({**s,field:value},'scipy-lbfgsb',s['free_gradient_inf'])
    for p in (Path(__file__).parent/'metric-data').glob('*/history.json'):
        for r in json.loads(p.read_text())['frames']:
            if r['solver']['status']==2:
                assert r['solver']['force_converged']
                check_exit(r['solver'],'coordinate-block-gn-lbfgs-v3',r['solver']['free_gradient_inf'])


@pytest.mark.parametrize('kind', ['old', 'new'])
def test_swapped_cross_source_labels_are_rejected(tmp_path,kind):
    import shutil
    from pathlib import Path
    root = Path(__file__).parent/'cross-data'
    plan=json.loads((root/'study.json').read_text())
    for diag,other in [('alt','back'),('back','alt')]:
        old='F05-G10-alt-cross-'+kind+'-'+diag
        spec=next(x for x in plan['runs'] if x['name']==old).copy()
        spec['name']='F05-G10-alt-cross-'+kind+'-'+other
        shutil.copytree(root/old,tmp_path/spec['name'])
        with pytest.raises(ValueError,match='cross source'):
            audit.verify_run(tmp_path,spec,geometry=False)


def test_empty_selection_does_not_create_output_or_dispatch(tmp_path,monkeypatch):
    from . import run
    monkeypatch.setattr(run,'ProcessPoolExecutor',lambda **kw: pytest.fail('unexpected dispatch'))
    with pytest.raises(ValueError,match='nonempty'):
        run.run(tmp_path/'empty',[])
    assert not (tmp_path/'empty').exists()


def test_scipy_archived_success_flip_rejected_by_full_reader(tmp_path):
    import shutil
    from pathlib import Path
    root=Path(__file__).parent/'data'
    spec=next(x for x in json.loads((root/'study.json').read_text())['runs'] if x['name']=='F05-G05-alt')
    shutil.copytree(root/spec['name'],tmp_path/spec['name'])
    path=tmp_path/spec['name']/'history.json';m=json.loads(path.read_text())
    m['frames'][-1]['solver']['success']=True;write(path,m)
    with pytest.raises(ValueError,match='solver exit'):
        audit.verify_run(tmp_path,spec,geometry=False)


@pytest.mark.parametrize('directory,frame,field,value', [
    ('data', -1, 'message', 'ABNORMAL: '),
    ('data', -1, 'message', 'WARNING: ROUNDING ERRORS PREVENT PROGRESS'),
    ('data', 0, 'message', 'CONVERGENCE: RELATIVE REDUCTION OF F <= FACTR*EPSMCH'),
    ('data', 0, 'evaluations', 99999999),
    ('metric-data', 0, 'evaluations', 99999999),
])
def test_actual_exit_control_flow_single_field_corruption(tmp_path,directory,frame,field,value):
    import shutil
    from pathlib import Path
    root=Path(__file__).parent/directory
    spec=next(x for x in json.loads((root/'study.json').read_text())['runs'] if x['name']=='F05-G05-alt')
    shutil.copytree(root/spec['name'],tmp_path/spec['name'])
    path=tmp_path/spec['name']/'history.json';m=json.loads(path.read_text())
    m['frames'][frame]['solver'][field]=value;write(path,m)
    with pytest.raises(ValueError,match='solver exit'):
        audit.verify_run(tmp_path,spec,geometry=True)


def test_exit_budget_priority_without_claiming_trial_replay():
    from copy import deepcopy
    from pathlib import Path
    from .exit_contract import check_exit
    m=json.loads((Path(__file__).parent/'data/F05-G05-alt/history.json').read_text())
    s=deepcopy(m['frames'][-1]['solver']);force=s['free_gradient_inf']
    # An abnormal trial can exceed maxfun before the next accepted step.
    # Enough accepted iterations to make this evaluation total reachable under
    # the bounded searches; five iterations cannot consume 32001 evaluations.
    s.update(iterations=500,evaluations=s['options']['maxfun']+1,message='ABNORMAL: ')
    check_exit(s,'scipy-lbfgsb',force)
    with pytest.raises(ValueError):
        check_exit({**s,'evaluations':s['options']['maxfun']},'scipy-lbfgsb',force)
    # The iteration boundary overrides even a simultaneously exceeded maxfun.
    with pytest.raises(ValueError):
        check_exit({**s,'iterations':s['options']['maxiter']},'scipy-lbfgsb',force)
    check_exit({**s,'iterations':s['options']['maxiter'], 'message':'STOP: TOTAL NO. OF ITERATIONS REACHED LIMIT'},'scipy-lbfgsb',force)
