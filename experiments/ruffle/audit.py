"""Rebuild inputs, energies, forces, spectra and certificates from raw archives."""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.linalg import eigh
from folds.energy import Sheet
from folds.ruffle_patch_v2 import PatchSheet
from folds.history import load
from folds.geometry import projection_certificate
from folds.stability import height_hessian, energy_curvature
from .study import make_mesh,inputs,bending_field,sha,write_json,validate_spec
from .report import circle

HISTORICAL=Path(__file__).resolve().parent/'historical-sources'


def verify_source(root,filename,digest):
    """Resolve exact archived source bytes; no hash aliases or executable copies."""
    repo=Path(__file__).resolve().parents[2]
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('invalid source digest')
    source=repo/filename
    if not source.resolve().is_relative_to(repo) or not source.is_file():raise ValueError('invalid source path')
    if sha(source)==digest:return False
    snapshot=Path(root)/'sources'/(digest+'.txt')
    if not snapshot.exists():
        manifest=json.loads((HISTORICAL/'manifest.json').read_text())
        if digest not in manifest.get(filename,[]):raise ValueError('source changed without preserved snapshot: '+filename)
        snapshot=HISTORICAL/(digest+'.txt')
    if not snapshot.is_file() or sha(snapshot)!=digest:raise ValueError('source snapshot hash mismatch: '+filename)
    return True


