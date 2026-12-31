"""Numerical cross-checks and deliberate corruption, without golden morphology."""
import json
import numpy as np
import pytest
from scipy.linalg import eigvalsh
from experiments.ruffle.study import inputs,make_mesh,write_json
from folds.ruffle_patch_v2 import PatchSheet
from .run import specification
from .planar import angular_minimum
from .audit import reconstruct,check
from .report import build,circle


def test_area_inputs_independent():
    mesh=make_mesh(dict(n=24,m=6,r0=.4,diagonal='alternating',grading=1.5))
    for q in [0,.01,.06,.08,.10,.12]:
        for arm,bq in [('edge',.06),('broad',.12)]:
            lam,loading=inputs(mesh,q,broad_q=bq)
            other,gb,ge,area=reconstruct(mesh,q,arm,.06)
            np.testing.assert_allclose(lam,other,atol=3e-14)
            np.testing.assert_allclose([gb,ge,area],[loading['g_broad'],loading['g_edge'],loading['target_area']],atol=2e-13)


def test_all_sector_spectrum_and_perturbed_bound():
    mesh=make_mesh(dict(n=16,m=3,r0=.4,diagonal='alternating',grading=1.5))
    sheet=PatchSheet(mesh,3e-5);lam,_=inputs(mesh,.01,broad_q=.06)
    H=sheet.height_hessian(mesh.flat(),lam)
    result,v,spectra=angular_minimum(H,16,3)
    exact=eigvalsh(H.toarray())
    np.testing.assert_allclose(np.sort(spectra.ravel()),exact,atol=1e-12)
    np.testing.assert_allclose(v@(H@v),exact[0],atol=1e-12)
    # Broken rotational symmetry must widen the bound, never silently certify.
    H=H.tolil();H[0,0]-=.001;H=H.tocsr()
    result,v,_=angular_minimum(H,16,3);minimum=eigvalsh(H.toarray())[0]
    lo,hi=result['minimum_interval'];assert lo<=minimum<=hi
    assert result['remainder_inf_bound']>1e-6


def test_local_peaks_are_not_spectral_peak():
    t=2*np.pi*np.arange(192)/192
    obs=circle(.1*np.cos(4*t)+.02*np.cos(16*t))
    assert obs['dominant_k']==4
    assert obs['local_maxima']['0.005']['count']>4
    assert obs['local_maxima']['0.05']['count']==4


@pytest.fixture(scope='module')
def tiny(tmp_path_factory):
    root=tmp_path_factory.mktemp('fork')/'data';spec=specification()
    spec['common']['mesh'].update(n=12,m=3)
    spec['common']['loads']=[0,.04,.06];spec['branch_loads']=[.08,.12]
    import subprocess,sys
    spec_path=root.parent/'input.json';write_json(spec_path,spec)
    subprocess.run([sys.executable,'-m','experiments.fork.replay','--spec',str(spec_path),'--out',str(root)],check=True,capture_output=True,text=True)
    build(root);check(root,deep=False)
    return root


def test_real_small_replay(tiny):
    assert json.loads((tiny/'index.json').read_text())['pairs'][-1]['q']==.12


@pytest.mark.parametrize('corruption',['initial','gradient','area','candidate'])
def test_changed_data_rejected(tiny,tmp_path,corruption,monkeypatch):
    import shutil
    root=tmp_path/'changed';shutil.copytree(tiny,root)
    path=root/'runs/broad/history.npz'
    if corruption in ('initial','gradient'):
        with np.load(path) as f:a={k:f[k] for k in f.files}
        a[corruption][-1,20,2]+=.01
        np.savez_compressed(path,**a)
        # Regenerate the export and its hashes, so the audit must catch the
        # broken physical/continuation relation, not merely an old checksum.
        build(root)
    elif corruption=='area':
        path=root/'runs/broad/history.json';meta=json.loads(path.read_text());meta['frames'][-1]['target_area']+=.01;write_json(path,meta)
        # Build correctly refuses mismatched paired area before audit.
        with pytest.raises(ValueError,match='unequal target areas'):build(root)
        return
    else:
        path=root/'index.json';data=json.loads(path.read_text());data['runs']['edge']['frames'][-1]['candidate']=not data['runs']['edge']['frames'][-1]['candidate'];write_json(path,data)
    with pytest.raises((ValueError,AssertionError)):check(root,deep=False)
    # Preserve the original physical regression after adding the independent
    # production gate: an early checksum rejection alone cannot prove it.
    from . import audit
    monkeypatch.setattr(audit,'verify_production',lambda *args:None)
    with pytest.raises((ValueError,AssertionError)):check(root,deep=False)
    if corruption=='initial':
        import subprocess,sys
        result=subprocess.run([sys.executable,'-O','-m','experiments.fork.audit',str(root),'--quick','--out',str(tmp_path/'receipt.json')],capture_output=True,text=True)
        assert result.returncode!=0
        assert not (tmp_path/'receipt.json').exists()

