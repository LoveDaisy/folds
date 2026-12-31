"""Recompute inputs, actual loading, forces, metrics and static certificates."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import numpy as np
from folds.energy import Sheet
from folds.history import load
from folds.geometry import projection_certificate
from experiments.ear.audit import check, same, audit_study as audit_ear
from experiments.ear.run import OPTIONS
from .model import cases, inputs, measure
from .run import certificate, digest


def independent_fields(c,mesh):
    """Different chain: edge multiplicities, clipped scalar projections, bisection.

    No calls to ear.fields/growth/segment_distance or attachment.inputs.
    """
    X,F = mesh.X,mesh.F
    edges,counts = np.unique(np.sort(np.concatenate([F[:,[0,1]],F[:,[1,2]],F[:,[2,0]]]),axis=1),axis=0,return_counts=True)
    boundary = edges[counts==1]
    actual = (abs(X[:,1])<1e-14) & (abs(X[:,0])<=c.attachment+1e-12)
    reference = (abs(X[:,1])<1e-14) & (abs(X[:,0])<=c.growth_attachment+1e-12)
    excluded = reference[boundary].all(1)
    centroids = X[F].mean(1)
    d = np.full(len(F),np.inf)
    for a,b in boundary[~excluded]:
        v = X[b]-X[a]; t = np.clip((centroids-X[a])@v/(v@v),0,1)
        d = np.minimum(d,np.sqrt(np.sum((centroids-X[a]-t[:,None]*v)**2,axis=1)))
    u,v = X[F[:,1]]-X[F[:,0]],X[F[:,2]]-X[F[:,0]]
    area = (u[:,0]*v[:,1]-u[:,1]*v[:,0])/2
    profile = np.exp(-d/c.width)
    multipliers=[]
    for q in c.area_excess:
        low,high = 0.,10.
        for _ in range(80):
            mid = (low+high)/2
            if np.sum(area*np.expm1(2*mid*profile)) > q*area.sum():
                high=mid
            else:
                low=mid
        multipliers.append(np.exp(((low+high)/2 if q else 0)*profile))
    return area,d,actual,reference,np.asarray(multipliers),boundary,excluded


def edge_set(edges):
    return set(map(tuple,np.sort(np.asarray(edges).reshape(-1,2),axis=1)))


def audit_matrix(root,geometry=True):
    root=Path(root).resolve()
    index=json.loads((root/'index.json').read_text())
    check(index['schema']=='folds.attachment.matrix/1','matrix schema')
    names=[x['case'] for x in index['cases']]
    check(len(names)==len(set(names)),'duplicate case')
    check(set(p.name for p in root.iterdir() if p.is_dir())==set(names),'case directories')
    result={'cases':len(names),'frames':0,'failed_frames':0,'uncertified_frames':0,
            'geometry_recomputed':geometry,'max_area_error':0.,'max_independent_lambda_error':0.,
            'stability':'not_assessed'}
    for item in index['cases']:
        name=item['case']; path=root/name
        check(name in cases(),'known case')
        c=cases()[name]; mesh,expected=inputs(c)
        a,m=load(path); browser=json.loads((path/'trajectory.json').read_text())
        same(m['config'],c.dictionary(),name+' config')
        check(item['config']==m['config'] and item['frames']==m['frames'],name+' index')
        check(browser['config']==m['config'] and browser['frames']==m['frames'],name+' browser metadata')
        check(browser['schema']=='folds.attachment.browser/1',name+' browser schema')
        check(m['extra']['solver_options']==asdict(OPTIONS),name+' solver contract')
        check(m['extra']['contract']=='folds.attachment/1',name+' contract')
        with np.load(path/'inputs.npz',allow_pickle=False) as f:
            check(set(f.files)==set(expected),name+' field inventory')
            stored={k:f[k] for k in f.files}
        for key,value in expected.items():
            check(np.array_equal(stored[key],value),name+' input '+key)
            check(np.array_equal(browser[key],value),name+' browser '+key)
        for key,value in {'X':mesh.X,'F':mesh.F,'fixed':mesh.fixed,'fixed_positions':mesh.fixed_positions}.items():
            check(np.array_equal(a[key],value),name+' mesh '+key)
            check(np.array_equal(browser[key],value),name+' browser mesh '+key)
        for key,value in mesh.boundaries.items():
            check(np.array_equal(a['boundary_'+key],value),name+' boundary '+key)
        check(np.array_equal(browser['rim'],mesh.boundaries['rim']),name+' rim')
        area,d,fixed,reference,lam_schedule,boundary,excluded=independent_fields(c,mesh)
        check(np.allclose(stored['face_area0'],area,atol=2e-17,rtol=2e-14),name+' independent areas')
        check(np.allclose(stored['face_distance'],d,atol=3e-16,rtol=2e-14),name+' independent distances')
        check(np.array_equal(stored['fixed_mask'],fixed),name+' independent fixed mask')
        check(np.array_equal(stored['growth_reference_fixed_mask'],reference),name+' independent growth mask')
        check(edge_set(stored['growth_reference_edges'])==edge_set(boundary[~excluded]),name+' independent growth edges')
        check(edge_set(stored['growth_excluded_edges'])==edge_set(boundary[excluded]),name+' independent excluded edges')
        actual_excluded=fixed[boundary].all(1)
        check(edge_set(stored['free_edges'])==edge_set(boundary[~actual_excluded]),name+' independent free edges')
        check(edge_set(stored['fixed_edges'])==edge_set(boundary[actual_excluded]),name+' independent attached edges')
        error=float(np.max(abs(stored['face_lambda_schedule']-lam_schedule)))
        result['max_independent_lambda_error']=max(result['max_independent_lambda_error'],error)
        check(error<3e-14,name+' independent growth')
        ratio=stored['face_lambda_schedule']**2@area/area.sum()
        err=float(np.max(abs(ratio-1-np.asarray(c.area_excess))))
        result['max_area_error']=max(result['max_area_error'],err)
        check(err<1e-13,name+' all-step target area matching')
        check(np.array_equal(stored['noise_full_z'],c.mirror*np.random.default_rng(c.seed).normal(0,c.noise_sigma,len(mesh.X))),name+' material noise')
        provenance=m['extra']['provenance']; check(browser['provenance']==provenance,name+' provenance')
        offset=0; initial=mesh.flat()
        if provenance:
            check(Path(provenance['source_matrix']).name==provenance['source_matrix'],name+' portable source')
            check(provenance['source_case']==name,name+' restart case')
            source=root.parent/provenance['source_matrix']/name
            sa,sm=load(source)
            check(not sm['extra']['provenance'],name+' only one restart')
            check(sm['config']==m['config'],name+' restart config')
            check(not sm['frames'][-1]['solver']['force_converged'],name+' failed source')
            check(provenance['source_frame']==len(sm['frames'])-1,name+' source terminal frame')
            offset=sm['frames'][-1]['load_index']
            check(provenance['source_load_index']==offset,name+' source load')
            check(provenance['source_sha256']=={f:digest(source/f) for f in ['history.npz','history.json']},name+' source hash')
            initial=sa['P'][-1].copy()
        records=m['frames']; t=len(records)
        check(0<t<=len(c.area_excess)-offset,name+' frame count')
        for key,shape in {'P':(t,len(mesh.X),3),'initial':(t,len(mesh.X),3),
                          'gradient':(t,len(mesh.X),3),'face_lambda':(t,len(mesh.F))}.items():
            check(a[key].shape==shape and np.isfinite(a[key]).all(),name+' array '+key)
        for key in ['P','face_lambda']:
            check(np.array_equal(browser[key],a[key]),name+' browser '+key)
        sheet=Sheet(mesh,c.beta)
        for j,r in enumerate(records):
            i=j+offset; P=a['P'][j]; lam=a['face_lambda'][j]
            check(r['load_index']==i and r['area_excess']==c.area_excess[i],name+' load index')
            if j: initial=a['P'][j-1].copy()
            if i==1 and not provenance: initial[:,2]+=stored['noise_applied_z']
            check(np.array_equal(a['initial'][j],initial),name+' actual loading path')
            check(np.array_equal(P[mesh.fixed],mesh.fixed_positions),name+' fixed coordinates')
            check(np.array_equal(lam,stored['face_lambda_schedule'][i]),name+' actual growth')
            same(r['target_area'],float(area@lam**2),name+' actual area target')
            same(r['target_area_ratio'],float(area@lam**2/area.sum()),name+' area ratio')
            same(r['growth_amplitude'],float(stored['growth_amplitudes'][i]),name+' growth amplitude')
            es,eb,grad=sheet.evaluate(P,lam); force=float(abs(grad[mesh.free]).max())
            check(np.allclose(grad,a['gradient'][j],atol=1e-14,rtol=1e-12),name+' gradient')
            stop=r['solver']
            same(stop['energy_stretch'],es,name+' stretching'); same(stop['energy_bend'],eb,name+' bending')
            same(stop['free_gradient_inf'],force,name+' force')
            check(stop['options']==asdict(OPTIONS),name+' options')
            check(stop['force_converged']==(force<=OPTIONS.gradient_accept),name+' force claim')
            check(stop['equilibrium_claim']==('first_order_only' if force<=OPTIONS.gradient_accept else 'unverified'),name+' equilibrium claim')
            trace=a[f'iteration_trace_{j}']
            check(trace.shape==(stop['iterations'],3) and np.isfinite(trace).all(),name+' iteration trace')
            if len(trace): check(np.allclose(trace[-1],[es,eb,force],atol=1e-13,rtol=1e-10),name+' trace endpoint')
            same(r['ear_observation'],measure(c,mesh,P),name+' observations')
            check(r['stability']=='not_assessed' and r['validity']['stability']=='not_assessed',name+' no stability inflation')
            check(r['validity']['finite'] and r['validity']['fixed_position_error']==0 and r['validity']['contact']=='not_modeled',name+' validity')
            if geometry:
                check(r['ear_geometry']==certificate(mesh,P),name+' static certificate')
                check(r['geometry']==projection_certificate(mesh,P),name+' lab projection')
            certified=r['ear_geometry']['status']=='certified_no_intersection'
            check(r['display_valid']==(force<=OPTIONS.gradient_accept and certified),name+' display claim')
            reasons=([] if force<=OPTIONS.gradient_accept else ['force_not_converged'])+([] if certified else ['intersection_unresolved'])
            check(r['invalid_reasons']==reasons,name+' invalid reasons')
            result['frames']+=1; result['failed_frames']+=int(not stop['force_converged'])
            result['uncertified_frames']+=int(not certified)
            if not stop['force_converged']: check(j==t-1,name+' continue after failure')
        check(t==len(c.area_excess)-offset or not records[-1]['solver']['force_converged'],name+' unexplained truncation')
    return result


def audit(root,geometry=True):
    root=Path(root).resolve()
    if (root/'index.json').exists(): return audit_matrix(root,geometry)
    study=json.loads((root/'study.json').read_text())
    check(study['schema']=='folds.attachment.study/1','study schema')
    from .rebuild import STUDY
    check(study==STUDY,'study roster and matrix roles')
    check({p.name for p in root.iterdir() if p.is_dir()}=={s['directory'] for s in STUDY['matrices']},'study directories')
    reports={}; loaded={}
    for spec in study['matrices']:
        directory=spec['directory']; matrix=root/directory
        reports[directory]=audit_matrix(matrix,geometry)
        index=json.loads((matrix/'index.json').read_text())
        names={item['case'] for item in index['cases']}
        if 'restart_of' in spec:
            original=json.loads((root/spec['restart_of']/'index.json').read_text())
            expected={x['case'] for x in original['cases'] if not x['frames'][-1]['solver']['force_converged']}
        else: expected=set(cases(spec['matrix']))
        check(names==expected,directory+' complete roster')
        for name in names: loaded[(directory,name)]=load(matrix/name)
    # Cross-input invariants are asserted on actual archived fields, not just configs.
    invariants=[]
    for group in ['v1','controls-v1','diagonal-v1']:
        suffixes=[''] if group=='v1' else ['-mirror','-seed43'] if group=='controls-v1' else ['-diagonal']
        for suffix in suffixes:
            fields={n:dict(np.load(root/group/(n+suffix)/'inputs.npz',allow_pickle=False)) for n in cases('primary')}
            for g in ['G05','G10']:
                a,b=fields['F05-'+g],fields['F10-'+g]
                for k in ['noise_full_z','face_distance','face_lambda_schedule','target_area_schedule','growth_reference_fixed_mask']:
                    check(np.array_equal(a[k],b[k]),group+' pin-independent '+k)
                common=~a['fixed_mask'] & ~b['fixed_mask']
                check(np.array_equal(a['noise_applied_z'][common],b['noise_applied_z'][common]),group+' common material noise')
            for f in ['F05','F10']:
                a,b=fields[f+'-G05'],fields[f+'-G10']
                for k in ['fixed_mask','noise_full_z','noise_applied_z']:
                    check(np.array_equal(a[k],b[k]),group+' partition-independent '+k)
            invariants.append(group+suffix)
    mirrors={}
    for name in cases('primary'):
        values=[]
        for group,mg in [('v1','controls-v1'),('restarts-v1','control-restarts-v1')]:
            if (group,name) not in loaded or (mg,name+'-mirror') not in loaded: continue
            a,ma=loaded[(group,name)]; b,mb=loaded[(mg,name+'-mirror')]
            check([r['load_index'] for r in ma['frames']]==[r['load_index'] for r in mb['frames']],name+' mirror loads')
            reflected=a['P'].copy(); reflected[:,:,2]*=-1
            values.append(float(np.max(abs(reflected-b['P']))))
        mirrors[name]=max(values)
    # Descriptive errors are reported, not used as shape-selection gates.
    from .summarize import summarize
    check(json.loads((root.parent/'comparison.json').read_text())==summarize(root),'comparison reconstruction')
    manifest=root.parent/'manifest.json'
    manifest_checked=False
    if manifest.exists():
        repo=Path(__file__).resolve().parents[2]
        seals=json.loads(manifest.read_text())['sha256']
        for relative,value in seals.items(): check(digest(repo/relative)==value,'manifest '+relative)
        check(set(seals)>={str(p.relative_to(repo)) for p in root.rglob('*') if p.is_file()},'manifest coverage')
        manifest_checked=True
    return {'matrices':reports,'factorial_invariants':invariants,'mirror_max_coordinate_error':mirrors,
            'ear_v1':audit_ear(Path(__file__).resolve().parents[1]/'ear'/'data',geometry),
            'manifest_checked':manifest_checked,'comparison_checked':True,
            'frames':sum(r['frames'] for r in reports.values()),
            'failed_frames':sum(r['failed_frames'] for r in reports.values()),
            'uncertified_frames':sum(r['uncertified_frames'] for r in reports.values())}


def main():
    p=argparse.ArgumentParser(__doc__); p.add_argument('root',type=Path)
    p.add_argument('--skip-geometry',action='store_true',help='development only; final audit recomputes geometry')
    args=p.parse_args(); print(json.dumps(audit(args.root,not args.skip_geometry),indent=2,allow_nan=False))

if __name__=='__main__': main()
