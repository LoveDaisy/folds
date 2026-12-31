"""Input, backend and corruption checks, not expected wrinkle counts."""
import json
import shutil
import numpy as np
import pytest
from folds.ruffle_patch_v2 import PatchSheet
from folds.ruffle_check_v1 import independent_energy
from folds.ruffle_native_v1 import build,NativePatchSheet
from .study import mesh_for,fields,target,simulate,write
from .audit import check


def test_open_disk_and_distance_field():
    mesh=mesh_for(n=16,m=6)
    edges=np.sort(np.concatenate([mesh.F[:,[0,1]],mesh.F[:,[1,2]],mesh.F[:,[2,0]]]),axis=1)
    u,count=np.unique(edges,axis=0,return_counts=True)
    assert len(mesh.X)-len(u)+len(mesh.F)==1
    assert np.all(np.isin(count,[1,2]))
    free=set(map(tuple,np.sort(np.column_stack((mesh.boundaries['free'][:-1],mesh.boundaries['free'][1:])),axis=1)))
    base=set(map(tuple,np.sort(np.column_stack((mesh.fixed[:-1],mesh.fixed[1:])),axis=1)))
    assert free|base==set(map(tuple,u[count==1]))
    assert free.isdisjoint(base)


def test_matched_area_counterfactual():
    mesh=mesh_for(n=20,m=8);opts={}
    for q in (0,.04,.06,.12):
        main,mi=target(mesh,q,opts);control,ci=target(mesh,q,opts,spread=True)
        assert mi['target_area']==pytest.approx(ci['target_area'],abs=1e-12)
        if q<=.06:assert np.array_equal(main,control)
        else:assert not np.allclose(main,control)


def test_existing_model_native_and_independent(tmp_path):
    mesh=mesh_for(n=12,m=5);P=mesh.flat();P[mesh.free,2]=np.random.default_rng(17).normal(0,.002,len(mesh.free))
    lam,_=target(mesh,.06,{});kap=3e-5*fields(mesh)[2];sheet=PatchSheet(mesh,kap)
    lib,_=build(tmp_path/'native');native=NativePatchSheet(sheet,lib)
    es,eb,g=sheet.evaluate(P,lam);ns,nb,ng=native.evaluate(P,lam)
    assert np.allclose([es,eb],[ns,nb],atol=1e-14)
    assert np.allclose(g,ng,atol=2e-11)
    assert np.allclose([es,eb],independent_energy(mesh,P,lam,kap),atol=1e-13)
    d=np.random.default_rng(18).normal(size=P.shape);d[mesh.fixed]=0;d/=np.linalg.norm(d);h=1e-6
    fd=(independent_energy(mesh,P+h*d,lam,kap).sum()-independent_energy(mesh,P-h*d,lam,kap).sum())/(2*h)
    assert fd==pytest.approx(np.sum(g*d),abs=1e-8)


@pytest.fixture
def archive(tmp_path):
    run=dict(id='test',mesh=dict(n=12,m=5),fields={},kappa=3e-5,seed=7,perturb_rms=.00125,loads=[0,.04],solver=dict(maxiter=1,maxfun=100,gtol=2e-8,gradient_accept=1e-7))
    dest=tmp_path/'test';simulate(run,dest)
    check(dest)
    return dest


@pytest.mark.parametrize('key',['P','initial','gradient','lam','X','F','fixed_positions','kappa'])
def test_corrupted_arrays_rejected(archive,key):
    with np.load(archive/'history.npz') as z:a={k:z[k] for k in z.files}
    a[key].flat[-1]+=1 if key=='F' else .0005
    np.savez_compressed(archive/'history.npz',**a)
    with pytest.raises((ValueError,IndexError)):check(archive)


