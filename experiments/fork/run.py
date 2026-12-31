"""One computed prefix, two continuations; no branch reseeding."""
import argparse
import copy
import json
from pathlib import Path
import numpy as np
from folds.history import History, load
from folds.ruffle_patch_v2 import PatchSheet
from folds.ruffle_solver_v1 import relax
from experiments.ruffle.study import (make_mesh, inputs, bending_field, simulate,
                                      OPTIONS, sha, write_json, REPO)

HERE = Path(__file__).resolve().parent


def specification():
    return dict(schema='fork.study/1', fork_q=.06,
                common=dict(id='common', mesh=dict(n=192,m=40,r0=.4,diagonal='alternating',grading=1.5),
                            model='quadratic-patch-natural-v2',coefficient=3e-5,seed=7,perturb_rms=.005,
                            growth=dict(broad_q=.06,broad_p=3,edge_p=32),
                            loads=[0,.01,.02,.03,.04,.05,.06],
                            bending_field=dict(edge_ratio=.02,width=.2),retain_history=True),
                branch_loads=[.07,.08,.09,.10,.11,.12],
                arms=dict(edge=dict(broad_q=.06,broad_p=3,edge_p=32),
                          broad=dict(broad_q=.12,broad_p=3,edge_p=32)))


def sheet_for(config, native_dir=None):
    mesh=make_mesh(config['mesh'])
    kappa=config['coefficient']*bending_field(mesh,**config['bending_field'])
    sheet=PatchSheet(mesh,kappa)
    if native_dir:
        from folds.ruffle_native_v1 import build, NativePatchSheet
        lib,backend=build(native_dir);sheet=NativePatchSheet(sheet,lib)
    else: backend=dict(backend='numpy-reference')
    return mesh,sheet,kappa,backend


def execute(out, native_dir=None, spec=None):
    out=Path(out);spec=spec or specification()
    out.mkdir(parents=True,exist_ok=False)
    write_json(out/'spec.json',spec)
    # The prefix is computed exactly once, using the merged versioned model.
    simulate(spec['common'],out/'runs'/'common',native_dir)
    a,meta=load(out/'runs'/'common')
    if len(a['P'])!=len(spec['common']['loads']) or not meta['frames'][-1]['solver']['force_converged']:
        write_json(out/'failure.json',dict(stage='common',reason='prefix incomplete or force tolerance failed'))
        return
    for arm,growth in spec['arms'].items():
        cfg=copy.deepcopy(meta['config']);cfg.update(id=arm,growth=growth,
            loads=spec['common']['loads']+spec['branch_loads'],
            lineage=dict(parent='common',fork_frame=len(a['P'])-1,
                         parent_npz_sha256=sha(out/'runs/common/history.npz'),
                         parent_json_sha256=sha(out/'runs/common/history.json')))
        cfg['code_sha256']['experiments/fork/run.py']=sha(Path(__file__))
        mesh,sheet,kappa,backend=sheet_for(cfg,native_dir)
        if backend!=cfg['backend']:raise ValueError('branch backend differs from common')
        h=History(mesh,cfg)
        # Copy only the accepted, identical prefix. Each relax starts afresh as in
        # the reference study; retain_history is within a load, not across loads.
        h.frames=[p.copy() for p in a['P']];h.initial=[p.copy() for p in a['initial']]
        h.lambdas=[p.copy() for p in a['face_lambda']];h.gradients=[p.copy() for p in a['gradient']]
        h.records=copy.deepcopy(meta['frames']);h.traces=[a[f'iteration_trace_{i}'].copy() for i in range(len(a['P']))]
        P=a['P'][-1].copy()
        for q in spec['branch_loads']:
            initial=P.copy();lam,loading=inputs(mesh,q,**growth)
            P,g,stop,trace=relax(sheet,initial,lam,OPTIONS,retain_history=cfg['retain_history'])
            h.append(P,initial,lam,g,dict(**loading,solver=stop,stability='not_assessed',
                preflight=None,perturbation=dict(status='continued_nonplanar')),trace)
            # Shallow projected surfaces only are candidates; unknown stays unknown.
            print(f'{arm} q={q:g} force={stop["free_gradient_inf"]:.3g} iterations={stop["iterations"]} geometry={h.records[-1]["geometry"]["status"]}',flush=True)
            if not stop['force_converged']:break
        path=out/'runs'/arm;h.save(path)
        np.savez_compressed(path/'bending.npz',kappa=kappa)
        (path/'preflight.npz').write_bytes((out/'runs/common/preflight.npz').read_bytes())
    write_json(out/'sources.json',{str(p.relative_to(REPO)):sha(p) for p in sorted(HERE.glob('*.py'))})


def main():
    p=argparse.ArgumentParser(__doc__);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--native-dir',type=Path);args=p.parse_args()
    execute(args.out,args.native_dir)

if __name__=='__main__':main()
