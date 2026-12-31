from .policy import force_converged
"""Accepted-anchor coordinate-block L-BFGS, audited trials, version 1.

Uses the established search metric and Wolfe/Armijo implementation; every
actual objective call is guarded against the CURRENT accepted state.
"""
import hashlib
import json
import numpy as np
from folds.ruffle_precondition_v1 import metric
from folds.ruffle_solver_v1 import _step

VERSION='accepted-anchor-patch-lbfgs-v1'


def digest(a):
    a=np.ascontiguousarray(a,dtype=np.float64)
    return hashlib.sha256(a.tobytes()).hexdigest()


class Transcript:
    def __init__(self,path,expected=None):
        self.file=open(path,'w');self.expected=iter(expected) if expected is not None else None
        self.count=0;self.chain='0'*64
    def emit(self,kind,**record):
        row=dict(index=self.count,kind=kind,**record)
        if self.expected is not None:
            try: old=next(self.expected)
            except StopIteration: raise ValueError('replay has extra event')
            if row!=old: raise ValueError(f'replay differs at {self.count}: {kind}')
        line=json.dumps(row,sort_keys=True,separators=(',',':'),allow_nan=False)
        self.chain=hashlib.sha256((self.chain+line).encode()).hexdigest()
        self.file.write(line+'\n');self.file.flush();self.count+=1
    def close(self):
        self.file.close()
        if self.expected is not None and next(self.expected,None) is not None:raise ValueError('replay missing events')
        return dict(events=self.count,chain=self.chain)


class Motion:
    def __init__(self,guard,sheet,transcript,activation=4e-5,stiffness=10.):
        self.guard=guard;self.sheet=sheet;self.log=transcript
        self.activation=activation;self.stiffness=stiffness;self.anchor=None;self.anchor_id=-1
        self.evaluations=0;self.rejections=0;self.active=0
    def accept(self,p,phase,**info):
        self.anchor=np.array(p,copy=True);self.anchor_id+=1
        self.log.emit('accept',state=self.anchor_id,phase=phase,p=digest(p),**info)
    def trial(self,p,lam,phase):
        if self.anchor is None: raise ValueError('no accepted anchor')
        cert=self.guard.certify(self.anchor,p)
        row=dict(phase=phase,anchor=self.anchor_id,from_p=digest(self.anchor),p=digest(p),path=cert)
        self.evaluations+=1
        if cert['status']!='certified':
            self.rejections+=1;self.log.emit('trial',**row,decision='path_rejected')
            raise ValueError('path rejected')
        try:
            es,eb,g=self.sheet.evaluate(p,lam)
            # A conservative whole-path gap bound proves exact zero response.
            # Otherwise enumerate/refine the active set with the shared penalty.
            gap=cert['minimum_gap_lower_bound']
            if gap is not None and gap>self.activation:
                ce,cg,contact=0.,np.zeros_like(p),dict(active_pairs=0,force_norm=0.,energy=0.)
            else: ce,cg,contact=self.guard.response(p,self.activation,self.stiffness)
            total=es+eb+ce;g=g+cg
            if not np.isfinite(total) or not np.isfinite(g).all(): raise ValueError('nonfinite objective')
        except (ValueError,FloatingPointError):
            self.log.emit('trial',**row,decision='energy_rejected');raise
        self.active+=contact['active_pairs']
        self.log.emit('trial',**row,decision='evaluated',stretch=es,bend=eb,contact=contact,gradient=digest(g))
        return total,g,dict(stretch=es,bend=eb,contact=contact)


def relax(motion,initial,lam,options,phase,planar=False):
    sheet=motion.sheet;mesh=sheet.mesh;dims=2 if planar else 3
    P=np.array(initial,copy=True)
    if not np.array_equal(P,motion.anchor):raise ValueError('relax initial must be accepted anchor')
    if planar and np.any(P[:,2]!=0):raise ValueError('planar solve requires flat heights')
    def unpack(x):
        q=P.copy();q[mesh.free,:dims]=x.reshape(-1,dims);return q
    cached_x=None;cached=None
    def evaluate(x):
        nonlocal cached_x,cached
        if cached_x is None or not np.array_equal(x,cached_x):
            q=unpack(x);E,full,parts=motion.trial(q,lam,phase)
            cached=(E,full[mesh.free,:dims].ravel(),full,parts);cached_x=x.copy()
        return cached
    x=P[mesh.free,:dims].ravel().copy();pairs=[];trace=[];updates=[]
    E,g,full,parts=evaluate(x);start_evals=motion.evaluations
    reason='iteration_limit';fallbacks=0
    for iteration in range(options['maxiter']):
        if np.max(abs(g))<=options['gtol']:reason='gtol';break
        if motion.evaluations-start_evals>=options['maxfun']:reason='evaluation_limit';break
        if iteration%100==0:
            solve,info=metric(sheet,unpack(x),lam,planar);updates.append(dict(iteration=iteration,**info))
        q=g.copy();alphas=[]
        for s,y,rho in reversed(pairs):
            a=rho*np.dot(s,q);alphas.append(a);q-=a*y
        direction=solve(q)
        for (s,y,rho),a in zip(pairs,reversed(alphas)):direction+=s*(a-rho*np.dot(y,direction))
        direction=-direction
        if not np.isfinite(direction).all() or np.dot(direction,g)>=0:
            direction=-solve(g);pairs=[]
        if not np.isfinite(direction).all() or np.dot(direction,g)>=0:
            direction=-g.copy();pairs=[]
        accepted,fallback=_step(evaluate,x,direction,E,g);fallbacks+=int(fallback)
        if accepted is None:reason='line_search_failed';break
        xn,result=accepted;En,gn,full,parts=result
        s=xn-x;y=gn-g;sy=np.dot(s,y)
        if sy>1e-12*np.linalg.norm(s)*np.linalg.norm(y):
            pairs.append((s,y,1/sy));pairs=pairs[-20:]
        x,E,g=xn,En,gn
        motion.accept(unpack(x),phase,iteration=iteration,energy=E)
        # Clear the cache at anchor changes: the next requested trial (including
        # a repeated endpoint) must have this anchor's path certificate.
        cached_x=None;cached=None
        trace.append([E,float(np.max(abs(g)))])
        if len(trace)%500==0:print(f'  {phase} it={len(trace)} force={np.max(abs(g)):.3g}',flush=True)
    final=unpack(x)
    # Record final current-anchor evaluation as well; full XYZ force is separate
    # from the constrained XY preflight stopping force.
    E,full,parts=motion.trial(final,lam,phase)
    force=float(np.max(abs(full[mesh.free])))
    stop=dict(exit=reason,iterations=len(trace),evaluations=motion.evaluations-start_evals,
              free_gradient_inf=force,constrained_gradient_inf=float(np.max(abs(g))),
              force_converged=force_converged(force,options['gradient_accept']),total_energy=E,**parts,
              metric_updates=updates,armijo_fallbacks=fallbacks,planar=planar)
    motion.log.emit('stop',phase=phase,p=digest(final),**stop)
    return final,full,stop,np.asarray(trace).reshape(-1,2)