def check(root,only=None,output=None):
    root=Path(root);checker_digest=sha(Path(__file__));spec=json.loads((root/'spec.json').read_text());validate_spec(spec)
    index=json.loads((root/'index.json').read_text());byid={r['id']:r for r in index['runs']}
    if len(byid)!=len(index['runs']) or [r['id'] for r in index['runs']]!=[r['id'] for r in spec['runs']]:raise ValueError('run identities/order mismatch')
    raw=np.frombuffer((root/'geometry.bin').read_bytes(),dtype='<f8')
    if sha(root/'geometry.bin')!=index['geometry_sha256']:raise ValueError('viewer bytes hash')
    requested=set(only) if only is not None else set(byid)
    if not requested or not requested<=set(byid):raise ValueError('unknown or empty audit selection')
    expected_offset=0;offsets={}
    for entry in index['runs']:
        offsets[entry['id']]=expected_offset
        expected_offset+=(entry['viewer']['frames']+1)*entry['viewer']['vertices']*3
    if len(raw)!=expected_offset:raise ValueError('viewer binary layout size')
    rows=[]
    for r in spec['runs']:
        if r['id'] not in requested:continue
        name=r['id'];entry=byid[name];path=root/entry['archive'];a,meta=load(path);mesh=make_mesh(r['mesh'])
        for key,value in r.items():
            if meta['config'].get(key)!=value:raise ValueError(name+' config/spec mismatch: '+key)
        for key,expected in [('X',mesh.X),('F',mesh.F),('fixed',mesh.fixed),('fixed_positions',mesh.fixed_positions),('material_angles',mesh.material_angles)]:np.testing.assert_array_equal(a[key],expected,err_msg=name+' '+key)
        for name_,digest in entry['sha256'].items():
            if sha(path/name_)!=digest:raise ValueError(name+' archive hash')
        historical_sources=[]
        for filename,digest in meta['config']['code_sha256'].items():
            if verify_source(root,filename,digest):historical_sources.append(filename)
        coefficient=r['coefficient']*(bending_field(mesh,**r['bending_field']) if r.get('bending_field') else 1.)
        cls=Sheet if r['model']=='legacy' else PatchSheet;sheet=cls(mesh,coefficient)
        with np.load(path/'bending.npz',allow_pickle=False) as field:np.testing.assert_array_equal(field['kappa'],np.broadcast_to(coefficient,(len(mesh.X),)))
        count=len(a['P'])
        if not count or count!=len(meta['frames']) or count!=len(entry['frames']) or any(len(a[k])!=count for k in ('initial','face_lambda','gradient')):raise ValueError(name+' frame cardinality')
        if count!=len(r['loads']) and not (count<len(r['loads']) and (meta['frames'][-1].get('failure') or not meta['frames'][-1]['solver']['force_converged'])):raise ValueError(name+' unexplained incomplete history')
        viewer=entry['viewer']
        if viewer['vertices']!=len(mesh.X) or viewer['frames']!=count or viewer['offset_float64']!=offsets[name]:raise ValueError(name+' viewer layout')
        np.testing.assert_array_equal(viewer['faces'],mesh.F);np.testing.assert_array_equal(viewer['outer'],mesh.boundaries['outer']);np.testing.assert_array_equal(viewer['fixed'],mesh.fixed)
        start=offsets[name];np.testing.assert_array_equal(raw[start:start+len(mesh.X)*3].reshape(-1,3),np.c_[mesh.X,np.zeros(len(mesh.X))])
        np.testing.assert_array_equal(a['initial'][0],mesh.flat())
        n=r['mesh']['n'];per=[];rng=np.random.default_rng(r['seed'])
        with np.load(path/'preflight.npz',allow_pickle=False) as pre:
            for i,(P,f) in enumerate(zip(a['P'],meta['frames'])):
                if entry['frames'][i]['frame']!=i:raise ValueError(name+' displayed frame ID')
                lam,loading=inputs(mesh,r['loads'][i],**r['growth']);np.testing.assert_array_equal(a['face_lambda'][i],lam)
                for key,value in loading.items():
                    np.testing.assert_allclose(f[key],value,atol=1e-13,rtol=1e-12)
                    if key in entry['frames'][i]:np.testing.assert_allclose(entry['frames'][i][key],value,atol=1e-13,rtol=1e-12)
                if f['validity']['stability']!='not_assessed' or entry['frames'][i]['stability']!='not_assessed':raise ValueError(name+' unsupported stability claim')
                np.testing.assert_array_equal(P[mesh.fixed],mesh.fixed_positions)
                es,eb,g=sheet.evaluate(P,lam);force=float(abs(g[mesh.free]).max())
                np.testing.assert_allclose([es,eb],[f['solver']['energy_stretch'],f['solver']['energy_bend']],atol=2e-13,rtol=1e-9)
                np.testing.assert_allclose(g,a['gradient'][i],atol=2e-11,rtol=1e-7)
                np.testing.assert_allclose(force,f['solver']['free_gradient_inf'],atol=2e-11,rtol=1e-6)
                observed=circle(P[mesh.boundaries['outer'],2])
                np.testing.assert_allclose(f['observation']['rim_rms'],observed['rms'],atol=1e-13)
                rim_z=P[mesh.boundaries['outer'],2];amplitude=abs(np.fft.rfft(rim_z-rim_z.mean()))
                expected_k=int(amplitude[1:].argmax()+1) if observed['rms']>=meta['config']['visibility_threshold'] else None
                if f['observation']['visible_k']!=expected_k:raise ValueError(name+' rendered observation label')
                geom=projection_certificate(mesh,P)
                if f.get('projection_geometry') is not None and f['projection_geometry']!=geom:raise ValueError(name+' projection diagnostic')
                if geom['status']=='unknown':
                    from experiments.ear.collision import spatial_certificate
                    geom=spatial_certificate(mesh,P)
                if geom!=f['geometry'] or geom!=entry['frames'][i]['geometry']:raise ValueError(name+' geometry mismatch')
                usable=force<=f['solver']['options']['gradient_accept'] and geom['status']=='certified_no_intersection'
                if bool(usable)!=entry['frames'][i]['usable']:raise ValueError(name+' usability mismatch')
                for j in range(r['mesh']['m']+1):
                    obs=circle(P[j*n:(j+1)*n,2]);stored=entry['frames'][i]['radial'][j]
                    if stored['radial_index']!=j:raise ValueError(name+' material circle ID')
                    np.testing.assert_array_equal(stored['vertex_ids'],np.arange(j*n,(j+1)*n))
                    np.testing.assert_allclose(stored['material_radius'],np.linalg.norm(mesh.X[j*n]),atol=1e-13)
                    for key,value in obs.items():
                        if value is None:
                            if stored[key] is not None:raise ValueError(name+' spectral null mismatch')
                        else:np.testing.assert_allclose(stored[key],value,atol=1e-13)
                eigen_min=None
                if f.get('preflight'):
                    pp=pre[f'p{i}_P'];vectors=pre[f'p{i}_vectors'];record=f['preflight']
                    H=height_hessian(sheet,pp,lam) if r['model']=='legacy' else sheet.height_hessian(pp,lam)
                    _,_,planar_g=sheet.evaluate(pp,lam)
                    np.testing.assert_allclose(planar_g,pre[f'p{i}_gradient'],atol=2e-11,rtol=1e-7)
                    if np.max(abs(planar_g[mesh.free]))>record['solver']['options']['gradient_accept']:raise ValueError(name+' planar preflight force')
                    np.testing.assert_allclose(pre[f'p{i}_values'],record['eigenvalues'],atol=1e-13)
                    np.testing.assert_allclose(vectors.T@vectors,np.eye(vectors.shape[1]),atol=2e-10)
                    np.testing.assert_allclose(H@vectors,vectors*np.array(record['eigenvalues'])[None,:],atol=2e-9,rtol=1e-7)
                    # Independent driver and full lowest-prefix search, not just supplied residuals.
                    vals=eigh(H.toarray(),subset_by_index=(0,len(record['eigenvalues'])-1),driver='evx',eigvals_only=True)
                    np.testing.assert_allclose(vals,record['eigenvalues'],atol=2e-10,rtol=1e-7)
                    curves=energy_curvature(sheet,pp,lam,vectors[:,0])
                    np.testing.assert_allclose([c['curvature'] for c in curves],[c['curvature'] for c in record['energy_curvature']],atol=2e-9,rtol=1e-5)
                    eigen_min=float(vals[0])
                    if vals[0]<-1e-9:
                        stored_vals=pre[f'p{i}_values'];active=np.flatnonzero((stored_vals< -1e-9)&(stored_vals<=stored_vals[0]+max(1e-7,.05*abs(stored_vals[0]))))
                        coefficients=rng.normal(size=len(active))
                        np.testing.assert_array_equal(coefficients,f['perturbation']['cluster_coefficients'])
                    if f['perturbation']['status']=='energy_descent':
                        direction=vectors[:,active]@coefficients;direction/=np.linalg.norm(direction)
                        amplitude=r['perturb_rms']*np.sqrt(len(mesh.free))/(2**f['perturbation']['backtracks'])
                        actual_initial=pp.copy();actual_initial[mesh.free,2]+=amplitude*direction
                        np.testing.assert_allclose(a['initial'][i],actual_initial,atol=1e-14,rtol=0)
                        # RMS here includes a possible constant vertical component.
                        actual=np.sqrt(np.mean((a['initial'][i,mesh.free,2]-pp[mesh.free,2])**2))
                        np.testing.assert_allclose(actual,f['perturbation']['actual_free_rms'],atol=1e-13)
                        e0=sum(sheet.evaluate(pp,lam)[:2]);e1=sum(sheet.evaluate(a['initial'][i],lam)[:2])
                        np.testing.assert_allclose(e1-e0,f['perturbation']['delta_energy'],atol=2e-13)
                elif i and not f.get('failure'):
                    np.testing.assert_array_equal(a['initial'][i],a['P'][i-1])
                v=entry['viewer'];offset=v['offset_float64']+(i+1)*v['vertices']*3
                np.testing.assert_array_equal(raw[offset:offset+P.size].reshape(P.shape),P)
                per.append(dict(frame=i,force=force,geometry=geom['status'],usable=bool(usable),preflight_minimum=eigen_min))
        rows.append(dict(id=name,archive_sha256=entry['sha256'],frames=per,historical_sources=historical_sources,stencil=getattr(sheet,'stencil',None)));print('checked',name,flush=True)
    result=dict(schema='ruffle.audit/1',status='passed',scope='full' if requested==set(byid) else 'selected_runs',index_sha256=sha(root/'index.json'),geometry_sha256=sha(root/'geometry.bin'),checker_sha256=checker_digest,selected_run_ids=sorted(requested),runs=rows,total_frames=sum(len(r['frames']) for r in rows),
                criterion='record consistency; no required wave number, sign of energy change, or geometry result',
                limitations='Nonplanar complete spectrum not computed; separate witness probes do not assess stability. Static certificate only. Historical source snapshots are hash checked; physics is recomputed by the current implementation.')
    destination=Path(output) if output is not None else root/'verification.json'
    if output is None and requested!=set(byid):raise ValueError('partial audit needs explicit --out')
    destination.parent.mkdir(parents=True,exist_ok=True);write_json(destination,result);return result


