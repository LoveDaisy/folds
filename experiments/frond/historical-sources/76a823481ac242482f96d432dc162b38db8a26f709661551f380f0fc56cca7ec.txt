"""Export original vertices only after rebuilding the archive checks."""
import argparse
import inspect
import json
from pathlib import Path
import numpy as np
from .audit import check,require
from .plot import load
from .study import write,sha,mesh_for,distances,fields


def export(root):
    root=Path(root);runs=[];audits=[]
    for path in sorted(p for p in root.iterdir() if (p/'history.npz').exists()):
        verification=check(path);audits.append(verification)
        a,m=load(path);c=json.loads((path/'config.json').read_text());mesh=mesh_for(**c['mesh'])
        # Explicit boundary resolution; radial samples near the centre of the rim.
        n=c['mesh']['n'];mrad=c['mesh']['m'];ids=np.arange(mrad+1)*(n+1)+n//2
        d=distances(mesh.X[ids],mesh)
        bound=inspect.signature(fields).bind(mesh,**c['fields']);bound.apply_defaults();resolved=bound.arguments
        resolution=dict(centre_spoke_ids=ids.tolist(),free_edge_distances=d.tolist(),
                        vertices_in_narrow_width=int(np.sum((d<resolved['edge_width']) & (np.linalg.norm(mesh.X[ids],axis=1)>.5))),
                        vertices_in_soft_width=int(np.sum((d<resolved['soft_width']) & (np.linalg.norm(mesh.X[ids],axis=1)>.5))))
        frames=[]
        for i,f in enumerate(m['frames']):
            frames.append(dict(frame=i,q=f['q'],P=a['P'][i].tolist(),candidate=f['candidate'],force=f['solver']['free_gradient_inf'],geometry=f['geometry'],
                               measurement=verification['frames'][i]['measurement'],stability='not_assessed'))
        runs.append(dict(id=c['id'],X=a['X'].tolist(),F=a['F'].tolist(),fixed=a['fixed'].tolist(),free=a['boundary_free'].tolist(),rim=a['boundary_rim'].tolist(),
                         frames=frames,resolution=resolution,archive_sha256=sha(path/'history.npz'),config_sha256=sha(path/'config.json')))
    require(bool(runs),'no runs')
    write(root/'verification.json',audits);write(root/'display.json',dict(schema='frond.display/1',runs=runs))
    write(root/'resolution.json',{r['id']:r['resolution'] for r in runs})
    print('exported',sum(len(r['frames']) for r in runs),'actual frames, no interpolated states')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);export(p.parse_args().root)
