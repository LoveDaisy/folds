"""Separate planar probes: all angular blocks, error bounds, scalar energy signs.

These equilibria are diagnostic inputs, never inserted into growth histories.
"""
import argparse
from pathlib import Path
import numpy as np
from scipy.linalg import eigh
from scipy.sparse import coo_matrix
from folds.ruffle_solver_v1 import relax
from folds.ruffle_check_v1 import independent_energy
from experiments.ruffle.study import inputs, OPTIONS, write_json, sha
from .run import sheet_for, specification


def angular_minimum(H,n,m):
    """Cyclic average of H, all n/2 Hermitian blocks, rigorous norm remainder.

    Alternating diagonals repeat every two angular vertices. No angular sector
    is discarded. Weyl's inequality bounds the original matrix minimum by the
    averaged minimum +/- ||H-Havg||_infinity (both matrices symmetric).
    """
    cells=n//2;size=2*m
    if n%2 or H.shape!=(n*m,n*m):raise ValueError('incompatible ring Hessian')
    a=H.tocoo();rowcell=(a.row%n)//2;colcell=(a.col%n)//2
    i=(a.row//n)*2+a.row%2;j=(a.col//n)*2+a.col%2;d=(colcell-rowcell)%cells
    B=np.zeros((cells,size,size));np.add.at(B,(d,i,j),a.data/cells)
    ds,ii,jj=np.nonzero(B)
    rows=[];cols=[];values=[]
    for c in range(cells):
        rows.append((ii//2)*n+2*c+ii%2)
        cols.append((jj//2)*n+2*((c+ds)%cells)+jj%2)
        values.append(B[ds,ii,jj])
    averaged=coo_matrix((np.concatenate(values),(np.concatenate(rows),np.concatenate(cols))),shape=H.shape).tocsr()
    error=float(np.max(np.asarray(abs(H-averaged).sum(axis=1))))
    blocks=np.fft.ifft(B,axis=0)*cells
    spectra=[];best=None
    for k,block in enumerate(blocks):
        vals,vecs=eigh((block+block.conj().T)/2,driver='evr')
        spectra.append(vals)
        if best is None or vals[0]<best[0]:best=(float(vals[0]),k,vecs[:,0])
    value,k,v=best
    complex_v=np.exp(2j*np.pi*k*np.arange(cells)/cells)[:,None]*v[None,:]
    real=complex_v.real
    if np.linalg.norm(real)<1e-8:real=complex_v.imag
    vector=np.empty(n*m)
    for c in range(cells):
        ids=np.arange(size)//2*n+2*c+np.arange(size)%2
        vector[ids]=real[c]
    vector/=np.linalg.norm(vector)
    rayleigh=float(vector@(H@vector))
    return dict(average_minimum=value,remainder_inf_bound=error,
                minimum_interval=[value-error,value+error],angular_cell_mode=k,
                rayleigh=rayleigh,residual=float(np.linalg.norm(H@vector-rayleigh*vector))),vector,np.array(spectra)


def diagnose(out,native_dir=None,upper=.01,bisections=8):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    cfg=specification()['common'];mesh,sheet,kappa,_=sheet_for(cfg,native_dir)
    rows=[];arrays={}
    def probe(q):
        lam,loading=inputs(mesh,q,**cfg['growth'])
        # Independent planar equilibrium from flat for each actual material load.
        P,g,stop,trace=relax(sheet,mesh.flat(),lam,OPTIONS,planar=True,retain_history=True)
        # Project roundoff drift onto the exact two-vertex rotational symmetry.
        # This changes only a diagnostic planar input. Full physical force is
        # checked after projection; no projected point enters production.
        before=P.copy();n=cfg['mesh']['n'];cells=n//2;angles=2*np.pi*np.arange(cells)/cells
        rotations=np.array([[[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]] for t in angles])
        blocks=P[:,:2].reshape(-1,cells,2,2)
        local=np.einsum('rcai,cij->rcaj',blocks,rotations)
        mean=local.mean(axis=1)
        projected=np.einsum('rai,cji->rcaj',mean,rotations).reshape(-1,2)
        P[:,:2]=projected;P[mesh.fixed]=mesh.fixed_positions
        _,_,g=sheet.evaluate(P,lam)
        projected_force=float(np.max(abs(g[mesh.free])))
        if projected_force>OPTIONS.gradient_accept:raise ValueError('projected planar force failed')
        H=sheet.height_hessian(P,lam)
        result,v,values=angular_minimum(H,cfg['mesh']['n'],cfg['mesh']['m'])
        direction=np.zeros_like(P);direction[mesh.free,2]=v
        # Independent scalar polynomial fits and membrane calculation, not the
        # production Hessian or analytical force; symmetric energy signs.
        E0=float(independent_energy(mesh,P,lam,kappa).sum());energy=[]
        for step in (1e-3,3e-4,1e-4):
            plus=float(independent_energy(mesh,P+step*direction,lam,kappa).sum())
            minus=float(independent_energy(mesh,P-step*direction,lam,kappa).sum())
            energy.append(dict(step=step,plus_delta=plus-E0,minus_delta=minus-E0,
                               curvature=(plus+minus-2*E0)/step**2))
        lo,hi=result['minimum_interval']
        status='negative_height_curvature' if result['rayleigh']< -1e-9 else ('positive_height_curvature' if lo>1e-9 else 'unresolved')
        row=dict(q=q,loading=loading,solver=stop,projected_force=projected_force,symmetry_projection_max=float(abs(P-before).max()),**result,state=status,independent_energy=energy)
        idx=len(rows);rows.append(row)
        arrays.update({f'p{idx}_P':P,f'p{idx}_before_projection':before,f'p{idx}_gradient':g,f'p{idx}_trace':trace,
                       f'p{idx}_direction':v,f'p{idx}_block_spectrum':values,f'p{idx}_lambda':lam})
        print('planar',q,status,result['minimum_interval'],flush=True)
        write_json(out/'diagnosis.json',dict(schema='fork.planar/1',config=cfg,probes=rows,
                   method='all two-vertex angular blocks of cyclic average + Weyl infinity-norm bound',
                   claim='discrete relaxed planar branch only; no continuous critical load, no nonplanar stability'))
        np.savez_compressed(out/'diagnosis.npz',**arrays)
        return row
    low=probe(0);high=probe(upper)
    if low['state']=='positive_height_curvature' and high['state']=='negative_height_curvature':
        for _ in range(bisections):
            mid=probe((low['q']+high['q'])/2)
            if mid['state']=='positive_height_curvature':low=mid
            elif mid['state']=='negative_height_curvature':high=mid
            else:break
    record=__import__('json').loads((out/'diagnosis.json').read_text())
    record['bracket']=[low['q'],high['q']]
    record['source_sha256']=sha(Path(__file__))
    write_json(out/'diagnosis.json',record)

if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--native-dir',type=Path)
    p.add_argument('--upper',type=float,default=.01);p.add_argument('--bisections',type=int,default=8)
    args=p.parse_args();diagnose(args.out,args.native_dir,args.upper,args.bisections)
