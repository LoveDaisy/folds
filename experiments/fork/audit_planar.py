"""Independent full-sector planar check through explicit sparse Fourier bases."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import numpy as np
from scipy.sparse import coo_matrix
from scipy.linalg import eigh
from folds.ruffle_patch_v2 import PatchSheet
from folds.ruffle_check_v1 import independent_energy
from experiments.ruffle.study import make_mesh,bending_field,sha,write_json,OPTIONS
from .audit import reconstruct,require,solver_contract,verification_sources
from .contracts import loading_contract
from .production import verify as verify_production


STEPS=(1e-3,3e-4,1e-4)


def check_interval(row,minimum,error):
    np.testing.assert_allclose(row['minimum_interval'],[minimum-error,minimum+error],atol=3e-11,rtol=2e-7)


def check_energy_samples(samples,E0,evaluate):
    require([s['step'] for s in samples]==list(STEPS),'energy step inventory/order')
    for sample in samples:
        h=sample['step'];Ep,Em=evaluate(h)
        # Differences have energy units, not curvature units. Cancellation
        # resolution scales with the absolute scalar energies being subtracted.
        resolution=128*np.finfo(float).eps*max(abs(E0),abs(Ep),abs(Em),np.finfo(float).tiny)
        actual=[Ep-E0,Em-E0]
        stored=[sample['plus_delta'],sample['minus_delta']]
        for a,b in zip(actual,stored):
            require(np.isfinite(b) and abs(a-b)<=resolution,'energy difference resolution')
            if abs(a)>resolution:require(np.sign(a)==np.sign(b),'energy difference sign')
        curve=(actual[0]+actual[1])/h**2
        tolerance=4*resolution/h**2+abs(curve)*1e-7
        require(np.isfinite(sample['curvature']) and abs(sample['curvature']-curve)<=tolerance,'energy curvature recomputation')
        require(abs(sample['curvature']-(stored[0]+stored[1])/h**2)<=tolerance,'stored energy/curvature inconsistency')


def check_request(request, record):
    upper=request['upper'];budget=request['bisections'];probes=record['probes']
    require(np.isfinite(upper) and upper>0 and type(budget) is int and budget>=0,'planar request bounds')
    require(len(probes)>=2 and probes[0]['q']==0 and probes[1]['q']==upper,'planar request endpoints')
    low,high=probes[:2];used=2
    for _ in range(budget):
        if low['state']!='positive_height_curvature' or high['state']!='negative_height_curvature':break
        require(used<len(probes),'planar request missing bisection')
        mid=probes[used];used+=1
        require(mid['q']==(low['q']+high['q'])/2,'planar request midpoint')
        if mid['state']=='positive_height_curvature':low=mid
        elif mid['state']=='negative_height_curvature':high=mid
        else:break
    require(used==len(probes),'planar request excess probes')
    require(record['bracket']==[low['q'],high['q']],'planar request final bracket')


def check(path,out=None):
    path=Path(path);verify_production(path,'planar');record=json.loads((path/'diagnosis.json').read_text());cfg=record['config'];mesh=make_mesh(cfg['mesh'])
    binding=json.loads((path/'production.json').read_text())
    if binding['mode']=='production-time':check_request(binding['request'],record)
    require(cfg['model']=='quadratic-patch-natural-v2' and cfg['growth']==dict(broad_q=.06,broad_p=3,edge_p=32) and cfg['retain_history'] is True,'planar material/model contract')
    kappa=cfg['coefficient']*bending_field(mesh,**cfg['bending_field']);sheet=PatchSheet(mesh,kappa)
    n,m=cfg['mesh']['n'],cfg['mesh']['m'];C=n//2;size=2*m;rows=[]
    reference_area=reconstruct(mesh,0,'common',.06)[3]
    require(record['source_sha256']==sha(Path(__file__).with_name('planar.py')),'planar source changed')
    with np.load(path/'diagnosis.npz',allow_pickle=False) as arrays:
        for i,row in enumerate(record['probes']):
            P=arrays[f'p{i}_P'];before=arrays[f'p{i}_before_projection'];lam,gb,ge,area=reconstruct(mesh,row['q'],'common',.06)
            loading_contract(row['loading'],row['q'],'common',.06,gb,ge,area,reference_area,message='planar loading reconstruction')
            np.testing.assert_allclose(lam,arrays[f'p{i}_lambda'],atol=3e-14)
            np.testing.assert_array_equal(P[mesh.fixed],mesh.fixed_positions)
            np.testing.assert_array_equal(P[:,2],0)
            # Reconstruct the rotational projection via explicit vertex rotation.
            expected=np.zeros_like(P)
            for c in range(C):
                t=2*np.pi*c/C;R=np.array([[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]])
                perm=np.arange(len(P)).reshape(m+1,n)
                perm=np.roll(perm,-2*c,axis=1).ravel()
                expected[:,:2]+=before[perm,:2]@R/C
            expected[mesh.fixed]=mesh.fixed_positions
            np.testing.assert_allclose(P,expected,atol=2e-14,rtol=0)
            require(np.isclose(row['symmetry_projection_max'],float(abs(P-before).max()),atol=2e-14,rtol=1e-12),'projection change reconstruction')
            es0,eb0,g0=sheet.evaluate(before,arrays[f'p{i}_lambda'])
            trace=arrays[f'p{i}_trace'];stop=row['solver']
            np.testing.assert_allclose([es0,eb0,float(abs(g0[mesh.free]).max())],
                [stop['energy_stretch'],stop['energy_bend'],stop['free_gradient_inf']],atol=3e-11,rtol=1e-7)
            solver_contract(stop,asdict(OPTIONS),True,True,float(abs(g0[mesh.free]).max()),trace,initial_energy=sum(sheet.evaluate(mesh.flat(),lam)[:2]))
            if len(trace):np.testing.assert_allclose(trace[-1],[es0,eb0,float(abs(g0[mesh.free]).max())],atol=3e-11,rtol=1e-7)
            g=sheet.evaluate(P,arrays[f'p{i}_lambda'])[2]
            np.testing.assert_allclose(g,arrays[f'p{i}_gradient'],atol=3e-11)
            force=float(abs(g[mesh.free]).max());require(force<=OPTIONS.gradient_accept,'planar force')
            np.testing.assert_allclose(force,row['projected_force'],atol=3e-11)
            H=sheet.height_hessian(P,arrays[f'p{i}_lambda'])
            # Independently form the group average by sparse permutations, rather
            # than production COO buckets / FFT of a first-cell block.
            average=H.copy()*0
            indices=np.arange(m*n).reshape(m,n)
            for c in range(C):
                perm=np.roll(indices,-2*c,axis=1).ravel()
                average+=H[perm][:,perm]/C
            error=float(abs(H-average).sum(axis=1).max())
            values=[]
            r=np.arange(n*m);component=2*(r//n)+r%2;cell=(r%n)//2
            for k in range(C):
                Q=coo_matrix((np.exp(2j*np.pi*k*cell/C)/np.sqrt(C),(r,component)),shape=(n*m,size)).tocsr()
                block=(Q.conj().T@average@Q).toarray()
                values.append(eigh((block+block.conj().T)/2,driver='evx',eigvals_only=True))
            values=np.array(values)
            np.testing.assert_allclose(values,arrays[f'p{i}_block_spectrum'],atol=3e-11,rtol=2e-7)
            np.testing.assert_allclose([values.min(),error],[row['average_minimum'],row['remainder_inf_bound']],atol=3e-11,rtol=2e-6)
            check_interval(row,float(values.min()),error)
            v=arrays[f'p{i}_direction'];np.testing.assert_allclose(v@v,1,atol=1e-13)
            rayleigh=float(v@(H@v));np.testing.assert_allclose(rayleigh,row['rayleigh'],atol=3e-12)
            np.testing.assert_allclose(np.linalg.norm(H@v-rayleigh*v),row['residual'],atol=3e-12)
            E0=float(independent_energy(mesh,P,arrays[f'p{i}_lambda'],kappa).sum())
            d=np.zeros_like(P);d[mesh.free,2]=v
            def evaluate(h):
                return (float(independent_energy(mesh,P+h*d,arrays[f'p{i}_lambda'],kappa).sum()),
                        float(independent_energy(mesh,P-h*d,arrays[f'p{i}_lambda'],kappa).sum()))
            check_energy_samples(row['independent_energy'],E0,evaluate)
            state='negative_height_curvature' if rayleigh< -1e-9 else ('positive_height_curvature' if values.min()-error>1e-9 else 'unresolved')
            require(row['state']==state,'unsupported planar sign')
            rows.append(dict(q=row['q'],state=state,force=force,average_minimum=float(values.min()),error_bound=error))
            print('independently checked planar',row['q'],flush=True)
    lo,hi=record['bracket']
    require(any(r['q']==lo and r['state']=='positive_height_curvature' for r in rows),'positive bracket endpoint')
    require(any(r['q']==hi and r['state']=='negative_height_curvature' for r in rows),'negative bracket endpoint')
    result=dict(status='passed',method='all sparse explicit Fourier basis restrictions + independent evx; group average by permutation',
                diagnosis_json_sha256=sha(path/'diagnosis.json'),diagnosis_npz_sha256=sha(path/'diagnosis.npz'),probes=rows,
                production_sha256=sha(path/'production.json'),checker_sha256=sha(Path(__file__)),
                verification_code_sha256=verification_sources(planar=True))
    if out:write_json(out,result)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('path',type=Path);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();check(a.path,a.out)
