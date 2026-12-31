"""Recomputable real trigger / safe-endpoint-crossing / incident faults."""
import argparse
from dataclasses import asdict
from pathlib import Path
import numpy as np
from folds.contact import PathGuard,GuardOptions,ContactPenalty
from .guard import Guard
from .audit import require,close
from .solver import Motion,Transcript
from .study import write


def two(z):
    return np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.],[.2,.2,z],[.5,.2,z],[.2,.5,z]])


def run(out,native_dir):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);options=GuardOptions(clearance=.002,max_depth=12,max_nodes=256)
    F=np.array([[0,1,2],[3,4,5]]);g=Guard(F,6,native_dir,options)
    p,q=two(.1),two(-.1);endpoints=[g.certify(x,x) for x in [p,q]];cross=g.certify(p,q)
    require(all(x['status']=='certified' for x in endpoints) and cross['status']=='unknown','endpoint crossing fault')
    reference=PathGuard(F,6,options).certify(p,q);require(reference['status']=='unknown','reference crossing')
    trigger=two(.01);E,G,info=g.response(trigger,.018)
    re,rg,_=ContactPenalty(PathGuard(F,6,options),.018).evaluate(trigger)
    close(E,re,'penalty energy');close(G,rg,'penalty gradient')
    v=np.zeros_like(p);v[3:,2]=1;h=1e-6
    fd=(g.response(trigger+h*v,.018)[0]-g.response(trigger-h*v,.018)[0])/(2*h)
    close(fd,np.sum(G*v),'penalty directional difference',atol=1e-10,rtol=1e-7)
    off,offg,offinfo=g.response(trigger,.005)
    require(E>0 and info['active_pairs']==1 and off==0 and np.all(offg==0) and offinfo['active_pairs']==0,'response switch')
    class NeverObjective:
        calls=0
        def evaluate(self,*args):
            self.calls+=1;raise ValueError('must not evaluate unsafe candidate')
    objective=NeverObjective();log=Transcript(out/'risk.jsonl');motion=Motion(g,objective,log)
    motion.accept(p,'fault');rejected=False
    try:motion.trial(q,np.ones(2),'fault')
    except ValueError:rejected=True
    require(rejected and objective.calls==0 and np.array_equal(motion.anchor,p) and motion.anchor_id==0,'risk accepted or unsafe objective')
    log.close()
    faults=[];arrays=dict(cross_start=p,cross_end=q,F=F,trigger=trigger,response_gradient=G)
    examples=[
        ('edge',np.array([[0,1,2],[1,0,3]]),np.array([[0.,0,0],[1,0,0],[0,1,0],[0,-1,0]]),np.array([[0.,0,0],[1,0,0],[0,1,0],[0,.5,0]])),
        ('vertex',np.array([[0,1,2],[0,3,4]]),np.array([[0.,0,0],[1,0,0],[0,1,0],[-1,0,0],[0,-1,0]]),np.array([[0.,0,0],[1,0,0],[0,1,0],[.4,.1,0],[.1,.4,0]])),
        ('degenerate',np.array([[0,1,2]]),np.array([[0.,0,0],[1,0,0],[0,1,0]]),np.array([[0.,0,0],[1,0,0],[0,-1,0]]))]
    for name,f,p,q in examples:
        guard=Guard(f,len(p),native_dir,options);certificate=guard.certify(p,q)
        require(certificate['status']=='unknown',name+' accepted')
        arrays[name+'_F']=f;arrays[name+'_start']=p;arrays[name+'_end']=q
        faults.append(dict(name=name,path=certificate))
    np.savez_compressed(out/'raw.npz',**arrays)
    report=dict(guard=asdict(options),endpoints=endpoints,crossing=cross,reference_crossing=reference,
                response=dict(energy=E,info=info,analytic_direction=float(np.sum(G*v)),finite_difference=float(fd),off_energy=off),
                risk_rejected=rejected,unsafe_objective_calls=objective.calls,incident_and_degenerate=faults)
    write(out/'report.json',report);return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--native-dir',type=Path,required=True);a=p.parse_args();run(a.out,a.native_dir)
