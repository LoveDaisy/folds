"""Sparse-metric L-BFGS: exact objective, accepted-state line search revision 3."""
from dataclasses import asdict
import warnings
import numpy as np
from scipy.optimize import line_search
from .energy import DegenerateFace
from .ruffle_precondition_v1 import metric


def _step(evaluate,x,direction,E,g):
    """Accept a verified strong Wolfe step, or a finite Armijo decrease.

    SciPy may return a nonempty alpha on exhaustion with no final gradient.
    Trial degeneracy is a rejected proposal, never an accepted solver state.
    """
    slope=float(np.dot(g,direction))
    if not np.isfinite(direction).all() or not np.isfinite(slope) or slope>=0:
        return None,False
    def trial(alpha,wolfe=False):
        if alpha is None or not np.isfinite(alpha) or alpha<=0:return None
        xn=x+alpha*direction
        if not np.isfinite(xn).all() or np.array_equal(xn,x):return None
        try:result=evaluate(xn)
        except (ValueError,FloatingPointError):return None
        En,gn=result[:2]
        if not np.isfinite(En) or not np.isfinite(gn).all():return None
        if not (En<E and En<=E+1e-4*alpha*slope):return None
        if wolfe and not abs(np.dot(gn,direction))<=.9*abs(slope):return None
        return xn,result
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            found=line_search(lambda z:evaluate(z)[0],lambda z:evaluate(z)[1],x,direction,g,E,c1=1e-4,c2=.9,maxiter=16)
        if found[-1] is not None and np.isfinite(found[-1]).all():
            accepted=trial(found[0],wolfe=True)
            if accepted is not None:return accepted,False
    except (ValueError,FloatingPointError):
        pass
    alpha=1.
    while alpha>2**-30:
        accepted=trial(alpha)
        if accepted is not None:return accepted,True
        alpha/=2
    return None,True


def relax(sheet,initial,lam,options,planar=False,retain_history=False):
    mesh=sheet.mesh;dims=2 if planar else 3
    P=np.array(initial,dtype=float,copy=True);P[mesh.fixed]=mesh.fixed_positions
    if planar:
        if np.any(mesh.fixed_positions[:,2]!=0):raise ValueError('nonplanar fixed points')
        P[:,2]=0
    def unpack(x):
        q=P.copy();q[mesh.free,:dims]=x.reshape(-1,dims);return q
    evaluations=0;cached_x=None;cached=None
    def evaluate(x):
        nonlocal cached_x,cached,evaluations
        if cached_x is None or not np.array_equal(x,cached_x):
            evaluations+=1
            q=unpack(x);es,eb,g=sheet.evaluate(q,lam)
            if not np.isfinite(es+eb) or not np.isfinite(g).all():raise ValueError('nonfinite energy/gradient')
            cached=(es+eb,g[mesh.free,:dims].ravel(),es,eb,g)
            cached_x=x.copy()
        return cached
    x=P[mesh.free,:dims].ravel().copy();trace=[];pairs=[];metric_records=[]
    status=1;message='iteration limit';success=False;search_failures=0
    try:
        E,g,*_=evaluate(x)
        for iteration in range(options.maxiter):
            if np.max(np.abs(g))<=options.gtol:
                status=0;message='physical free gradient reached gtol';success=True;break
            if evaluations>=options.maxfun:
                message='evaluation limit';break
            if iteration%100==0:
                solve,info=metric(sheet,unpack(x),lam,planar);metric_records.append(dict(iteration=iteration,**info))
                if not retain_history:pairs=[]
            q=g.copy();alphas=[]
            for s,y,rho in reversed(pairs):
                a=rho*np.dot(s,q);alphas.append(a);q-=a*y
            direction=solve(q)
            for (s,y,rho),a in zip(pairs,reversed(alphas)):
                direction+=s*(a-rho*np.dot(y,direction))
            direction=-direction
            slope=np.dot(direction,g)
            if not np.isfinite(slope) or slope>=0 or not np.isfinite(direction).all():
                direction=-solve(g);pairs=[]
            slope=np.dot(direction,g)
            if not np.isfinite(slope) or slope>=0 or not np.isfinite(direction).all():
                direction=-g.copy();pairs=[]
            accepted,fallback=_step(evaluate,x,direction,E,g)
            search_failures+=int(fallback)
            if accepted is None:status=2;message='line search unresolved';break
            xn,result=accepted;En,gn=result[:2];s=xn-x;y=gn-g;sy=np.dot(s,y)
            if sy>1e-12*np.linalg.norm(s)*np.linalg.norm(y):
                pairs.append((s,y,1/sy));pairs=pairs[-20:]
            x,E,g=xn,En,gn
            es,eb=evaluate(x)[2:4];trace.append([es,eb,float(np.max(np.abs(g)))])
            if len(trace)%500==0:print(f'  relax iter={len(trace)} force={np.max(np.abs(g)):.3g} energy={E:.7g}',flush=True)
    except DegenerateFace as exc:
        status=-2;message=str(exc)
    final=unpack(x)
    es,eb,full=sheet.evaluate(final,lam);force=float(np.max(np.abs(full[mesh.free])))
    stop=dict(success=success,status=status,message=message,iterations=len(trace),evaluations=evaluations,
              energy_stretch=es,energy_bend=eb,free_gradient_inf=force,force_converged=force<=options.gradient_accept,
              equilibrium_claim='first_order_only' if force<=options.gradient_accept else 'unverified',planar_constraint=planar,
              options=asdict(options),solver_version='coordinate-block-gn-lbfgs-v3',retain_history=retain_history,metric_updates=metric_records,armijo_fallbacks=search_failures)
    return final,full,stop,np.asarray(trace).reshape(-1,3)