@pytest.mark.parametrize('field,value',[('backend',{'backend':'serial-c11-v1'}),('planar_constraint',True),('evaluations',-5),('solver_version','fake'),('status',2)])
def test_solver_contract_tamper(tiny,tmp_path,field,value,monkeypatch):
    import shutil
    root=tmp_path/'solver';shutil.copytree(tiny,root)
    path=root/'runs/broad/history.json';meta=json.loads(path.read_text())
    if field=='backend':meta['config'][field]=value
    else:meta['frames'][-1]['solver'][field]=value
    write_json(path,meta);build(root)
    with pytest.raises(ValueError,match='production raw'):check(root,deep=True)
    from . import audit
    monkeypatch.setattr(audit,'verify_production',lambda *args:None)
    with pytest.raises((ValueError,AssertionError)):check(root,deep=True)


def test_converged_exit_cannot_claim_line_search_failure(tiny,tmp_path,monkeypatch):
    import shutil
    root=tmp_path/'exit';shutil.copytree(tiny,root)
    path=root/'runs/broad/history.json';meta=json.loads(path.read_text())
    stop=meta['frames'][-1]['solver']
    assert stop['iterations']<stop['options']['maxiter']
    assert stop['free_gradient_inf']<stop['options']['gtol']
    stop.update(success=False,status=2,message='line search unresolved')
    write_json(path,meta);build(root)
    with pytest.raises(ValueError,match='production raw'):check(root,deep=True)
    from . import audit
    monkeypatch.setattr(audit,'verify_production',lambda *args:None)
    with pytest.raises(ValueError,match='gtol exit'):check(root,deep=True)


def test_impossible_iteration_trace_rejected(tiny,tmp_path,monkeypatch):
    import shutil
    root=tmp_path/'trace';shutil.copytree(tiny,root)
    path=root/'runs/broad/history.npz'
    with np.load(path) as f:arrays={k:f[k] for k in f.files}
    arrays['iteration_trace_4'][0]=[-10,-20,-30]
    np.savez_compressed(path,**arrays);build(root)
    with pytest.raises(ValueError,match='production raw'):check(root,deep=True)
    from . import audit
    monkeypatch.setattr(audit,'verify_production',lambda *args:None)
    with pytest.raises(ValueError,match='trace'):check(root,deep=True)


@pytest.mark.parametrize('corruption',['shape','nan','inf','negative_energy','negative_force','energy_up','energy_equal'])
def test_trace_contract_rejects_invalid_accepted_states(tiny,corruption):
    from .audit import solver_contract
    meta=json.loads((tiny/'runs/broad/history.json').read_text());stop=meta['frames'][-1]['solver']
    with np.load(tiny/'runs/broad/history.npz') as arrays:trace=arrays['iteration_trace_4'].copy()
    if corruption=='shape':trace=trace[:,:2]
    elif corruption=='nan':trace[0,0]=np.nan
    elif corruption=='inf':trace[0,0]=np.inf
    elif corruption=='negative_energy':trace[0,1]=-1
    elif corruption=='negative_force':trace[0,2]=-1
    elif corruption=='energy_up':trace[0,:2]=0
    else:trace[0,:2]=trace[1,:2]
    with pytest.raises(ValueError,match='trace'):
        solver_contract(stop,meta['config']['solver'],True,False,stop['free_gradient_inf'],trace)


