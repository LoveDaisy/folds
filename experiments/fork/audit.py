"""Independent input reconstruction, physics, full lineage and export verification."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import numpy as np
from scipy.optimize import brentq
from scipy.linalg import eigh
from folds.history import load,rim_observation
from folds.ruffle_patch_v2 import PatchSheet
from folds.ruffle_check_v1 import independent_energy
from folds.geometry import projection_certificate
from experiments.ruffle.study import make_mesh,bending_field,sha,write_json,REPO,OPTIONS
from folds.stability import unstable_perturbation,energy_curvature
from .report import measure,THRESHOLDS


from .contracts import require, solver_contract, loading_contract
from .production import verify as verify_production


ARCHIVE_FILES={'history.json','history.npz','preflight.npz','bending.npz'}


def input_bindings(root,index):
    """Bind every audited input, and verify the index's complete archive inventory."""
    root=Path(root);bindings={}
    for name in ('spec.json','historical.json','index.json','geometry.bin','production.json'):
        bindings[name]=sha(root/name)
    require(set(index['runs'])=={'common','edge','broad'},'archive identities')
    for arm,entry in index['runs'].items():
        require(entry['archive']=='runs/'+arm,'archive path')
        require(set(entry['source_sha256'])==ARCHIVE_FILES,'archive inventory')
        require({p.name for p in (root/'runs'/arm).iterdir() if p.is_file()}==ARCHIVE_FILES,'actual archive inventory')
        for name,digest in entry['source_sha256'].items():
            key='runs/'+arm+'/'+name;actual=sha(root/key)
            require(actual==digest,'archive changed after export: '+key)
            bindings[key]=actual
    return bindings


def verification_sources(planar=False):
    names=['audit.py','contracts.py','production.py','isolation.py','report.py','run.py','planar.py','historical-identities.json']
    if planar:names.append('audit_planar.py')
    return {name:sha(Path(__file__).with_name(name)) for name in names}


def reconstruct(mesh,q,arm,fork_q):
    """Separate root solve for area, without the production inputs routine."""
    A=np.linalg.det(mesh.X[mesh.F[:,1:]]-mesh.X[mesh.F[:,:1]])/2
    r0=float(np.linalg.norm(mesh.X[mesh.boundaries['inner'][0]]))
    r=np.linalg.norm(mesh.X[mesh.F].mean(axis=1),axis=1)
    rho=np.clip((r-r0)/(1-r0),0,1);wide=rho**3;narrow=rho**32
    wide_q=q if arm=='broad' else min(q,fork_q)
    gb=0. if wide_q==0 else brentq(lambda g:np.sum(A*np.expm1(2*g*wide))-wide_q*A.sum(),0,8,xtol=1e-14)
    ge=0. if q<=wide_q else brentq(lambda g:np.sum(A*np.expm1(2*(gb*wide+g*narrow)))-q*A.sum(),0,8,xtol=1e-14)
    lam=np.exp(gb*wide+ge*narrow)
    return lam,gb,ge,float(np.sum(A*lam**2))


