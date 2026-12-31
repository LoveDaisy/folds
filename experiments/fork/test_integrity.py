"""Both gates must bite independently on actual 12x3 production records."""
import copy
import json
import shutil
from pathlib import Path
import numpy as np
import pytest
from experiments.ruffle.study import write_json, sha
from .test_fork import tiny, tiny_planar
from . import audit, audit_planar, production
from .report import build


CASES = [
    ('stability','stable','top-level stability'),
    ('equilibrium_claim','stable','equilibrium claim'),
    ('broad_q',0,'loading reconstruction'),
    ('area_excess',42,'loading reconstruction'),
    ('reference_area',-5,'loading reconstruction'),
    ('evaluations',99999999,'evaluation count search bound'),
    ('armijo_fallbacks',99999999,'fallback count search bound'),
    ('force',0,'trace continued'),
    ('force',2e-8,'trace continued'),
    ('force',1e-8,'trace continued'),
]


@pytest.mark.parametrize('field,value,message',CASES)
def test_owner_single_edits_two_independent_gates(tiny,tmp_path,monkeypatch,field,value,message):
    root=tmp_path/'copy';shutil.copytree(tiny,root)
    baseline=(root/'production.json').read_bytes()
    path=root/'runs/broad/history.json';meta=json.loads(path.read_text());frame=meta['frames'][-1]
    if field == 'force':
        path=path.with_suffix('.npz')
        with np.load(path) as f:arrays={k:f[k] for k in f.files}
        trace=arrays['iteration_trace_4'];assert len(trace)>2
        trace[0,2]=value;np.savez_compressed(path,**arrays)
    else:
        if field in ('equilibrium_claim','evaluations','armijo_fallbacks'):frame['solver'][field]=value
        else:frame[field]=value
        write_json(path,meta)
    build(root)  # All export hashes refreshed; original-production baseline cannot refresh.
    assert (root/'production.json').read_bytes()==baseline
    out=tmp_path/'receipt.json'
    with pytest.raises(ValueError,match='production raw binding'):audit.check(root,out,deep=True)
    assert not out.exists()
    # Isolate the second gate explicitly, without changing the production receipt.
    monkeypatch.setattr(audit,'verify_production',lambda *args:None)
    with pytest.raises(ValueError,match=message):audit.check(root,out,deep=True)
    assert not out.exists()


@pytest.mark.parametrize('stage',['normal','preflight','planar','branch'])
@pytest.mark.parametrize('field,value,message',[
    ('equilibrium_claim','stable','equilibrium claim'),
    ('evaluations',99999999,'evaluation count search bound'),
    ('armijo_fallbacks',99999999,'fallback count search bound'),
    ('force',0,'trace continued'),('force',2e-8,'trace continued'),
    ('force_converged',False,'force verdict|continued after failed force'),
    ('message','line search unresolved','gtol exit'),
])
def test_all_solver_stages_semantic_gate(tiny,tiny_planar,tmp_path,monkeypatch,stage,field,value,message):
    root=tmp_path/'stage';shutil.copytree(tiny_planar if stage=='planar' else tiny,root)
    if stage=='planar':
        path=root/'diagnosis.json';meta=json.loads(path.read_text());idx=1;stop=meta['probes'][idx]['solver']
        arrays_path=root/'diagnosis.npz';trace_key=f'p{idx}_trace';checker=audit_planar
    else:
        arm='broad' if stage=='branch' else 'common';idx=4 if stage=='branch' else 1
        path=root/f'runs/{arm}/history.json';meta=json.loads(path.read_text());stop=meta['frames'][idx]['solver']
        arrays_path=path.with_suffix('.npz')
        trace_key=f'iteration_trace_{idx}';checker=audit
        if stage=='preflight':
            stop=meta['frames'][idx]['preflight']['solver'];arrays_path=path.parent/'preflight.npz';trace_key=f'p{idx}_trace'
    if field=='force':
        with np.load(arrays_path) as f:arrays={k:f[k] for k in f.files}
        assert len(arrays[trace_key])>2
        arrays[trace_key][0,2]=value;np.savez_compressed(arrays_path,**arrays)
    else:
        stop[field]=value;write_json(path,meta)
    if stage!='planar':build(root)
    with pytest.raises(ValueError,match='production raw binding'):checker.check(root)
    monkeypatch.setattr(checker,'verify_production',lambda *args:None)
    with pytest.raises(ValueError,match=message):checker.check(root)


