"""Read-only derivatives of the protected fan and the fork's two actual paths."""
import hashlib
import json
from pathlib import Path
import numpy as np
from scipy.signal import find_peaks

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def source_set(scene, case):
    if scene == 'overfold':
        base = ROOT/('experiments/refinement/data/v1/narrow' if case == 'refined' else 'experiments/overfold/data/v3/'+case)
        names = ['history.npz', 'history.json', 'config.json', 'binding.json', 'trials.jsonl', 'replay.json', 'audit.json']
    else:
        base = ROOT/'experiments/fork/data/v1/runs'/case
        names = ['history.npz', 'history.json', 'bending.npz', 'preflight.npz']
    return base, {str((base/n).relative_to(ROOT)): hashlib.sha256((base/n).read_bytes()).hexdigest() for n in names}


def peaks(z):
    ids, stats = find_peaks(np.tile(z, 3), prominence=.005)
    keep = (ids >= len(z)) & (ids < 2*len(z))
    return ids[keep]-len(z), stats['prominences'][keep]


def extend(index, bounds, save, encode):
    from experiments.overfold.audit import check
    pins = json.loads((HERE/'source-pins.json').read_text())
    from export_resolution import identity, detail, framing
    anchor = identity(ROOT)
    index['resolutionDetail'] = dict(anchor=anchor.tolist(), radius=.06, focus=framing(ROOT, anchor))
    index['scales'] = {}
    for scene, cases in [('overfold', ['narrow', 'spread', 'relinked', 'refined']), ('fork', ['edge', 'broad'])]:
        index['scales'][scene] = 1.
        for case in cases:
            base, sources = source_set(scene, case)
            if sources != pins[scene+'/'+case]:
                raise ValueError('original evidence changed: '+scene+'/'+case)
            a = np.load(base/'history.npz', allow_pickle=False)
            h = json.loads((base/'history.json').read_text())
            if scene == 'overfold':
                # Validates binding, every accepted trial path, force and replay receipt.
                report, _ = check(base)
                audit = json.loads((base/'audit.json').read_text())
                if report['evidence'] != audit['evidence'] or report['active'] != 0:
                    raise ValueError('deep-fold audit/replay is stale')
                config = json.loads((base/'config.json').read_text())
                kappa = a['kappa']
            else:
                config = h['config']
                kappa = np.load(base/'bending.npz', allow_pickle=False)['kappa']
            mesh = dict(scene=scene, case=case, X=a['X'].tolist(), F=a['F'].tolist(), fixed=a['fixed'].tolist(),
                        kappa=kappa.tolist(), angles=a['material_angles'].tolist(),
                        trace=(a['boundary_outer'][109:157].tolist() if scene == 'fork' else []))
            local = detail(a, anchor) if scene == 'overfold' and case in ['narrow', 'refined'] else None
            if local:
                mesh['materialDetail'] = {k:v for k,v in local.items() if k != 'localMax'}
            mesh_ref = save(f'{scene}-{case}-mesh.json', encode(mesh))
            records = []
            for fi, f in enumerate(h['frames']):
                P, F, X = a['P'][fi], a['F'], a['X']
                lam = a['lam' if scene == 'overfold' else 'face_lambda'][fi]
                v = f['q' if scene == 'overfold' else 'load']
                geometry = audit['frames'][fi] if scene == 'overfold' else f['geometry']
                qualified = bool(f['candidate'] and f['solver']['force_converged']) if scene == 'overfold' else bool(f['solver']['force_converged'] and geometry['status'] == 'certified_no_intersection')
                if scene == 'fork':
                    normal = np.cross(P[F[:,1]]-P[F[:,0]], P[F[:,2]]-P[F[:,0]])
                    normal /= np.linalg.norm(normal, axis=1)[:,None]
                    from folds.mesh import Mesh
                    m = Mesh(X,F,a['fixed'],a['fixed_positions'])
                    tilt = np.rad2deg(np.arccos(np.clip(normal[:,2],-1,1))).max()
                    turn = np.rad2deg(np.arccos(np.clip((normal[m.pairs[:,0]]*normal[m.pairs[:,1]]).sum(1),-1,1))).max()
                    qualified &= bool(tilt <= 85 and turn <= 45)
                if not qualified:
                    raise ValueError('unqualified requested frame')
                s = f['solver']
                r = dict(scene=scene, case=case, frame=fi, state=f.get('state',fi), value=v, qualified=True,
                         stability=f['stability'], force=s['free_gradient_inf'], exit=s.get('exit',s.get('message')),
                         success=s.get('success'), energy=s['total_energy'] if scene == 'overfold' else s['energy_stretch']+s['energy_bend'],
                         geometry=geometry, target_area=f['target_area'], reference_area=f['reference_area'],
                         g_broad=f['g_broad'], g_edge=f['g_edge'], planarMinimum=None,
                         payload=save(f'{scene}-{case}-f{fi}.bin', np.r_[P.ravel(),lam].astype('<f8').tobytes()))
                if scene == 'overfold':
                    r.update(contact=s['contact'], certificate=dict(status='certified_path_from_flat', replay='verified', events=report['events'], active=report['active']),
                             planarMinimum=float(a['eigenvalues_1'][0]) if fi == 1 else None)
                else:
                    pk, prom = peaks(P[a['boundary_outer'],2]); take = (pk >= 109)&(pk < 157)
                    area = np.linalg.det(X[F[:,1:]]-X[F[:,:1]])/2
                    delta = area*(lam**2-a['face_lambda'][2]**2)
                    share = float(delta[np.linalg.norm(X[F].mean(1),axis=1)>=.94].sum()/delta.sum()) if fi > 2 else None
                    r.update(trace=dict(indices=pk[take].tolist(), vertices=a['boundary_outer'][pk[take]].tolist(),
                                        prominences=prom[take].tolist(), threshold=.005, start=109, stop=157,
                                        angles=a['material_angles'][a['boundary_outer'][109:157]].tolist()),
                             extraOuterShare=share, spectrum=f['observation'],
                             planarMinimum=min(f['preflight']['eigenvalues']) if f['preflight'] else None,
                             shallow=dict(tilt=float(tilt), adjacent=float(turn)))
                if local: r['localMax'] = local['localMax'][fi]
                records.append(r)
                index['scales'][scene] = max(index['scales'][scene], float(lam.max()))
                bounds.setdefault(('resolution' if case == 'refined' else scene)+'/all', []).append(P)
                if scene == 'overfold' and case == 'narrow': bounds.setdefault('resolution/all', []).append(P)
            bounds[('resolution' if case == 'refined' else scene)+'/all'].append(np.c_[a['X'],np.zeros(len(a['X']))])
            if scene == 'overfold' and case == 'narrow': bounds['resolution/all'].append(np.c_[a['X'],np.zeros(len(a['X']))])
            index['cases'][scene+'/'+case] = save(f'{scene}-{case}.json', encode(dict(schema='folds.grow.case/1',scene=scene,case=case,
                sources=sources,config=config,mesh=mesh_ref,frames=records)))
