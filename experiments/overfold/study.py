"""Recompute protected fans from the flat sheet, never from an old archive."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from scipy.linalg import eigh
from folds.ruffle_patch_v2 import PatchSheet, MODEL
from folds.ruffle_native_v1 import build, NativePatchSheet
from folds.contact import GuardOptions
from experiments.frond.study import mesh_for, fields, target
from .policy import semantics, validate_config, VERSION as SAFETY_VERSION
from .guard import Guard, VERSION as PATH_VERSION
from .solver import Transcript, Motion, relax, digest, VERSION as SOLVER_VERSION

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
SHARED=['experiments/frond/study.py','src/folds/ruffle_patch_v2.py','src/folds/ruffle_native_v1.py',
        'src/folds/ruffle_native_v1.c','src/folds/ruffle_solver_v1.py','src/folds/ruffle_precondition_v1.py',
        'src/folds/mesh.py','src/folds/energy.py','src/folds/contact.py','src/folds/contact_geometry.py','uv.lock']


def write(path,value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sources():
    return {str(p.relative_to(REPO)):sha(p) for p in [*(REPO/n for n in SHARED),*(HERE/n for n in ['study.py','solver.py','guard.py','guard.c','policy.py'])]}


def default_run(name='narrow'):
    return dict(id=name,mesh=dict(n=96,m=28,skew=.12),kappa=3e-5,
                fields=dict(broad_width=.28,edge_width=.035,edge_ratio=.008,soft_width=.18),
                growth=dict(spread=name=='spread'),seed=7,perturb_rms=.00125,
                loads=[0.,.04,.06,.09,.12,.16,.20,.24],
                solver=dict(gtol=2e-8,gradient_accept=1e-7,maxiter=16000,maxfun=24000))


def simulate(run,out,native_dir,expected=None):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    if not run['loads'] or run['loads'][0]!=0 or np.any(np.diff(run['loads'])<=0) or not np.isfinite(run['loads']).all():raise ValueError('increasing loads from zero required')
    mesh=mesh_for(**run['mesh']);_,_,kf=fields(mesh,**run['fields']);kappa=run['kappa']*kf
    ref=PatchSheet(mesh,kappa);lib,backend=build(native_dir);sheet=NativePatchSheet(ref,lib)
    safety=semantics()
    options=GuardOptions(**safety['guard'])
    # The motion guard deliberately certifies the larger activation distance.
    # Activation is still > the hard gap; accepted paths may prove zero response.
    guard=Guard(mesh.F,len(mesh.X),native_dir,options,certified_clearance=safety['certified_clearance'])
    response_activation=safety['activation']
    c=dict(schema='overfold/1',model=MODEL,path_version=PATH_VERSION,solver_version=SOLVER_VERSION,
           run=run,backend=backend,guard_backend=guard.backend,safety_contract=SAFETY_VERSION,**safety,
           sources=sources())
    validate_config(c)
    write(out/'config.json',c)
    log=Transcript(out/'trials.jsonl',expected)
    motion=Motion(guard,sheet,log,response_activation,safety['stiffness'])
    P=mesh.flat();flat_cert=guard.certify(P,P)
    log.emit('origin',p=digest(P),path=flat_cert)
    if flat_cert['status']!='certified':raise ValueError('flat sheet rejected')
    motion.accept(P,'origin')
    arrays=dict(X=mesh.X,F=mesh.F,fixed=mesh.fixed,fixed_positions=mesh.fixed_positions,
                kappa=kappa,material_angles=mesh.material_angles,**{'boundary_'+k:v for k,v in mesh.boundaries.items()})
    records=[];Ps=[];initials=[];lams=[];gradients=[];rng=np.random.default_rng(run['seed']);start=time.monotonic()
    def save(final=False):
        np.savez_compressed(out/'history.npz',**arrays,P=np.array(Ps),initial=np.array(initials),lam=np.array(lams),gradient=np.array(gradients))
        write(out/'history.json',dict(schema='overfold/1',frames=records,transcript=dict(events=log.count,chain=log.chain),
                                     path_rejections=motion.rejections,active_pair_evaluations=motion.active,complete=final))
    for i,q in enumerate(run['loads']):
        phase=f'f{i}';lam,loading=target(mesh,q,run['fields'],**run['growth']);perturb=dict(status='continued')
        if q>0 and np.std(P[mesh.free,2])<1e-5:
            P,pg,stop,trace=relax(motion,P,lam,run['solver'],phase+'/planar',True)
            arrays[f'planar_{i}']=P.copy();arrays[f'planar_gradient_{i}']=pg;arrays[f'planar_trace_{i}']=trace
            if not stop['force_converged']:
                perturb=dict(status='planar_force_failure');grad=pg
                records.append(dict(**loading,solver=stop,perturbation=perturb,candidate=False,stability='not_assessed'))
                Ps.append(P.copy());initials.append(P.copy());lams.append(lam);gradients.append(grad);save();break
            H=sheet.height_hessian(P,lam);count=min(16,len(mesh.free))
            while True:
                vals,vecs=eigh(H.toarray(),subset_by_index=(0,count-1),driver='evr')
                active=np.flatnonzero((vals<=vals[0]+max(1e-7,.05*abs(vals[0])))&(vals<-1e-9))
                if len(active)<count or count==len(mesh.free):break
                count=min(2*count,len(mesh.free))
            arrays[f'eigenvalues_{i}']=vals;arrays[f'eigenvectors_{i}']=vecs
            coeff=rng.normal(size=len(active));v=vecs[:,active]@coeff
            if not len(active):raise ValueError('no resolved unstable subspace')
            v/=np.linalg.norm(v);amplitude=run['perturb_rms']*np.sqrt(len(v))
            E0=sum(sheet.evaluate(P,lam)[:2]);found=False
            for bt in range(24):
                candidate=P.copy();candidate[mesh.free,2]+=amplitude*v
                try:
                    E,_,_=motion.trial(candidate,lam,phase+'/perturb')
                    if E<E0-max(1e-16,abs(E0)*1e-12):
                        motion.accept(candidate,phase+'/perturb',backtrack=bt);P=candidate;found=True;break
                except ValueError:pass
                amplitude/=2
            perturb=dict(status='guarded_energy_descent' if found else 'descent_unresolved',planar_solver=stop,
                         cluster_indices=active.tolist(),cluster_coefficients=coeff.tolist(),amplitude_l2=amplitude,backtracks=bt)
            if not found:raise ValueError('perturbation unresolved')
        initial=P.copy()
        P,grad,stop,trace=relax(motion,P,lam,run['solver'],phase)
        arrays[f'trace_{i}']=trace
        records.append(dict(**loading,solver=stop,perturbation=perturb,candidate=stop['force_converged'],stability='not_assessed',state=motion.anchor_id))
        Ps.append(P.copy());initials.append(initial);lams.append(lam);gradients.append(grad);save()
        print(f"{run['id']} q={q} force={stop['free_gradient_inf']:.3g} zspan={np.ptp(P[:,2]):.4f} trials={log.count} elapsed={time.monotonic()-start:.1f}s",flush=True)
        if not stop['force_converged']:break
    receipt=log.close();save(True)
    write(out/'binding.json',dict(config=sha(out/'config.json'),history=sha(out/'history.json'),arrays=sha(out/'history.npz'),trials=sha(out/'trials.jsonl'),**receipt))
    return arrays,records


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--native-dir',type=Path,required=True)
    p.add_argument('--case',choices=['narrow','spread','relinked','coarse'],default='narrow');p.add_argument('--spec',type=Path)
    a=p.parse_args();run=json.loads(a.spec.read_text()) if a.spec else default_run(a.case)
    if not a.spec and a.case=='relinked':run['mesh']['diagonal']='backward'
    if not a.spec and a.case=='coarse':run['mesh'].update(n=64,m=20)
    simulate(run,a.out,a.native_dir)


if __name__=='__main__':main()
