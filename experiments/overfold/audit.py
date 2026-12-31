"""Fail-closed reader; deterministic full trial replay plus independent checks."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import io
from .policy import validate_config, force_converged
import numpy as np
from folds.ruffle_patch_v2 import PatchSheet, MODEL
from folds.ruffle_check_v1 import independent_energy
from experiments.frond.study import mesh_for,fields,target
from .guard import VERSION as PATH_VERSION,Guard
from .solver import VERSION as SOLVER_VERSION,digest
from .study import sha,write,sources,simulate,REPO
from .measure import measure


def require(ok,message):
    if not ok:raise ValueError(message)


def close(a,b,message,atol=3e-12,rtol=2e-9):
    require(np.shape(a)==np.shape(b) and np.isfinite(a).all() and np.allclose(a,b,atol=atol,rtol=rtol),message)


def verification_sources():
    # Transitive planar-Hessian / independent-check dependencies are bound by
    # the replay credential as well as the production core recorded in config.
    names=['src/folds/stability.py','src/folds/solver.py','src/folds/geometry.py',
           'src/folds/ruffle_check_v1.py','experiments/ear/collision.py',
           'experiments/overfold/audit.py','experiments/overfold/measure.py']
    return {n:sha(REPO/n) for n in names}


def fingerprint(root):
    return {name:sha(root/name) for name in ['config.json','history.json','history.npz','trials.jsonl','binding.json']}


def transcript(rows,clearance):
    """Reconstruct anchor state and require complete trial/accept adjacency.

    Actual coordinates behind hashes are recreated by full deterministic replay.
    This structural gate independently prevents missing steps / stale anchors.
    """
    state=-1;current=None;last=None;states={};stops={};chain='0'*64;active=0;rejected=0
    def certificate(cert):
        if cert['status']!='certified':return False
        leaves=cert['leaves'];require(bool(leaves),'empty certified path');cursor=0.
        for leaf in leaves:
            a,b=leaf['t'];require(a==cursor and a<b<=1,'missing/overlapping path interval');cursor=b
            bound=leaf['gap_lower_bound']
            require(bound is None or (np.isfinite(bound) and bound>clearance),'bad gap bound')
        require(cursor==1.,'incomplete path coverage');return True
    for k,r in enumerate(rows):
        require(r['index']==k,'missing trial index')
        line=json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False)
        chain=hashlib.sha256((chain+line).encode()).hexdigest()
        kind=r['kind']
        if kind=='origin':
            require(k==0 and certificate(r['path']),'invalid origin');current=r['p'];last=r
        elif kind=='trial':
            require(state>=0 and r['anchor']==state and r['from_p']==current,'stale trial anchor')
            safe=certificate(r['path'])
            if r['decision']=='evaluated':
                require(safe,'unsafe energy trial');active+=r['contact']['active_pairs']
                require(r['contact']['energy']>=0 and np.isfinite([r['stretch'],r['bend'],r['contact']['energy']]).all(),'nonfinite energies')
            elif r['decision']=='path_rejected':require(not safe,'false path rejection');rejected+=1
            elif r['decision']=='energy_rejected':require(safe,'energy rejection without path check')
            else:raise ValueError('unknown trial decision')
            last=r
        elif kind=='accept':
            require(r['state']==state+1,'missing acceptance state')
            if state==-1:require(k==1 and last['kind']=='origin' and r['p']==current,'invalid origin acceptance')
            else:require(last['kind']=='trial' and last['decision']=='evaluated' and r['p']==last['p'],'accept without immediately guarded trial')
            current=r['p'];state+=1;states[state]=current;last=r
        elif kind=='stop':
            require(r['p']==current and r['phase'] not in stops,'invalid stop state');stops[r['phase']]=r;last=r
        else:raise ValueError('unknown event')
    return dict(events=len(rows),chain=chain),states,stops,active,rejected


def capture(root):
    names=['config.json','history.json','history.npz','trials.jsonl','binding.json']
    return {n:(Path(root)/n).read_bytes() for n in names}


def hashes(snapshot):
    return {n:hashlib.sha256(b).hexdigest() for n,b in snapshot.items()}


def unchanged(root,evidence):
    """Compare live inputs to audited digests; never use these reads to bind output."""
    root=Path(root)
    require(fingerprint(root)==evidence['files'],'evidence changed during read')
    if evidence['replay_sha256'] is not None:
        require(sha(root/'replay.json')==evidence['replay_sha256'],'replay credential changed during read')
    require((sources(),verification_sources())==(evidence['sources'],evidence['verification_sources']),'source changed during read')


def check(root,require_replay=True,diagnostics=False,_snapshot=None):
    root=Path(root);source_start=(sources(),verification_sources())
    snapshot=capture(root) if _snapshot is None else _snapshot
    fixed=hashes(snapshot)
    proof=(root/'replay.json').read_bytes() if require_replay else None
    evidence=dict(files=fixed,replay_sha256=hashlib.sha256(proof).hexdigest() if proof is not None else None,
                  sources=source_start[0],verification_sources=source_start[1])
    c=json.loads(snapshot['config.json']);m=json.loads(snapshot['history.json']);b=json.loads(snapshot['binding.json'])
    validate_config(c)
    require(c['schema']==m['schema']=='overfold/1' and c['model']==MODEL and c['path_version']==PATH_VERSION and c['solver_version']==SOLVER_VERSION,'version identity')
    require(c['sources']==sources(),'runtime sources changed')
    require(c['backend']['backend']=='serial-c11-v1' and c['guard_backend']['version']==PATH_VERSION,'backend identity')
    from .guard import FLAGS
    require(c['guard_backend']['flags']==FLAGS and c['guard_backend']['source_sha256']==sources()['experiments/overfold/guard.c'],'guard provenance')
    require(c['backend']['source_sha256']==sources()['src/folds/ruffle_native_v1.c'] and c['backend']['flags']==['-O3','-std=c11','-shared','-fPIC'] and bool(c['backend']['compiler']) and bool(c['guard_backend']['compiler']),'energy/compiler provenance')
    require(c['guard']['clearance']<c['activation']<c['certified_clearance'] and c['physical_thickness'] is None,'gap/response contract')
    for name,file in [('config','config.json'),('history','history.json'),('arrays','history.npz'),('trials','trials.jsonl')]:require(b[name]==fixed[file],'binding '+name)
    rows=[json.loads(line) for line in snapshot['trials.jsonl'].decode().splitlines()]
    receipt,states,stops,active,rejected=transcript(rows,c['certified_clearance'])
    require(receipt==m['transcript'] and all(b[k]==v for k,v in receipt.items()),'transcript binding')
    require(m['active_pair_evaluations']==active and m['path_rejections']==rejected and m['complete'] is True,'completion counters')
    run=c['run'];mesh=mesh_for(**run['mesh']);_,_,kf=fields(mesh,**run['fields']);sheet=PatchSheet(mesh,run['kappa']*kf)
    with np.load(io.BytesIO(snapshot['history.npz']),allow_pickle=False) as data:a={k:data[k] for k in data.files}
    require(rows[0]['p']==digest(mesh.flat()),'origin must be actual flat sheet')
    for key,expected in dict(X=mesh.X,F=mesh.F,fixed=mesh.fixed,fixed_positions=mesh.fixed_positions,kappa=sheet.kappa,material_angles=mesh.material_angles,**{'boundary_'+k:v for k,v in mesh.boundaries.items()}).items():
        require(np.array_equal(a[key],expected),'input '+key)
    frames=m['frames'];nf=len(frames)
    require(0<nf<=len(run['loads']),'frame count')
    for key in ['P','initial','gradient']:require(a[key].shape==(nf,len(mesh.X),3) and np.isfinite(a[key]).all(),'array '+key)
    require(a['lam'].shape==(nf,len(mesh.F)),'lambda shape')
    report=[]
    for i,rec in enumerate(frames):
        P=a['P'][i];lam,loading=target(mesh,run['loads'][i],run['fields'],**run['growth'])
        require(np.array_equal(P[mesh.fixed],mesh.fixed_positions),'fixed positions')
        require(np.array_equal(a['initial'][i,mesh.fixed],mesh.fixed_positions),'initial fixed positions')
        close(a['lam'][i],lam,'growth field')
        for k,v in loading.items():close(rec[k],v,'loading '+k)
        es,eb,g=sheet.evaluate(P,lam);s=rec['solver'];force=float(np.max(abs(g[mesh.free])))
        # Delivered branch proves zero response at every evaluated trial.
        require(active==0,'this archive requires independent nonzero-response audit extension')
        close(a['gradient'][i],g,'gradient');close(s['stretch'],es,'stretch');close(s['bend'],eb,'bend');close(s['total_energy'],es+eb,'energy');close(s['free_gradient_inf'],force,'force')
        require(s['force_converged']==force_converged(force,run['solver']['gradient_accept']) and rec['candidate']==s['force_converged'],'force/candidate classification')
        require(rec['stability']=='not_assessed','stability claim')
        phase=f'f{i}' if rec['perturbation']['status']!='planar_force_failure' else f'f{i}/planar'
        require(phase in stops and all(stops[phase][k]==v for k,v in s.items()),'frame stop mismatch')
        if 'state' in rec:require(states[rec['state']]==digest(P),'frame state binding')
        if not rec['candidate']:require(i==nf-1,'continued after failed force')
        info=dict(q=rec['q'],force=force,candidate=rec['candidate'])
        if diagnostics:info.update(measure(mesh,P,lam))
        report.append(info)
    if require_replay:
        r=json.loads(proof)
        require(r['status']=='verified' and r['files']==fixed and r['events']==receipt['events'] and r['sources']==sources() and r['verification_sources']==verification_sources(),'missing/stale replay credential')
    unchanged(root,evidence)
    return dict(schema='overfold-audit/1',frames=report,events=receipt['events'],active=active,path_rejections=rejected,evidence=evidence), (a,m,c)


def replay(root,directory):
    root=Path(root);directory=Path(directory)
    verification_start=verification_sources();production_start=sources()
    snapshot=capture(root);fixed=hashes(snapshot)
    _,(a,m,c)=check(root,require_replay=False,_snapshot=snapshot)
    rows=[json.loads(line) for line in snapshot['trials.jsonl'].decode().splitlines()]
    simulate(c['run'],directory/'replay',directory/'native',expected=rows)
    rr=directory/'replay'
    require(json.loads((rr/'config.json').read_text())==c,'reconstructed configuration mismatch')
    with np.load(rr/'history.npz',allow_pickle=False) as other:
        require(set(other.files)==set(a),'replay array keys')
        for key in a:require(np.array_equal(a[key],other[key]),'replay array '+key)
    require(json.loads((rr/'history.json').read_text())==m,'replay history')
    require(verification_start==verification_sources(),'verification source changed during replay')
    require(fingerprint(root)==fixed,'evidence changed during replay')
    require(production_start==sources(),'production source changed during replay')
    proof=dict(status='verified',files=fixed,sources=production_start,verification_sources=verification_start,events=len(rows),
               scope='deterministic replay of every objective trial and accepted motion from flat; no physical dynamics claim')
    write(root/'replay.json',proof);return proof


def independent(root):
    report,(a,m,c)=check(root,diagnostics=True)
    mesh=mesh_for(**c['run']['mesh']);sheet=PatchSheet(mesh,a['kappa']);checks=[]
    for i in sorted(set([0,len(a['P'])-1])):
        P=a['P'][i];lam=a['lam'][i];energy=independent_energy(mesh,P,lam,a['kappa'])
        close(energy,[m['frames'][i]['solver']['stretch'],m['frames'][i]['solver']['bend']],'independent dense energy')
        v=np.random.default_rng(300+i).normal(size=P.shape);v[mesh.fixed]=0;v/=np.linalg.norm(v)
        displaced=P+2e-4*v;_,_,g=sheet.evaluate(displaced,lam);h=2e-6
        fd=(independent_energy(mesh,displaced+h*v,lam,a['kappa']).sum()-independent_energy(mesh,displaced-h*v,lam,a['kappa']).sum())/(2*h)
        close(fd,float(np.sum(g*v)),'independent force FD',atol=3e-8,rtol=3e-5)
        checks.append(dict(frame=i,dense_energy=energy.tolist(),force_directional=fd,analytic=float(np.sum(g*v))))
    # Independent static exact shared-edge predicates, and a second LAPACK
    # driver for the recorded lowest planar eigenspace (including normalization).
    from experiments.ear.collision import spatial_certificate
    from scipy.linalg import eigh
    static=[];spectra=[]
    for i in sorted(set([0,len(a['P'])-1])):
        cert=spatial_certificate(mesh,a['P'][i])
        require(cert['status']=='certified_no_intersection','independent static unresolved')
        static.append(dict(frame=i,certificate=cert))
    for i in range(len(a['P'])):
        key=f'eigenvalues_{i}'
        if key not in a:continue
        vals=a[key];vecs=a[f'eigenvectors_{i}'];planar=a[f'planar_{i}']
        H=sheet.height_hessian(planar,a['lam'][i])
        low=eigh(H.toarray(),subset_by_index=(0,len(vals)-1),driver='evx',eigvals_only=True)
        close(vals,low,'independent lowest planar spectrum',atol=1e-10,rtol=1e-8)
        close(vecs.T@vecs,np.eye(len(vals)),'orthonormal complete planar eigenvectors',atol=2e-10)
        require(np.linalg.norm(H@vecs-vecs*vals,axis=0).max()<1e-9,'planar eigen residual')
        spectra.append(dict(frame=i,lowest_values=low.tolist(),orthogonality_error=float(np.max(abs(vecs.T@vecs-np.eye(len(vals)))))))
    report['independent_static']=static
    report['independent_planar_spectrum']=spectra
    report['independent_energy_force']=checks
    write(Path(root)/'audit.json',report);return report


def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--replay-dir',type=Path);p.add_argument('--independent',action='store_true');a=p.parse_args()
    if a.replay_dir:replay(a.root,a.replay_dir)
    report=independent(a.root) if a.independent else check(a.root)[0]
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
