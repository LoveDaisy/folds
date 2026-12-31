"""Measurements from raw material circles; no display-coordinate processing."""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.signal import find_peaks
from folds.history import load
from .study import write_json, sha


def circle(z):
    z=np.asarray(z);f=np.fft.rfft(z-z.mean())/len(z);power=2*abs(f)**2
    power[0]=0
    if len(z)%2==0:power[-1]/=2
    total=float(power.sum());peak=int(power[1:].argmax()+1) if total>1e-24 else None
    maxima,_=find_peaks(np.tile(z,3),prominence=.005)
    count=int(np.sum((maxima>=len(z))&(maxima<2*len(z))))
    return dict(prominent_maxima=count,prominence_threshold=.005,mean=float(z.mean()),rms=float(np.std(z)),range=float(np.ptp(z)),power=power.tolist(),peak=peak,
                peak_fraction=float(power[peak]/total) if peak is not None else None,
                coarse_rms=float(np.sqrt(power[1:6].sum())),fine_rms=float(np.sqrt(power[8:].sum())),
                nyquist_quarter_fraction=float(power[len(z)//4:].sum()/total) if total>1e-24 else None)


def build(root):
    root=Path(root);spec=json.loads((root/'spec.json').read_text());runs=[];binary=bytearray()
    for r in spec['runs']:
        path=root/'runs'/r['id'];a,meta=load(path);n=r['mesh']['n'];m=r['mesh']['m']
        frames=[]
        for i,P in enumerate(a['P']):
            f=meta['frames'][i];radial=[]
            for j in range(m+1):
                ids=np.arange(j*n,(j+1)*n)
                radial.append(dict(radial_index=j,material_radius=float(np.linalg.norm(a['X'][j*n])),vertex_ids=ids.tolist(),**circle(P[ids,2])))
            P0=a['P'][max(i-1,0)]
            valid=f['solver']['force_converged'] and f['geometry']['status']=='certified_no_intersection'
            frames.append(dict(frame=i,load=f['load'],g_broad=f['g_broad'],g_edge=f['g_edge'],broad_q=f['broad_q'],area_excess=f['area_excess'],target_area=f['target_area'],
                               solver=f['solver'],geometry=f['geometry'],preflight=f.get('preflight'),perturbation=f.get('perturbation'),
                               stability=f['validity']['stability'],usable=bool(valid),radial=radial,
                               z_min=float(P[:,2].min()),z_max=float(P[:,2].max()),
                               max_vertex_displacement_since_previous=float(np.linalg.norm(P-P0,axis=1).max())))
        X=np.c_[a['X'],np.zeros(len(a['X']))]
        offset=len(binary)//8
        binary.extend(np.asarray(np.concatenate([X[None,:,:],a['P']],axis=0),dtype='<f8').tobytes())
        # Discrete loading localization, resolved in actual radial rows.
        A=np.linalg.det(a['X'][a['F'][:,1:]]-a['X'][a['F'][:,:1]])/2
        added=A*(a['face_lambda'][-1]**2-1)
        early_index=int(np.argmin(abs(np.array(r['loads'][:len(a['P'])])-r['growth'].get('broad_q',.04))))
        later=A*(a['face_lambda'][-1]**2-a['face_lambda'][early_index]**2)
        lastrow=np.max(a['F']//n,axis=1)==m
        localization=dict(last_row_added_fraction=float(added[lastrow].sum()/added.sum()) if added.sum() else None,
                          last_row_later_increment_fraction=float(later[lastrow].sum()/later.sum()) if later.sum()>1e-15 else None,
                          broad_reference_frame=early_index,reference_is_broad_only=not r['growth'].get('single',False) and r['growth'].get('simultaneous_final_q') is None,
                          per_radial_row_later_increment=[float(later[np.max(a['F']//n,axis=1)==j].sum()) for j in range(1,m+1)])
        inner_index=int(np.argmin(abs(np.linalg.norm(a['X'][::n],axis=1)-.8)))
        early_k=frames[early_index]['radial'][-1]['peak']
        outer_k=frames[-1]['radial'][-1]['peak']
        harmonic=dict(early_rim_peak=early_k,final_rim_peak=outer_k,inner_radial_index=inner_index,
                      inner_final=frames[-1]['radial'][inner_index],outer_final=frames[-1]['radial'][-1],
                      integer_multiple_of_early=bool(early_k and outer_k and outer_k%early_k==0))
        files={name:sha(path/name) for name in ('history.json','history.npz','preflight.npz','bending.npz')}
        runs.append(dict(id=r['id'],config=meta['config'],archive='runs/'+r['id'],sha256=files,
                         frames=frames,localization=localization,harmonic=harmonic,
                         viewer=dict(offset_float64=offset,vertices=len(X),frames=len(a['P']),faces=a['F'].tolist(),
                                     outer=a['boundary_outer'].tolist(),fixed=a['fixed'].tolist())))
    (root/'geometry.bin').write_bytes(binary)
    write_json(root/'index.json',dict(schema='ruffle.index/1',runs=runs,geometry_sha256=sha(root/'geometry.bin'),
               measurement='actual vertex heights on uniform material circles; coarse k1..5, fine k8..Nyquist, k6..7 omitted; these bands are analysis, not inputs',
               scope='static PL zero thickness; no contact response or swept-step certificate; all nonplanar stability not assessed'))
    if any(r['id']=='resolved-v2' for r in runs):
        from .resolution import measure
        measure(root)
    print(f'built {len(runs)} runs, {sum(len(r["frames"]) for r in runs)} actual frames')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();build(a.root)
