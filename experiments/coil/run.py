"""Free XYZ guarded BFGS with complete candidate and certificate transcripts."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from folds.coil import Coil, CoilConfig
from folds.contact import PathGuard, GuardOptions, ContactPenalty

REPO = Path(__file__).resolve().parents[2]
SOURCE_NAMES = ['src/folds/coil.py','src/folds/energy.py','src/folds/mesh.py',
                'src/folds/contact.py','src/folds/contact_geometry.py','experiments/coil/run.py','uv.lock']


def sources():
    return {n:hashlib.sha256((REPO/n).read_bytes()).hexdigest() for n in SOURCE_NAMES}


def write_json(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def evaluate(sheet, response, p, k):
    e,g,parts = sheet.elastic(p,k)
    ce,cg,info = (response.evaluate(p) if response is not None else
                  (0.,np.zeros_like(p),dict(active_pairs=0,force_norm=0.,energy=0.)))
    return e+ce,(g+cg)[sheet.free].ravel(),dict(**parts,contact=info)


def solve(sheet,guard,response,loads,maxiter=1800,tolerance=2e-7,step_cap=.025):
    p = sheet.flat()
    initial = guard.certify(p,p)
    if initial['status'] != 'certified':
        raise ValueError('initial flat sheet uncertified')
    q = sheet.pack(p)
    states, proposals, trials, frames = [p.copy()],[],[],[]
    H = np.eye(len(q))*100
    for li,k in enumerate(loads):
        e,g,parts = evaluate(sheet,response,p,k)
        reason = 'iteration_limit'
        for iteration in range(maxiter):
            if np.max(abs(g)) <= tolerance:
                reason = 'free_xyz_gradient_tolerance'
                break
            d = -H@g
            if g@d >= -1e-14*(g@g):
                H = np.eye(len(q))*100
                d = -100*g
            d *= min(1.,step_cap/max(1e-30,np.max(abs(d))))
            accepted = False
            for bt in range(28):
                candidate = q+2.**(-bt)*d
                pp = sheet.positions(candidate)
                cert = guard.certify(p,pp)
                safe = cert['status'] == 'certified'
                ee,gg,part = None,None,None
                decision = 'armijo_rejected' if safe else 'path_rejected'
                if safe:
                    try:
                        ee,gg,part = evaluate(sheet,response,pp,k)
                    except ValueError:
                        decision = 'energy_domain_rejected'
                dot = float(g@(candidate-q))
                accepted = bool(ee is not None and ee <= e+1e-4*dot)
                trials.append(dict(load_index=li,iteration=iteration,backtrack=bt,
                    from_state=len(states)-1,accepted=accepted,
                    decision='accepted' if accepted else decision,
                    from_energy=e,energy=ee,gradient_dot_step=dot,path=cert))
                proposals.append(pp)
                if accepted:
                    step,y = candidate-q,gg-g
                    sy = float(step@y)
                    if sy > 1e-12*np.linalg.norm(step)*np.linalg.norm(y):
                        Hy = H@y
                        H += ((sy+y@Hy)/(sy*sy))*np.outer(step,step)-(np.outer(Hy,step)+np.outer(step,Hy))/sy
                    else:
                        H = np.eye(len(q))*100
                    q,p,e,g,parts = candidate,pp,ee,gg,part
                    states.append(p.copy())
                    break
            if not accepted:
                reason = 'line_search_failed'
                break
        frames.append(dict(curvature=float(k),state=len(states)-1,total_energy=e,**parts,
                           free_gradient_inf=float(np.max(abs(g))),
                           force_converged=bool(np.max(abs(g))<=tolerance),
                           iterations=iteration,exit=reason,stability='not_assessed'))
        print(f"k={k:g} states={len(states)} g={max(abs(g)):.3g} active={parts['contact']['active_pairs']} {reason}",flush=True)
        if not frames[-1]['force_converged']:
            break
    return dict(states=np.array(states),proposals=np.array(proposals).reshape(-1,len(p),3)),dict(
        initial_certificate=initial,frames=frames,trials=trials)


def run(out,config=CoilConfig(),loads=None,response=True,maxiter=1800,tolerance=2e-7,step_cap=.025):
    out = Path(out)
    out.mkdir(parents=True,exist_ok=False)
    sheet = Coil(config)
    options = GuardOptions()
    guard = PathGuard(sheet.F,len(sheet.X),options)
    loads = list(np.arange(0,9.01,.5)) if loads is None else list(loads)
    c = dict(schema='folds.coil/1',model='coil-hinge/1',sheet=asdict(config),loads=loads,
             guard=asdict(options),activation=.018,stiffness=10.,response=response,
             maxiter=maxiter,tolerance=tolerance,step_cap=step_cap,physical_thickness=None,
             source_sha256=sources())
    write_json(out/'config.json',c)
    start = time.perf_counter()
    arrays,meta = solve(sheet,guard,ContactPenalty(guard,c['activation'],c['stiffness']) if response else None,
                       loads,maxiter,tolerance,step_cap)
    np.savez_compressed(out/'history.npz',X=sheet.X,F=sheet.F,**arrays)
    meta['seconds'] = time.perf_counter()-start
    write_json(out/'history.json',meta)
    return meta


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--nx',type=int,default=20)
    p.add_argument('--ny',type=int,default=3)
    p.add_argument('--width',type=float,default=.16)
    p.add_argument('--angle',type=float,default=0.,help='radians in material plane')
    p.add_argument('--rigidity',type=float,default=.0002)
    p.add_argument('--edge-growth',type=float,default=0.)
    p.add_argument('--diagonal',choices=['forward','backward','alternating'],default='forward')
    p.add_argument('--stop',type=float,default=9.)
    p.add_argument('--load-step',type=float,default=.5)
    p.add_argument('--maxiter',type=int,default=1800)
    p.add_argument('--step-cap',type=float,default=.025)
    p.add_argument('--no-response',action='store_true')
    a = p.parse_args()
    run(a.out,CoilConfig(a.nx,a.ny,a.width,a.diagonal,a.angle,a.rigidity,a.edge_growth),
        np.arange(0,a.stop+a.load_step/2,a.load_step),not a.no_response,a.maxiter,step_cap=a.step_cap)
