"""Rebuild inputs; re-evaluate every stored state; independent scalar spot checks."""
import argparse
import json
import re
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks
from folds.ruffle_patch_v2 import PatchSheet,MODEL
from folds.ruffle_check_v1 import independent_energy
from experiments.ear.collision import spatial_certificate
from .study import mesh_for,fields,target,geometry,sha,write,REPO,SOURCES
from .plot import load
from .inputs import verified_inputs, derived_close, same_bytes, numeric_leaves, certificate_types, frame_types


def require(value,message):
    if not value:raise ValueError(message)


def close(a,b,name,atol=2e-12,rtol=2e-9):
    numeric_leaves(a,name);numeric_leaves(b,name)
    require(np.shape(a)==np.shape(b) and np.isfinite(a).all() and np.allclose(a,b,atol=atol,rtol=rtol),name)


def measure(mesh,P):
    ids=mesh.boundaries['rim'];edge=P[ids];X=mesh.X[ids]
    s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(X,axis=0),axis=1))]
    spacing=np.median(np.diff(s))
    z=edge[:,2];broad=gaussian_filter1d(z,.18/spacing,mode='nearest');fine=z-broad
    peaks,prop=find_peaks(fine,prominence=.004,distance=3)
    valleys,vprop=find_peaks(-fine,prominence=.004,distance=3)
    e=P[mesh.F[:,1:]]-P[mesh.F[:,:1]];N=np.cross(e[:,0],e[:,1]);area=np.linalg.norm(N,axis=1);N/=area[:,None]
    angles=np.arccos(np.clip(np.sum(N[mesh.pairs[:,0]]*N[mesh.pairs[:,1]],axis=1),-1,1))
    return dict(z_span=float(np.ptp(P[:,2])),rim_z_span=float(np.ptp(z)),rim_broad_rms=float(np.std(broad)),rim_residual_rms=float(np.std(fine)),
                residual_peak_ids=ids[peaks].tolist(),residual_valley_ids=ids[valleys].tolist(),peak_prominences=prop['prominences'].tolist(),
                peak_spacing_material=np.diff(s[peaks]).tolist(),rim_segment_max=float(np.diff(s).max()),
                adjacent_normal_angle_deg_q95_max=np.rad2deg(np.quantile(angles,[.95,1])).tolist(),
                min_face_double_area=float(area.min()),min_normal_z=float(N[:,2].min()))



def check_stop(sheet, P, initial, lam, stop, trace, options, planar):
    """One exit/trace contract for planar preflight, failed preflight and 3D."""
    mesh=sheet.mesh;es,eb,g=sheet.evaluate(P,lam)
    force=float(np.max(abs(g[mesh.free])))
    active_force=float(np.max(abs(g[mesh.free,:2 if planar else 3])))
    close(stop['energy_stretch'],es,'stop Es');close(stop['energy_bend'],eb,'stop Eb')
    close(stop['free_gradient_inf'],force,'stop force')
    require(stop['options']==options,'stop options')
    require(stop['planar_constraint'] is planar,'planar constraint')
    if planar:require(np.all(P[:,2]==0),'planar coordinates')
    force_ok=force<=options['gradient_accept']
    require(type(stop['force_converged']) is bool and stop['force_converged']==force_ok,'force classification')
    require(stop['equilibrium_claim']==('first_order_only' if force_ok else 'unverified'),'equilibrium claim')
    require(stop['solver_version']=='coordinate-block-gn-lbfgs-v3' and stop['retain_history'] is True,'solver identity')
    iterations=stop['iterations'];evaluations=stop['evaluations']
    require(type(iterations) is int and 0<=iterations<=options['maxiter'],'iterations')
    require(type(evaluations) is int and evaluations>=iterations+1,'evaluations')
    require(trace.shape==(iterations,3) and np.isfinite(trace).all(),'finite iteration trace')
    require(np.all(trace[:,2]>=0),'trace force')
    start=initial.copy();start[mesh.fixed]=mesh.fixed_positions
    if planar:start[:,2]=0
    initial_energy=sum(sheet.evaluate(start,lam)[:2])
    if iterations:
        close(trace[-1],[es,eb,active_force],'trace end')
        require(np.all(np.diff(np.r_[initial_energy,trace[:,:2].sum(1)])<0),'accepted energy decrease')
    else:require(np.array_equal(P,start),'zero-iteration coordinates')
    require(es+eb<=initial_energy+2e-14,'net energy')
    status=stop['status'];message=stop['message'];success=stop['success']
    require(type(success) is bool and type(status) is int,'exit types')
    if status==0:
        require(success and message=='physical free gradient reached gtol' and active_force<=options['gtol'] and iterations<options['maxiter'],'success exit')
    else:
        require(not success,'failure success flag')
        if status==1:
            require(message in ('iteration limit','evaluation limit'),'limit message')
            if message=='iteration limit':require(iterations==options['maxiter'],'iteration limit')
            else:require(iterations<options['maxiter'] and evaluations>=options['maxfun'] and active_force>options['gtol'],'evaluation limit')
        elif status==2:
            require(message=='line search unresolved' and iterations<options['maxiter'] and active_force>options['gtol'],'search exit')
        elif status==-2:
            require(iterations<options['maxiter'] and active_force>options['gtol'] and isinstance(message,str) and bool(message) and message not in ('iteration limit','evaluation limit','line search unresolved','physical free gradient reached gtol'),'degenerate exit')
        else:require(False,'unknown exit status')
    return es,eb,g,force_ok


