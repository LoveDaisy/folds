from dataclasses import replace
import json
from pathlib import Path
import shutil
import numpy as np
import pytest
from folds.history import load
from .model import Config, cases, inputs
from .audit import independent_fields, audit_matrix
from .summarize import select


@pytest.mark.parametrize('name',list(cases()))
def test_independent_inputs(name):
    c=cases()[name]; mesh,f=inputs(c)
    area,d,fixed,reference,lam,_,_=independent_fields(c,mesh)
    assert np.allclose(f['face_area0'],area,atol=2e-17,rtol=2e-14)
    assert np.allclose(f['face_distance'],d,atol=3e-16,rtol=2e-14)
    assert np.array_equal(f['fixed_mask'],fixed)
    assert np.array_equal(f['growth_reference_fixed_mask'],reference)
    assert np.max(abs(f['face_lambda_schedule']-lam))<3e-14
    assert np.max(abs(f['target_area_schedule']/area.sum()-1-np.array(c.area_excess)))<1e-13
    assert np.all(f['noise_applied_z'][fixed]==0)


def test_crossed_interventions_do_not_shift_material_noise():
    fields={n:inputs(c)[1] for n,c in cases('primary').items()}
    for g in ['G05','G10']:
        a,b=fields['F05-'+g],fields['F10-'+g]
        common=~(a['fixed_mask']|b['fixed_mask'])
        assert np.array_equal(a['noise_full_z'],b['noise_full_z'])
        assert np.array_equal(a['noise_applied_z'][common],b['noise_applied_z'][common])
        assert np.array_equal(a['face_lambda_schedule'],b['face_lambda_schedule'])
        # The wider pin set actually removes some perturbations without shifting others.
        assert np.any(a['noise_applied_z']!=b['noise_applied_z'])
    for f in ['F05','F10']:
        a,b=fields[f+'-G05'],fields[f+'-G10']
        assert np.array_equal(a['noise_applied_z'],b['noise_applied_z'])
        assert np.array_equal(a['fixed_mask'],b['fixed_mask'])
        assert np.all(b['face_distance']>=a['face_distance']-1e-16)
        assert np.max(abs(a['face_lambda_schedule']-b['face_lambda_schedule']))>.01


def test_mirror_and_diagonal_keep_material_field():
    mesh,a=inputs(Config())
    _,b=inputs(replace(Config(),mirror=-1))
    md,d=inputs(replace(Config(),diagonal='backward'))
    assert np.array_equal(b['noise_full_z'],-a['noise_full_z'])
    assert np.array_equal(mesh.X,md.X)
    assert not np.array_equal(mesh.F,md.F)
    assert np.array_equal(a['noise_full_z'],d['noise_full_z'])


def test_selection_uses_valid_same_load_and_propagates_restart():
    original={'frames':[{'area_excess':.05,'display_valid':False}]}
    restart={'frames':[{'area_excess':.05,'display_valid':True},{'area_excess':.3,'display_valid':True}]}
    assert select(original,restart,.05)[0]=='restart'
    assert select(original,restart,.4)==(None,None,None)


@pytest.mark.parametrize('corruption,match',[
    ('mask','input fixed_mask'),('noise','actual loading path'),
    ('target','area ratio'),('stability','no stability inflation'),
    ('growth','actual growth'),('display','display claim')])
def test_audit_rejects_coordinated_corruption(tmp_path,corruption,match):
    root=tmp_path/'matrix'; root.mkdir()
    source=Path(__file__).parent/'data'/'v1'/'F05-G05'
    assert source.exists(), 'delivery archive required'
    dest=root/source.name; shutil.copytree(source,dest)
    a,m=load(dest); b=json.loads((dest/'trajectory.json').read_text())
    if corruption=='mask':
        with np.load(dest/'inputs.npz',allow_pickle=False) as f: fields=dict(f)
        fields['fixed_mask'][5]=~fields['fixed_mask'][5]
        np.savez_compressed(dest/'inputs.npz',**fields)
        b['fixed_mask']=fields['fixed_mask'].tolist()
    elif corruption=='noise': a['initial'][1,10,2]+=.001
    elif corruption=='target': m['frames'][1]['target_area_ratio']+=.001
    elif corruption=='stability':
        m['frames'][1]['stability']='stable'; m['frames'][1]['validity']['stability']='stable'
    elif corruption=='growth':
        a['face_lambda'][1,10]+=.001; b['face_lambda']=a['face_lambda'].tolist()
    else: m['frames'][1]['display_valid']=False
    np.savez_compressed(dest/'history.npz',**a)
    b['frames']=m['frames']
    (dest/'history.json').write_text(json.dumps(m))
    (dest/'trajectory.json').write_text(json.dumps(b))
    (root/'index.json').write_text(json.dumps({'schema':'folds.attachment.matrix/1','cases':[
        {'case':source.name,'config':m['config'],'frames':m['frames']}]}))
    with pytest.raises(ValueError,match=match): audit_matrix(root,geometry=False)


def test_restart_exact_failed_coordinates_and_once_only(tmp_path,monkeypatch):
    from . import run
    from folds.solver import SolverOptions
    monkeypatch.setattr(run,'OPTIONS',SolverOptions(ftol=0,gtol=1e-20,maxiter=1,maxfun=3,gradient_accept=1e-18))
    c=replace(Config(),n=12,m=4)
    first=tmp_path/'original'/'case'; second=tmp_path/'restart'/'case'
    run.run_case(c,first)
    a,m=load(first); assert not m['frames'][-1]['solver']['force_converged']
    run.run_case(c,second,source=first)
    b,n=load(second)
    assert np.array_equal(b['initial'][0],a['P'][-1])
    assert n['frames'][0]['load_index']==m['frames'][-1]['load_index']
    with pytest.raises(ValueError,match='only one bounded restart'):
        run.run_case(c,tmp_path/'third',source=second)


def test_missing_archive_cannot_be_silently_skipped():
    study=json.loads((Path(__file__).parent/'data'/'study.json').read_text())
    originals=[x for x in study['matrices'] if 'restart_of' not in x]
    assert {x['matrix'] for x in originals}=={'primary','controls','diagonal'}


def test_documented_relative_study_audit(monkeypatch):
    from .audit import audit
    repo=Path(__file__).resolve().parents[2]
    monkeypatch.chdir(repo)
    result=audit(Path('experiments/attachment/data'),geometry=False)
    assert result['comparison_checked']
    assert result['frames']>0
    assert not any(v['geometry_recomputed'] for v in result['matrices'].values())


def test_study_roster_cannot_drop_a_control_matrix(tmp_path):
    from .audit import audit
    from .rebuild import STUDY
    spec={**STUDY,'matrices':STUDY['matrices'][:1]}
    (tmp_path/'study.json').write_text(json.dumps(spec))
    with pytest.raises(ValueError,match='study roster'):
        audit(tmp_path,geometry=False)
