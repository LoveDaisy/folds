"""Distance-to-free-edge growth on an open fan, no prescribed wrinkles."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from scipy.optimize import brentq
from scipy.linalg import eigh
from folds.mesh import Mesh
from folds.ruffle_patch_v2 import PatchSheet
from folds.ruffle_solver_v1 import relax
from folds.solver import SolverOptions
from folds.geometry import projection_certificate
from folds.stability import unstable_perturbation

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SOURCES = ['experiments/frond/study.py', 'src/folds/mesh.py', 'src/folds/energy.py',
           'src/folds/ruffle_patch_v2.py', 'src/folds/ruffle_solver_v1.py',
           'src/folds/ruffle_precondition_v1.py', 'src/folds/ruffle_native_v1.py',
           'src/folds/ruffle_native_v1.c', 'src/folds/solver.py', 'src/folds/stability.py',
           'src/folds/geometry.py', 'uv.lock']


def write(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+'\n')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def mesh_for(n=64, m=20, diagonal='alternating', grading=1.5, angle=2.15, r0=.12, skew=.12):
    if n < 8 or m < 4 or diagonal not in ('alternating','forward','backward') or not (0 < angle < np.pi and 0 < r0 < 1 and grading > 0 and abs(skew)<.5):
        raise ValueError('invalid fan mesh')
    t = np.linspace(-angle, angle, n+1)
    s = 1-(1-np.linspace(0, 1, m+1))**grading
    radius = r0+s[:,None]*(1+skew*t[None,:]/angle-r0)
    X = np.stack((radius*np.cos(t), radius*np.sin(t)), axis=-1).reshape(-1,2)
    F=[]
    for i in range(m):
        for j in range(n):
            a=i*(n+1)+j; b=a+1; c=a+n+1; d=c+1
            flip=(i+j)%2 if diagonal=='alternating' else diagonal=='backward'
            F.extend([(a,c,d),(a,d,b)] if flip else [(a,c,b),(b,c,d)])
    fixed=np.arange(n+1)
    rim=np.arange(m*(n+1),(m+1)*(n+1))
    # Ordered free polyline from left base through rim to right base.
    edge=np.r_[np.arange(0,(m+1)*(n+1),n+1),rim[1:],np.arange(m*(n+1)-1,n-1,-(n+1))]
    return Mesh(X,np.array(F),fixed,np.c_[X[fixed],np.zeros(len(fixed))],
                {'base':fixed,'rim':rim,'free':edge},np.tile(t,m+1))


def distances(points, mesh):
    edge=mesh.X[mesh.boundaries['free']]
    a,b=edge[:-1],edge[1:];v=b-a
    delta=points[:,None,:]-a[None,:,:]
    t=np.clip(np.einsum('ijk,jk->ij',delta,v)/np.sum(v*v,axis=1),0,1)
    return np.sqrt(np.min(np.sum((delta-t[:,:,None]*v)**2,axis=2),axis=1))


def fields(mesh, broad_width=.28, edge_width=.055, edge_ratio=.025, soft_width=.18):
    if not (0 < edge_width < broad_width and 0 < edge_ratio <= 1 and soft_width>0):
        raise ValueError('invalid widths or edge ratio')
    C=mesh.X[mesh.F].mean(1);d=distances(C,mesh)
    # Fade growth off at the fixed base; geometry and fields have no oscillatory term.
    r=np.linalg.norm(C,axis=1);r0=np.linalg.norm(mesh.X[mesh.fixed[0]])
    fade=np.clip((r-r0)/.22,0,1);fade=fade*fade*(3-2*fade)
    broad=fade*np.exp(-(d/broad_width)**2)
    narrow=fade*np.exp(-(d/edge_width)**2)
    dv=distances(mesh.X,mesh)
    f=np.clip(1-dv/soft_width,0,1);f=f*f*(3-2*f)
    kfield=np.exp(np.log(edge_ratio)*f)
    return broad,narrow,kfield


def target(mesh, q, field_options, broad_q=.06, spread=False):
    wb,we,_=fields(mesh,**field_options)
    A=np.linalg.det(mesh.X[mesh.F[:,1:]]-mesh.X[mesh.F[:,:1]])/2
    def amplitude(base,w,excess):
        if excess==0:return 0.
        return brentq(lambda g:np.dot(A,np.exp(2*(base+g*w)))/A.sum()-1-excess,0,20,xtol=1e-14)
    qb=q if spread else min(q,broad_q)
    gb=amplitude(0,wb,qb)
    ge=amplitude(gb*wb,we,q) if q>qb else 0.
    return np.exp(gb*wb+ge*we),dict(q=q,g_broad=gb,g_edge=ge,reference_area=float(A.sum()),target_area=float(np.dot(A,np.exp(2*(gb*wb+ge*we)))))


def geometry(mesh,P):
    # Only shallow graph surfaces are admitted. Unknown never becomes a candidate.
    return projection_certificate(mesh,P)


def simulate(run, out, native_dir=None):
    out=Path(out)
    loads=np.asarray(run['loads'],float)
    if (loads.ndim!=1 or len(loads)<2 or loads[0]!=0 or not np.isfinite(loads).all() or np.any(np.diff(loads)<=0)
            or not np.isfinite([run['kappa'],run['perturb_rms']]).all() or min(run['kappa'],run['perturb_rms'])<=0):
        raise ValueError('positive coefficients and increasing finite loads from zero required')
    if out.exists():raise FileExistsError(out)
    out.mkdir(parents=True)
    mesh=mesh_for(**run['mesh']);_,_,kf=fields(mesh,**run['fields'])
    kappa=run['kappa']*kf;sheet=PatchSheet(mesh,kappa)
    backend={'backend':'numpy-reference'}
    if native_dir:
        from folds.ruffle_native_v1 import build,NativePatchSheet
        lib,backend=build(native_dir);sheet=NativePatchSheet(sheet,lib)
    options=SolverOptions(**run.get('solver',dict(gtol=2e-8,gradient_accept=1e-7,maxiter=16000,maxfun=24000)))
    config=dict(run,model='quadratic-patch-natural-v2',backend=backend,solver=asdict(options),
                sources={p:sha(REPO/p) for p in SOURCES},schema='frond/1')
    write(out/'config.json',config)
    P=mesh.flat();arrays=dict(X=mesh.X,F=mesh.F,fixed=mesh.fixed,fixed_positions=mesh.fixed_positions,
                              material_angles=mesh.material_angles,kappa=kappa,**{'boundary_'+k:v for k,v in mesh.boundaries.items()})
    records=[];Ps=[];initials=[];lams=[];gradients=[]
    rng=np.random.default_rng(run['seed'])
    def save():
        np.savez_compressed(out/'history.npz',**arrays,P=np.array(Ps),initial=np.array(initials),lam=np.array(lams),gradient=np.array(gradients))
        write(out/'history.json',dict(schema='frond/1',frames=records))
    for i,q in enumerate(run['loads']):
        lam,loading=target(mesh,q,run['fields'],**run.get('growth',{}));perturb={'status':'continued'}
        start=time.monotonic()
        if q>0 and np.std(P[mesh.free,2])<1e-5:
            planar,pg,stop,trace=relax(sheet,P,lam,options,planar=True,retain_history=True)
            arrays[f'planar_{i}']=planar;arrays[f'planar_gradient_{i}']=pg;arrays[f'planar_trace_{i}']=trace
            if not stop['force_converged']:
                arrays[f'trace_{i}']=trace
                rec=dict(**loading,solver=stop,perturbation={'status':'planar_force_failure'},geometry=geometry(mesh,planar),stability='not_assessed',candidate=False)
                Ps.append(planar);initials.append(P.copy());lams.append(lam);gradients.append(pg);records.append(rec);save()
                print(f"{run['id']} planar force failure q={q}: {stop['message']}",flush=True)
                break
            H=sheet.height_hessian(planar,lam)
            count=min(16,len(mesh.free))
            while True:
                vals,vecs=eigh(H.toarray(),subset_by_index=(0,count-1),driver='evr')
                width=max(1e-7,.05*abs(vals[0]))
                if not np.all((vals<=vals[0]+width)&(vals<-1e-9)) or count==len(mesh.free):break
                count=min(2*count,len(mesh.free))
            P,perturb=unstable_perturbation(sheet,planar,lam,vals,vecs,rng,rms=run['perturb_rms'])
            arrays[f'eigenvalues_{i}']=vals;arrays[f'eigenvectors_{i}']=vecs
            perturb.update(planar_solver=stop,actual_rms=float(np.sqrt(np.mean((P[mesh.free,2]-planar[mesh.free,2])**2))))
        initial=P.copy()
        P,grad,stop,trace=relax(sheet,initial,lam,options,retain_history=True)
        arrays[f'trace_{i}']=trace
        cert=geometry(mesh,P)
        rec=dict(**loading,solver=stop,perturbation=perturb,geometry=cert,stability='not_assessed',
                 candidate=bool(stop['force_converged'] and cert['status']=='certified_no_intersection'))
        Ps.append(P.copy());initials.append(initial);lams.append(lam);gradients.append(grad);records.append(rec);save()
        print(f"{run['id']} f{i} q={q} zspan={np.ptp(P[:,2]):.4f} force={stop['free_gradient_inf']:.2g} it={stop['iterations']} cert={cert['status']} sec={time.monotonic()-start:.1f}",flush=True)
        if not stop['force_converged']:break
    return records


def main():
    p=argparse.ArgumentParser();p.add_argument('--spec',type=Path,default=HERE/'spec.json');p.add_argument('--out',type=Path,required=True)
    p.add_argument('--only');p.add_argument('--native-dir',type=Path);a=p.parse_args()
    spec=json.loads(a.spec.read_text());selected=[r for r in spec['runs'] if a.only is None or r['id']==a.only]
    if not selected:raise ValueError('no matching run')
    for r in selected:simulate(r,a.out/r['id'],a.native_dir)


if __name__=='__main__':main()