def test_gtol_reached_on_last_allowed_step_is_iteration_limit():
    from dataclasses import asdict,replace
    from experiments.ruffle.study import OPTIONS
    from folds.ruffle_solver_v1 import relax
    from .audit import solver_contract
    mesh=make_mesh(dict(n=12,m=3,r0=.4,diagonal='alternating',grading=1.5))
    sheet=PatchSheet(mesh,3e-5);lam,_=inputs(mesh,.01)
    initial=mesh.flat();force0=float(abs(sheet.evaluate(initial,lam)[2][mesh.free]).max())
    options=replace(OPTIONS,maxiter=1,gtol=0.)
    _,_,stop,_=relax(sheet,initial,lam,options,planar=True,retain_history=True)
    assert stop['free_gradient_inf']<force0
    options=replace(options,gtol=(force0+stop['free_gradient_inf'])/2)
    _,_,stop,trace=relax(sheet,initial,lam,options,planar=True,retain_history=True)
    assert stop['free_gradient_inf']<options.gtol
    assert not stop['success'] and stop['message']=='iteration limit' and len(trace)==1
    solver_contract(stop,asdict(options),True,True,stop['free_gradient_inf'],trace)
    # A pre-loop converged state instead exits successfully, with a (0,3) trace.
    options=replace(options,gtol=2*force0)
    _,_,stop,trace=relax(sheet,initial,lam,options,planar=True,retain_history=True)
    assert stop['success'] and trace.shape==(0,3)
    solver_contract(stop,asdict(options),True,True,stop['free_gradient_inf'],trace)


@pytest.fixture(scope='module')
def tiny_planar(tmp_path_factory):
    from .audit_planar import check as check_planar
    root=tmp_path_factory.mktemp('fork-planar')/'data';spec=specification()
    spec['common']['mesh'].update(n=12,m=3)
    from .production import diagnose
    diagnose(root,upper=.05,bisections=1,spec=spec)
    assert check_planar(root)['status']=='passed'
    return root


@pytest.mark.parametrize('field,value,message',[
    ('g_broad',42,'planar loading'),('target_area',-3,'planar loading'),
    ('gtol',1,'solver options'),('gradient_accept',10,'solver options'),
    ('symmetry_projection_max',99,'projection change'),
])
def test_planar_record_tamper(tiny_planar,tmp_path,field,value,message,monkeypatch):
    import shutil
    from .audit_planar import check as check_planar
    root=tmp_path/'planar';shutil.copytree(tiny_planar,root)
    path=root/'diagnosis.json';record=json.loads(path.read_text());row=record['probes'][-1]
    if field in ('g_broad','target_area'):row['loading'][field]=value
    elif field in ('gtol','gradient_accept'):row['solver']['options'][field]=value
    else:row[field]=value
    write_json(path,record);receipt=tmp_path/'receipt.json'
    with pytest.raises(ValueError,match='production raw'):check_planar(root,receipt)
    from . import audit_planar
    monkeypatch.setattr(audit_planar,'verify_production',lambda *args:None)
    with pytest.raises(ValueError,match=message):check_planar(root,receipt)
    assert not receipt.exists()


def test_planar_interval_and_energy_corruption():
    from .audit_planar import check_interval,check_energy_samples,STEPS
    check_interval({'minimum_interval':[-2e-9,-1e-9]},-1.5e-9,.5e-9)
    with pytest.raises(AssertionError):check_interval({'minimum_interval':[1,2]},-1.5e-9,.5e-9)
    E0=1e-8
    def evaluate(h):return E0-8e-10*h*h,E0-8e-10*h*h
    samples=[dict(step=h,plus_delta=evaluate(h)[0]-E0,minus_delta=evaluate(h)[1]-E0,
                  curvature=2*(evaluate(h)[0]-E0)/h**2) for h in STEPS]
    check_energy_samples(samples,E0,evaluate)
    import copy
    for kind in ['sign','curve','missing','step']:
        bad=copy.deepcopy(samples)
        if kind=='sign':bad[0]['plus_delta']*=-1;bad[0]['minus_delta']*=-1
        if kind=='curve':bad[0]['curvature']*=-1
        if kind=='missing':bad.pop()
        if kind=='step':bad[0]['step']=.1
        with pytest.raises(ValueError):check_energy_samples(bad,E0,evaluate)


