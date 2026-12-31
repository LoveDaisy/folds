"""Run the fixed small matrix. Every output path must be new."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from folds.energy import Sheet
from folds.history import History,load
from folds.solver import SolverOptions,relax
from folds.geometry import projection_certificate
from .model import Config,make_mesh,growth,fields,boundary_edges,observations,align
from .collision import spatial_certificate

OPTIONS = SolverOptions(ftol=0.,gtol=2e-8,gradient_accept=1e-7,maxiter=24000,maxfun=32000,maxls=40)


def cases(matrix='all'):
    base = Config()
    result = {}
    for label,w in [('narrow',.08),('broad',.35)]:
        c = replace(base,width=w)
        result[label] = c
        result[label+'-mirror'] = replace(c,mirror=-1)
        result[label+'-seed19'] = replace(c,seed=19)
        result[label+'-seed43'] = replace(c,seed=43)
        result[label+'-wide-base'] = replace(c,attachment=.5)
        result[label+'-refined'] = replace(c,n=56,m=12)
        result[label+'-diagonal'] = replace(c,diagonal='backward')
    extra={'narrow-wide-base-mirror':replace(base,attachment=.5,mirror=-1),
           'narrow-wide-base-seed43':replace(base,attachment=.5,seed=43)}
    if matrix=='primary':
        return result
    if matrix=='intervention':
        return extra
    return {**result,**extra}


def run_case(c,path,source=None):
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    mesh = make_mesh(c); sheet = Sheet(mesh,c.beta)
    area,distance = fields(mesh)
    h = History(mesh,c.dictionary())
    P = mesh.flat()
    offset=0
    provenance={}
    if source is not None:
        arrays,meta=load(source)
        if 'restart_load_index' in meta['extra']:
            raise ValueError('only one bounded restart from the original matrix is allowed')
        if meta['config'] != json.loads(json.dumps(c.dictionary())):
            raise ValueError('restart config differs')
        if meta['frames'][-1]['solver']['force_converged']:
            raise ValueError('restart only a failed terminal frame')
        offset=len(meta['frames'])-1
        P=arrays['P'][-1].copy()
        provenance={'restart_load_index':offset,'source_case':Path(source).name,
                    'source_matrix':Path(source).parent.name,
                    'source_P':P.tolist(),'source_record':meta['frames'][-1],
                    'source_sha256':{f:hashlib.sha256((Path(source)/f).read_bytes()).hexdigest()
                                     for f in ['history.json','history.npz']}}
    rng = np.random.default_rng(c.seed)
    start = time.monotonic()
    for index in range(offset,len(c.area_excess)):
        a=c.area_excess[index]
        lam, amplitude = growth(mesh,c.width,a)
        initial = P.copy()
        # Single iid kick, no mode/angle modulation, mirrored before solving.
        if index == 1 and source is None:
            initial[mesh.free,2] += c.mirror*rng.normal(0,c.noise_sigma,len(mesh.free))
        P,grad,stop,trace = relax(sheet,initial,lam,OPTIONS)
        aligned,_,_ = align(mesh,P)
        cert = projection_certificate(mesh,aligned)
        if cert['status'] != 'certified_no_intersection':
            cert = spatial_certificate(mesh,P)
        valid = bool(stop['force_converged'] and cert['status']=='certified_no_intersection')
        record = {'area_excess':a,'growth_amplitude':amplitude,
                  'target_area':float(np.dot(area,lam**2)),
                  'target_area_ratio':float(np.dot(area,lam**2)/area.sum()),
                  'solver':stop,'ear_observation':observations(mesh,P),
                  'ear_geometry':cert,'display_valid':valid,
                  'invalid_reasons':([] if stop['force_converged'] else ['force_not_converged'])+
                     ([] if cert['status']=='certified_no_intersection' else ['intersection_unresolved']),
                  'stability':'not_assessed'}
        h.append(P,initial,lam,grad,record,trace)
        print(path.name,index,a,stop['force_converged'],f"force={stop['free_gradient_inf']:.2g}",
              cert['status'],f"cup={record['ear_observation']['cup_depth']:.3g}",flush=True)
        if not stop['force_converged']:
            break
    extra={'contract':'folds.ear/1','seconds':time.monotonic()-start,
                       'energy':'folds.energy.Sheet; unweighted beta; no gravity, natural curvature or contact',
                       'perturbation':('none on restart; use failed source terminal coordinates' if source else
                                       'one iid Gaussian z kick at first nonzero load; mirror is its exact sign reversal'),
                       **provenance}
    h.save(path,extra=extra)
    free_edges,fixed_edges = boundary_edges(mesh)
    # Float64 JSON, no visual transformations. Arrays are directly JSON.parse-able.
    browser = {'schema':'folds.ear.browser/1','config':c.dictionary(),
               'X':mesh.X.tolist(),'F':mesh.F.tolist(),'fixed':mesh.fixed.tolist(),
               'fixed_positions':mesh.fixed_positions.tolist(),
               'free_edges':free_edges.tolist(),'fixed_edges':fixed_edges.tolist(),
               'rim':mesh.boundaries['rim'].tolist(),'face_distance':distance.tolist(),
               'face_area0':area.tolist(),'P':np.array(h.frames).tolist(),
               'face_lambda':np.array(h.lambdas).tolist(),'frames':h.records,
               'provenance':provenance,
               'source_history':'history.npz','software':json.loads((path/'history.json').read_text())['software']}
    (path/'trajectory.json').write_text(json.dumps(browser,separators=(',',':'),allow_nan=False)+'\n')
    return {'case':path.name,'config':c.dictionary(),'frames':h.records,'seconds':time.monotonic()-start}


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--out',required=True)
    p.add_argument('--case',choices=list(cases()),action='append')
    p.add_argument('--matrix',choices=['primary','intervention'],default='primary')
    p.add_argument('--resume-from',type=Path,help='new one-budget continuation of every failed case in this matrix')
    args = p.parse_args()
    out = Path(args.out); out.mkdir(parents=True,exist_ok=False)
    matrix = cases()
    chosen = args.case or list(cases(args.matrix))
    if args.resume_from:
        old=json.loads((args.resume_from/'index.json').read_text())
        failed={item['case'] for item in old['cases'] if not item['frames'][-1]['solver']['force_converged']}
        chosen=[name for name in chosen if name in failed]
    records = []
    for name in chosen:
        records.append(run_case(matrix[name],out/name,args.resume_from/name if args.resume_from else None))
    (out/'index.json').write_text(json.dumps({'schema':'folds.ear.matrix/1','cases':records},indent=2)+'\n')

if __name__ == '__main__':
    main()
