"""Actual bounded solves. Existing output directories are never overwritten."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from folds.energy import Sheet
from folds.history import History, load
from folds.solver import relax
from folds.geometry import projection_certificate
from experiments.ear.model import align
from experiments.ear.collision import spatial_certificate
from experiments.ear.run import OPTIONS
from .model import cases, inputs, measure


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def certificate(mesh,P):
    aligned,_,_ = align(mesh,P)
    cert = projection_certificate(mesh,aligned)
    return cert if cert['status']=='certified_no_intersection' else spatial_certificate(mesh,P)


def run_case(c,path,source=None):
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    mesh, fields = inputs(c); sheet = Sheet(mesh,c.beta)
    h = History(mesh,c.dictionary()); P = mesh.flat(); offset = 0; provenance = {}
    if source is not None:
        a,m = load(source)
        if m['extra'].get('provenance'):
            raise ValueError('only one bounded restart is allowed')
        if m['config'] != json.loads(json.dumps(c.dictionary())):
            raise ValueError('restart config differs')
        if m['frames'][-1]['solver']['force_converged']:
            raise ValueError('restart requires failed source')
        offset = m['frames'][-1]['load_index']; P = a['P'][-1].copy()
        # Relative sibling matrices only, portable when moved as a study.
        provenance = {'source_matrix':Path(source).parent.name,'source_case':Path(source).name,
                      'source_frame':len(m['frames'])-1,'source_load_index':offset,
                      'source_sha256':{f:digest(Path(source)/f) for f in ['history.npz','history.json']}}
    start = time.monotonic()
    for i in range(offset,len(c.area_excess)):
        initial = P.copy()
        if i==1 and source is None:
            initial[:,2] += fields['noise_applied_z']
        lam = fields['face_lambda_schedule'][i]
        P,grad,stop,trace = relax(sheet,initial,lam,OPTIONS)
        cert = certificate(mesh,P)
        valid = stop['force_converged'] and cert['status']=='certified_no_intersection'
        rec = {'load_index':i,'area_excess':c.area_excess[i],
               'growth_amplitude':float(fields['growth_amplitudes'][i]),
               'target_area':float(fields['target_area_schedule'][i]),
               'target_area_ratio':float(fields['target_area_schedule'][i]/fields['face_area0'].sum()),
               'solver':stop,'ear_observation':measure(c,mesh,P),'ear_geometry':cert,
               'display_valid':valid,'invalid_reasons':([] if stop['force_converged'] else ['force_not_converged'])+
               ([] if cert['status']=='certified_no_intersection' else ['intersection_unresolved']),
               'stability':'not_assessed'}
        h.append(P,initial,lam,grad,rec,trace)
        print(path.name,i,stop['message'],f"force={stop['free_gradient_inf']:.3g}",
              cert['status'],f"eig={rec['ear_observation']['quadratic_eigenvalues']}",flush=True)
        if not stop['force_converged']:
            break
    extra = {'contract':'folds.attachment/1','seconds':time.monotonic()-start,
             'provenance':provenance,'solver_options':asdict(OPTIONS),
             'energy':'folds.energy.Sheet; unweighted beta; no contact/gravity/natural curvature',
             'perturbation':c.noise_policy,'restart_policy':'once from original failed terminal; no additional noise'}
    h.save(path,extra=extra)
    np.savez_compressed(path/'inputs.npz',**fields)
    browser = {'schema':'folds.attachment.browser/1','config':c.dictionary(),
               'X':mesh.X.tolist(),'F':mesh.F.tolist(),'fixed':mesh.fixed.tolist(),
               'fixed_positions':mesh.fixed_positions.tolist(),'rim':mesh.boundaries['rim'].tolist(),
               **{k:v.tolist() for k,v in fields.items()},
               'P':np.asarray(h.frames).tolist(),'face_lambda':np.asarray(h.lambdas).tolist(),
               'frames':h.records,'provenance':provenance,'source_history':'history.npz'}
    (path/'trajectory.json').write_text(json.dumps(browser,separators=(',',':'),allow_nan=False)+'\n')
    return {'case':path.name,'config':c.dictionary(),'frames':h.records,'seconds':time.monotonic()-start}


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--matrix',choices=['primary','controls','diagonal'],default='primary')
    p.add_argument('--case',choices=list(cases()),action='append')
    p.add_argument('--resume-from',type=Path)
    args = p.parse_args(); args.out.mkdir(parents=True,exist_ok=False)
    selected = args.case or list(cases(args.matrix)); matrix = cases()
    if args.resume_from:
        old = json.loads((args.resume_from/'index.json').read_text())
        failed = {x['case'] for x in old['cases'] if not x['frames'][-1]['solver']['force_converged']}
        selected = [n for n in selected if n in failed]
    rows = [run_case(matrix[n],args.out/n,args.resume_from/n if args.resume_from else None) for n in selected]
    (args.out/'index.json').write_text(json.dumps({'schema':'folds.attachment.matrix/1','cases':rows},indent=2)+'\n')

if __name__=='__main__':
    main()
