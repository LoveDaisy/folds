"""Slow independent scalar energy for verification; never a production backend.

Local dense polynomial solves and direct residuals, with no production sparse
operators or analytical force. Used by finite differences on archived curls.
"""
import numpy as np

CHECK_VERSION='dense-expanding-patch-v2'


def independent_energy(mesh, P, lam, kappa):
    """Dense local polynomial fit + scalar energies; no production operators."""
    P,lam=np.asarray(P,dtype=float),np.asarray(lam,dtype=float)
    if P.shape!=(len(mesh.X),3) or not np.isfinite(P).all():raise ValueError('invalid positions')
    if lam.shape!=(len(mesh.F),) or not np.isfinite(lam).all() or np.any(lam<=0):raise ValueError('invalid growth')
    field=np.asarray(kappa,dtype=float)
    if field.shape not in ((),(len(P),)) or not np.isfinite(field).all() or np.any(field<0):raise ValueError('invalid kappa')
    field=np.broadcast_to(field,(len(P),))
    areas = np.linalg.det(mesh.X[mesh.F[:,1:]]-mesh.X[mesh.F[:,:1]])/2
    va = np.bincount(mesh.F.ravel(),weights=np.repeat(areas/3,3),minlength=len(P))
    ta = np.bincount(mesh.F.ravel(),weights=np.repeat(areas*lam**2/3,3),minlength=len(P))
    if np.any(va<=0):raise ValueError('unreferenced material vertex')
    es=0.
    for i, tri in enumerate(mesh.F):
        d=mesh.X[tri[1:]]-mesh.X[tri[0]]
        edges=P[tri[1:]]-P[tri[0]]
        if np.linalg.norm(np.cross(*edges))<1e-12:raise ValueError('degenerate current face')
        J=np.linalg.solve(d,edges)/lam[i]
        es+=areas[i]*lam[i]**2*np.sum((J@J.T-np.eye(2))**2)/8
    adjacency=[set() for _ in P]
    for face in mesh.F:
        for v in face: adjacency[v].update(set(face)-{v})
    eb=0.
    for i in range(len(P)):
        # Rebuild graph balls directly, independently of production operators.
        near={i};rings=0
        while True:
            expanded=near.union(*(adjacency[j] for j in near));rings+=1
            ids=sorted(expanded-{i});d=mesh.X[ids]-mesh.X[i]
            scale=np.sqrt(np.mean(np.sum(d*d,axis=1))) if ids else 1.
            if scale<=0:raise ValueError('coincident material stencil points')
            u,v=(d/scale).T
            C=np.column_stack((u,v,u*u/2,u*v,v*v/2))
            if rings>=2 and len(ids)>=5 and np.linalg.matrix_rank(C)==5:break
            if expanded==near:raise ValueError('rank-five material stencil required')
            near=expanded
        distance2=np.sum(d*d,axis=1)
        if np.any(distance2<=1e-24*scale**2):raise ValueError('coincident material stencil points')
        coeff,_,rank,_=np.linalg.lstsq(C,P[ids]-P[i],rcond=None)
        if rank!=5:raise ValueError('rank-five material fit required')
        derivatives=coeff/np.array([scale,scale,scale**2,scale**2,scale**2])[:,None]
        N=np.cross(derivatives[0],derivatives[1]);size=np.linalg.norm(N)
        if size<1e-12:raise ValueError('degenerate quadratic patch tangent')
        N/=size
        b=derivatives[2:]@N
        r=(P[ids]-P[i]-C@coeff)@N
        eb+=field[i]/2*va[i]**2/ta[i]*(b@np.diag([1,2,1])@b+np.sum(r*r/distance2**2))
    result=np.array([es,eb])
    if not np.isfinite(result).all():raise ValueError('nonfinite energy')
    return result
