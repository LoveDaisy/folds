"""Curvature-resolution diagnostics from unmodified archived geometry.

Chi uses the fitted second form, so it is an estimator, not an independent
error bound. Adjacent face angles are direct piecewise-linear observations.
"""
from pathlib import Path
import numpy as np
from folds.history import load
from folds.ruffle_patch_v2 import PatchSheet
from .study import make_mesh,bending_field,write_json,sha


def measure(root,run='resolved-v2'):
    root=Path(root);archive=root/'runs'/run;a,meta=load(archive);config=meta['config']
    mesh=make_mesh(config['mesh']);coefficient=config['coefficient']*(bending_field(mesh,**config['bending_field']) if config.get('bending_field') else 1.)
    sheet=PatchSheet(mesh,coefficient)
    edges=np.unique(np.sort(np.concatenate([mesh.F[:,[0,1]],mesh.F[:,[1,2]],mesh.F[:,[2,0]]]),axis=1),axis=0)
    ii=np.r_[edges[:,0],edges[:,1]];jj=np.r_[edges[:,1],edges[:,0]];d=mesh.X[jj]-mesh.X[ii];rows=[]
    for k,P in enumerate(a['P']):
        D=np.array([op@P for op in sheet.ops]);N=np.cross(D[0],D[1]);size=np.linalg.norm(N,axis=1);N/=size[:,None]
        b=np.einsum('kij,ij->ki',D[2:],N).T
        ell=np.linalg.norm(d[:,0,None]*D[0,ii]+d[:,1,None]*D[1,ii],axis=1)
        chi=abs(b[ii,0]*d[:,0]**2+2*b[ii,1]*d[:,0]*d[:,1]+b[ii,2]*d[:,1]**2)/ell
        e=P[mesh.F[:,1:]]-P[mesh.F[:,:1]];normal=np.cross(e[:,0],e[:,1]);double_area=np.linalg.norm(normal,axis=1);normal/=double_area[:,None]
        angles=np.arccos(np.clip(np.sum(normal[mesh.pairs[:,0]]*normal[mesh.pairs[:,1]],axis=1),-1,1))
        rows.append(dict(frame=k,chi_q50_q95_q99_max=np.quantile(chi,[.5,.95,.99,1]).tolist(),
                         adjacent_face_angle_degrees_q95_max=np.rad2deg(np.quantile(angles,[.95,1])).tolist(),
                         actual_area=float(double_area.sum()/2),min_actual_double_area=float(double_area.min()),min_patch_tangent_area=float(size.min())))
    result=dict(run=run,archive_sha256=sha(archive/'history.npz'),stencil=sheet.stencil,
                definition='abs(dX^T b dX) / norm(dX1*t1+dX2*t2) over directed material edges; estimates edge length / normal-curvature radius. No certified error bound.',frames=rows)
    write_json(root/'curvature-resolution.json',result);return result
