"""Quadratic-patch-natural-v2: projected material Hessians + consistency residual.

At each material vertex fit a full quadratic to positions in a two-ring vertex
stencil. t1,t2 are first derivatives, h=(P_xx,P_xy,P_yy); n=unit(t1 cross t2).
Eb = 1/2 sum_i kappa_i A_i/lambda_i² [bxx²+2bxy²+byy²
                  + sum_j ((R_i P)_j dot n_i)²/|X_j-X_i|^4].
b=h dot n, R is the quadratic
fit residual. A_i is one third of incident reference face areas, lambda_i²
the same area-weighted mean of face target area multipliers. No fitted thickness.
Positive residual controls unresolved normal modes and vanishes for quadratics.
Boundary fits use existing neighbors only; no fictitious boundary values.
"""
import numpy as np
from scipy.sparse import coo_matrix, diags
from .energy import Sheet, DegenerateFace
from .stability import height_hessian as legacy_height_hessian

MODEL='quadratic-patch-natural-v2'


def patch_operators(mesh):
    X,F=mesh.X,mesh.F;nv=len(X)
    adjacency=[set() for _ in X]
    for face in F:
        for v in face: adjacency[v].update(set(face)-{v})
    entries=[([],[],[]) for _ in range(5)]
    rr,rc,rv,owner,weight=[],[],[],[],[]
    conditions=[];max_rings=0
    for i in range(nv):
        near={i};front={i};rings=0
        while True:
            front=set().union(*(adjacency[j] for j in front))-near
            near.update(front);rings+=1
            ids=np.array(sorted(near-{i}),int)
            d=X[ids]-X[i]
            scale=np.sqrt(np.mean(np.sum(d*d,axis=1))) if len(ids) else 1.
            z=d/scale
            C=np.c_[z[:,0],z[:,1],z[:,0]**2/2,z[:,0]*z[:,1],z[:,1]**2/2]
            if rings>=2 and np.linalg.matrix_rank(C)==5: break
            if not front: raise ValueError('quadratic-patch v1 requires a rank-five material stencil')
        conditions.append(float(np.linalg.cond(C)));max_rings=max(max_rings,rings)
        # Coefficients include central value elimination; rescale physical derivatives.
        delta=np.c_[-np.ones(len(ids)),np.eye(len(ids))]
        L=np.linalg.pinv(C,rcond=1e-12) @ delta
        R=delta-C @ L
        L/=np.array([scale,scale,scale**2,scale**2,scale**2])[:,None]
        ids=np.r_[i,ids]
        for k,(row,col,val) in enumerate(entries):
            row.extend([i]*len(ids));col.extend(ids);val.extend(L[k])
        for j in range(len(R)):
            rowid=len(owner);rr.extend([rowid]*len(ids));rc.extend(ids);rv.extend(R[j]);owner.append(i)
            distance2=float(np.sum(d[j]**2))
            if distance2<=1e-24*scale**2:raise ValueError('coincident material stencil points')
            weight.append(1/distance2**2)
    ops=[coo_matrix((val,(row,col)),shape=(nv,nv)).tocsr() for row,col,val in entries]
    residual=coo_matrix((rv,(rr,rc)),shape=(len(owner),nv)).tocsr()
    return ops,residual,np.array(owner),np.array(weight),dict(max_stencil_condition=max(conditions),max_rings=max_rings)


