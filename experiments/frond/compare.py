"""Matched intervention and targeted mesh/path probes, with no golden outcomes."""
import argparse
import json
from pathlib import Path
import numpy as np
from .pairing import checked,validate
from .audit import require,measure,close
from .study import mesh_for,write,sha


def comparisons(root):
    root=Path(root)
    paths=sorted(p for p in root.iterdir() if (p/'history.npz').exists())
    archives=checked(paths)
    require(root/'main' in archives and root/'spread' in archives,'comparison requires main and spread archives')
    pair=validate(archives,root/'main',root/'spread')
    loaded={p.name:(*archives[p],archives.configs[p],mesh_for(**archives.configs[p]['mesh'])) for p in paths}
    a,m,c,mesh=loaded['main'];b,mb,cb,_=loaded['spread']
    matched=[]
    for row in pair['frames']:
        i,j=row['main_frame'],row['spread_frame'];f,g=m['frames'][i],mb['frames'][j]
        matched.append(dict(q=f['q'],main_frame=i,spread_frame=j,main_area=f['target_area'],spread_area=g['target_area'],
                            coordinate_rms=float(np.sqrt(np.mean((a['P'][i]-b['P'][j])**2))),main=measure(mesh,a['P'][i]),spread=measure(mesh,b['P'][j])))
    probes={}
    for name in ('coarse','refined','relinked','halfstep'):
        if name not in loaded:continue
        ar,mr,cr,msh=loaded[name];rows=[]
        # Compare only exactly common MATERIAL vertices, no coordinate interpolation.
        from scipy.spatial import cKDTree
        dist,indices=cKDTree(msh.X).query(mesh.X);common=np.flatnonzero(dist<1e-12);other=indices[common]
        for i,f in enumerate(m['frames']):
            found=[(j,g) for j,g in enumerate(mr['frames']) if abs(g['q']-f['q'])<1e-12]
            if not found:continue
            j,g=found[0];P=a['P'][i,common];Q=ar['P'][j,other];mirror=Q.copy();mirror[:,2]*=-1
            rows.append(dict(q=f['q'],frame=j,candidate=g['candidate'],measurement=measure(msh,ar['P'][j]),
                common_vertices=len(common),common_xyz_rms=float(np.sqrt(np.mean((P-Q)**2))),
                common_xyz_rms_allow_z_reflection=float(min(np.sqrt(np.mean((P-Q)**2)),np.sqrt(np.mean((P-mirror)**2)))),
                target_area=g['target_area'],actual_initial_rms=g['perturbation'].get('actual_rms')))
        probes[name]=rows
    result=dict(schema='frond.comparison/1',matched=matched,probes=probes,pairing=pair,
                sources={n:sha(root/n/'history.npz') for n in loaded},
                caveat='Matched total area is exact within a mesh. Refinement changes polygon area and eigenspace. RMS allowing a height reflection is analysis only; no displayed coordinate is reflected. No claim of pointwise branch convergence.')
    write(root/'comparison.json',result)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);comparisons(p.parse_args().root)
