"""Replay every proposal; independent static geometry and global distance QPs.

Checks consistency, not a predetermined experimental outcome. Reject -O.
"""
import argparse
import json
from pathlib import Path
import time
import numpy as np
from scipy.optimize import minimize
from folds.coil import Coil,CoilConfig
from folds.contact import PathGuard,GuardOptions,ContactPenalty
from folds.contact_geometry import triangle_distance
from experiments.ear.collision import spatial_certificate
from .run import evaluate,sources,write_json


def require(condition,message):
    if not condition:raise ValueError(message)


def close(a,b,tol=3e-12):
    require(np.allclose(a,b,rtol=2e-10,atol=tol),'numerical transcript mismatch')


def independent_distance(a,b):
    # Four barycentric coordinates; convex constrained QP, no production witness.
    A=np.stack((a[1]-a[0],a[2]-a[0],b[0]-b[1],b[0]-b[2]))
    offset=a[0]-b[0]
    def fun(x):
        d=offset+x@A
        return float(d@d),2*A@d
    result=minimize(fun,np.full(4,1/3),jac=True,method='SLSQP',bounds=[(0,1)]*4,
        constraints=[dict(type='ineq',fun=lambda x:np.array([1-x[0]-x[1],1-x[2]-x[3]]),
                          jac=lambda x:np.array([[-1,-1,0,0],[0,0,-1,-1]]))],
        options=dict(ftol=1e-15,maxiter=300))
    require(result.success,'independent QP failed: '+result.message)
    require(min(result.x)>=-1e-10 and max(result.x)<=1+1e-10 and
            max(result.x[:2].sum(),result.x[2:].sum())<=1+1e-10,'QP infeasible')
    return float(np.sqrt(max(0,result.fun)))


def independent_minimum(p,f,pairs):
    """Search ALL eligible pairs; only AABB lower bounds prune QP calls."""
    tri=p[f];lo,hi=tri.min(1),tri.max(1)
    i,j=pairs.T
    lower=np.linalg.norm(np.maximum(0,np.maximum(lo[i]-hi[j],lo[j]-hi[i])),axis=1)
    best=float('inf');calls=0
    for index in np.argsort(lower):
        if lower[index]>best+1e-10:break
        a,b=pairs[index]
        best=min(best,independent_distance(tri[a],tri[b]));calls+=1
    return best,calls


def distances(sheet,guard,p,activation):
    i,j=guard.pairs.T
    d,wa,wb=triangle_distance(p[sheet.F[i]],p[sheet.F[j]])
    mat=sheet.X[sheet.F]
    md=np.linalg.norm(mat[i,:,None]-mat[j,None,:],axis=-1).min((1,2))
    remote=md>.30
    def entry(index):
        a,b=int(i[index]),int(j[index])
        xyz=np.array([wa[index]@p[sheet.F[a]],wb[index]@p[sheet.F[b]]])
        material=np.array([wa[index]@mat[a],wb[index]@mat[b]])
        return dict(face_pair=[a,b],distance=float(d[index]),barycentric=[wa[index].tolist(),wb[index].tolist()],
                    xyz=xyz.tolist(),material=material.tolist(),
                    material_witness_distance=float(np.linalg.norm(material[0]-material[1])),
                    minimum_material_vertex_distance=float(md[index]),remote=bool(remote[index]))
    remote_ids=np.flatnonzero(remote)
    return dict(minimum=entry(int(np.argmin(d))),
                remote_minimum=entry(int(remote_ids[np.argmin(d[remote])])),
                active=[entry(int(index)) for index in np.flatnonzero(d<activation)]),remote


def verify_execution(c,m,a,s,response):
    """Reconstruct solver control flow, including iterations with no trial.

    Zero-based `iterations` is the loop index at exit, not accepted-step count.
    An accepted last permitted iteration may meet tolerance but still exits by
    iteration_limit: the solver checks tolerance at the NEXT iteration's start.
    """
    require(type(c['maxiter']) is int and c['maxiter']>0,'execution maxiter')
    require(1<=len(m['frames'])<=len(c['loads']),'execution frame count')
    cursor=0;state=0;trials=m['trials']
    for li,frame in enumerate(m['frames']):
        reason='iteration_limit'
        for iteration in range(c['maxiter']):
            _,gradient,_=evaluate(s,response,a['states'][state],c['loads'][li])
            if np.max(abs(gradient))<=c['tolerance']:
                reason='free_xyz_gradient_tolerance'
                break
            accepted=False
            for backtrack in range(28):
                require(cursor<len(trials),'execution missing terminal trial')
                t=trials[cursor]
                require((t['load_index'],t['iteration'],t['backtrack'],t['from_state'])==
                        (li,iteration,backtrack,state),'execution iteration/backtrack order')
                cursor+=1
                if t['accepted']:
                    state+=1
                    require(state<len(a['states']),'execution missing accepted state')
                    accepted=True
                    break
            if not accepted:
                reason='line_search_failed'
                break
        require((frame['exit'],frame['iterations'],frame['state'])==
                (reason,iteration,state),'execution exit/iterations/state mismatch')
        _,gradient,_=evaluate(s,response,a['states'][state],c['loads'][li])
        if np.max(abs(gradient))>c['tolerance']:
            require(li==len(m['frames'])-1,'execution continued after failure')
    require(cursor==len(trials),'execution trials outside frames or after exit')
    require(state+1==len(a['states']),'execution unexplained states')


