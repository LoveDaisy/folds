import json
from pathlib import Path
import subprocess
import sys
import numpy as np
import pytest
from folds.coil import CoilConfig
from .run import run
from .audit import audit,independent_distance


def test_independent_parallel_distance():
    a=np.array([[0,0,0],[1,0,0],[0,1,0.]])
    b=a+np.array([.1,.1,.023])
    assert abs(independent_distance(a,b)-.023)<1e-10


def test_audit_replay_and_corruption(tmp_path):
    root=tmp_path/'small'
    run(root,CoilConfig(nx=4,ny=2),[0,1],maxiter=600,tolerance=1e-6)
    audit(root,True);audit(root)
    p=root/'history.json';m=json.loads(p.read_text());m['trials'][0]['accepted']=not m['trials'][0]['accepted'];p.write_text(json.dumps(m))
    with pytest.raises(ValueError,match='Armijo|execution'):audit(root)


@pytest.mark.parametrize('module',['audit','seal'])
def test_optimized_verifier_refuses(module,tmp_path):
    result=subprocess.run([sys.executable,'-O','-m','experiments.coil.'+module,str(tmp_path)],
                          cwd=Path(__file__).resolve().parents[2],capture_output=True,text=True)
    assert result.returncode!=0
    assert 'optimized Python' in result.stderr


def test_named_inputs_match_delivered_configs():
    from dataclasses import asdict
    from .suite import CASES
    root=Path(__file__).parent/'data/v1'
    for name,(config,stop,step,response) in CASES.items():
        c=json.loads((root/name/'config.json').read_text())
        assert c['sheet']==asdict(config)
        assert c['loads']==list(np.arange(0,stop+step/2,step))
        assert c['response']==response


def test_no_response_display_never_marks_proximity_as_force(tmp_path):
    import hashlib
    from .seal import check_display
    root=tmp_path;case=root/'off';case.mkdir()
    x=np.array([[0.,0.],[1.,0.],[0.,1.]])
    np.savez(case/'history.npz',X=x,F=[[0,1,2]],states=[np.c_[x,np.zeros(3)]])
    config=dict(response=False)
    source=dict(curvature=0,state=0,force_converged=True,exit='free_xyz_gradient_tolerance',free_gradient_inf=0.,contact=dict(active_pairs=0))
    (case/'config.json').write_text(json.dumps(config))
    (case/'history.json').write_text(json.dumps(dict(frames=[source])))
    (case/'audit.json').write_text(json.dumps(dict(frames=[dict(geometry=dict(active=[dict(face_pair=[0,1])]))])))
    frame=dict(curvature=0,state=0,converged=True,exit=source['exit'],gradient=0.,active=0,xyz=np.c_[x,np.zeros(3)].tolist(),active_faces=[])
    display=dict(schema='folds.coil.display/1',cases=dict(off=dict(config=config,history_sha256=hashlib.sha256((case/'history.npz').read_bytes()).hexdigest(),X=x.tolist(),F=[[0,1,2]],frames=[frame])))
    path=root/'display.json';path.write_text(json.dumps(display));check_display(root)
    frame['active_faces']=[0];path.write_text(json.dumps(display))
    with pytest.raises(ValueError,match='activation'):check_display(root)


@pytest.mark.parametrize('write',[True,False])
@pytest.mark.parametrize('mutation',['exit','iterations','gradient_iterations','truncate','extra_trial'])
def test_execution_corruption_rejected(tmp_path,write,mutation):
    root=tmp_path/'limited'
    run(root,CoilConfig(nx=4,ny=2),[0,1],maxiter=1)
    audit(root,True)
    path=root/'history.json';m=json.loads(path.read_text())
    assert m['frames'][-1]['exit']=='iteration_limit'
    if mutation=='exit':m['frames'][-1]['exit']='line_search_failed'
    elif mutation=='iterations':m['frames'][-1]['iterations']=999
    elif mutation=='gradient_iterations':m['frames'][0]['iterations']=1
    elif mutation=='truncate':
        m['frames']=m['frames'][:1]
    else:m['trials'].append(dict(m['trials'][-1]))
    path.write_text(json.dumps(m))
    if write:(root/'audit.json').unlink()
    with pytest.raises(ValueError,match='execution|missing trials'):audit(root,write)


@pytest.mark.parametrize('mutation',['none','truncate','skip_iteration','continue_rejected'])
def test_failed_execution_requires_complete_terminal_group(mutation):
    from copy import deepcopy
    from folds.coil import Coil
    from .audit import verify_execution
    root=Path(__file__).parent/'data/v1/guard_only'
    c=json.loads((root/'config.json').read_text())
    m=json.loads((root/'history.json').read_text())
    with np.load(root/'history.npz') as z:a={k:z[k] for k in z.files}
    m=deepcopy(m)
    if mutation=='truncate':m['trials'].pop();a['proposals']=a['proposals'][:-1]
    elif mutation=='skip_iteration':m['trials'][-28]['iteration']+=1
    elif mutation=='continue_rejected':
        # Invent an iteration after a completely rejected group.
        t=dict(m['trials'][-1]);t.update(iteration=t['iteration']+1,backtrack=0)
        m['trials'].append(t)
    s=Coil(CoilConfig(**c['sheet']))
    if mutation=='none':verify_execution(c,m,a,s,None)
    else:
        with pytest.raises(ValueError,match='execution'):verify_execution(c,m,a,s,None)


def test_last_accepted_iteration_can_converge_at_limit(monkeypatch):
    from . import audit as module
    states=np.zeros((2,1,3));states[1,0,0]=1
    monkeypatch.setattr(module,'evaluate',lambda s,r,p,k:(0.,np.array([2. if p[0,0]==0 else 0.]),{}))
    c=dict(maxiter=1,loads=[1],tolerance=1.)
    m=dict(frames=[dict(exit='iteration_limit',iterations=0,state=1)],
           trials=[dict(load_index=0,iteration=0,backtrack=0,from_state=0,accepted=True)])
    module.verify_execution(c,m,dict(states=states),None,None)
    c['maxiter']=2;m['frames'][0].update(exit='free_xyz_gradient_tolerance',iterations=1)
    module.verify_execution(c,m,dict(states=states),None,None)