@pytest.mark.parametrize('field,value,message',[
    ('g_broad',42,'planar loading'),('target_area',-3,'planar loading'),
    ('broad_q',42,'planar loading'),('reference_area',-5,'planar loading'),('area_excess',42,'planar loading'),
    ('gtol',1,'solver options'),('gradient_accept',10,'solver options'),
    ('symmetry_projection_max',99,'projection change'),('minimum_interval',[1,2],None),
    ('energy_sign',None,'energy difference'),
])
def test_previous_planar_counterexamples_two_gates(tiny_planar,tmp_path,monkeypatch,field,value,message):
    root=tmp_path/'planar';shutil.copytree(tiny_planar,root)
    path=root/'diagnosis.json';meta=json.loads(path.read_text());row=meta['probes'][-1]
    if field in ('g_broad','target_area','broad_q','reference_area','area_excess'):row['loading'][field]=value
    elif field in ('gtol','gradient_accept'):row['solver']['options'][field]=value
    elif field=='energy_sign':
        row['independent_energy'][0]['plus_delta']*=-1;row['independent_energy'][0]['minus_delta']*=-1
    else:row[field]=value
    write_json(path,meta)
    with pytest.raises(ValueError,match='production raw binding'):audit_planar.check(root)
    monkeypatch.setattr(audit_planar,'verify_production',lambda *args:None)
    with pytest.raises((ValueError,AssertionError),match=message):audit_planar.check(root)


def test_report_never_creates_or_repairs_binding(tiny,tmp_path):
    root=tmp_path/'raw';shutil.copytree(tiny,root);(root/'production.json').unlink()
    build(root)
    assert not (root/'production.json').exists()
    with pytest.raises(FileNotFoundError):audit.check(root)


def test_receipt_is_exclusive_and_not_derived(tiny,tmp_path):
    root=tmp_path/'raw';shutil.copytree(tiny,root)
    before=(root/'production.json').read_bytes()
    with pytest.raises(FileExistsError):production.bind(root,'fork','returned')
    build(root);audit.check(root)
    assert (root/'production.json').read_bytes()==before


@pytest.mark.parametrize('name',['v1','dense-step','planar-v1'])
def test_fixed_historical_identities_are_independent_of_report(name,tmp_path):
    source=Path(__file__).parent/'data'/name
    kind='planar' if name=='planar-v1' else 'fork'
    assert production.verify(source,kind)['mode']=='fixed-historical'
    root=tmp_path/'historical';shutil.copytree(source,root)
    path=root/('diagnosis.json' if kind=='planar' else 'spec.json');path.write_bytes(path.read_bytes()+b'\n')
    # Even replacing the local receipt's hash cannot redefine a fixed identity.
    receipt=json.loads((root/'production.json').read_text());receipt['raw_sha256']=production.inventory(root,kind)
    write_json(root/'production.json',receipt)
    with pytest.raises(ValueError,match='fixed historical identity'):production.verify(root,kind)


def test_failed_production_retains_raw_and_exception_binding(tmp_path):
    import subprocess
    out=tmp_path/'failure'
    # Real child failure after spec.json is saved; parent monkeypatches no
    # longer cross the production boundary.
    with pytest.raises(subprocess.CalledProcessError):
        production.execute(out,spec={'common':{}})
    record=json.loads((out/'production.json').read_text())
    assert record['outcome']=='exception' and record['raw_sha256']['spec.json']==sha(out/'spec.json')
    assert (out/'runtime.json').is_file()
    with pytest.raises(ValueError,match='did not return normally'):production.verify(out,'fork')


