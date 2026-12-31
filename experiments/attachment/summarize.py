"""Load-matched rows, factorial effects, legacy input/path checks; no shape gate."""
import argparse
import json
from pathlib import Path
import numpy as np
from folds.history import load
from experiments.ear.model import Config as EarConfig, make_mesh, growth, fields
from .model import cases, inputs
from .run import digest


def select(original,restart,q):
    candidates=[(label,i,r) for label,item in [('original',original),('restart',restart)] if item
                for i,r in enumerate(item['frames']) if r['area_excess']==q]
    valid=[x for x in candidates if x[2]['display_valid']]
    return (valid or candidates or [(None,None,None)])[0]


def row(name,q,original,restart,original_directory,restart_directory):
    source,i,r=select(original,restart,q)
    result={'case':name,'area_excess':q,'source':source,'frame':i,
            'directory':(restart_directory if source=='restart' else original_directory) if source else None,
            'display_valid':bool(r and r['display_valid'])}
    if r:
        result.update({k:r['ear_observation'][k] for k in [
            'cup_depth','quadratic_eigenvalues','bowl_same_sign','rim_residual_rms',
            'rim_dihedral_rms_deg','interior_dihedral_rms_deg','common_band_dihedral_rms_deg',
            'common_interior_dihedral_rms_deg','rigid_fit_rotation_deg','actual_area']
            if k in r['ear_observation']})
        result.update(force_inf=r['solver']['free_gradient_inf'],scipy_success=r['solver']['success'],
                      geometry=r['ear_geometry']['status'],invalid_reasons=r['invalid_reasons'],stability=r['stability'])
    else: result['invalid_reasons']=['no_frame_at_this_load']
    return result


def legacy_checks(root,rows):
    ear=Path(__file__).resolve().parents[1]/'ear'/'data'; checks=[]
    for suffix,matrix,oldmatrix,oldsuffix in [
        ('','v1','v1',''),('-mirror','controls-v1','v1','-mirror'),
        ('-seed43','controls-v1','v1','-seed43'),('-diagonal','diagonal-v1','v1','-diagonal')]:
        for base,oldbase in [('F05-G05','narrow'),('F10-G10','narrow-wide-base')]:
            # ear's wide mirror/seed43 live in the separate follow-up matrix.
            om=oldmatrix; oldname=oldbase+oldsuffix
            if base=='F10-G10' and suffix in ('-mirror','-seed43'): om='intervention-v1'
            oldpath=ear/om/oldname
            if not oldpath.exists(): continue
            name=base+suffix; c=cases()[name]; mesh,fi=inputs(c)
            oa,meta=load(oldpath); oldc=EarConfig(**meta['config']); oldmesh=make_mesh(oldc)
            oldlam=np.array([growth(oldmesh,oldc.width,q)[0] for q in oldc.area_excess])
            oldnoise=np.zeros(len(mesh.X)); oldnoise[oldmesh.free]=oldc.mirror*np.random.default_rng(oldc.seed).normal(0,oldc.noise_sigma,len(oldmesh.free))
            common=np.intersect1d(mesh.free,oldmesh.free)
            continuation='intervention-continuations-v1' if om=='intervention-v1' else 'continuations-v1'
            rp=ear/continuation/oldname
            restart=load(rp)[1] if rp.exists() else None
            different={k:{'attachment':v,'ear':meta['config'].get(k)} for k,v in json.loads(json.dumps(c.dictionary())).items()
                       if v!=meta['config'].get(k)}
            oldrows=[]
            for q in c.area_excess:
                source,i,r=select(meta,restart,q)
                nr=next(x for x in rows if x['case']==name and x['area_excess']==q)
                oldrows.append({'area_excess':q,'source':source,'directory':continuation if source=='restart' else om,
                                'frame':i,'display_valid':bool(r and r['display_valid']),
                                'attachment_source':nr['source'],'attachment_valid':nr['display_valid'],
                                'ear_observation':r['ear_observation'] if r else None})
            checks.append({'case':name,'ear_case':oldname,'ear_original_directory':om,
                'ear_source_sha256':{f:digest(oldpath/f) for f in ['history.npz','history.json']},
                'ear_restart_sha256':{f:digest(rp/f) for f in ['history.npz','history.json']} if rp.exists() else {},
                'different_config_fields':different,'material_points_equal':bool(np.array_equal(oa['X'],mesh.X)),
                'triangles_equal':bool(np.array_equal(oa['F'],mesh.F)),
                'fixed_equal':bool(np.array_equal(oa['fixed'],mesh.fixed)),
                'growth_distance_max_error':float(abs(fields(oldmesh)[1]-fi['face_distance']).max()),
                'lambda_schedule_max_error':float(abs(oldlam-fi['face_lambda_schedule']).max()),
                'target_area_max_error':float(abs(oldlam**2@fi['face_area0']-fi['target_area_schedule']).max()),
                'common_free_noise_max_difference':float(abs(oldnoise[common]-fi['noise_applied_z'][common]).max()),
                'noise_equal':bool(np.array_equal(oldnoise,fi['noise_applied_z'])),
                'old_noise_policy':'draw only mesh.free in index order',
                'new_noise_policy':c.noise_policy,'solver_options_equal':meta['frames'][0]['solver']['options']==json.loads((root/matrix/name/'history.json').read_text())['frames'][0]['solver']['options'],
                'loads':oldrows})
    return checks