@pytest.mark.parametrize('kind',['q','candidate','energy','sources','iterations','truncate'])
def test_corrupted_metadata_rejected(archive,kind):
    path=archive/('config.json' if kind=='sources' else 'history.json');m=json.loads(path.read_text())
    if kind=='sources':m['sources']={}
    elif kind=='q':m['frames'][-1]['q']+=.001
    elif kind=='candidate':m['frames'][-1]['candidate']=not m['frames'][-1]['candidate']
    elif kind=='energy':m['frames'][-1]['solver']['energy_bend']+=.001
    elif kind=='iterations':m['frames'][-1]['solver']['iterations']=999
    else:m['frames']=m['frames'][:-1]
    write(path,m)
    with pytest.raises(ValueError):check(archive)


def test_optimization_does_not_disable_checks(archive):
    import os,subprocess,sys
    m=json.loads((archive/'history.json').read_text());m['frames'][0]['q']=9;write(archive/'history.json',m)
    out=archive.parent/'audit.json';p=subprocess.run([sys.executable,'-O','-m','experiments.frond.audit',str(archive),'--out',str(out)],capture_output=True,text=True)
    assert p.returncode!=0 and not out.exists()


@pytest.mark.parametrize('field',['P','force','candidate','q','measurement','F'])
def test_export_corruption_rejected(archive,field):
    from .report import export
    from .seal import verify_display
    root=archive.parent;export(root);verify_display(root)
    p=root/'display.json';m=json.loads(p.read_text());r=m['runs'][0];f=r['frames'][0]
    if field=='P':f['P'][0][0]+=.001
    elif field=='force':f['force']+=.001
    elif field=='candidate':f['candidate']=not f['candidate']
    elif field=='q':f['q']+=.001
    elif field=='F':r['F'][0][0]=999
    else:f['measurement']['z_span']+=.001
    write(p,m)
    with pytest.raises(ValueError):verify_display(root)


def test_seal_refuses_initially_corrupt_gradient(archive):
    from .report import export
    import subprocess,sys
    root=archive.parent;export(root)
    with np.load(archive/'history.npz') as z:a={k:z[k] for k in z.files}
    a['gradient'][0,0,0]+=.01;np.savez_compressed(archive/'history.npz',**a)
    # Rebind the display hash: rejection must come from gradient replay,
    # not merely a stale checksum of an otherwise correct displayed mesh.
    from .study import sha
    from .seal import verify_display
    display=json.loads((root/'display.json').read_text())
    display['runs'][0]['archive_sha256']=sha(archive/'history.npz');write(root/'display.json',display)
    verify_display(root)
    p=subprocess.run([sys.executable,'-m','experiments.frond.seal',str(root),'--write'],capture_output=True,text=True)
    assert p.returncode!=0 and not (root/'manifest.json').exists()


def test_empty_display_cannot_be_sealed(tmp_path):
    from .seal import verify_display
    write(tmp_path/'display.json',dict(schema='frond.display/1',runs=[]))
    with pytest.raises(ValueError,match='no archives'):verify_display(tmp_path)


@pytest.mark.parametrize('kind',['candidate','coordinates'])
def test_direct_plot_refuses_corruption_before_drawing(archive,kind,tmp_path):
    from .plot import surfaces
    if kind=='candidate':
        p=archive/'history.json';m=json.loads(p.read_text());m['frames'][-1]['candidate']=True;write(p,m)
    else:
        with np.load(archive/'history.npz') as z:a={k:z[k] for k in z.files}
        a['P'][-1,-1,2]+=.1;np.savez_compressed(archive/'history.npz',**a)
    out=tmp_path/'invalid.png'
    with pytest.raises(ValueError):surfaces([(archive,1,'corrupt')],out)
    assert not out.exists()


@pytest.fixture(scope='module')
def converged_archive(tmp_path_factory):
    p=tmp_path_factory.mktemp('preflight')/'success'
    simulate(dict(id='success',mesh=dict(n=12,m=5),fields={},kappa=3e-5,seed=7,perturb_rms=.00125,loads=[0,.04]),p)
    check(p)
    return p