class PatchSheet:
    model=MODEL
    def __init__(self,mesh,kappa):
        kappa=np.asarray(kappa,dtype=float)
        if kappa.shape not in ((),(len(mesh.X),)) or not np.isfinite(kappa).all() or np.any(kappa<0): raise ValueError('kappa must be a finite nonnegative scalar or vertex field')
        self.mesh,self.kappa=mesh,kappa.copy()
        self.membrane=Sheet(mesh,0.)
        self.A,self.Q=self.membrane.A,self.membrane.Q
        self.ops,self.R,self.owner,self.residual_weight,self.stencil=patch_operators(mesh)
        self.vertex_area=np.bincount(mesh.F.ravel(),weights=np.repeat(self.A/3,3),minlength=len(mesh.X))
        if np.any(self.vertex_area<=0): raise ValueError('unreferenced material vertex')

    def natural_weight(self,lam):
        target=np.bincount(self.mesh.F.ravel(),weights=np.repeat(self.A*lam**2/3,3),minlength=len(self.mesh.X))
        return self.vertex_area**2/target

    def evaluate(self,P,lam):
        P,lam=np.asarray(P,dtype=np.float64),np.asarray(lam,dtype=np.float64)
        es,_,grad=self.membrane.evaluate(P,lam)
        D=np.array([op @ P for op in self.ops])
        t1,t2=D[:2];N=np.cross(t1,t2);size=np.linalg.norm(N,axis=1)
        if np.min(size)<1e-12: raise DegenerateFace('degenerate quadratic patch tangent')
        N/=size[:,None]
        H=D[2:];b=np.einsum('kij,ij->ki',H,N)
        w=self.kappa*self.natural_weight(lam)
        coeff=np.array([1.,2.,1.])[:,None]*w[None,:]*b
        Eb=float(np.sum(coeff*b)/2)
        dD=np.zeros_like(D);dD[2:]=coeff[:,:,None]*N[None,:,:]
        dN=np.einsum('ki,kij->ij',coeff,H)
        residual=self.R @ P;rn=np.einsum('ij,ij->i',residual,N[self.owner])
        rw=w[self.owner]*self.residual_weight
        Eb+=float(np.dot(rw,rn**2)/2)
        grad+=self.R.T @ ((rw*rn)[:,None]*N[self.owner])
        np.add.at(dN,self.owner,(rw*rn)[:,None]*residual)
        B=(dN-N*np.sum(N*dN,axis=1)[:,None])/size[:,None]
        dD[0]=np.cross(t2,B);dD[1]=np.cross(B,t1)
        for op,g in zip(self.ops,dD):grad+=op.T @ g
        if not np.isfinite(Eb) or not np.isfinite(grad).all():raise ValueError('nonfinite bending energy/gradient')
        return es,Eb,grad

    def height_hessian(self,P,lam):
        P,lam=np.asarray(P,dtype=np.float64),np.asarray(lam,dtype=np.float64)
        self.membrane.evaluate(P,lam)  # same shape, positivity and degeneracy contract
        if not np.array_equal(P[:,:2],self.mesh.X):
            # Exact general planar Hessian by analytic linearization of the patch.
            D=np.array([op @ P for op in self.ops]);t1,t2=D[:2];H=D[2:]
            det=t1[:,0]*t2[:,1]-t1[:,1]*t2[:,0]
            if np.any(np.abs(det)<1e-12):raise DegenerateFace('planar patch tangent')
            # dn_xy = -[t1_xy;t2_xy]^-1 [dz_x,dz_y].
            inv=np.linalg.inv(np.stack([t1[:,:2],t2[:,:2]],axis=1))
            nx=-(diags(inv[:,0,0])@self.ops[0]+diags(inv[:,0,1])@self.ops[1])
            ny=-(diags(inv[:,1,0])@self.ops[0]+diags(inv[:,1,1])@self.ops[1])
            sign=np.sign(det)
            curvature=[diags(sign)@(op+diags(h[:,0])@nx+diags(h[:,1])@ny) for op,h in zip(self.ops[2:],H)]
            rp=self.R @ P
            residual=diags(sign[self.owner])@(self.R+diags(rp[:,0])@nx[self.owner]+diags(rp[:,1])@ny[self.owner])
        else:
            curvature=self.ops[2:];residual=self.R
        w=self.kappa*self.natural_weight(lam)
        hb=sum(factor*(op.T@diags(w)@op) for factor,op in zip((1,2,1),curvature))
        hb+=residual.T@diags(w[self.owner]*self.residual_weight)@residual
        free=self.mesh.free
        return legacy_height_hessian(self.membrane,P,lam)+hb[free][:,free]