def summarize(root):
    root=Path(root); study=json.loads((root/'study.json').read_text()); rows=[]; failures=[]
    for spec in study['matrices']:
        if 'restart_of' in spec: continue
        directory=spec['directory']; originals=json.loads((root/directory/'index.json').read_text())['cases']
        restspec=next((s for s in study['matrices'] if s.get('restart_of')==directory),None)
        rd=restspec['directory'] if restspec else None
        restarts={} if not rd else {x['case']:x for x in json.loads((root/rd/'index.json').read_text())['cases']}
        for original in originals:
            name=original['case']; restart=restarts.get(name)
            for q in original['config']['area_excess']: rows.append(row(name,q,original,restart,directory,rd))
            for label,case in [('original',original),('restart',restart)]:
                if case:
                    for i,r in enumerate(case['frames']):
                        if not r['display_valid']:
                            failures.append({'case':name,'source':label,'directory':rd if label=='restart' else directory,
                                             'frame':i,'area_excess':r['area_excess'],
                                             'invalid_reasons':r['invalid_reasons'],'solver':r['solver'],
                                             'geometry':r['ear_geometry']['status']})
    factorial=[]
    for suffix in ['','-mirror','-seed43','-diagonal']:
        for q in cases()['F05-G05'].area_excess:
            r={n:next(x for x in rows if x['case']==n+suffix and x['area_excess']==q) for n in cases('primary')}
            common=all(x['display_valid'] for x in r.values())
            f={'variant':suffix or 'seed7','area_excess':q,'all_four_valid':common,
               'same_sign':{n:x.get('bowl_same_sign') if x['display_valid'] else None for n,x in r.items()}}
            if common:
                f['effects']={}
                for key in ['rim_residual_rms','common_band_dihedral_rms_deg','cup_depth']:
                    a,b,c,d=[r[n][key] for n in ['F05-G05','F05-G10','F10-G05','F10-G10']]
                    f['effects'][key]={'pin_at_G05':c-a,'pin_at_G10':d-b,
                                      'growth_at_F05':b-a,'growth_at_F10':d-c,
                                      'interaction':d-c-b+a}
            factorial.append(f)
    redistribution=[]
    for name,c in cases('primary').items():
        mesh,fi=inputs(c); centers=mesh.X[mesh.F].mean(1)
        base=(abs(centers[:,0])<=.5) & (centers[:,1]<=.125)
        for i,q in enumerate(c.area_excess):
            added=fi['face_area0']*(fi['face_lambda_schedule'][i]**2-1)
            redistribution.append({'case':name,'area_excess':q,'base_region':'|face-centroid x|<=.5 and y<=.125',
                'base_material_area':float(fi['face_area0'][base].sum()),
                'base_added_natural_area':float(added[base].sum()),
                'total_added_natural_area':float(added.sum()),
                'base_mean_lambda':float(np.average(fi['face_lambda_schedule'][i,base],weights=fi['face_area0'][base]))})
    return {'schema':'folds.attachment.comparison/1','rows':rows,'failed_or_uncertified_frames':failures,
            'factorial':factorial,'input_redistribution':redistribution,'legacy_input_path_checks':legacy_checks(root,rows)}


def main():
    p=argparse.ArgumentParser(__doc__); p.add_argument('root',type=Path); p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    with args.out.open('x') as f: f.write(json.dumps(summarize(args.root),indent=2,allow_nan=False)+'\n')

if __name__=='__main__': main()
