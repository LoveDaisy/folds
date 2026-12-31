"""Positive sparse residual Gauss-Newton metric for quadratic patch relaxation.

Only a search metric: objective and physical force remain unmodified. Normal
variation in residual stabilization is omitted from this approximate metric.
"""
import numpy as np
from scipy.sparse import coo_matrix, diags, vstack
from scipy.sparse.linalg import splu


def metric(sheet,P,lam,planar=False):
    ref=getattr(sheet,'reference',sheet);mesh=ref.mesh;nv=len(P);F=mesh.F;nf=len(F)
    T=ref.Q/lam[:,None,None];e=P[F[:,1:]]-P[F[:,:1]];J=T@e
    S=np.array([[-1.,1.,0.],[-1.,0.,1.]])
    B=T@S
    local=np.empty((nf,2,2,3,3))
    for a in range(2):
        for b in range(2):local[:,a,b]=B[:,a,:,None]*J[:,b,None,:]+B[:,b,:,None]*J[:,a,None,:]
    local*=np.sqrt(ref.A)[:,None,None,None,None]*lam[:,None,None,None,None]/2
    rows=np.broadcast_to(np.arange(4*nf).reshape(nf,2,2,1,1),local.shape).ravel()
    cols=np.broadcast_to((3*F[:,:,None]+np.arange(3)).reshape(nf,1,1,3,3),local.shape).ravel()
    js=coo_matrix((local.ravel(),(rows,cols)),shape=(4*nf,3*nv)).tocsr()
    blocks=[js]
    if hasattr(ref,'ops'):
        D=np.array([op@P for op in ref.ops]);t1,t2=D[:2];N=np.cross(t1,t2);size=np.linalg.norm(N,axis=1);N/=size[:,None]
        w=ref.kappa*ref.natural_weight(lam)
        for factor,op,h in zip((1,2,1),ref.ops[2:],D[2:]):
            b=(h-N*np.sum(N*h,axis=1)[:,None])/size[:,None]
            a1=np.cross(t2,b);a2=np.cross(b,t1)
            pieces=[]
            for d in range(3):pieces.append(diags(N[:,d])@op+diags(a1[:,d])@ref.ops[0]+diags(a2[:,d])@ref.ops[1])
            rr=[];cc=[];vv=[]
            for d,piece in enumerate(pieces):
                c=piece.tocoo();rr.extend(c.row);cc.extend(3*c.col+d);vv.extend(c.data*np.sqrt(factor*w[c.row]))
            blocks.append(coo_matrix((vv,(rr,cc)),shape=(nv,3*nv)).tocsr())
        # Positive metric for unresolved normal residuals. The actual gradient
        # still includes d(normal); this omission cannot change the energy.
        r=ref.R.tocoo();nr=ref.R.shape[0];rw=np.sqrt(w[ref.owner]*ref.residual_weight)
        rows=np.tile(r.row,3);cols=np.concatenate([3*r.col+d for d in range(3)])
        vals=np.concatenate([r.data*N[ref.owner[r.row],d]*rw[r.row] for d in range(3)])
        blocks.append(coo_matrix((vals,(rows,cols)),shape=(nr,3*nv)).tocsr())
    indices=(3*mesh.free[:,None]+np.arange(2 if planar else 3)).ravel()
    jac=vstack(blocks,format='csr')[:,indices]
    jac.eliminate_zeros()
    # Keep positive principal coordinate blocks; drop cross-coordinate search
    # couplings to bound factor fill. This affects the search, never the model.
    dims=2 if planar else 3
    matrices=[];factors=[];ridges=[]
    for d in range(dims):
        jd=jac[:,d::dims];H=(jd.T@jd).tocsc()
        ridge=max(float(H.diagonal().max())*1e-10,1e-12)
        H+=diags(np.full(H.shape[0],ridge),format='csc')
        matrices.append(H);factors.append(splu(H));ridges.append(ridge)
    def solve(g):
        q=np.asarray(g).reshape(-1,dims)
        return np.column_stack([factor.solve(q[:,d]) for d,factor in enumerate(factors)]).ravel()
    return solve,dict(ridge=max(ridges),nnz=sum(int(h.nnz) for h in matrices),
                      factor_nnz=sum(int(f.L.nnz+f.U.nnz) for f in factors),coordinate_blocks=dims)