def independent_circle(z,stored):
    # Direct DFT (no FFT) and explicit periodic prominence walks (no find_peaks).
    z=np.asarray(z);n=len(z);k=np.arange(n//2+1)
    f=np.exp(-2j*np.pi*k[:,None]*np.arange(n)/n)@(z-z.mean())/n
    power=2*abs(f)**2;power[0]=0
    if n%2==0:power[-1]/=2
    np.testing.assert_allclose(power,stored['power'],atol=2e-14,rtol=1e-10)
    prominences=[]
    for j in range(n):
        if not (z[j]>z[(j-1)%n] and z[j]>z[(j+1)%n]):continue
        minima=[]
        for sign in (-1,1):
            minimum=z[j]
            for step in range(1,n+1):
                value=z[(j+sign*step)%n]
                if value>z[j]:break
                minimum=min(minimum,value)
            minima.append(minimum)
        prominences.append(z[j]-max(minima))
    for threshold,obs in stored['local_maxima'].items():
        require(sum(p>=float(threshold) for p in prominences)==obs['count'],'independent prominent local maxima')


def check(root,output=None,deep=True):
    root=Path(root);verify_production(root,'fork');spec=json.loads((root/'spec.json').read_text());index=json.loads((root/'index.json').read_text())
    bindings=input_bindings(root,index)
    require(index['thresholds']==THRESHOLDS,'export threshold inventory/order')
    require(spec['schema']=='fork.study/1' and spec['fork_q']==.06 and set(spec['arms'])=={'edge','broad'},'study identity')
    require(spec['common']['model']=='quadratic-patch-natural-v2' and spec['common']['retain_history'] is True,'model/history identity')
    require(spec['common']['growth']==dict(broad_q=.06,broad_p=3,edge_p=32),'common growth definition')
    require(spec['arms']==dict(edge=dict(broad_q=.06,broad_p=3,edge_p=32),broad=dict(broad_q=.12,broad_p=3,edge_p=32)),'branch growth definition')
    schedule=spec['common']['loads']+spec['branch_loads']
    require(schedule[0]==0 and np.isfinite(schedule).all() and (np.diff(schedule)>0).all() and schedule[-1]<=.12,'load schedule')
    raw=np.frombuffer((root/'geometry.bin').read_bytes(),dtype='<f8')
    require(sha(root/'geometry.bin')==index['geometry_sha256'],'export hash')
    common,cm=load(root/'runs/common');prefix=len(common['P']);fork=prefix-1
    require(cm['config']['loads']==spec['common']['loads'],'common schedule')
    require(len(common['P'])==len(spec['common']['loads']) and cm['frames'][-1]['load']==spec['fork_q'],'fork q/cardinality')
    rows=[];loaded={};offset=0;physics_cache={}
    for name in ['common',*spec['arms']]:
        a,meta=load(root/'runs'/name);cfg=meta['config'];mesh=make_mesh(cfg['mesh']);loaded[name]=(a,meta)
        require(meta['software']['scipy']=='1.17.0','unsupported search implementation')
        backend=cfg['backend']
        production=json.loads((root/'production.json').read_text())
        if production['mode']=='production-time':
            requested=production['request']['backend']
            require(requested in ('numpy','native'),'production request backend')
            require(backend['backend']=={'numpy':'numpy-reference','native':'serial-c11-v1'}[requested],'production request backend mismatch')
            require(meta['software']==production['software']|{'folds':meta['software']['folds']},'production software mismatch')
        if backend.get('backend')=='numpy-reference':require(backend==dict(backend='numpy-reference'),'numpy backend identity')
        else:
            require(set(backend)=={'backend','compiler','flags','source_sha256'} and backend['backend']=='serial-c11-v1','native backend identity')
            require(backend['flags']==['-O3','-std=c11','-shared','-fPIC'] and bool(backend['compiler']),'native build identity')
            require(backend['source_sha256']==sha(REPO/'src/folds/ruffle_native_v1.c'),'native source identity')
        source_names={'src/folds/'+n for n in ('ruffle_precondition_v1.py','ruffle_solver_v1.py','ruffle_patch_v2.py','ruffle_native_v1.c','ruffle_native_v1.py','energy.py','mesh.py','solver.py','stability.py','history.py','geometry.py')}|{'experiments/ruffle/study.py','experiments/ear/collision.py','uv.lock'}|({'experiments/fork/run.py'} if name!='common' else set())
        require(set(cfg['code_sha256'])==source_names,'physical source inventory')
        for key in spec['common']:
            if key not in ('id','loads','growth'):require(cfg[key]==spec['common'][key],'inconsistent shared config '+key)
        require(cfg['id']==name and cfg['growth']==(spec['common']['growth'] if name=='common' else spec['arms'][name]),'arm config identity/growth')
        require(cfg['backend']==cm['config']['backend'],'backend differs from common')
        require(cfg['solver']==asdict(OPTIONS),'solver options changed')
        expected_loads=spec['common']['loads']+([] if name=='common' else spec['branch_loads'])
        require(cfg['loads']==expected_loads,'schedule mismatch')
        require(len(a['P'])==len(meta['frames']) and 0<len(a['P'])<=len(expected_loads),'frame cardinality')
        if len(a['P'])<len(expected_loads):require(not meta['frames'][-1]['solver']['force_converged'],'unexplained incomplete path')
        for key in ('X','F','fixed','fixed_positions','material_angles'):
            np.testing.assert_array_equal(a[key],getattr(mesh,key))
        for key,value in mesh.boundaries.items():np.testing.assert_array_equal(a['boundary_'+key],value)
        if name!='common':
            parent=cfg['lineage'];require(parent['parent']=='common' and parent['fork_frame']==fork,'parent identity')
            for ext in ('npz','json'):require(parent['parent_'+ext+'_sha256']==sha(root/f'runs/common/history.{ext}'),'parent hash')
            for key in ('P','initial','face_lambda','gradient'):np.testing.assert_array_equal(a[key][:prefix],common[key])
            require(meta['frames'][:prefix]==cm['frames'],'shared records differ')
            for i in range(prefix):np.testing.assert_array_equal(a[f'iteration_trace_{i}'],common[f'iteration_trace_{i}'])
            require((root/f'runs/{name}/preflight.npz').read_bytes()==(root/'runs/common/preflight.npz').read_bytes(),'preflight inheritance')
        for source,digest in cfg['code_sha256'].items():require(sha(REPO/source)==digest,'source mismatch '+source)
        field=cfg['coefficient']*bending_field(mesh,**cfg['bending_field']);sheet=PatchSheet(mesh,field)
        with np.load(root/f'runs/{name}/bending.npz') as fieldfile:np.testing.assert_array_equal(fieldfile['kappa'],field)
        pre=np.load(root/f'runs/{name}/preflight.npz',allow_pickle=False);rng=np.random.default_rng(cfg['seed'])
        entry=index['runs'][name]
        for file,digest in entry['source_sha256'].items():require(sha(root/'runs'/name/file)==digest,'archive hash')
        require(entry['offset_float64']==offset and entry['vertices']==len(mesh.X),'export offset/size')
        for key in ('P','initial','gradient'):require(a[key].shape==(len(meta['frames']),len(mesh.X),3),'coordinate/gradient shape')
        require(a['face_lambda'].shape==(len(meta['frames']),len(mesh.F)),'lambda shape')
        for i,(P,f) in enumerate(zip(a['P'],meta['frames'])):
            previous=mesh.flat() if i==0 else a['P'][i-1]
            expected_preflight=expected_loads[i]>0 and np.std(previous[mesh.free,2])<1e-5
            require(bool(f['preflight'])==expected_preflight,'preflight stage selection')
            q=expected_loads[i];lam,gb,ge,area=reconstruct(mesh,q,name,spec['fork_q'])
            np.testing.assert_allclose(lam,a['face_lambda'][i],atol=3e-14,rtol=2e-14)
            loading_contract(f,q,name,spec['fork_q'],gb,ge,area,reconstruct(mesh,0,name,spec['fork_q'])[3])
            require(f['stability']=='not_assessed','top-level stability not assessed')
            if i<len(a['P'])-1:require(f['solver']['force_converged'],'continued after failed force')
            np.testing.assert_array_equal(P[mesh.fixed],mesh.fixed_positions)
            np.testing.assert_array_equal(a['initial'][i,mesh.fixed],mesh.fixed_positions)
            if f.get('preflight'):
                pp=pre[f'p{i}_P'];vals=pre[f'p{i}_values'];v=pre[f'p{i}_vectors']
                np.testing.assert_array_equal(pp[:,2],0)
                np.testing.assert_array_equal(pp[mesh.fixed],mesh.fixed_positions)
                require(set(f['preflight'])=={'solver','eigenvalues','residuals','energy_curvature'},'preflight evidence inventory')
                np.testing.assert_array_equal(vals,f['preflight']['eigenvalues'])
                np.testing.assert_allclose(v.T@v,np.eye(v.shape[1]),atol=3e-10)
                pes,peb,pg=sheet.evaluate(pp,a['face_lambda'][i]);ps=f['preflight']['solver']
                np.testing.assert_allclose(pg,pre[f'p{i}_gradient'],atol=3e-11)
                np.testing.assert_allclose([pes,peb,float(abs(pg[mesh.free]).max())],
                    [ps['energy_stretch'],ps['energy_bend'],ps['free_gradient_inf']],atol=3e-11,rtol=1e-7)
                require(ps['options']==cfg['solver'] and ps['planar_constraint'],'preflight solver contract')
                pt=pre[f'p{i}_trace'];require(len(pt)==ps['iterations'],'preflight trace cardinality')
                solver_contract(ps,cfg['solver'],cfg['retain_history'],True,float(abs(pg[mesh.free]).max()),pt,initial_energy=sum(sheet.evaluate(np.c_[previous[:,:2],np.zeros(len(P))],lam)[:2]))
                if len(pt):np.testing.assert_allclose(pt[-1],[pes,peb,float(abs(pg[mesh.free]).max())],atol=3e-11,rtol=1e-7)
                require(np.max(abs(pre[f'p{i}_gradient'][mesh.free]))<=cfg['solver']['gradient_accept'],'planar force')
                if name=='common' and deep:
                    H=sheet.height_hessian(pp,a['face_lambda'][i])
                    eig=eigh(H.toarray(),subset_by_index=(0,len(vals)-1),driver='evx',eigvals_only=True)
                    np.testing.assert_allclose(eig,vals,atol=3e-10,rtol=1e-7)
                    np.testing.assert_allclose(H@v,v*vals,atol=3e-9)
                    np.testing.assert_allclose(np.linalg.norm(H@v-v*vals,axis=0),f['preflight']['residuals'],atol=3e-11)
                    curves=energy_curvature(sheet,pp,a['face_lambda'][i],v[:,0])
                    require(len(curves)==len(f['preflight']['energy_curvature']),'preflight energy probe cardinality')
                    for computed,stored in zip(curves,f['preflight']['energy_curvature']):
                        np.testing.assert_allclose(list(computed.values()),list(stored.values()),atol=3e-9,rtol=1e-5)
                initial,perturb=unstable_perturbation(sheet,pp,a['face_lambda'][i],vals,v,rng,rms=cfg['perturb_rms'])
                np.testing.assert_allclose(initial,a['initial'][i],atol=2e-14,rtol=0)
                if perturb['status']=='energy_descent':
                    np.testing.assert_allclose(perturb['delta_energy'],f['perturbation']['delta_energy'],atol=2e-13)
                    actual=float(np.sqrt(np.mean((initial[mesh.free,2]-pp[mesh.free,2])**2)))
                    np.testing.assert_allclose(actual,f['perturbation']['actual_free_rms'],atol=1e-14)
                    perturb['actual_free_rms']=actual
                require(perturb.keys()==f['perturbation'].keys(),'perturbation fields')
                for key,value in perturb.items():
                    if key in ('delta_energy','actual_free_rms'):np.testing.assert_allclose(value,f['perturbation'][key],atol=2e-13)
                    else:require(value==f['perturbation'][key],'actual perturbation record '+key)
            elif i:
                np.testing.assert_array_equal(a['initial'][i],a['P'][i-1])
                require(f['perturbation']==dict(status='continued_nonplanar'),'unrecorded perturbation')
            else:np.testing.assert_array_equal(a['initial'][i],mesh.flat())
            if name!='common' and i>=prefix:require(f['perturbation']==dict(status='continued_nonplanar') and f['preflight'] is None,'branch reseed')
            if name!='common' and i<prefix:es,eb,g,geom=physics_cache[i]
            else:
                es,eb,g=sheet.evaluate(P,a['face_lambda'][i]);geom=projection_certificate(mesh,P)
                if name=='common':physics_cache[i]=(es,eb,g,geom)
            force=float(abs(g[mesh.free]).max());s=f['solver']
            np.testing.assert_allclose(g,a['gradient'][i],atol=3e-11,rtol=1e-7)
            np.testing.assert_allclose([es,eb,force],[s['energy_stretch'],s['energy_bend'],s['free_gradient_inf']],atol=3e-11,rtol=1e-7)
            trace=a[f'iteration_trace_{i}'];solver_contract(s,cfg['solver'],cfg['retain_history'],False,force,trace,initial_energy=sum(sheet.evaluate(a['initial'][i],lam)[:2]))
            if len(trace):np.testing.assert_allclose(trace[-1],[es,eb,force],atol=3e-11,rtol=1e-7)
            require(f['geometry']==geom,'static geometry')
            require(f['validity']==dict(finite=True,fixed_position_error=0.,stability='not_assessed',contact='not_modeled'),'invalid validity/stability claim')
            observation=rim_observation(mesh,P,cfg['visibility_threshold'])
            require(f['observation']==observation,'raw history observation changed')
            if deep and (name=='common' or i>=prefix):
                scalar=independent_energy(mesh,P,a['face_lambda'][i],field)
                np.testing.assert_allclose(scalar,[es,eb],atol=2e-12,rtol=3e-8)
            np.testing.assert_array_equal(raw[offset:offset+P.size].reshape(P.shape),P);offset+=P.size
        require(entry['faces']==mesh.F.tolist() and entry['fixed']==mesh.fixed.tolist(),'export mesh')
        require(entry['frames']==measure(a,meta,mesh),'export observations/candidate labels')
        for i,f in enumerate(entry['frames']):
            for j in [f['inner_index'],len(f['radial'])-1]:
                independent_circle(a['P'][i,j*cfg['mesh']['n']:(j+1)*cfg['mesh']['n'],2],f['radial'][j])
        rows.append(dict(id=name,frames=len(a['P']),force_max=max(f['solver']['free_gradient_inf'] for f in meta['frames'])))
    require(offset==len(raw),'export trailing bytes')
    for i,pair in enumerate(index['pairs']):
        ea,em=loaded['edge'];ba,bm=loaded['broad']
        require(pair['frame']==i and pair['q']==em['frames'][i]['load']==bm['frames'][i]['load'],'paired identity')
        diff=em['frames'][i]['target_area']-bm['frames'][i]['target_area']
        require(abs(diff)<1e-12 and pair['target_area_difference']==diff,'equal target area')
        require(pair['candidate']==(index['runs']['edge']['frames'][i]['candidate'] and index['runs']['broad']['frames'][i]['candidate']),'paired eligibility')
    require(len(index['pairs'])==min(len(loaded['edge'][0]['P']),len(loaded['broad'][0]['P'])),'pair coverage')
    historical=json.loads((root/'historical.json').read_text())
    old=REPO/'experiments/ruffle/data/v1/runs/refined';oa,om=load(old)
    require(historical['archive']=='experiments/ruffle/data/v1/runs/refined' and historical['config']==om['config'],'historical provenance')
    require(set(historical['source_sha256'])==ARCHIVE_FILES,'historical archive inventory')
    for filename,digest in historical['source_sha256'].items():require(sha(old/filename)==digest,'historical archive changed')
    observations=measure(oa,om,make_mesh(om['config']['mesh']))
    for f in observations:
        f['inner']=f['radial'][f['inner_index']];f['outer']=f['radial'][-1]
        del f['radial'];del f['lambda_by_face']
    require(historical['frames']==observations,'historical observations changed')
    for i,f in enumerate(observations):
        for label in ['inner','outer']:
            j=f[label]['radial_index'];n=om['config']['mesh']['n']
            independent_circle(oa['P'][i,j*n:(j+1)*n,2],f[label])
    result=dict(schema='fork.audit/1',status='passed',deep=deep,runs=rows,index_sha256=sha(root/'index.json'),
                production_sha256=sha(root/'production.json'),input_sha256=bindings,geometry_sha256=sha(root/'geometry.bin'),checker_sha256=sha(Path(__file__)),verification_code_sha256=verification_sources(),
                limitations='Static zero thickness only; no contact/path certificate; nonplanar stability not assessed. No required spectrum, energy sign or peak count.')
    if output:write_json(output,result)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('root',type=Path);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--quick',action='store_true');a=p.parse_args();print(check(a.root,a.out,not a.quick))
