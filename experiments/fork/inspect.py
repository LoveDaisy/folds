"""Read a production-bound original material point, frame and solver record."""
import argparse
import json
from pathlib import Path
from folds.history import load
from .production import verify
from experiments.ruffle.study import sha


def read(root, arm='edge', frame=-1, point=20):
    root=Path(root);binding=verify(root,'fork');a,m=load(root/'runs'/arm)
    frame=frame % len(a['P']) if frame<0 else frame
    if not 0<=frame<len(a['P']) or not 0<=point<len(a['X']):raise ValueError('frame/point outside original archive')
    return dict(arm=arm,frame=frame,point=point,config=m['config'],software=m['software'],
        material_X=a['X'][point].tolist(),material_angle=float(a['material_angles'][point]),
        fixed=a['fixed'].tolist(),fixed_positions=a['fixed_positions'].tolist(),
        initial=a['initial'][frame,point].tolist(),P=a['P'][frame,point].tolist(),gradient=a['gradient'][frame,point].tolist(),
        face_lambda=a['face_lambda'][frame].tolist(),iteration_trace=a[f'iteration_trace_{frame}'].tolist(),
        record=m['frames'][frame],production_mode=binding['mode'],production_sha256=sha(root/'production.json'),
        archive_sha256={p.name:sha(p) for p in sorted((root/'runs'/arm).iterdir()) if p.is_file()})


if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('root',type=Path)
    p.add_argument('--arm',choices=['common','edge','broad'],default='edge')
    p.add_argument('--frame',type=int,default=-1);p.add_argument('--point',type=int,default=20);a=p.parse_args()
    print(json.dumps(read(a.root,a.arm,a.frame,a.point),ensure_ascii=False,indent=2,allow_nan=False))
