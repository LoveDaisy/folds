"""One relationship gate for audited main/spread comparisons and figures."""
import hashlib
import inspect
import json
from pathlib import Path
import numpy as np
from .study import fields, mesh_for, target


class Snapshots(dict):
    """Audited arrays/metadata plus configurations bound to the same audit."""
    def __init__(self):
        super().__init__()
        self.configs = {}


def checked(paths):
    from .audit import check, require
    archives = Snapshots()
    for path in dict.fromkeys(Path(p) for p in paths):
        report, archives[path] = check(path, return_loaded=True)
        raw = (path / 'config.json').read_bytes()
        require(hashlib.sha256(raw).hexdigest() == report['config_sha256'], 'configuration changed after audit')
        archives.configs[path] = json.loads(raw)
    return archives


def resolved(function, *args, **kwargs):
    bound = inspect.signature(function).bind(*args, **kwargs)
    bound.apply_defaults()
    return {k: v for k, v in bound.arguments.items() if k != 'mesh'}


def validate(archives, main, spread):
    """Return exact common frames; absent loads are diagnostics, never interpolated.

    Validation does not require candidates: force/geometry failures remain available
    to diagnostics, but consumers must withhold their deformed surfaces.
    """
    from .audit import require, close
    main, spread = Path(main), Path(spread)
    a, ma = archives[main]; b, mb = archives[spread]
    c, cb = archives.configs[main], archives.configs[spread]
    require(c['id'] == 'main' and cb['id'] == 'spread', 'paired arm identity')
    mesh = mesh_for(**c['mesh'])
    for key in ('mesh', 'seed', 'perturb_rms', 'kappa', 'solver', 'model', 'backend'):
        require(c[key] == cb[key], 'matched input ' + key)
    require(resolved(fields, mesh, **c['fields']) == resolved(fields, mesh, **cb['fields']), 'matched input fields')
    growth = resolved(target, mesh, 0, c['fields'], **c.get('growth', {}))
    control = resolved(target, mesh, 0, cb['fields'], **cb.get('growth', {}))
    require(growth['spread'] is False and control['spread'] is True, 'paired growth laws: main must localize, spread must remain broad')
    require(growth['broad_q'] == control['broad_q'], 'matched intervention threshold')
    # Pairing denotes the original experiment, whose intervention point belongs
    # to target's definition, not to two mutually agreeing input records.
    threshold = resolved(target, mesh, 0, c['fields'])['broad_q']
    require(growth['broad_q'] == threshold, 'original intervention threshold required for main/spread pairing')
    for key in ('X', 'F', 'fixed', 'fixed_positions', 'kappa', 'material_angles', 'boundary_free', 'boundary_rim', 'boundary_base'):
        require(np.array_equal(a[key], b[key]), 'matched actual input ' + key)
    require(np.array_equal(a['initial'][0], b['initial'][0]), 'actual initial state mismatch')
    qa = {f['q']: i for i, f in enumerate(ma['frames'])}
    qb = {f['q']: i for i, f in enumerate(mb['frames'])}
    require(len(qa) == len(ma['frames']) and len(qb) == len(mb['frames']), 'duplicate paired load')
    area = np.linalg.det(a['X'][a['F'][:, 1:]] - a['X'][a['F'][:, :1]]) / 2
    rows = []
    for q in sorted(qa.keys() & qb.keys()):
        i, j = qa[q], qb[q]
        require([f['q'] for f in ma['frames'][:i+1]] == [f['q'] for f in mb['frames'][:j+1]],
                'matched loading history')
        A, B = float(area @ a['lam'][i]**2), float(area @ b['lam'][j]**2)
        close(A, B, 'matched actual target area', atol=2e-13, rtol=0)
        close(A, ma['frames'][i]['target_area'], 'main actual target area', atol=2e-13, rtol=0)
        close(B, mb['frames'][j]['target_area'], 'spread actual target area', atol=2e-13, rtol=0)
        delta = float(np.max(abs(a['lam'][i] - b['lam'][j])))
        if q <= threshold:
            for key in ('initial', 'P', 'lam'):
                require(np.array_equal(a[key][i], b[key][j]), 'pre-intervention ' + key + ' mismatch')
        else:
            require(delta > 1e-12, 'post-intervention actual lambda must differ')
            # At the first intervention, the actual incoming state must coincide.
            if i > 0 and j > 0 and ma['frames'][i-1]['q'] <= threshold and mb['frames'][j-1]['q'] <= threshold:
                require(np.array_equal(a['initial'][i], b['initial'][j]), 'actual intervention initial state mismatch')
        rows.append(dict(q=q, main_frame=i, spread_frame=j, lambda_max_difference=delta, actual_area_difference=A-B))
    missing = [dict(q=q, missing='spread' if q not in qb else 'main') for q in sorted(qa.keys() ^ qb.keys())]
    return dict(frames=rows, missing=missing, intervention_threshold=threshold,
                post_intervention_observed=any(r['q'] > threshold for r in rows))