def test_existing_output_is_never_modified(tmp_path):
    out=tmp_path/'existing';out.mkdir();(out/'keep').write_text('existing')
    for producer in (production.execute,production.diagnose):
        with pytest.raises(FileExistsError):producer(out)
    assert [p.name for p in out.iterdir()]==['keep']


def test_real_evaluation_budget_and_gtol_precedence():
    from dataclasses import asdict,replace
    from experiments.ruffle.study import make_mesh,inputs,OPTIONS
    from folds.ruffle_patch_v2 import PatchSheet
    from folds.ruffle_solver_v1 import relax
    from .contracts import solver_contract
    mesh=make_mesh(dict(n=12,m=3,r0=.4,diagonal='alternating',grading=1.5))
    sheet=PatchSheet(mesh,3e-5);lam,_=inputs(mesh,.01)
    for planar in (False,True):
        options=replace(OPTIONS,maxfun=1)
        _,_,stop,trace=relax(sheet,mesh.flat(),lam,options,planar=planar,retain_history=True)
        assert stop['message']=='evaluation limit' and stop['evaluations']==1 and len(trace)==0
        solver_contract(stop,asdict(options),True,planar,stop['free_gradient_inf'],trace)
        # At the same budget, gtol is tested first, before any metric/search.
        options=replace(options,gtol=2*stop['free_gradient_inf'])
        _,_,stop,trace=relax(sheet,mesh.flat(),lam,options,planar=planar,retain_history=True)
        assert stop['success'] and stop['evaluations']==1 and stop['metric_updates']==[]
        solver_contract(stop,asdict(options),True,planar,stop['free_gradient_inf'],trace)


def test_cli_readback_of_bound_original_point(tiny,tmp_path):
    import subprocess,sys
    out=subprocess.run([sys.executable,'-m','experiments.fork.inspect',str(tiny),'--arm','edge','--frame','4','--point','20'],capture_output=True,text=True,check=True)
    record=json.loads(out.stdout)
    with np.load(tiny/'runs/edge/history.npz') as a:
        assert record['P']==a['P'][4,20].tolist()
        assert record['initial']==a['initial'][4,20].tolist()
        assert record['gradient']==a['gradient'][4,20].tolist()
        assert record['face_lambda']==a['face_lambda'][4].tolist()
    assert record['production_mode']=='production-time'


@pytest.mark.parametrize('value',[3601,1682,1622])
def test_moderate_zero_fallback_evaluation_corruption(tiny,tmp_path,monkeypatch,value):
    from .contracts import WOLFE_EVALUATION_BOUND
    root=tmp_path/'counts';shutil.copytree(tiny,root)
    path=root/'runs/broad/history.json';meta=json.loads(path.read_text());stop=meta['frames'][-1]['solver']
    # A fresh solve need not take the archived 60 steps on another platform.
    n=stop['iterations']
    assert n>0 and stop['armijo_fallbacks']==0 and stop['evaluations']==n+1
    stop['evaluations']=max(value,2+n*WOLFE_EVALUATION_BOUND);write_json(path,meta);build(root)
    with pytest.raises(ValueError,match='production raw binding'):audit.check(root,deep=True)
    monkeypatch.setattr(audit,'verify_production',lambda *args:None)
    with pytest.raises(ValueError,match='evaluation count search bound'):audit.check(root,deep=True)


def test_original_60_step_count_counterexamples():
    from .contracts import solver_contract
    root=Path(__file__).parent/'data/small-v2/runs/broad'
    meta=json.loads((root/'history.json').read_text());stop=meta['frames'][-1]['solver']
    assert stop['iterations']==60 and stop['armijo_fallbacks']==0 and stop['evaluations']==61
    with np.load(root/'history.npz') as arrays:trace=arrays['iteration_trace_4']
    args=(meta['config']['solver'],True,False,stop['free_gradient_inf'],trace)
    solver_contract(stop,*args)
    for value in (3601,1682,1622):
        changed=copy.deepcopy(stop);changed['evaluations']=value
        with pytest.raises(ValueError,match='evaluation count search bound'):solver_contract(changed,*args)


