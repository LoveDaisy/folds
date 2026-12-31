"""Independent raw-archive checks for new grow derivatives (no exporter imports)."""
import hashlib
import json
from pathlib import Path
import numpy as np
from folds.mesh import Mesh
from folds.ruffle_patch_v2 import PatchSheet
from experiments.frond.study import target
from experiments.ruffle.study import inputs
from experiments.overfold.measure import gaps

ROOT=Path(__file__).resolve().parents[2]


def need(ok,message):
    if not ok: raise ValueError(message)


def equal(a,b,message):
    need(np.array_equal(a,b),message)


def periodic_peaks(z):
    # Explicit cyclic prominence search, independent of scipy.signal in exporter.
    found=[];prom=[];n=len(z)
    for i in range(n):
        if not (z[i]>z[(i-1)%n] and z[i]>z[(i+1)%n]): continue
        minima=[]
        for sign in [-1,1]:
            low=z[i]
            for k in range(1,n):
                q=z[(i+sign*k)%n]
                if q>z[i]: break
                low=min(low,q)
            minima.append(low)
        p=z[i]-max(minima)
        if p>=.005:found.append(i);prom.append(p)
    return np.array(found,dtype=int),np.array(prom)


def check(index,read,bounds,arrays):
    pins=json.loads((Path(__file__).with_name('source-pins.json')).read_text())
    count=0;scales={}
    common={}
    for scene,cases in [('overfold',['narrow','spread','relinked','refined']),('fork',['edge','broad'])]:
        scales[scene]=1.
        for case in cases:
            path=ROOT/'experiments/refinement/data/v1/narrow' if case=='refined' else ROOT/f'experiments/{scene}/data'/('v3/'+case if scene=='overfold' else 'v1/runs/'+case)
            sources={k:hashlib.sha256((ROOT/k).read_bytes()).hexdigest() for k in pins[scene+'/'+case]}
            need(sources==pins[scene+'/'+case],'stable original source pins')
            h=json.loads((path/'history.json').read_text());a=np.load(path/'history.npz',allow_pickle=False)
            c=json.loads((path/'config.json').read_text()) if scene=='overfold' else h['config']
            if scene=='overfold':
                proof=json.loads((path/'replay.json').read_text());binding=json.loads((path/'binding.json').read_text());audit=json.loads((path/'audit.json').read_text())
                need(proof['status']=='verified' and h['complete'] is True and h['active_pair_evaluations']==0,'deep original qualification')
                for n,d in proof['files'].items():need(hashlib.sha256((path/n).read_bytes()).hexdigest()==d,'deep replay binding '+n)
                need(audit['evidence']['files']==proof['files'] and audit['evidence']['replay_sha256']==hashlib.sha256((path/'replay.json').read_bytes()).hexdigest(),'deep audit credential')
                need(binding['chain']==h['transcript']['chain'] and binding['events']==proof['events']==h['transcript']['events'],'deep chain identity')
                # Validate every accepted path certificate and state binding without rerunning solver.
                from experiments.overfold.audit import transcript
                receipt,states,stops,active,rejected=transcript([json.loads(v) for v in (path/'trials.jsonl').read_text().splitlines()],c['certified_clearance'])
                need(active==0 and receipt==h['transcript'],'deep accepted path transcript')
                kappa=a['kappa']
            else:kappa=np.load(path/'bending.npz',allow_pickle=False)['kappa']
            mesh=Mesh(a['X'],a['F'],a['fixed'],a['fixed_positions'],boundaries={k[9:]:a[k] for k in a.files if k.startswith('boundary_')},material_angles=a['material_angles'])
            sheet=PatchSheet(mesh,kappa)
            meta=json.loads(read(index['cases'][scene+'/'+case]));m=json.loads(read(meta['mesh']))
            need(meta['scene']==m['scene']==scene and meta['case']==m['case']==case and meta['config']==c and meta['sources']==sources,'new metadata identity')
            for k in ['X','F','fixed']:equal(m[k],a[k],'new material '+k)
            equal(m['kappa'],kappa,'new kappa');equal(m['angles'],a['material_angles'],'new material angles')
            equal(m['trace'],a['boundary_outer'][109:157] if scene=='fork' else [],'material trace indices')
            need(len(meta['frames'])==len(h['frames']),'new frame count')
            values=[0,.04,.06,.09,.12,.16,.2,.24] if scene=='overfold' else [0,.04,.06,.08,.1,.12]
            for fi,(r,f) in enumerate(zip(meta['frames'],h['frames'])):
                v=f['q' if scene=='overfold' else 'load'];s=f['solver'];P=a['P'][fi];lam=a['lam' if scene=='overfold' else 'face_lambda'][fi]
                need(v==values[fi] and (r['scene'],r['case'],r['frame'],r['state'],r['value'])==(scene,case,fi,f.get('state',fi),v),'new exact frame identity')
                need(r['qualified'] is True and r['stability']==f['stability']=='not_assessed' and s['force_converged'] is True,'new qualification')
                raw=np.frombuffer(read(r['payload']),dtype='<f8');V=len(P)
                equal(raw,np.r_[P.ravel(),lam],'new every raw vertex and lambda');equal(P[a['fixed']],a['fixed_positions'],'new fixed points')
                es,eb,g=sheet.evaluate(P,lam)
                need(np.allclose(g,a['gradient'][fi],atol=3e-12,rtol=3e-7),'new raw gradient')
                need(abs(es+eb-r['energy'])<3e-12 and abs(abs(g[mesh.free]).max()-r['force'])<3e-12 and r['force']==s['free_gradient_inf']<=1e-7,'new energy/force')
                need(r['success']==s.get('success') and r['exit']==s.get('exit',s.get('message')),'new exit')
                calculated,info=target(mesh,v,c['run']['fields'],**c['run']['growth']) if scene=='overfold' else inputs(mesh,v,**c['growth'])
                need(np.allclose(calculated,lam,rtol=2e-13,atol=2e-14),'new growth formula')
                for k in ['target_area','reference_area','g_broad','g_edge']:need(r[k]==f[k] and abs(r[k]-info[k])<3e-12,'new area/input '+k)
                normals=np.cross(P[a['F'][:,1]]-P[a['F'][:,0]],P[a['F'][:,2]]-P[a['F'][:,0]])
                normals/=np.linalg.norm(normals,axis=1)[:,None]
                angles=np.degrees(np.arccos(np.clip(np.einsum('ij,ij->i',normals[mesh.pairs[:,0]],normals[mesh.pairs[:,1]]),-1,1)))
                if scene=='overfold':
                    expected_geometry=audit['frames'][fi];need(r['geometry']==expected_geometry,'deep geometry metadata')
                    down=normals[:,2]<0;area=np.linalg.det(a['X'][a['F'][:,1:]]-a['X'][a['F'][:,:1]])/2
                    need(r['geometry']['down_faces']==int(down.sum()) and abs(r['geometry']['down_reference_fraction']-area[down].sum()/area.sum())<1e-14,'down-facing triangles')
                    equal(r['geometry']['max_angle_pair'],mesh.pairs[np.argmax(angles)],'acute material faces')
                    need(abs(r['geometry']['adjacent_angle_deg'][-1]-angles.max())<1e-9,'acute angle')
                    need(r['geometry']['gaps']==gaps(a['X'],a['F'],P),'independent closest material gap')
                    need(r['contact']==s['contact'] and r['contact']['active_pairs']==0,'deep response')
                    need(r['certificate']==dict(status='certified_path_from_flat',replay='verified',events=proof['events'],active=0),'deep replay credential derivative')
                    need(states[f['state']]==hashlib.sha256(P.astype('<f8').tobytes()).hexdigest(),'deep state identity')
                    minimum=float(a['eigenvalues_1'][0]) if fi==1 else None
                else:
                    need(r['geometry']==f['geometry'] and f['geometry']['status']=='certified_no_intersection','fork static geometry')
                    tilt=np.degrees(np.arccos(np.clip(normals[:,2],-1,1))).max()
                    need(tilt<=85 and angles.max()<=45 and abs(r['shallow']['tilt']-tilt)<1e-9 and abs(r['shallow']['adjacent']-angles.max())<1e-9,'fork shallow qualification')
                    pk,prom=periodic_peaks(P[a['boundary_outer'],2]);take=(pk>=109)&(pk<157);trace=r['trace']
                    equal(trace['indices'],pk[take],'independent periodic local peaks');equal(trace['vertices'],a['boundary_outer'][pk[take]],'peak material vertices')
                    need(np.allclose(trace['prominences'],prom[take],atol=1e-14,rtol=0),'peak prominence')
                    equal(trace['angles'],a['material_angles'][a['boundary_outer'][109:157]],'trace actual material angles')
                    need((trace['start'],trace['stop'],trace['threshold'])==(109,157,.005),'trace definition')
                    area=np.linalg.det(a['X'][a['F'][:,1:]]-a['X'][a['F'][:,:1]])/2;delta=area*(lam**2-a['face_lambda'][2]**2)
                    share=float(delta[np.linalg.norm(a['X'][a['F']].mean(1),axis=1)>=.94].sum()/delta.sum()) if fi>2 else None
                    need(r['extraOuterShare']==share,'where extra area grows');need(r['spectrum']==f['observation'],'main spectrum differs from local peaks')
                    minimum=min(f['preflight']['eigenvalues']) if f['preflight'] else None
                need(r['planarMinimum']==minimum,'first nonzero planar diagnosis')
                scales[scene]=max(scales[scene],float(lam.max()))
                bounds.setdefault(('resolution' if case=='refined' else scene)+'/all',[]).append(P)
                if scene=='overfold' and case=='narrow':bounds.setdefault('resolution/all',[]).append(P)
                arrays[(scene+'/'+case,v)]=(P,a['F'],a['X']);count+=1
            bounds[('resolution' if case=='refined' else scene)+'/all'].append(mesh.flat())
            if scene=='overfold' and case=='narrow':bounds['resolution/all'].append(mesh.flat())
            common[(scene,case)]=a
        first,second=common[(scene,cases[0])],common[(scene,cases[1])]
        for k in ['P','initial','lam' if scene=='overfold' else 'face_lambda']:equal(first[k][:3],second[k][:3],'shared actual prefix '+k)
        equal(first['X'],second['X'],'common X')
    need(index['scales']==scales,'new shared field scales')
    # Linked planar probes are independent of the six-frame fork trajectory.
    diag=json.loads((ROOT/'experiments/fork/data/planar-v1/diagnosis.json').read_text())
    need(diag['bracket']==[.0009765625,.001015625],'documented independent planar bracket')
    for q,positive in zip(diag['bracket'],[True,False]):
        probe=next(p for p in diag['probes'] if p['q']==q)
        need(probe['minimum_interval'][0]>0 if positive else probe['minimum_interval'][1]<0,'planar sign endpoints')
    from check_resolution import check as resolution
    resolution(ROOT,index,read)
    return count