def check_provenance(config):
    """Validate recorded version identity, not the auditing machine's compiler."""
    require(config.get('model')==MODEL,'versioned model identity')
    backend=config.get('backend')
    require(type(backend) is dict,'backend record required')
    kind=backend.get('backend')
    if kind=='numpy-reference':
        require(set(backend)=={'backend'},'numpy backend structure')
    elif kind=='serial-c11-v1':
        require(set(backend)=={'backend','compiler','flags','source_sha256'},'C backend structure')
        compiler=backend['compiler']
        require(isinstance(compiler,str) and bool(compiler.strip()) and '\n' not in compiler and '\r' not in compiler,'recorded compiler')
        require(backend['flags']==['-O3','-std=c11','-shared','-fPIC'],'serial-c11-v1 compiler flags')
        digest=backend['source_sha256']
        require(isinstance(digest,str) and re.fullmatch('[0-9a-f]{64}',digest) is not None,'C source digest')
        require(digest==config['sources']['src/folds/ruffle_native_v1.c'],'C backend source binding')
    else:require(False,'unknown backend identity')

def check(path, independent=False, sources=True, return_loaded=False, strict_rebuild=False):
    path=Path(path);config_bytes=(path/'config.json').read_bytes();c=json.loads(config_bytes);a,m=load(path)
    require(c['schema']=='frond/1' and m['schema']=='frond/1','schema')
    require(set(c['sources'])==set(SOURCES),'source set')
    check_provenance(c)
    if sources:
        for name,digest in c['sources'].items():require(sha(REPO/name)==digest,'source '+name)
    mesh,kap,historical=verified_inputs(config_bytes,a,strict_rebuild=strict_rebuild);sheet=PatchSheet(mesh,kap)
    K=len(m['frames']);require(0<K<=len(c['loads']),'frame count')
    require(K==len(c['loads']) or not m['frames'][-1]['solver']['force_converged'],'truncated successful path')
    for name in ('P','initial','gradient'):require(a[name].shape==(K,len(mesh.X),3),name+' shape')
    require(a['lam'].shape==(K,len(mesh.F)),'target shape')
    rng=np.random.default_rng(c['seed']);rows=[]
    candidate_indices=[i for i,f in enumerate(m['frames']) if f['candidate']]
    independent_indices={0,K-1,*candidate_indices[-1:]} | {i for i,f in enumerate(m['frames']) if abs(f['q']-.09)<1e-12}
    for i,rec in enumerate(m['frames']):
        frame_types(rec)
        P=a['P'][i];initial=a['initial'][i];rebuilt_lam,info=target(mesh,c['loads'][i],c['fields'],**c.get('growth',{}))
        if strict_rebuild or not historical:
            same_bytes(a['lam'][i],rebuilt_lam,'lam')
        else:derived_close(a['lam'][i],rebuilt_lam,'lam')
        lam=a['lam'][i]  # Re-evaluate the actual physical input, not a new root.
        for k,v in info.items():
            if k=='q':require(type(rec[k]) in (int,float) and rec[k]==v,'loading q')
            else:derived_close(rec[k],v,'loading '+k)
        require(np.array_equal(P[mesh.fixed],mesh.fixed_positions) and np.array_equal(initial[mesh.fixed],mesh.fixed_positions),'fixed')
        prev=mesh.flat() if i==0 else a['P'][i-1]
        pert=rec['perturbation']
        preflight_required=rec['q']>0 and np.std(prev[mesh.free,2])<1e-5
        if preflight_required:
            require('planar_solver' in pert or pert=={'status':'planar_force_failure'},'required preflight branch')
        else:require(pert=={'status':'continued'},'continued perturbation branch')
        if 'planar_solver' in pert:
            planar=a[f'planar_{i}'];ps=pert['planar_solver'];es,eb,pg=sheet.evaluate(planar,lam)
            close(pg,a[f'planar_gradient_{i}'],'planar gradient')
            require(np.max(abs(planar[:,2]))==0 and np.max(abs(pg[mesh.free,:2]))<=c['solver']['gradient_accept'],'planar convergence')
            check_stop(sheet,planar,prev,lam,ps,a[f'planar_trace_{i}'],c['solver'],True)
            vals=a[f'eigenvalues_{i}'];vecs=a[f'eigenvectors_{i}'];H=sheet.height_hessian(planar,lam)
            require(vals.ndim==1 and 0<len(vals)<=len(mesh.free) and vecs.shape==(len(mesh.free),len(vals)),'eigenpair shape')
            require(np.isfinite(vals).all() and np.isfinite(vecs).all(),'finite eigenpairs')
            close(vecs.T@vecs,np.eye(len(vals)),'orthonormal eigenvectors',atol=2e-9)
            close(H@vecs,vecs*vals,'eigen residual',atol=2e-9)
            # Independent lowest spectrum driver also checks omitted negative modes.
            from scipy.linalg import eigh
            independent_vals=eigh(H.toarray(),subset_by_index=(0,len(vals)-1),driver='evx',eigvals_only=True)
            close(vals,independent_vals,'lowest spectrum',atol=2e-9)
            from folds.stability import unstable_perturbation
            expected,ep=unstable_perturbation(sheet,planar,lam,vals,vecs,rng,rms=c['perturb_rms'])
            close(initial,expected,'actual perturbation');require(pert['status']==ep['status'],'perturb status')
            for key,value in ep.items():
                if key=='cluster_indices':
                    require(type(pert[key]) is list and all(type(v) is int for v in pert[key]) and pert[key]==value,'perturb cluster_indices')
                elif type(value) is int:require(type(pert[key]) is int and pert[key]==value,'perturb '+key)
                elif key!='status':close(pert[key],value,'perturb '+key)
            close(pert['actual_rms'],np.sqrt(np.mean((initial[mesh.free,2]-planar[mesh.free,2])**2)),'perturb rms')
        else:require(np.array_equal(initial,prev),'continuation')
        es,eb,g=sheet.evaluate(P,lam);force=float(np.max(abs(g[mesh.free])))
        close(a['gradient'][i],g,'full gradient')
        stop=rec['solver']
        if pert['status']=='planar_force_failure':
            close(P,a[f'planar_{i}'],'failed planar coordinates')
            close(g,a[f'planar_gradient_{i}'],'failed planar gradient')
            close(a[f'trace_{i}'],a[f'planar_trace_{i}'],'failed planar trace')
        es,eb,g,force_ok=check_stop(sheet,P,initial,lam,stop,a[f'trace_{i}'],c['solver'],pert['status']=='planar_force_failure')
        if pert['status']=='planar_force_failure':require(not force_ok,'failed preflight force')
        cert=geometry(mesh,P);certificate_types(rec['geometry'],'geometry');require(cert==rec['geometry'],'geometry')
        candidate=force_ok and cert['status']=='certified_no_intersection';require(type(rec['candidate']) is bool and rec['candidate']==candidate,'candidate')
        require(rec['stability']=='not_assessed','no nonplanar stability claim')
        row=dict(frame=i,q=rec['q'],force=force,candidate=candidate,geometry=cert,measurement=measure(mesh,P))
        if independent and i in independent_indices:
            ie=independent_energy(mesh,P,lam,kap);close(ie,[es,eb],'independent energy',atol=2e-11,rtol=2e-7)
            row['independent_energy']=ie.tolist();fds=[]
            drng=np.random.default_rng(123+i)
            displacement=drng.normal(size=P.shape);displacement[mesh.fixed]=0
            displacement*=.0002/np.sqrt(np.mean(np.sum(displacement[mesh.free]**2,axis=1)))
            probe=P+displacement;probe_gradient=sheet.evaluate(probe,lam)[2]
            row['force_probe_free_vector_rms']=float(np.sqrt(np.mean(np.sum(displacement[mesh.free]**2,axis=1))))
            for j in range(3):
                d=drng.normal(size=P.shape);d[mesh.fixed]=0;d/=np.linalg.norm(d)
                h=2e-6
                numerical=(independent_energy(mesh,probe+h*d,lam,kap).sum()-independent_energy(mesh,probe-h*d,lam,kap).sum())/(2*h)
                analytical=float(np.sum(probe_gradient*d));require(abs(numerical-analytical)<2e-8,'independent force difference')
                fds.append(dict(numerical=float(numerical),analytical=analytical))
            row['independent_force_differences']=fds
            spatial=spatial_certificate(mesh,P);require(not candidate or spatial['status']=='certified_no_intersection','independent spatial certificate');row['spatial_certificate']=spatial
        rows.append(row)
        if i<K-1:require(force_ok,'continued after failure')
    result=dict(input_verification='strict-rebuild' if strict_rebuild else ('byte-bound-v1' if historical else 'exact-rebuild'),run=c['id'],history_sha256=sha(path/'history.npz'),config_sha256=sha(path/'config.json'),metadata_sha256=sha(path/'history.json'),frames=rows)
    return (result,(a,m)) if return_loaded else result


def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--out',type=Path,required=True);p.add_argument('--independent',action='store_true');p.add_argument('--strict-rebuild',action='store_true');a=p.parse_args()
    paths=[a.root] if (a.root/'history.npz').exists() else sorted(p for p in a.root.iterdir() if (p/'history.npz').exists())
    require(bool(paths),'no archives')
    result=[check(p,independent=a.independent,strict_rebuild=a.strict_rebuild) for p in paths];write(a.out,result)
    print('verified',len(result),'runs /',sum(len(r['frames']) for r in result),'actual frames')


if __name__=='__main__':main()