def test_search_budget_allocation_and_terminal_branches():
    from .contracts import evaluation_bounds
    # Bounds count only phi cache misses, and spend Armijo slots only where
    # fallback=True was returned. Failed zero-fallback tails evaluate nothing.
    assert evaluation_bounds(2,0,'physical free gradient reached gtol',0,10)==(55,36)
    assert evaluation_bounds(2,1,'physical free gradient reached gtol',0,10)==(85,66)
    assert evaluation_bounds(2,0,'line search unresolved',2,10)==(55,9)
    assert evaluation_bounds(2,1,'line search unresolved',2,10)==(112,66)
    assert evaluation_bounds(2,1,'degenerate quadratic patch tangent',-2,10)==(85,9)
    with pytest.raises(ValueError,match='fallback count'):evaluation_bounds(2,3,'iteration limit',1,10)


@pytest.mark.parametrize('change',['backend','software','historical_inventory','thresholds'])
def test_review_metadata_counterexamples(tiny,tmp_path,change):
    root=tmp_path/'metadata';shutil.copytree(tiny,root)
    if change in ('backend','software'):
        path=root/'production.json';meta=json.loads(path.read_text())
        if change=='backend':meta['request']['backend']='native'
        else:meta['software']['numpy']='incorrect'
        message='production request backend|production software'
    elif change=='historical_inventory':
        path=root/'historical.json';meta=json.loads(path.read_text());meta['source_sha256']={};message='historical archive inventory'
    else:
        path=root/'index.json';meta=json.loads(path.read_text());meta['thresholds']=[99];message='threshold inventory'
    write_json(path,meta)
    with pytest.raises(ValueError,match=message):audit.check(root,deep=True)


def test_budget_must_allow_the_search_entry():
    from .contracts import evaluation_bounds
    with pytest.raises(ValueError,match='before accepted search'):evaluation_bounds(2,0,'iteration limit',1,2)
    for fallback in (0,1):
        with pytest.raises(ValueError,match='terminal loop entry'):evaluation_bounds(2,fallback,'line search unresolved',2,3)
    with pytest.raises(ValueError,match='terminal loop entry'):evaluation_bounds(0,0,'line search unresolved',2,1)


@pytest.mark.parametrize('reject_trials',[False,True])
def test_actual_armijo_and_failed_tail_records(monkeypatch,reject_trials):
    from dataclasses import replace,asdict
    from folds import ruffle_solver_v1 as solver
    from folds.ruffle_patch_v2 import PatchSheet
    from experiments.ruffle.study import make_mesh,inputs,OPTIONS
    from .contracts import solver_contract
    mesh=make_mesh(dict(n=12,m=3,r0=.4,diagonal='alternating',grading=1.5))
    sheet=PatchSheet(mesh,3e-5);lam,_=inputs(mesh,.01)
    # Force the actual _step Armijo branch, preserving the real metric,
    # cache/counter, objective and all accepted coordinates.
    monkeypatch.setattr(solver,'line_search',lambda *args,**kwargs:(None,)*6)
    if reject_trials:
        evaluate=sheet.evaluate
        def boundary(P,lam):
            if not np.array_equal(P,mesh.flat()):raise ValueError('injected trial boundary')
            return evaluate(P,lam)
        monkeypatch.setattr(sheet,'evaluate',boundary)
    options=replace(OPTIONS,maxiter=1,maxfun=2)
    _,_,stop,trace=solver.relax(sheet,mesh.flat(),lam,options,retain_history=True)
    assert stop['armijo_fallbacks']==1
    assert stop['message']==('line search unresolved' if reject_trials else 'iteration limit')
    assert stop['iterations']==(0 if reject_trials else 1)
    assert stop['evaluations']>=options.maxfun
    solver_contract(stop,asdict(options),True,False,stop['free_gradient_inf'],trace)