@pytest.mark.parametrize('changed',['runs/broad/history.npz','spec.json','historical.json'])
def test_seal_refuses_post_audit_changes(tiny,tmp_path,monkeypatch,changed):
    import shutil
    from . import seal
    root=tmp_path/'seal';shutil.copytree(tiny,root)
    receipt=check(root,deep=True)
    index=json.loads((root/'index.json').read_text())
    from .audit import input_bindings
    assert receipt['input_sha256']==input_bindings(root,index)
    path=root/changed;path.write_bytes(path.read_bytes()+b'changed')
    if changed.startswith('runs/'):
        with pytest.raises(ValueError,match='archive changed'):input_bindings(root,index)
    else:assert receipt['input_sha256']!=input_bindings(root,index)
    # Exercise the actual write entry without copying either full production suite.
    monkeypatch.setattr(seal,'HERE',tmp_path)
    (tmp_path/'data').mkdir();shutil.copytree(root,tmp_path/'data/v1')
    write_json(tmp_path/'data/v1/verification.json',receipt)
    # Binding loop must reach the raw-input gate, not fail on absent other suites.
    for name in ('dense-step','planar-v1'):
        shutil.copytree(tmp_path/'data/v1',tmp_path/'data'/name)
    # Use real checker bytes and valid receipt top-level hashes.
    from pathlib import Path
    shutil.copy(Path(seal.__file__).with_name('audit.py'),tmp_path/'audit.py')
    shutil.copy(Path(seal.__file__).with_name('audit_planar.py'),tmp_path/'audit_planar.py')
    planar=tmp_path/'data/planar-v1';(planar/'diagnosis.json').write_text('{}');(planar/'diagnosis.npz').write_bytes(b'probe')
    write_json(planar/'verification.json',dict(status='passed',diagnosis_json_sha256=seal.sha(planar/'diagnosis.json'),diagnosis_npz_sha256=seal.sha(planar/'diagnosis.npz'),checker_sha256=seal.sha(tmp_path/'audit_planar.py')))
    with pytest.raises(ValueError,match='archive changed|stale audited inputs|production raw|stale verification code'):seal.seal(write=True)
    assert not (tmp_path/'manifest.json').exists()


@pytest.mark.parametrize('filename',['spec.json','historical.json'])
def test_receipt_binds_auxiliary_inputs(tiny,tmp_path,filename):
    import shutil
    from .audit import input_bindings
    root=tmp_path/'inputs';shutil.copytree(tiny,root)
    index=json.loads((root/'index.json').read_text());before=input_bindings(root,index)
    (root/filename).write_text((root/filename).read_text()+'\n')
    assert before!=input_bindings(root,index)


def test_fixed_report_refuses_changed_reproduction(tmp_path,monkeypatch):
    from . import results
    from pathlib import Path
    monkeypatch.setattr(results,'sha',lambda path:str(path))
    out=tmp_path/'false-report.md'
    with pytest.raises(ValueError,match='fixed narrative requires byte-identical'):
        results.build(Path(__file__).parent/'data/v1',out)
    assert not out.exists()


def test_seal_snapshot_must_match_receipt():
    from .seal import snapshot_bindings
    snapshot={'files':{'experiments/fork/data/v1/runs/broad/history.npz':'old'}}
    receipts={'v1':{'input_sha256':{'runs/broad/history.npz':'old'}}}
    snapshot_bindings(snapshot,receipts)
    snapshot['files']['experiments/fork/data/v1/runs/broad/history.npz']='changed-after-check'
    with pytest.raises(ValueError,match='snapshot differs'):snapshot_bindings(snapshot,receipts)
