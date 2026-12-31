"""Deterministic, per-frame derivatives and group-wide camera hulls. Never reads display.json or runs a solver."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from scipy.spatial import ConvexHull

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
CASES = {'frond': ['main', 'spread'], 'coil': ['aligned', 'tilted_deep', 'skew', 'skew_backward']}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def build(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    index = dict(schema='folds.grow/1', cases={}, lambdaMax=1., bounds={}, hulls={})
    bounds = {}
    for scene, cases in CASES.items():
        base = ROOT / 'experiments' / scene / 'data/v1'
        seal = json.loads((base / 'manifest.json').read_text())
        for case in cases:
            folder = base / case
            names = ['history.npz', 'history.json', 'config.json'] + (['audit.json'] if scene == 'coil' else [])
            sources = {}
            for name in names:
                data = (folder / name).read_bytes()
                require(digest(data) == seal['files'][case + '/' + name], 'unsealed source: ' + case + '/' + name)
                sources[str((folder / name).relative_to(ROOT))] = digest(data)
            a = np.load(folder / 'history.npz', allow_pickle=False)
            history = json.loads((folder / 'history.json').read_text())
            config = json.loads((folder / 'config.json').read_text())
            audit = json.loads((folder / 'audit.json').read_text()) if scene == 'coil' else None
            fixed = a['fixed'] if scene == 'frond' else np.array([0, config['sheet']['ny']+1, config['sheet']['ny']+2])
            # Topology and input coordinates remain binary64 / uint32. No quantization.
            mesh = dict(scene=scene, case=case, X=a['X'].tolist(), F=a['F'].tolist(), fixed=fixed.tolist(),
                        kappa=a['kappa'].tolist() if scene == 'frond' else None)
            def save(name, data):
                (out / name).write_bytes(data)
                return dict(file=name, sha256=digest(data), bytes=len(data))
            mesh_ref = save(f'{scene}-{case}-mesh.json', encode(mesh))
            records = []
            for fi, f in enumerate(history['frames']):
                if scene == 'frond' and f['q'] not in [0, .04, .06, .09]:
                    continue
                qualified = (f['candidate'] and f['solver']['force_converged'] and f['geometry']['status'] == 'certified_no_intersection') if scene == 'frond' else (f['force_converged'] and audit['frames'][fi]['independent_static']['status'] == 'certified_no_intersection')
                value = f['q'] if scene == 'frond' else f['curvature']
                rec = dict(scene=scene, case=case, frame=fi, value=value, qualified=bool(qualified),
                           state=fi if scene == 'frond' else f['state'], stability=f['stability'])
                if scene == 'frond':
                    rec.update(force=f['solver']['free_gradient_inf'], exit=f['solver']['message'], success=f['solver']['success'],
                               energy=f['solver']['energy_stretch']+f['solver']['energy_bend'], geometry=f['geometry'],
                               target_area=f['target_area'], reference_area=f['reference_area'],
                               g_broad=f['g_broad'], g_edge=f['g_edge'],
                               planarMinimum=float(a[f'eigenvalues_{fi}'][0]) if f'eigenvalues_{fi}' in a else None)
                    P, lam = a['P'][fi], a['lam'][fi]
                    index['lambdaMax'] = max(index['lambdaMax'], float(lam.max()))
                else:
                    rec.update(force=f['free_gradient_inf'], exit=f['exit'], energy=f['total_energy'],
                               contact=f['contact'], geometry=audit['frames'][fi]['geometry'],
                               certificate=audit['frames'][fi]['independent_static'])
                    P, lam = a['states'][f['state']], np.ones(len(a['F']))
                group = 'frond' if scene == 'frond' else ('direction' if case in ['aligned', 'tilted_deep'] else 'mesh')
                if qualified:
                    bounds.setdefault(f'{group}/all', []).append(P)
                bounds.setdefault(f'{group}/all', []).append(np.c_[a['X'], np.zeros(len(a['X']))])
                # Qualification happens before writing geometry, including for future inputs.
                rec['payload'] = save(f'{scene}-{case}-f{fi}.bin', np.r_[P.ravel(), lam].astype('<f8').tobytes()) if qualified else None
                records.append(rec)
            meta = dict(schema='folds.grow.case/1', scene=scene, case=case, sources=sources, mesh=mesh_ref,
                        config=config, frames=records)
            index['cases'][scene + '/' + case] = save(f'{scene}-{case}.json', encode(meta))
    from export_growth import extend
    extend(index, bounds, save, encode)
    for key, arrays in bounds.items():
        p = np.concatenate(arrays)
        index['bounds'][key] = [p.min(0).tolist(), p.max(0).tolist()]
        # Only original extreme points, used exclusively to fit the shared camera.
        # A 3D bounding box is too conservative for the open, curved silhouette.
        points = p[:, :2] if np.ptp(p[:, 2]) == 0 else p
        hull = p[np.sort(ConvexHull(points).vertices)]
        index['hulls'][key] = save('fit-'+key.replace('/', '-')+'.bin', hull.astype('<f8').tobytes())
    save('index.json', encode(index))
    return index


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, default=Path(__file__).with_name('data'))
    build(p.parse_args().out)
    print('exported twelve cases; original binary64 positions; only qualified frames')
