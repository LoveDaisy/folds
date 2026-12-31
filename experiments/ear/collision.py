"""Conservative triangle SAT certificate, including shared-vertex pairs.

Floating point, static zero thickness only. Failure is UNKNOWN, never a collision
assertion. Adjacent faces at a shared edge can intersect elsewhere only if their
planes are coplanar; positive separation of the opposite vertices in that plane
certifies this case. No contact response or swept-motion claim.
"""
import numpy as np
from fractions import Fraction
from scipy.optimize import linprog


def _shared_edge_separated(a,b,c,d,tol):
    """Exact predicates on rational, scale-normalized ORIGINAL coordinates.

    A nonzero triple product alone is insufficient: require plane distance
    >tol. Otherwise a plane containing the edge must separate both opposite
    vertices by >tol. Squared polynomial comparisons avoid sqrt/normal error.
    """
    e=[y-x for x,y in zip(a,b)]
    u=[y-x for x,y in zip(a,c)]
    v=[y-x for x,y in zip(a,d)]
    def dot(x,y):
        return sum(a*b for a,b in zip(x,y))
    def cross(x,y):
        return [x[1]*y[2]-x[2]*y[1],x[2]*y[0]-x[0]*y[2],x[0]*y[1]-x[1]*y[0]]
    n=cross(e,u)
    area2=dot(n,n); edge2=dot(e,e); triple=dot(n,v)
    if area2==0 or edge2==0:
        return False
    t2=tol*tol
    if triple*triple>t2*area2:
        return True
    opposite=dot(n,cross(e,v))
    return opposite<0 and area2>t2*edge2 and opposite*opposite>t2*edge2*area2


def spatial_certificate(mesh,P,tol=1e-10):
    P = np.asarray(P,dtype=float)
    if P.shape!=(len(mesh.X),3) or not np.isfinite(P).all():
        return {'status':'invalid','reason':'nonfinite_or_wrong_shape'}
    if not np.isfinite(tol) or tol<=0:
        raise ValueError('positive finite tolerance required')
    scale = np.ptp(P,axis=0).max()
    if scale <= 0:
        return {'status':'unknown','reason':'zero_extent'}
    tol=max(tol,64*np.finfo(float).eps*max(1.,float(np.max(abs(P)))/scale))
    if tol>=1e-3:
        return {'status':'unknown','reason':'coordinate_precision_insufficient'}
    # Do not infer coplanarity from rounded normalized coordinates or normals.
    # Exact division preserves the input's affine relations; float division may
    # invent a tiny triple product for a genuinely coplanar pair.
    exact_scale=Fraction(float(scale)); exact_tol=Fraction(float(tol))
    exact=[[Fraction(float(x))/exact_scale for x in row] for row in P]
    P = (P-P[0])/scale
    T = P[mesh.F]
    E = np.roll(T,-1,axis=1)-T
    N = np.cross(E[:,0],E[:,1])
    size = np.linalg.norm(N,axis=1)
    if size.min() <= tol:
        return {'status':'unknown','reason':'degenerate_or_near_degenerate'}
    N /= size[:,None]
    lo,hi = T.min(1),T.max(1)
    checked = 0
    for i in range(len(T)):
        js = np.flatnonzero(np.all(hi[i]+tol >= lo[i+1:],axis=1)&np.all(hi[i+1:]+tol >= lo[i],axis=1))+i+1
        for j in js:
            checked += 1
            common = np.intersect1d(mesh.F[i],mesh.F[j])
            if len(common) == 2:
                c=int(mesh.F[i][~np.isin(mesh.F[i],common)][0])
                d=int(mesh.F[j][~np.isin(mesh.F[j],common)][0])
                if _shared_edge_separated(exact[common[0]],exact[common[1]],exact[c],exact[d],exact_tol):
                    continue
                return {'status':'unknown','reason':'shared_edge_coplanar_unresolved','face_pair':[i,int(j)]}
            axes = np.vstack((N[i],N[j],np.cross(E[i,:,None],E[j,None,:]).reshape(-1,3),
                              np.cross(E[i],N[i]),np.cross(E[j],N[j])))
            norm = np.linalg.norm(axes,axis=1)
            axes = axes[norm>tol]/norm[norm>tol,None]
            a,b = T[i]@axes.T,T[j]@axes.T
            if not len(common):
                if np.max(np.maximum(b.min(0)-a.max(0),a.min(0)-b.max(0))) > tol:
                    continue
            else:
                origin = P[common[0]]
                a = (T[i][mesh.F[i]!=common[0]]-origin)@axes.T
                b = (T[j][mesh.F[j]!=common[0]]-origin)@axes.T
                if np.any(((a.min(0)>tol)&(b.max(0)<-tol))|((b.min(0)>tol)&(a.max(0)<-tol))):
                    continue
                # Find a strict supporting plane through the shared vertex.
                # SAT edge axes alone may touch one ray and miss a separator
                # in between two axes, even for a flat fan.
                ra = T[i][mesh.F[i]!=common[0]]-origin
                rb = T[j][mesh.F[j]!=common[0]]-origin
                rays = np.vstack([ra/np.linalg.norm(ra,axis=1)[:,None],
                                  -rb/np.linalg.norm(rb,axis=1)[:,None]])
                guess = rays.sum(0)
                if np.linalg.norm(guess)>tol and np.min(rays@(guess/np.linalg.norm(guess)))>tol:
                    continue
                solved = linprog(np.zeros(3),A_ub=-rays,b_ub=-np.ones(4),
                                 bounds=[(None,None)]*3,method='highs')
                if solved.success and np.linalg.norm(solved.x)>0:
                    axis = solved.x/np.linalg.norm(solved.x)
                    if min(np.min(ra@axis),np.min(-rb@axis))>tol:
                        continue
            return {'status':'unknown','reason':'triangle_pair_not_separated','face_pair':[i,int(j)]}
    return {'status':'certified_no_intersection','method':'triangle_sat_3d_v1',
            'relative_tolerance':tol,'candidate_pairs':checked,
            'scope':'static_piecewise_linear_zero_thickness_surface'}