def audit(root,write=False):
    require(__debug__,'audit refuses optimized Python: use normal interpreter')
    root=Path(root);start=time.perf_counter()
    c=json.loads((root/'config.json').read_text());m=json.loads((root/'history.json').read_text())
    require(c['schema']=='folds.coil/1' and c['model']=='coil-hinge/1','model version')
    require(c['source_sha256']==sources(),'source changed; regenerate in a fresh directory')
    s=Coil(CoilConfig(**c['sheet']));g=PathGuard(s.F,len(s.X),GuardOptions(**c['guard']))
    response=ContactPenalty(g,c['activation'],c['stiffness']) if c['response'] else None
    with np.load(root/'history.npz',allow_pickle=False) as z:a={key:z[key] for key in z.files}
    require(np.array_equal(a['X'],s.X) and np.array_equal(a['F'],s.F),'material/topology mismatch')
    require(np.array_equal(a['states'][0],s.flat()),'path must start at exact flat sheet')
    require(len(a['proposals'])==len(m['trials']),'missing trials')
    initial=g.certify(s.flat(),s.flat())
    require(initial['status']=='certified' and initial==m['initial_certificate'],'initial certificate')
    verify_execution(c,m,a,s,response)
    accepted=0;path_rejections=0;bounds=[];last_load=-1
    frame_states={0:0};iterations={};last_bt={}
    for pp,t in zip(a['proposals'],m['trials'],strict=True):
        li=t['load_index'];require(last_load<=li<len(c['loads']),'load order')
        if li>last_load:
            last_load=li
        require(t['from_state']==accepted,'broken accepted chain')
        require(np.array_equal(pp[s.fixed],s.flat()[s.fixed]),'fixture moved')
        p=a['states'][accepted];e,grad,_=evaluate(s,response,p,c['loads'][li])
        dot=float(grad@s.pack(pp-p))  # pack extracts free coordinates only
        close([t['from_energy'],t['gradient_dot_step']],[e,dot])
        cert=g.certify(p,pp);require(cert==t['path'],'path transcript mismatch')
        safe=cert['status']=='certified';ee=None
        decision='armijo_rejected' if safe else 'path_rejected'
        if safe:
            try:ee,_,_=evaluate(s,response,pp,c['loads'][li])
            except ValueError:decision='energy_domain_rejected'
        expected=bool(ee is not None and ee<=e+1e-4*dot)
        require(expected==t['accepted'],'incorrect Armijo decision')
        require(t['decision']==('accepted' if expected else decision),'decision label')
        if ee is None:require(t['energy'] is None,'unassessed candidate energy')
        else:close(ee,t['energy'])
        # Trial groups are contiguous: iteration increments after acceptance;
        # backtrack starts at zero for every new iteration and load.
        old=iterations.get(li,-1)
        if t['iteration']!=old:
            require(t['iteration']==old+1 and t['backtrack']==0,'iteration transcript')
        else:require(t['backtrack']==last_bt[li]+1,'backtrack transcript')
        iterations[li]=t['iteration'];last_bt[li]=t['backtrack']
        if expected:
            leaves=cert['leaves']
            require(leaves[0]['t'][0]==0 and leaves[-1]['t'][1]==1 and
                    all(x['t'][1]==y['t'][0] for x,y in zip(leaves,leaves[1:])),'path coverage')
            require(cert['minimum_gap_lower_bound']>g.options.gap_threshold,'invalid path bound')
            bounds.append(cert['minimum_gap_lower_bound'])
            accepted+=1
            require(np.array_equal(a['states'][accepted],pp),'accepted XYZ mismatch')
        elif not safe:path_rejections+=1
        frame_states[li]=accepted
    require(accepted+1==len(a['states']),'unexplained accepted states')
    require(1<=len(m['frames'])<=len(c['loads']),'frame count')
    reports=[];max_qp_error=0.;max_fd_error=0.;qp_calls=0
    for li,f in enumerate(m['frames']):
        require(f['curvature']==c['loads'][li],'frame load mismatch')
        expected_state=frame_states.get(li, m['frames'][li-1]['state'] if li else 0)
        require(f['state']==expected_state,'frame state mismatch')
        p=a['states'][f['state']];e,grad,parts=evaluate(s,response,p,f['curvature'])
        force=float(max(abs(grad)));close([e,force],[f['total_energy'],f['free_gradient_inf']])
        require(parts['contact']==f['contact'],'frame contact mismatch')
        close([parts['stretch'],parts['natural_hinge']],[f['stretch'],f['natural_hinge']])
        converged=force<=c['tolerance'];require(converged==f['force_converged'],'force label')
        require(f['stability']=='not_assessed','unsupported stability label')
        require(f['exit'] in ('free_xyz_gradient_tolerance','iteration_limit','line_search_failed'),'exit label')
        require(f['exit']!='free_xyz_gradient_tolerance' or converged,'exit/convergence mismatch')
        if not converged:require(li==len(m['frames'])-1,'continued after failed solve')
        certificate=spatial_certificate(s.mesh,p)
        require(certificate['status']=='certified_no_intersection','independent static check unresolved')
        gap,remote=distances(s,g,p,c['activation'])
        for key,pairs in [('minimum',g.pairs),('remote_minimum',g.pairs[remote])]:
            independent,calls=independent_minimum(p,s.F,pairs)
            error=abs(independent-gap[key]['distance']);max_qp_error=max(max_qp_error,error);qp_calls+=calls
            require(error<2e-7,'global independent distance mismatch')
        if response is not None:require(len(gap['active'])==f['contact']['active_pairs'],'active set mismatch')
        rng=np.random.default_rng(145);v=rng.normal(size=len(s.pack(p)));v/=np.linalg.norm(v);h=1e-7
        q=s.pack(p)
        fd=(evaluate(s,response,s.positions(q+h*v),f['curvature'])[0]-
            evaluate(s,response,s.positions(q-h*v),f['curvature'])[0])/(2*h)
        err=abs(fd-grad@v);max_fd_error=max(max_fd_error,err);require(err<2e-7,'total directional force mismatch')
        reports.append(dict(**f,geometry=gap,independent_static=certificate,
                            bbox=np.ptp(p,axis=0).tolist(),directional_error=err))
    if len(m['frames'])<len(c['loads']):require(not m['frames'][-1]['force_converged'],'premature stop')
    last=reports[-1];p=a['states'][last['state']];k=last['curvature']
    _,eg,_=s.elastic(p,k);eg=eg[s.free].ravel()
    _,tg,_=evaluate(s,response,p,k)
    v=-eg/max(1e-30,np.linalg.norm(eg));step=1e-6
    pp=s.positions(s.pack(p)+step*v)
    release=g.certify(p,pp)
    intervention=dict(curvature=k,state=last['state'],direction=v.tolist(),step=step,
        derivative_response_off=float(eg@v),derivative_as_run=float(tg@v),path=release,
        elastic_energy_change=float(s.elastic(pp,k)[0]-s.elastic(p,k)[0]),
        total_energy_change=float(evaluate(s,response,pp,k)[0]-evaluate(s,response,p,k)[0]))
    data=dict(schema='folds.coil.audit/1',states=len(a['states']),trials=len(m['trials']),
        path_rejections=path_rejections,minimum_path_lower_bound=min(bounds) if bounds else None,
        frames=reports,max_global_independent_distance_error=max_qp_error,independent_qp_calls=qp_calls,
        max_total_directional_error=max_fd_error,intervention=intervention,
        simulation_seconds=m['seconds'],audit_seconds=time.perf_counter()-start)
    path=root/'audit.json'
    if write:
        require(not path.exists(),'audit exists; use read-only or fresh output');write_json(path,data)
    else:
        saved=json.loads(path.read_text())
        for key in ('audit_seconds',):saved.pop(key);data.pop(key)
        require(saved==data,'saved audit mismatch')
    print(f'{root.name}: audited {len(a["states"])} states / {len(m["trials"])} proposals; QP max error {max_qp_error:.3g}',flush=True)
    return data


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--write',action='store_true')
    args=p.parse_args();audit(args.root,args.write)
