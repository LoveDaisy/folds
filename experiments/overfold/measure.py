"""Independent convex-hull gaps, mesh connectivity and actual face diagnostics."""
import itertools
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

E=np.array(list(itertools.combinations(range(9),2)))
T=np.array(list(itertools.combinations(range(9),3)))


def norm(a):return np.sqrt(np.sum(a*a,axis=-1))

def hull_gap(q):
    """Primal convex-combination upper / all-nine-support lower, not SAT code.

    If these do not agree positively, fail rather than inferring no collision.
    """
    p=q[:,E[:,0]];v=q[:,E[:,1]]-p
    t=np.clip(-np.sum(p*v,axis=-1)/np.maximum(np.sum(v*v,axis=-1),1e-300),0,1)
    candidates=[p+t[...,None]*v]
    p=q[:,T[:,0]];u=q[:,T[:,1]]-p;v=q[:,T[:,2]]-p
    n=np.cross(u,v);den=np.maximum(np.sum(n*n,axis=-1),1e-300)
    s=np.sum(np.cross(-p,v)*n,axis=-1)/den;t=np.sum(np.cross(u,-p)*n,axis=-1)/den
    ok=(s>=0)&(t>=0)&(s+t<=1)
    candidates.append(np.where(ok[...,None],p+s[...,None]*u+t[...,None]*v,p))
    candidates=np.concatenate(candidates,axis=1)
    axis=candidates[np.arange(len(q)),norm(candidates).argmin(1)]
    upper=norm(axis);lower=np.sum(q*axis[:,None],axis=-1).min(1)/upper
    if not (np.isfinite(lower).all() and (lower>0).all() and (upper-lower<1e-9).all()):
        raise ValueError('independent distance unresolved (never a no-intersection certificate)')
    return lower,upper


def gaps(X,F,P,cutoff=.008):
    t=P[F];lo=t.min(1);hi=t.max(1);mid=(hi+lo)/2;h=(hi-lo)/2
    # Radius is inflated far above binary64 roundoff for the bounded |P|<=8
    # domain. Refilter true boxes; shared vertices are classified separately.
    pairs=cKDTree(mid).query_pairs(cutoff+2*h.max()+1e-8,p=np.inf,output_type='ndarray')
    i,j=pairs.T
    lower_box=norm(np.maximum(0,np.abs(mid[i]-mid[j])-h[i]-h[j]))
    keep=(lower_box<cutoff+1e-8)&~(F[i][:,:,None]==F[j][:,None,:]).any((1,2))
    i,j=i[keep],j[keep]
    if not len(i):return dict(search_cutoff=cutoff,minimum_lower_bound=cutoff,minimum=None,remote_below_cutoff=0)
    lower=[];upper=[]
    for start in range(0,len(i),128):
        a,b=i[start:start+128],j[start:start+128]
        q=(t[a][:,:,None]-t[b][:,None,:]).reshape(-1,9,3)
        l,u=hull_gap(q);lower.extend(l);upper.extend(u)
    l,u=np.asarray(lower),np.asarray(upper);k=int(u.argmin())
    material=norm(X[F[i]][:,:,None]-X[F[j]][:,None,:]).min((1,2))
    # Any discarded pair is >=cutoff. Remote is a stated material criterion,
    # not a claim based on a small Euclidean gap alone.
    found=u[k]<cutoff
    return dict(search_cutoff=cutoff,minimum_lower_bound=float(min(l.min(),cutoff)),
                minimum=dict(face_pair=[int(i[k]),int(j[k])],lower=float(l[k]),upper=float(u[k]),
                             material_vertex_distance=float(material[k]),remote=bool(material[k]>.15)) if found else None,
                candidate_pairs=len(i),remote_below_cutoff=int(np.count_nonzero((material>.15)&(u<cutoff))),
                remote_definition='minimum pairwise material vertex distance > .15',
                maximum_primal_dual_difference=float(np.max(u-l)))


def measure(mesh,P,lam):
    F=mesh.F;X=mesh.X
    e=P[F[:,1:]]-P[F[:,:1]];N=np.cross(e[:,0],e[:,1]);area=norm(N);N/=area[:,None]
    ref=np.linalg.det(X[F[:,1:]]-X[F[:,:1]])/2;down=N[:,2]<0
    i,j=mesh.pairs.T
    angles=np.rad2deg(np.arccos(np.clip(np.sum(N[i]*N[j],axis=1),-1,1)))
    graph=coo_matrix((np.ones(2*len(i)),(np.r_[i,j],np.r_[j,i])),shape=(len(F),len(F))).tocsr()
    if down.any():
        n,labels=connected_components(graph[down][:,down],directed=False)
        counts=np.bincount(labels);areas=np.bincount(labels,weights=ref[down])
        comp=sorted([dict(faces=int(c),reference_area=float(a),reference_fraction=float(a/ref.sum())) for c,a in zip(counts,areas)],key=lambda x:-x['reference_area'])
    else:comp=[]
    sv=np.linalg.svd(np.linalg.solve(X[F[:,1:]]-X[F[:,:1]],e)/lam[:,None,None],compute_uv=False)
    quality=2*np.sqrt(3)*area/(np.sum(e[:,0]**2,axis=1)+np.sum(e[:,1]**2,axis=1)+np.sum((e[:,1]-e[:,0])**2,axis=1))
    most=int(angles.argmax());a,b=int(i[most]),int(j[most])
    return dict(z_span=float(np.ptp(P[:,2])),down_faces=int(down.sum()),down_reference_fraction=float(ref[down].sum()/ref.sum()),
                down_components=comp,isolated_down_faces=sum(c['faces']==1 for c in comp),
                adjacent_angle_deg=np.quantile(angles,[.95,.99,1]).tolist(),max_angle_pair=[a,b],
                max_angle_material_centers=X[F[[a,b]]].mean(1).tolist(),
                max_angle_face_quality=quality[[a,b]].tolist(),face_quality_min=float(quality.min()),
                singular_value_over_lambda_min_max=[float(sv.min()),float(sv.max())],
                down_quality_min=float(quality[down].min()) if down.any() else None,
                gaps=gaps(X,F,P))