@pytest.mark.parametrize('kind',['planar_force','planar_nan','planar_length','planar_end','planar_options','planar_success','success_false','status','message'])
def test_both_solver_records_reject_corruption(converged_archive,tmp_path,kind):
    p=tmp_path/'copy';shutil.copytree(converged_archive,p)
    meta=json.loads((p/'history.json').read_text());stop=meta['frames'][1]['perturbation']['planar_solver']
    with np.load(p/'history.npz') as z:a={k:z[k] for k in z.files}
    if kind=='planar_force':stop['free_gradient_inf']=15
    elif kind=='planar_nan':a['planar_trace_1'][:]=np.nan
    elif kind=='planar_length':a['planar_trace_1']=a['planar_trace_1'][:-1]
    elif kind=='planar_end':a['planar_trace_1'][-1,2]+=.1
    elif kind=='planar_options':stop['options']['gtol']=.1
    elif kind=='planar_success':stop['success']=False
    elif kind=='success_false':meta['frames'][1]['solver']['success']=False
    elif kind=='status':meta['frames'][1]['solver']['status']=2
    else:meta['frames'][1]['solver']['message']='iteration limit'
    np.savez_compressed(p/'history.npz',**a);write(p/'history.json',meta)
    with pytest.raises(ValueError):check(p)


def test_original_unknown_frame_cannot_be_promoted(tmp_path):
    from pathlib import Path
    from .plot import surfaces
    p=tmp_path/'main';shutil.copytree(Path(__file__).parent/'data/v1/main',p)
    m=json.loads((p/'history.json').read_text());assert m['frames'][4]['geometry']['status']=='unknown'
    m['frames'][4]['candidate']=True;write(p/'history.json',m)
    with pytest.raises(ValueError,match='candidate'):surfaces([(p,4,'forged')],tmp_path/'bad.png')
    assert not (tmp_path/'bad.png').exists()


@pytest.mark.parametrize('entry',['report','seal'])
@pytest.mark.parametrize('kind',['planar_force','planar_nan','success_false'])
def test_consumers_refuse_bad_exit(converged_archive,tmp_path,entry,kind):
    from .report import export
    import subprocess,sys
    p=tmp_path/'success';shutil.copytree(converged_archive,p)
    if entry=='seal':export(tmp_path)
    m=json.loads((p/'history.json').read_text())
    if kind=='planar_force':m['frames'][1]['perturbation']['planar_solver']['free_gradient_inf']=15
    elif kind=='success_false':m['frames'][1]['solver']['success']=False
    else:
        with np.load(p/'history.npz') as z:a={k:z[k] for k in z.files}
        a['planar_trace_1'][:]=np.nan;np.savez_compressed(p/'history.npz',**a)
    write(p/'history.json',m)
    if entry=='report':
        with pytest.raises(ValueError):export(tmp_path)
        assert not (tmp_path/'display.json').exists()
    else:
        result=subprocess.run([sys.executable,'-m','experiments.frond.seal',str(tmp_path),'--write'],capture_output=True,text=True)
        assert result.returncode!=0 and not (tmp_path/'manifest.json').exists()


def test_plot_consumes_checked_snapshot_once(archive,monkeypatch,tmp_path):
    from . import plot,audit
    original=audit.check;seen=[]
    def checked(*args,**kwargs):
        result=original(*args,**kwargs);seen.append(result[1]);return result
    monkeypatch.setattr(audit,'check',checked)
    monkeypatch.setattr(plot,'load',lambda *a:pytest.fail('unchecked reread'))
    snapshots=plot.verified([archive,archive])
    assert len(seen)==1 and snapshots[archive] is seen[0]
    plot.surfaces([(archive,0,'valid')],tmp_path/'valid.png')
    assert (tmp_path/'valid.png').exists()


@pytest.fixture(scope='module')
def native_archive(tmp_path_factory):
    root=tmp_path_factory.mktemp('native-provenance');p=root/'native'
    simulate(dict(id='native',mesh=dict(n=12,m=5),fields={},kappa=3e-5,seed=7,perturb_rms=.00125,loads=[0,.04]),p,root/'library')
    check(p)
    return p


