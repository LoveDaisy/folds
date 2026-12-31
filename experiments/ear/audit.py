"""Read-only reconstruction audit. Equality of claims is not a stability proof."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import numpy as np
from folds.energy import Sheet
from folds.history import load
from folds.geometry import projection_certificate
from .model import Config,make_mesh,fields,boundary_edges,growth,observations,align
from .collision import spatial_certificate
from .run import cases,OPTIONS


def check(condition,message):
    if not condition:
        raise ValueError(message)


def same(actual,expected,label):
    if isinstance(expected,dict):
        check(set(actual)==set(expected),label+' keys')
        for k,v in expected.items():
            same(actual[k],v,label+'.'+k)
    elif isinstance(expected,(list,tuple)):
        check(len(actual)==len(expected),label+' length')
        for i,(a,b) in enumerate(zip(actual,expected)):
            same(a,b,label+f'[{i}]')
    elif isinstance(expected,(float,int)) and not isinstance(expected,bool):
        check(np.isclose(actual,expected,atol=2e-10,rtol=2e-8),label+' number')
    else:
        check(actual==expected,label+' value')


def audit(root,geometry=True):
    root=Path(root).resolve()
    index=json.loads((root/'index.json').read_text())
    check(index['schema']=='folds.ear.matrix/1','matrix version')
    expected_cases=cases(); names=[c['case'] for c in index['cases']]
    check(len(names)==len(set(names)) and all(n in expected_cases for n in names),'matrix names')
    check(set(n.name for n in root.iterdir() if n.is_dir())==set(names),'extra/missing case directory')
    counts={'cases':len(names),'frames':0,'failed_frames':0,'uncertified_frames':0,'bowl_frames':0,
            'geometry_recomputed':geometry,'stability':'not_assessed','max_area_ratio_error':0.,
            'max_gradient_error':0.,'mirror_max_coordinate_error':{},'manifest_checked':False}
    loaded={}
    for item in index['cases']:
        name=item['case']; c=expected_cases[name]; path=root/name
        arrays,meta=load(path); mesh=make_mesh(c); sheet=Sheet(mesh,c.beta)
        same(meta['config'],c.dictionary(),name+' config')
        same(item['config'],meta['config'],name+' index config')
        check(item['frames']==meta['frames'],name+' index frames')
        for key,value in {'X':mesh.X,'F':mesh.F,'fixed':mesh.fixed,'fixed_positions':mesh.fixed_positions}.items():
            check(np.array_equal(arrays[key],value),name+' mesh '+key)
        for key,value in mesh.boundaries.items():
            check(np.array_equal(arrays['boundary_'+key],value),name+' boundary '+key)
        t=len(meta['frames']); v=len(mesh.X); f=len(mesh.F)
        offset=meta['extra'].get('restart_load_index',0)
        provenance={}
        if 'restart_load_index' in meta['extra']:
            provenance={k:meta['extra'][k] for k in ['restart_load_index','source_case','source_matrix',
                                                    'source_P','source_record','source_sha256']}
            source=root.parent/provenance['source_matrix']/provenance['source_case']
            source_arrays,source_meta=load(source)
            check('restart_load_index' not in source_meta['extra'],name+' bounded restart')
            check(source_meta['config']==meta['config'],name+' source config')
            check(offset==len(source_meta['frames'])-1,name+' source index')
            check(provenance['source_record']==source_meta['frames'][-1],name+' source record')
            check(not provenance['source_record']['solver']['force_converged'],name+' failed source')
            check(np.array_equal(provenance['source_P'],source_arrays['P'][-1]),name+' source P')
            for file,digest in provenance['source_sha256'].items():
                check(hashlib.sha256((source/file).read_bytes()).hexdigest()==digest,name+' source hash')
        check(0<t<=len(c.area_excess)-offset,name+' frame count')
        for key,shape in {'P':(t,v,3),'initial':(t,v,3),'face_lambda':(t,f),'gradient':(t,v,3)}.items():
            check(arrays[key].shape==shape and np.isfinite(arrays[key]).all(),name+' array '+key)
        browser=json.loads((path/'trajectory.json').read_text())
        check(browser['schema']=='folds.ear.browser/1',name+' browser version')
        check(browser['config']==meta['config'] and browser['frames']==meta['frames'],name+' browser metadata')
        check(browser.get('provenance',{})==provenance,name+' browser provenance')
        for key in ['P','face_lambda','X','F','fixed','fixed_positions']:
            check(np.array_equal(np.asarray(browser[key]),arrays[key]),name+' browser '+key)
        area,d=fields(mesh); free_edges,fixed_edges=boundary_edges(mesh)
        for key,value in {'face_area0':area,'face_distance':d,'free_edges':free_edges,'fixed_edges':fixed_edges,
                          'rim':mesh.boundaries['rim']}.items():
            check(np.array_equal(browser[key],value),name+' browser '+key)
        rng=np.random.default_rng(c.seed)
        for i,rec in enumerate(meta['frames']):
            counts['frames']+=1
            P=arrays['P'][i]
            initial=(np.asarray(provenance['source_P']) if provenance else mesh.flat()) if i==0 else arrays['P'][i-1].copy()
            if i==1 and not provenance:
                initial[mesh.free,2]+=c.mirror*rng.normal(0,c.noise_sigma,len(mesh.free))
            check(np.array_equal(initial,arrays['initial'][i]),name+' actual perturbation')
            check(np.array_equal(P[mesh.fixed],mesh.fixed_positions),name+' fixed positions')
            check(rec['validity']['finite']==bool(np.isfinite(P).all()),name+' finite claim')
            same(rec['validity']['fixed_position_error'],float(np.max(abs(P[mesh.fixed]-mesh.fixed_positions))),name+' fixed error')
            check(rec['validity']['contact']=='not_modeled',name+' contact claim')
            lam,amp=growth(mesh,c.width,c.area_excess[i+offset])
            check(np.array_equal(lam,arrays['face_lambda'][i]),name+' growth')
            ratio=float(np.dot(area,lam**2)/area.sum())
            counts['max_area_ratio_error']=max(counts['max_area_ratio_error'],abs(ratio-1-c.area_excess[i+offset]))
            same(rec['area_excess'],c.area_excess[i+offset],name+' load')
            same(rec['growth_amplitude'],amp,name+' amplitude')
            same(rec['target_area_ratio'],ratio,name+' area ratio')
            same(rec['target_area'],float(np.dot(area,lam**2)),name+' target area')
            es,eb,gradient=sheet.evaluate(P,lam)
            counts['max_gradient_error']=max(counts['max_gradient_error'],float(np.max(abs(gradient-arrays['gradient'][i]))))
            check(np.allclose(gradient,arrays['gradient'][i],atol=1e-14,rtol=1e-12),name+' gradient')
            stop=rec['solver']; force=float(np.max(abs(gradient[mesh.free])))
            same(stop['energy_stretch'],es,name+' Es'); same(stop['energy_bend'],eb,name+' Eb')
            same(stop['free_gradient_inf'],force,name+' force')
            check(stop['force_converged']==(force<=OPTIONS.gradient_accept),name+' force claim')
            check(stop['equilibrium_claim']==('first_order_only' if force<=OPTIONS.gradient_accept else 'unverified'),name+' equilibrium')
            check(stop['options']==asdict(OPTIONS),name+' solver settings')
            trace=arrays[f'iteration_trace_{i}']
            check(trace.shape==(stop['iterations'],3) and np.isfinite(trace).all(),name+' trace')
            if len(trace):
                check(np.allclose(trace[-1],[es,eb,force],atol=1e-13),name+' trace endpoint')
            same(rec['ear_observation'],observations(mesh,P),name+' observations')
            check(rec['stability']=='not_assessed' and rec['validity']['stability']=='not_assessed',name+' no stability inflation')
            cert=rec['ear_geometry']
            if geometry:
                aligned,_,_=align(mesh,P)
                computed=projection_certificate(mesh,aligned)
                if computed['status']!='certified_no_intersection':
                    computed=spatial_certificate(mesh,P)
                check(cert==computed,name+' geometric claim')
                check(rec['geometry']==projection_certificate(mesh,P),name+' lab projection')
            certified=cert['status']=='certified_no_intersection'
            valid=stop['force_converged'] and certified
            check(rec['display_valid']==valid,name+' display validity')
            reasons=([] if stop['force_converged'] else ['force_not_converged'])+([] if certified else ['intersection_unresolved'])
            check(rec['invalid_reasons']==reasons,name+' invalid reasons')
            counts['failed_frames']+=int(not stop['force_converged'])
            counts['uncertified_frames']+=int(not certified)
            counts['bowl_frames']+=int(rec['ear_observation']['bowl_same_sign'])
            if not stop['force_converged']:
                check(i==t-1,name+' stopped after force failure')
        check(t==len(c.area_excess)-offset or not meta['frames'][-1]['solver']['force_converged'],name+' unexplained truncation')
        loaded[name]=(arrays,meta)
    for label in ['narrow','broad']:
        if label in loaded and label+'-mirror' in loaded:
            p=loaded[label][0]['P'].copy(); p[:,:,2]*=-1
            counts['mirror_max_coordinate_error'][label]=float(np.max(abs(p-loaded[label+'-mirror'][0]['P'])))
            check(counts['mirror_max_coordinate_error'][label]<1e-8,label+' mirror reproducibility')
    # Byte identity ties raw data and source code to a portable delivery manifest.
    manifest=root.parent.parent/'manifest.json'
    if manifest.exists():
        m=json.loads(manifest.read_text())
        repo=Path(__file__).resolve().parents[2]
        for relative,digest in m['sha256'].items():
            check(hashlib.sha256((repo/relative).read_bytes()).hexdigest()==digest,'manifest '+relative)
        check(set(m['sha256'])>={str(p.relative_to(repo)) for p in root.rglob('*') if p.is_file()},'manifest data coverage')
        counts['manifest_checked']=True
    return counts


def audit_study(root,geometry=True):
    root=Path(root).resolve()
    study=json.loads((root/'study.json').read_text())
    check(study['schema']=='folds.ear.study/1','study version')
    result={'matrices':{m['directory']:audit(root/m['directory'],geometry) for m in study['matrices']},
            'wide_attachment_mirror_max_error':{}}
    for original,restart,reference,mirrored in [
        ('v1','intervention-v1','narrow-wide-base','narrow-wide-base-mirror'),
        ('continuations-v1','intervention-continuations-v1','narrow-wide-base','narrow-wide-base-mirror')]:
        a,ma=load(root/original/reference); b,mb=load(root/restart/mirrored)
        check([r['area_excess'] for r in ma['frames']]==[r['area_excess'] for r in mb['frames']],
              'wide attachment mirror schedule')
        expected=a['P'].copy(); expected[:,:,2]*=-1
        error=float(np.max(abs(expected-b['P'])))
        check(error<1e-8,'wide attachment mirror coordinates')
        result['wide_attachment_mirror_max_error'][original]=error
    from .summarize import summary
    generated=summary(root/'v1',root/'continuations-v1',root/'intervention-v1',root/'intervention-continuations-v1')
    check(json.loads((root.parent/'comparison.json').read_text())==generated,'comparison reconstruction')
    result['comparison_checked']=True
    result['total_frames']=sum(x['frames'] for x in result['matrices'].values())
    result['failed_frames']=sum(x['failed_frames'] for x in result['matrices'].values())
    result['uncertified_frames']=sum(x['uncertified_frames'] for x in result['matrices'].values())
    return result


def main():
    p=argparse.ArgumentParser(__doc__); p.add_argument('root',type=Path)
    p.add_argument('--skip-geometry',action='store_true')
    args=p.parse_args()
    function=audit if (args.root/'index.json').exists() else audit_study
    print(json.dumps(function(args.root,not args.skip_geometry),indent=2,allow_nan=False))

if __name__=='__main__':
    main()
