"""Nonplanar negative-curvature witnesses, never a stability certificate.

Matrix-free central differences of the full physical force. LOBPCG searches
for low Rayleigh directions with a positive search metric; a direction is only
accepted after independent energy differences and actual energy descent.
"""
import warnings
import numpy as np
from scipy.sparse.linalg import LinearOperator,lobpcg
from folds.ruffle_precondition_v1 import metric


def witness(sheet,P,lam,seed=83,count=4,iterations=80):
    free=sheet.mesh.free;size=3*len(free);calls=0
    def hv(v):
        nonlocal calls
        v=np.asarray(v).ravel();norm=np.linalg.norm(v)
        if norm==0:return np.zeros(size)
        step=2e-5/norm;d=np.zeros_like(P);d[free]=v.reshape(-1,3)
        a=sheet.evaluate(P+step*d,lam)[2][free].ravel();b=sheet.evaluate(P-step*d,lam)[2][free].ravel();calls+=2
        return (a-b)/(2*step)
    op=LinearOperator((size,size),matvec=hv,matmat=lambda V:np.column_stack([hv(v) for v in V.T]),dtype=float)
    solve,info=metric(sheet,P,lam)
    pre=LinearOperator((size,size),matvec=solve,matmat=lambda V:np.column_stack([solve(v) for v in V.T]),dtype=float)
    X=np.random.default_rng(seed).normal(size=(size,count))
    with warnings.catch_warnings(record=True) as caught:
        values,vectors,residuals=lobpcg(op,X,M=pre,largest=False,maxiter=iterations,tol=1e-7,retResidualNormsHistory=True)
    rows=[];E0=sum(sheet.evaluate(P,lam)[:2])
    for k in range(count):
        v=vectors[:,k];d=np.zeros_like(P);d[free]=v.reshape(-1,3)
        samples=[]
        for step in (1e-3,3e-4,1e-4):
            plus=sum(sheet.evaluate(P+step*d,lam)[:2]);minus=sum(sheet.evaluate(P-step*d,lam)[:2])
            samples.append(dict(step=step,plus_delta=plus-E0,minus_delta=minus-E0,curvature=(plus+minus-2*E0)/step**2))
        rows.append(dict(rayleigh=float(values[k]),residual=float(np.linalg.norm(hv(v)-values[k]*v)),energy_differences=samples))
    record=dict(method='full-force-central-difference-lobpcg-witness-v1',seed=seed,count=count,maxiter=iterations,
                fd_unit_direction_step=2e-5,operator_evaluations=calls,metric=info,directions=rows,
                warnings=[str(w.message) for w in caught],claim='negative witnesses only; not a complete lowest spectrum or stability assessment')
    return vectors,record


def escape(sheet,P,lam,vectors,record,rms=.001):
    # Use the lowest returned direction only when both energy and force paths
    # resolve its negative curvature. No requested wavelength or hand shape.
    row=record['directions'][0]
    if row['rayleigh']>=-1e-8 or max(s['curvature'] for s in row['energy_differences'])>=-1e-8:
        return P.copy(),dict(status='no_resolved_negative_witness')
    direction=np.zeros_like(P);direction[sheet.mesh.free]=vectors[:,0].reshape(-1,3)
    direction*=rms*np.sqrt(len(sheet.mesh.free))/np.linalg.norm(direction)
    E0=sum(sheet.evaluate(P,lam)[:2])
    for backtrack in range(24):
        trial=P+direction/(2**backtrack);E=sum(sheet.evaluate(trial,lam)[:2])
        if E<E0-max(1e-15,abs(E0)*1e-10):
            return trial,dict(status='energy_descent',actual_free_vector_rms=float(np.sqrt(np.mean(np.sum((trial-P)[sheet.mesh.free]**2,axis=1)))),backtracks=backtrack,delta_energy=E-E0)
    return P.copy(),dict(status='negative_witness_but_descent_unresolved')


def main():
    import argparse
    from pathlib import Path
    from folds.history import load
    from folds.ruffle_patch_v2 import PatchSheet,MODEL
    from folds.ruffle_native_v1 import build,NativePatchSheet
    from .study import make_mesh,bending_field,write_json,sha
    p=argparse.ArgumentParser(__doc__);p.add_argument('archive',type=Path);p.add_argument('--frame',type=int,default=-1);p.add_argument('--out',type=Path,required=True);p.add_argument('--native-dir',type=Path)
    args=p.parse_args();a,meta=load(args.archive);cfg=meta['config']
    if cfg.get('model')!=MODEL:raise ValueError('instability requires model '+MODEL)
    count=len(a['P'])
    if not -count<=args.frame<count:raise ValueError('frame index out of range')
    i=args.frame if args.frame>=0 else count+args.frame
    mesh=make_mesh(cfg['mesh'])
    coefficient=cfg['coefficient']*(bending_field(mesh,**cfg['bending_field']) if cfg.get('bending_field') else 1.)
    sheet=PatchSheet(mesh,coefficient)
    if args.native_dir:
        lib,_=build(args.native_dir);sheet=NativePatchSheet(sheet,lib)
    v,record=witness(sheet,a['P'][i],a['face_lambda'][i])
    args.out.mkdir(parents=True,exist_ok=False)
    record.update(archive=str(args.archive),archive_sha256=sha(args.archive/'history.npz'),frame=i,
                  model=cfg['model'],selection_version='strict-frame-model-v2')
    write_json(args.out/'witness.json',record);np.savez_compressed(args.out/'witness.npz',vectors=v)
    print([(r['rayleigh'],r['residual']) for r in record['directions']])

if __name__=='__main__':main()