def damage_provenance(config,kind):
    if kind=='model_missing':config.pop('model')
    elif kind=='model_wrong':config['model']='wrong'
    elif kind=='both_missing':config.pop('model');config.pop('backend')
    elif kind=='backend_missing':config.pop('backend')
    elif kind=='backend_type':config['backend']='serial-c11-v1'
    elif kind=='backend_unknown':config['backend']['backend']='unknown'
    elif kind=='numpy_extra':config['backend']['backend']='numpy-reference'
    elif kind=='compiler_missing':config['backend'].pop('compiler')
    elif kind=='compiler_blank':config['backend']['compiler']=' '
    elif kind=='flags_missing':config['backend'].pop('flags')
    elif kind=='flags_wrong':config['backend']['flags'].append('-ffast-math')
    elif kind=='digest_missing':config['backend'].pop('source_sha256')
    elif kind=='digest_wrong':config['backend']['source_sha256']='0'*64
    elif kind=='digest_invalid':config['backend']['source_sha256']='not-a-hash'


@pytest.mark.parametrize('entry',['check','report','seal'])
@pytest.mark.parametrize('kind',['model_missing','model_wrong','both_missing','backend_missing','backend_type','backend_unknown','numpy_extra','compiler_missing','compiler_blank','flags_missing','flags_wrong','digest_missing','digest_wrong','digest_invalid'])
def test_provenance_required_before_first_seal(native_archive,tmp_path,entry,kind):
    from .report import export
    import subprocess,sys
    p=tmp_path/'native';shutil.copytree(native_archive,p)
    if entry=='seal':export(tmp_path)
    c=json.loads((p/'config.json').read_text());damage_provenance(c,kind);write(p/'config.json',c)
    if entry=='seal':
        from .study import sha
        from .seal import verify_display
        display=json.loads((tmp_path/'display.json').read_text())
        display['runs'][0]['config_sha256']=sha(p/'config.json');write(tmp_path/'display.json',display)
        verify_display(tmp_path)  # An updated display hash alone must not admit lost provenance.
    if entry=='check':
        with pytest.raises(ValueError):check(p)
    elif entry=='report':
        with pytest.raises(ValueError):export(tmp_path)
        assert not (tmp_path/'display.json').exists()
    else:
        result=subprocess.run([sys.executable,'-m','experiments.frond.seal',str(tmp_path),'--write'],capture_output=True,text=True)
        assert result.returncode!=0 and not (tmp_path/'manifest.json').exists()


def test_both_real_backends_export_and_first_seal(native_archive,converged_archive,tmp_path):
    from .report import export
    import subprocess,sys
    for source in (native_archive,converged_archive):shutil.copytree(source,tmp_path/source.name)
    export(tmp_path)
    result=subprocess.run([sys.executable,'-m','experiments.frond.seal',str(tmp_path),'--write'],capture_output=True,text=True)
    assert result.returncode==0,result.stderr


@pytest.mark.parametrize('kind',['false_descent','missing_preflight','zero_column','scaled_column','wrong_shape'])
def test_perturbation_branch_and_eigenbasis(converged_archive,tmp_path,kind):
    p=tmp_path/'copy';shutil.copytree(converged_archive,p)
    m=json.loads((p/'history.json').read_text())
    with np.load(p/'history.npz') as z:a={k:z[k] for k in z.files}
    if kind=='false_descent':m['frames'][0]['perturbation']['status']='energy_descent'
    elif kind=='missing_preflight':m['frames'][1]['perturbation']={'status':'continued'}
    elif kind=='zero_column':a['eigenvectors_1'][:,-1]=0
    elif kind=='scaled_column':a['eigenvectors_1'][:,-1]*=2
    else:a['eigenvectors_1']=a['eigenvectors_1'][:-1]
    write(p/'history.json',m);np.savez_compressed(p/'history.npz',**a)
    with pytest.raises(ValueError):check(p)
