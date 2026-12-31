"""Independent archive -> derivative check. Does not import the exporter or display.json.

Checks use explicit exceptions and also run under python -O. --negative proves
semantic rejection after the modified package's own size/hash have been updated.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

import numpy as np
from scipy.spatial import ConvexHull

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from experiments.frond.study import mesh_for, target, fields
from folds.ruffle_patch_v2 import PatchSheet
from folds.coil import Coil, CoilConfig
from folds.contact import PathGuard, GuardOptions, ContactPenalty
from experiments.coil.run import evaluate
from experiments.coil.audit import distances


def need(ok, message):
    if not ok:
        raise ValueError(message)


def same(actual, expected, name):
    need(np.array_equal(actual, expected), name)


def check(data):
    data = Path(data)
    index = json.loads((data / 'index.json').read_text())
    cases = {'frond/main', 'frond/spread', 'coil/aligned', 'coil/tilted_deep', 'coil/skew', 'coil/skew_backward'}
    need(index['schema'] == 'folds.grow/1' and set(index['cases']) == cases | {'overfold/narrow','overfold/spread','overfold/relinked','overfold/refined','fork/edge','fork/broad'}, 'case set')
    used = {'index.json'}
    def read(ref):
        name = ref['file']
        need(Path(name).name == name and not name.startswith('.'), 'path')
        b = (data / name).read_bytes()
        need(len(b) == ref['bytes'] and hashlib.sha256(b).hexdigest() == ref['sha256'], 'payload digest ' + name)
        used.add(name)
        return b
    count, bounds, lambda_max, arrays = 0, {}, 1., {}
    for key in sorted(cases):
        scene, case = key.split('/')
        path = ROOT / 'experiments' / scene / 'data/v1' / case
        h = json.loads((path / 'history.json').read_text())
        c = json.loads((path / 'config.json').read_text())
        a = np.load(path / 'history.npz', allow_pickle=False)
        m = json.loads(read(index['cases'][key]))
        need(m['schema'] == 'folds.grow.case/1' and m['scene'] == scene and m['case'] == case and m['config'] == c, 'case identity/input')
        source_names = ['config.json', 'history.json', 'history.npz'] + (['audit.json'] if scene == 'coil' else [])
        expected_sources = {str((path/n).relative_to(ROOT)): hashlib.sha256((path/n).read_bytes()).hexdigest() for n in source_names}
        need(m['sources'] == expected_sources, 'source identity')
        manifest = json.loads((path.parent / 'manifest.json').read_text())
        for n in source_names:
            need(expected_sources[str((path/n).relative_to(ROOT))] == manifest['files'][case+'/'+n], 'original seal')
        mesh = json.loads(read(m['mesh']))
        need(mesh['scene'] == scene and mesh['case'] == case, 'mesh identity')
        same(mesh['X'], a['X'], 'material coordinates')
        same(mesh['F'], a['F'], 'topology')
        if scene == 'frond':
            sheet_mesh = mesh_for(**c['mesh'])
            sheet = PatchSheet(sheet_mesh, a['kappa'])
            fixed = a['fixed']
            same(mesh['kappa'], a['kappa'], 'bending input')
            same(a['kappa'], c['kappa']*fields(sheet_mesh, **c['fields'])[2], 'bending input formula')
            records = [(i, f) for i, f in enumerate(h['frames']) if f['q'] in [0, .04, .06, .09]]
            need([f['q'] for _, f in records] == [0, .04, .06, .09], 'shared true q frames')
        else:
            audit = json.loads((path/'audit.json').read_text())
            sheet = Coil(CoilConfig(**c['sheet']))
            guard = PathGuard(sheet.F, len(sheet.X), GuardOptions(**c['guard']))
            response = ContactPenalty(guard, c['activation'], c['stiffness'])
            fixed = sheet.fixed
            records = list(enumerate(h['frames']))
            need(mesh['kappa'] is None, 'coil is a separate rule')
        same(mesh['fixed'], fixed, 'fixture identity')
        need(len(m['frames']) == len(records), 'frame count')
        group = 'frond' if scene == 'frond' else ('direction' if case in ['aligned', 'tilted_deep'] else 'mesh')
        bounds.setdefault(group+'/all', []).append(np.c_[a['X'], np.zeros(len(a['X']))])
        for r, (fi, f) in zip(m['frames'], records):
            v = f['q'] if scene == 'frond' else f['curvature']
            need((r['scene'], r['case'], r['frame'], r['value'], r['state'], r['stability']) == (scene, case, fi, v, fi if scene == 'frond' else f['state'], f['stability']), 'frame identity')
            qualified = (f['candidate'] and f['solver']['force_converged'] and f['geometry']['status'] == 'certified_no_intersection') if scene == 'frond' else (f['force_converged'] and audit['frames'][fi]['independent_static']['status'] == 'certified_no_intersection')
            need(r['qualified'] == qualified, 'qualification')
            if not qualified:
                need(r['payload'] is None, 'failed geometry exported')
                continue
            raw = np.frombuffer(read(r['payload']), dtype='<f8')
            V, T = len(a['X']), len(a['F'])
            need(raw.shape == (3*V+T,), 'payload dimensions')
            P = raw[:3*V].reshape(V, 3)
            original = a['P'][fi] if scene == 'frond' else a['states'][f['state']]
            same(P, original, 'all display XYZ to raw archive')
            same(P[fixed], np.c_[a['X'][fixed], np.zeros(len(fixed))], 'fixed positions')
            if scene == 'frond':
                lam, info = target(sheet_mesh, v, c['fields'], **c.get('growth', {}))
                same(raw[3*V:], a['lam'][fi], 'archived lambda')
                need(np.allclose(lam, raw[3*V:], rtol=2e-13, atol=2e-14), 'recomputed lambda')
                es, eb, g = sheet.evaluate(P, lam)
                need(np.allclose(g, a['gradient'][fi], rtol=2e-7, atol=2e-12), 'raw force vector')
                need(abs(np.max(abs(g[sheet_mesh.free]))-r['force']) < 2e-12, 'independent force')
                for name in ['q', 'g_broad', 'g_edge', 'target_area', 'reference_area']:
                    need(abs(info[name]-(r['value'] if name == 'q' else r[name])) < 2e-12, 'growth '+name)
                need(r['geometry'] == f['geometry'] and r['success'] == f['solver']['success'] and r['exit'] == f['solver']['message'], 'geometry/exit')
                need(r['energy'] == f['solver']['energy_stretch']+f['solver']['energy_bend'], 'energy source')
                need(abs(es+eb-r['energy']) < 2e-12, 'energy recomputation')
                need(r['planarMinimum'] == (float(a[f'eigenvalues_{fi}'][0]) if f'eigenvalues_{fi}' in a else None), 'planar curvature')
                lambda_max = max(lambda_max, float(a['lam'][fi].max()))
            else:
                same(raw[3*V:], np.ones(T), 'coil has no material growth')
                geometry, _ = distances(sheet, guard, P, c['activation'])
                # Covers global AND remote minima, witnesses, material points and every active face.
                need(r['geometry'] == geometry == audit['frames'][fi]['geometry'], 'two gaps / all response locations')
                e, g, parts = evaluate(sheet, response, P, v)
                need(r['contact'] == parts['contact'] == f['contact'], 'actual response force and active count')
                need(r['force'] == f['free_gradient_inf'] and abs(max(abs(g))-r['force']) < 2e-13, 'coil free force')
                need(r['energy'] == f['total_energy'] and abs(e-r['energy']) < 2e-13, 'coil energy')
                need(r['exit'] == f['exit'] and r['certificate'] == audit['frames'][fi]['independent_static'], 'coil exit/certificate')
            bounds.setdefault(f'{group}/all', []).append(P)
            arrays[(key, v)] = (P, a['F'], a['X'])
            count += 1
    from check_growth import check as check_growth
    count += check_growth(index, read, bounds, arrays)
    need(index['lambdaMax'] == lambda_max, 'common lambda scale')
    need(set(index['bounds']) == set(bounds), 'common framing identity')
    need(set(index['hulls']) == set(bounds), 'common silhouette identity')
    for key, parts in bounds.items():
        P = np.concatenate(parts)
        same(index['bounds'][key], [P.min(0), P.max(0)], 'shared camera framing '+key)
        hull = np.frombuffer(read(index['hulls'][key]), dtype='<f8').reshape(-1, 3)
        original_points = set(map(tuple, P))
        need(len(hull) > 2 and all(tuple(p) in original_points for p in hull), 'camera points are original points')
        # Independently verify containment of ALL original positions, not just the
        # exporter's chosen points; camera-only hulls never become surface geometry.
        dims = 2 if np.ptp(P[:, 2]) == 0 else 3
        equations = ConvexHull(hull[:, :dims]).equations
        need(np.max(P[:, :dims] @ equations[:, :-1].T + equations[:, -1]) < 1e-10, 'camera hull clips original geometry')
    for v in [0, .04, .06]:
        same(arrays['frond/main', v][0], arrays['frond/spread', v][0], 'shared pre-intervention shape')
    same(arrays['frond/main', .09][1], arrays['frond/spread', .09][1], 'matched topology')
    main = np.load(ROOT/'experiments/frond/data/v1/main/history.npz')
    spread = np.load(ROOT/'experiments/frond/data/v1/spread/history.npz')
    same(main['initial'][:4], spread['initial'][:4], 'matched actual perturbation / continuation')
    same(main['lam'][:3], spread['lam'][:3], 'shared pre-intervention input')
    need({p.name for p in data.iterdir() if p.is_file()} == used, 'unreferenced payload (including forbidden/failed frames)')
    return dict(cases=len(index['cases']), frames=count, files=len(used), bytes=sum((data/n).stat().st_size for n in used))


def negative(data, scratch):
    """Re-sign altered packages so only semantic comparison can catch the change."""
    results = []
    for mutation in ['xyz', 'topology', 'fixed', 'lambda', 'gaps', 'active', 'force', 'identity', 'qualification', 'missing-source', 'camera-clipped', 'deep-xyz', 'deep-path', 'deep-down', 'deep-angle', 'fork-trace', 'fork-prominence', 'fork-area', 'deep-replay-source', 'resolution-anchor', 'resolution-faces', 'resolution-pairs', 'resolution-local', 'resolution-focus', 'resolution-xyz', 'resolution-path', 'resolution-source']:
        with tempfile.TemporaryDirectory(prefix='grow-negative-', dir=scratch) as tmp:
            dest = Path(tmp)/'data';shutil.copytree(data, dest)
            idx = json.loads((dest/'index.json').read_text())
            key = 'overfold/refined' if mutation.startswith('resolution-') else 'overfold/narrow' if mutation.startswith('deep-') else 'fork/edge' if mutation.startswith('fork-') else 'coil/skew' if mutation in ['gaps', 'active'] else 'frond/main'
            ref = idx['cases'][key];meta = json.loads((dest/ref['file']).read_text());r = meta['frames'][-1]
            def rewrite(ref, payload):
                b = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                (dest/ref['file']).write_bytes(b);ref.update(bytes=len(b), sha256=hashlib.sha256(b).hexdigest())
            if mutation in ['resolution-anchor','resolution-faces','resolution-pairs']:
                mesh=json.loads((dest/meta['mesh']['file']).read_text());d=mesh['materialDetail']
                if mutation=='resolution-anchor':d['anchor'][0]+=.01
                elif mutation=='resolution-faces':d['faces'][0]+=1
                else:d['pairs'][0][0]+=1
                rewrite(meta['mesh'],mesh)
            elif mutation=='resolution-local':meta['frames'][3]['localMax']=r['localMax']
            elif mutation=='resolution-focus':idx['resolutionDetail']['focus'][0]+=.01
            elif mutation=='resolution-path':r['certificate']['active']=1
            elif mutation=='resolution-source':meta['sources'].pop(next(k for k in meta['sources'] if k.endswith('replay.json')))
            elif mutation in ['deep-xyz','resolution-xyz']:
                raw = np.frombuffer((dest/r['payload']['file']).read_bytes(), dtype='<f8').copy();raw[400] += .002;rewrite(r['payload'], raw.tobytes())
            elif mutation == 'deep-path':r['certificate']['active'] = 1
            elif mutation == 'deep-down':r['geometry']['down_faces'] += 1
            elif mutation == 'deep-angle':r['geometry']['max_angle_pair'][0] += 1
            elif mutation == 'fork-trace':r['trace']['vertices'][0] += 1
            elif mutation == 'fork-prominence':r['trace']['prominences'][0] += .001
            elif mutation == 'fork-area':r['extraOuterShare'] += .01
            elif mutation == 'deep-replay-source':meta['sources'][next(k for k in meta['sources'] if k.endswith('replay.json'))] = '0'*64
            elif mutation in ['xyz', 'lambda']:
                raw = np.frombuffer((dest/r['payload']['file']).read_bytes(), dtype='<f8').copy()
                raw[300 if mutation == 'xyz' else -1] += .001
                rewrite(r['payload'], raw.tobytes())
            elif mutation in ['topology', 'fixed']:
                mesh = json.loads((dest/meta['mesh']['file']).read_text())
                if mutation == 'topology':mesh['F'][0][0] += 1
                else:mesh['fixed'][0] += 1
                rewrite(meta['mesh'], mesh)
            elif mutation == 'gaps':
                # At k=0 the two minima differ: avoid an accidental identity swap.
                r = meta['frames'][0]
                r['geometry']['minimum'], r['geometry']['remote_minimum'] = r['geometry']['remote_minimum'], r['geometry']['minimum']
            elif mutation == 'active':r['geometry']['active'][0]['face_pair'][0] += 1
            elif mutation == 'force':r['force'] += .001
            elif mutation == 'identity':r['frame'] = 2
            elif mutation == 'qualification':r['qualified'] = False
            elif mutation == 'camera-clipped':
                ref_hull = idx['hulls']['frond/all']
                hull = np.frombuffer((dest/ref_hull['file']).read_bytes(), dtype='<f8').copy().reshape(-1, 3)
                hull *= .5
                rewrite(ref_hull, hull.tobytes())
            else:meta['sources'].pop(next(iter(meta['sources'])))
            rewrite(ref, meta);(dest/'index.json').write_text(json.dumps(idx))
            try:check(dest)
            except (ValueError, KeyError) as e:results.append(dict(mutation=mutation, rejected=str(e)))
            else:raise ValueError('semantic negative passed: '+mutation)
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path(__file__).with_name('data'))
    parser.add_argument('--negative', action='store_true')
    parser.add_argument('--scratch', type=Path)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    result = check(args.data)
    if args.negative:
        need(args.scratch is not None and args.scratch.is_dir(), '--negative requires an existing --scratch directory')
        result['negative'] = negative(args.data, args.scratch)
    if args.report:
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    print(json.dumps(result, ensure_ascii=False))
