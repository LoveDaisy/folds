"""Export measurements and exact coordinates, with paired-frame provenance."""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.signal import find_peaks
from folds.history import load
from experiments.ruffle.study import sha, write_json

THRESHOLDS=[.001,.005,.01,.02,.05]


def circle(z):
    z=np.asarray(z);spectrum=2*abs(np.fft.rfft(z-z.mean())/len(z))**2
    spectrum[0]=0
    if len(z)%2==0:spectrum[-1]/=2
    peaks={}
    for threshold in THRESHOLDS:
        ids,props=find_peaks(np.tile(z,3),prominence=threshold)
        take=(ids>=len(z))&(ids<2*len(z))
        peaks[str(threshold)]=dict(count=int(take.sum()),vertex_offsets=(ids[take]-len(z)).tolist(),
                                  prominences=props['prominences'][take].tolist())
    power=float(spectrum.sum());dominant=int(spectrum[1:].argmax()+1) if power>1e-24 else None
    return dict(rms=float(np.std(z)),range=float(np.ptp(z)),mean=float(z.mean()),power=spectrum.tolist(),
                dominant_k=dominant,coarse_rms=float(np.sqrt(spectrum[1:6].sum())),
                fine_rms=float(np.sqrt(spectrum[8:].sum())),local_maxima=peaks)


def geometry_limits(mesh,P):
    e=P[mesh.F[:,1:]]-P[mesh.F[:,:1]];normal=np.cross(e[:,0],e[:,1])
    normal/=np.linalg.norm(normal,axis=1)[:,None]
    tilt=np.rad2deg(np.arccos(np.clip(normal[:,2],-1,1)))
    adjacent=np.rad2deg(np.arccos(np.clip(np.sum(normal[mesh.pairs[:,0]]*normal[mesh.pairs[:,1]],axis=1),-1,1)))
    return dict(max_face_tilt_degrees=float(tilt.max()),max_adjacent_angle_degrees=float(adjacent.max()),
                shallow_display=bool(tilt.max()<=85 and adjacent.max()<=45))


def measure(a,meta,mesh):
    n=meta['config']['mesh']['n'];m=meta['config']['mesh']['m'];rows=[]
    inner=int(np.argmin(abs(np.linalg.norm(a['X'][::n],axis=1)-.8)))
    A=np.linalg.det(a['X'][a['F'][:,1:]]-a['X'][a['F'][:,:1]])/2
    radial_face=np.max(a['F']//n,axis=1)
    for i,P in enumerate(a['P']):
        f=meta['frames'][i];limits=geometry_limits(mesh,P)
        eligible=f['solver']['force_converged'] and f['geometry']['status']=='certified_no_intersection' and limits['shallow_display']
        added=A*(a['face_lambda'][i]**2-1)
        allcircles=[dict(radial_index=j,material_radius=float(np.linalg.norm(a['X'][j*n])),
                         vertex_ids=list(range(j*n,(j+1)*n)),**circle(P[j*n:(j+1)*n,2])) for j in range(m+1)]
        rows.append(dict(frame=i,q=f['load'],g_broad=f['g_broad'],g_edge=f['g_edge'],target_area=f['target_area'],
             force=f['solver']['free_gradient_inf'],geometry=f['geometry'],stability='not_assessed',candidate=bool(eligible),
             **limits,radial=allcircles,inner_index=inner,
             growth_by_row=[float(added[radial_face==j].sum()) for j in range(1,m+1)],
             lambda_by_face=a['face_lambda'][i].tolist()))
    return rows


def build(root):
    from experiments.ruffle.study import make_mesh
    root=Path(root);spec=json.loads((root/'spec.json').read_text());entries={};binary=bytearray()
    for name in ['common',*spec['arms']]:
        path=root/'runs'/name;a,meta=load(path);mesh=make_mesh(meta['config']['mesh'])
        frames=measure(a,meta,mesh);offset=len(binary)//8
        binary.extend(np.asarray(a['P'],dtype='<f8').tobytes())
        entries[name]=dict(archive='runs/'+name,frames=frames,offset_float64=offset,vertices=len(a['X']),
                          faces=a['F'].tolist(),fixed=a['fixed'].tolist(),n=spec['common']['mesh']['n'],
                          source_sha256={p.name:sha(p) for p in path.iterdir() if p.is_file()})
    pairs=[]
    for i,(e,b) in enumerate(zip(entries['edge']['frames'],entries['broad']['frames'])):
        if e['q']!=b['q']:raise ValueError('unpaired frame q')
        if abs(e['target_area']-b['target_area'])>1e-12:raise ValueError('unequal target areas')
        pairs.append(dict(frame=i,q=e['q'],candidate=e['candidate'] and b['candidate'],
                          target_area_difference=e['target_area']-b['target_area']))
    (root/'geometry.bin').write_bytes(binary)
    result=dict(schema='fork.index/1',runs=entries,pairs=pairs,geometry_sha256=sha(root/'geometry.bin'),
                thresholds=THRESHOLDS,scope='Actual raw coordinates; static zero thickness; no path/contact or nonplanar stability claim',
                display_rule='force_converged AND static certificate AND max face tilt <=85 deg AND max adjacent angle <=45 deg; conservative display filter, not a physical stability test',
                measurement='k1..5 and k>=8 are spectral bands, not fold counts. Periodic local maxima use absolute height prominence; harmonics can create real local peaks without independent modes.')
    write_json(root/'index.json',result)
    # Historical comparison is deliberately separate: never part of either path.
    old=Path(__file__).resolve().parents[1]/'ruffle/data/v1/runs/refined'
    a,meta=load(old);mesh=make_mesh(meta['config']['mesh'])
    history=dict(archive='experiments/ruffle/data/v1/runs/refined',source_sha256={p.name:sha(p) for p in old.iterdir() if p.is_file()},
                 config=meta['config'],frames=measure(a,meta,mesh),
                 limitation='Historical solver and saved load schedule differ; descriptive comparison only, not the causal paired control')
    # Do not duplicate all lambda/radial data from historical evidence.
    for f in history['frames']:
        f['inner']=f['radial'][f['inner_index']];f['outer']=f['radial'][-1]
        del f['radial'];del f['lambda_by_face']
    write_json(root/'historical.json',history)
    print('exported',sum(len(e['frames']) for e in entries.values()),'actual stored frames',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);a=p.parse_args();build(a.root)