def test_actual_invalid_direction_tail_has_no_evaluation():
    from folds.ruffle_solver_v1 import _step
    def forbidden(x):raise AssertionError('invalid-direction branch must not evaluate')
    result,flag=_step(forbidden,np.ones(2),np.full(2,np.nan),1.,np.ones(2))
    assert result is None and flag is False


@pytest.mark.parametrize('zoom',[False,True])
def test_locked_scipy_reachable_phi_paths(monkeypatch,zoom):
    import warnings
    import scipy.optimize._linesearch as ls
    from .contracts import WOLFE_EVALUATION_BOUND
    calls=[];zooms=[];original=ls._zoom
    def counted_zoom(*a,**kw):
        zooms.append(True);return original(*a,**kw)
    monkeypatch.setattr(ls,'_zoom',counted_zoom)
    # Scripted oracle drives the LOCKED implementation, not a copied loop:
    # exhaust all 16 expansions, or enter zoom on the last possible iteration.
    def phi(alpha):
        calls.append(alpha)
        return 1e12 if zoom and len(calls)>=16 else -alpha**2
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        ls.scalar_search_wolfe2(phi,lambda alpha:-2.,phi0=0.,derphi0=-1.,maxiter=16)
    assert len(calls)==(27 if zoom else 17)
    assert len(set(calls))==len(calls)
    assert len(zooms)==int(zoom)
    assert len(calls)<=WOLFE_EVALUATION_BOUND==27


@pytest.mark.parametrize('stage',['normal','preflight','planar','branch'])
def test_first_impossible_count_per_solver_stage(tiny,tiny_planar,tmp_path,monkeypatch,stage):
    root=tmp_path/'boundary';shutil.copytree(tiny_planar if stage=='planar' else tiny,root)
    if stage=='planar':
        path=root/'diagnosis.json';meta=json.loads(path.read_text());stop=meta['probes'][1]['solver'];checker=audit_planar
    else:
        path=root/('runs/broad/history.json' if stage=='branch' else 'runs/common/history.json')
        meta=json.loads(path.read_text());frame=meta['frames'][-1 if stage=='branch' else 1]
        stop=frame['preflight']['solver'] if stage=='preflight' else frame['solver'];checker=audit
    n=stop['iterations'];assert stop['success'] and stop['armijo_fallbacks']==0
    stop['evaluations']=1+n*27+1
    write_json(path,meta)
    if stage!='planar':build(root)
    with pytest.raises(ValueError,match='production raw binding'):checker.check(root)
    monkeypatch.setattr(checker,'verify_production',lambda *args:None)
    with pytest.raises(ValueError,match='evaluation count search bound'):checker.check(root)


@pytest.mark.parametrize('field,value',[('upper',.01),('bisections',0),('bisections',2)])
def test_planar_requested_sequence(tiny_planar,tmp_path,field,value):
    root=tmp_path/'request';shutil.copytree(tiny_planar,root)
    path=root/'production.json';binding=json.loads(path.read_text());binding['request'][field]=value;write_json(path,binding)
    with pytest.raises(ValueError,match='planar request'):audit_planar.check(root)


def test_planar_request_early_stop_and_bracket():
    from .audit_planar import check_request
    req=dict(upper=.1,bisections=8)
    def probe(q,state):return dict(q=q,state=state)
    positive='positive_height_curvature';negative='negative_height_curvature'
    r=dict(probes=[probe(0,positive),probe(.1,negative),probe(.05,'unresolved')],bracket=[0,.1])
    check_request(req,r)
    r['bracket']=[0,.05]
    with pytest.raises(ValueError,match='final bracket'):check_request(req,r)
    check_request(req,dict(probes=[probe(0,positive),probe(.1,positive)],bracket=[0,.1]))
