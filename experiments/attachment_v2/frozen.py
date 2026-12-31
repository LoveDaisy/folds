"""Exact registered inputs, anchored outside the record being verified.

The immutable historical manifest is the source authority, not a digest supplied
by the candidate study. No input export or re-signing step exists here.
"""
import hashlib
import json
from pathlib import Path
import numpy as np
from folds.mesh import Mesh

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
HISTORICAL_SHA256 = '74b33ef773e6873f2e074500e2f6debf28dfb5e9d60851e3565d2f9496aae2fd'


def need(ok, message):
    if not ok:
        raise ValueError('frozen input '+message)


def same_bits(a, b):
    """Array identity includes signed zero, dtype/byte order and logical shape."""
    a, b = np.asarray(a), np.asarray(b)
    return a.shape == b.shape and a.dtype == b.dtype and a.tobytes(order='C') == b.tobytes(order='C')


def historical():
    raw = (ROOT/'manifest.json').read_bytes()
    need(hashlib.sha256(raw).hexdigest() == HISTORICAL_SHA256, 'historical manifest bytes')
    return json.loads(raw)['sha256']


def source(relative):
    path = ROOT/relative
    raw = path.read_bytes()
    need(hashlib.sha256(raw).hexdigest() == historical()[str(path.relative_to(REPO))], 'source bytes '+relative)
    return path


def study():
    return json.loads(source('metric-data/study.json').read_text())


def input_key(config):
    # These three parameters select mechanics, never material/growth/noise inputs.
    return {k: v for k, v in config.items() if k not in ('schema', 'bending', 'kappa')}


def registered(c):
    key = input_key(json.loads(json.dumps(c.dictionary())))
    return next((s['name'] for s in study()['runs'] if input_key(s['config']) == key), None)


def exact_inputs(name):
    # Both files are checked against a fixed historical authority, even when
    # verifying a candidate at this same path. A self-consistent rewrite fails.
    with np.load(source('metric-data/'+name+'/history.npz'), allow_pickle=False) as z:
        mesh = Mesh(z['X'], z['F'], z['fixed'], z['fixed_positions'],
                    {k.removeprefix('boundary_'): z[k] for k in z.files if k.startswith('boundary_')})
    with np.load(source('metric-data/'+name+'/inputs.npz'), allow_pickle=False) as z:
        fields = {k: z[k] for k in z.files}
    return mesh, fields


def check_reconstruction(c, mesh, fields, generated, rebuilt):
    """Tolerances apply only to independently derived numbers, never identity.

    Coordinate budget: 8 binary64 eps at unit radius (trig and products).
    Field budgets retain the original attachment independent audit's bounds;
    target bisection versus Brent has a 3e-14 absolute budget. No noise tolerance.
    """
    need(np.allclose(mesh.X, generated.X, atol=8*np.finfo(float).eps, rtol=0), 'coordinate formula')
    for k in ('F', 'fixed', 'fixed_positions'):
        need(same_bits(getattr(mesh, k), getattr(generated, k)), 'discrete mesh '+k)
    need(set(mesh.boundaries) == set(generated.boundaries), 'boundary inventory')
    for k in mesh.boundaries:
        need(same_bits(mesh.boundaries[k], generated.boundaries[k]), 'boundary '+k)
    need(set(fields) == set(rebuilt), 'field inventory')
    for k in fields:
        if k in ('noise_full_z', 'noise_applied_z') or fields[k].dtype.kind in 'biu':
            need(same_bits(fields[k], rebuilt[k]), 'discrete/noise formula '+k)
        else:
            need(np.allclose(fields[k], rebuilt[k], atol=3e-14, rtol=2e-14), 'field formula '+k)
    # Independent edge-count / scalar projection / bisection chain, not the
    # vectorized production growth implementation used above.
    from experiments.attachment.audit import independent_fields, edge_set
    area, distance, fixed, reference, lam, boundary, excluded = independent_fields(c, mesh)
    need(np.allclose(fields['face_area0'], area, atol=2e-17, rtol=2e-14), 'independent area')
    need(np.allclose(fields['face_distance'], distance, atol=3e-16, rtol=2e-14), 'independent distance')
    need(same_bits(fields['fixed_mask'], fixed), 'independent fixed')
    need(same_bits(fields['growth_reference_fixed_mask'], reference), 'independent growth mask')
    for k, edges in [('growth_reference_edges', boundary[~excluded]), ('growth_excluded_edges', boundary[excluded]),
                     ('free_edges', boundary[~fixed[boundary].all(1)]), ('fixed_edges', boundary[fixed[boundary].all(1)])]:
        need(edge_set(fields[k]) == edge_set(edges), 'independent '+k)
    need(np.allclose(fields['face_lambda_schedule'], lam, atol=3e-14, rtol=1e-14), 'independent target')
    need(np.allclose(lam**2@area/area.sum(), 1+np.asarray(c.area_excess), atol=1e-13, rtol=0), 'area matching')