def combine(root,paths):
    root=Path(root);index=json.loads((root/'index.json').read_text());expected={r['id']:r for r in index['runs']}
    seen=set();rows=[];receipts={}
    for path in paths:
        result=json.loads(Path(path).read_text())
        if result['status']!='passed' or result['index_sha256']!=sha(root/'index.json') or result['geometry_sha256']!=sha(root/'geometry.bin') or result['checker_sha256']!=sha(Path(__file__)):
            raise ValueError('partition not bound to current checker/index/geometry')
        ids=set(result['selected_run_ids'])
        if seen&ids or ids!={r['id'] for r in result['runs']}:raise ValueError('duplicate or inconsistent partition coverage')
        for row in result['runs']:
            if row['id'] not in expected or row['archive_sha256']!=expected[row['id']]['sha256']:raise ValueError('partition archive binding')
            entry=expected[row['id']]
            if [f['frame'] for f in row['frames']]!=list(range(len(entry['frames']))):raise ValueError('partition frame coverage')
            for filename,digest in row['archive_sha256'].items():
                if sha(root/entry['archive']/filename)!=digest:raise ValueError('archive changed after audit')
        seen.update(ids);rows.extend(result['runs']);receipts[Path(path).name]=sha(path)
    if seen!=set(expected):raise ValueError('incomplete audit coverage')
    result=dict(schema='ruffle.audit/1',status='passed',scope='full',execution='disjoint independent partitions',
                index_sha256=sha(root/'index.json'),geometry_sha256=sha(root/'geometry.bin'),checker_sha256=sha(Path(__file__)),
                partitions=receipts,runs=rows,total_frames=sum(len(r['frames']) for r in rows),
                limitations='Static zero thickness only; no swept-step/contact response or nonplanar stability assessment')
    write_json(root/'verification.json',result);return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--only',nargs='+');p.add_argument('--out',type=Path);p.add_argument('--combine',nargs='+',type=Path)
    args=p.parse_args()
    if args.combine:combine(args.root,args.combine)
    else:check(args.root,args.only,args.out)
