"""Real continuation with centroid radial growth; no prescribed angular mode."""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from scipy.optimize import brentq
from folds.energy import Sheet
from folds.history import History, load
from folds.mesh import ring
from folds.runs import STRICT, PLANAR
from folds.solver import relax
from folds.stability import spectrum, energy_curvature, unstable_perturbation

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SCHEMA = 'edge.study/1'


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+'\n')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def provenance():
    names = ['src/folds/'+n+'.py' for n in ('energy', 'mesh', 'solver', 'stability', 'history', 'geometry', 'runs')]
    names += ['uv.lock', 'experiments/edge/study.py']
    return {n: digest(REPO/n) for n in names}


def face_input(mesh, p):
    """Return reference face areas and radial exponent (rotation invariant)."""
    if not np.isfinite(p) or p <= 0:
        raise ValueError('p must be positive and finite')
    r0 = np.linalg.norm(mesh.X[mesh.boundaries['inner'][0]])
    center = mesh.X[mesh.F].mean(1)
    rho = np.clip((np.linalg.norm(center, axis=1)-r0)/(1-r0), 0, 1)
    edges = mesh.X[mesh.F[:, 1:]]-mesh.X[mesh.F[:, :1]]
    return np.linalg.det(edges)/2, rho**p


def growth(mesh, p, control, value):
    """area_excess is discrete sum(A0 lambda²)/sum(A0)-1, not deformed area."""
    if not np.isfinite(value) or value < 0 or control not in ('area_excess', 'g'):
        raise ValueError('nonnegative finite load and known control required')
    area, w = face_input(mesh, p)
    if control == 'g' or value == 0:
        g = float(value)
    else:
        def residual(g):
            return np.dot(area, np.expm1(2*g*w))/area.sum()-value
        hi = 1.
        while residual(hi) < 0:
            hi *= 2
            if hi > 128:
                raise ValueError('area load outside safe growth range')
        g = brentq(residual, 0, hi, xtol=1e-14)
    lam = np.exp(g*w)
    excess = float(np.dot(area, np.expm1(2*g*w))/area.sum())
    # Fraction of added target area in the outer quarter of material width.
    r0 = np.linalg.norm(mesh.X[mesh.boundaries['inner'][0]])
    rho = (np.linalg.norm(mesh.X[mesh.F].mean(1), axis=1)-r0)/(1-r0)
    added = area*np.expm1(2*g*w)
    return lam, dict(g=g, area_excess=excess, target_area=float(np.dot(area, lam**2)),
                     reference_area=float(area.sum()), max_face_lambda=float(lam.max()),
                     outer_quarter_added_area_fraction=float(added[rho >= .75].sum()/added.sum()) if added.sum() else None)


def validate_spec(spec):
    if spec['schema'] != SCHEMA or not spec['runs']:
        raise ValueError('unsupported/empty spec')
    seen = set()
    for r in spec['runs']:
        name = r['id']
        if name in seen or not name or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in name):
            raise ValueError('unique safe run IDs required')
        seen.add(name)
        values = np.asarray(r['loads'], float)
        if (values.ndim != 1 or len(values) < 2 or values[0] != 0 or
                not np.isfinite(values).all() or np.any(np.diff(values) <= 0)):
            raise ValueError('increasing finite loads starting at zero required')
        if not np.isfinite(r['beta']) or r['beta'] <= 0 or not np.isfinite(r['perturb_free_rms']) or r['perturb_free_rms'] <= 0:
            raise ValueError('positive beta and perturbation required')
        if not isinstance(r['seed'], int) or r['seed'] < 0:
            raise ValueError('nonnegative integer seed required')
        mesh = ring(**r['mesh'])
        for v in values:
            growth(mesh, r['p'], r['control'], v)


def simulate(run, out):
    out = Path(out)
    if out.exists():
        raise FileExistsError(f'refuse overwrite: {out}')
    mesh = ring(**run['mesh'])
    sheet = Sheet(mesh, run['beta'])
    config = dict(run, schema='folds.config/1', study_schema=SCHEMA,
                  loading='current-load-negative-curvature-v1', visibility_threshold=.001,
                  growth_definition='lambda_f=exp(g*clip((norm(mean(X_f))-r0)/(1-r0),0,1)^p)',
                  solver=asdict(STRICT), planar_solver=asdict(PLANAR), eigenpairs=16,
                  cluster_atol=1e-7, cluster_rtol=.05, code_sha256=provenance())
    h = History(mesh, config)
    rng = np.random.default_rng(run['seed'])
    P = mesh.flat()
    evidence = {}
    for i, value in enumerate(run['loads']):
        lam, loading = growth(mesh, run['p'], run['control'], value)
        before = P.copy()
        preflight = None
        perturb = {'status': 'continued_nonplanar_branch'}
        failure = None
        if np.std(P[mesh.free, 2]) < .001:
            planar, pg, ps, pt = relax(sheet, P, lam, PLANAR, planar=True)
            if not ps['force_converged']:
                h.append(planar, before, lam, pg, dict(load=value, **loading, solver=ps, failure='planar_preflight_force'), pt)
                break
            count = min(config['eigenpairs'], len(mesh.free))
            while True:
                values, vectors, residuals = spectrum(sheet, planar, lam, count)
                width = max(config['cluster_atol'], config['cluster_rtol']*abs(values[0]))
                active = (values <= values[0]+width) & (values < -1e-9)
                if not np.all(active) or count == len(mesh.free):
                    break
                count = min(2*count, len(mesh.free))
            prefix = f'p{i}_'
            evidence.update({prefix+'P': planar, prefix+'initial': before, prefix+'gradient': pg,
                             prefix+'trace': pt, prefix+'values': values, prefix+'vectors': vectors})
            preflight = dict(prefix=prefix, solver=ps, eigenvalues=values.tolist(), residuals=residuals.tolist(),
                             energy_curvature=energy_curvature(sheet, planar, lam, vectors[:, 0]))
            P, perturb = unstable_perturbation(sheet, planar, lam, values, vectors, rng, rms=run['perturb_free_rms'])
            if perturb['status'] == 'descent_unresolved':
                failure = 'unresolved_negative_descent'
        initial = P.copy()
        P, grad, stop, trace = relax(sheet, initial, lam, STRICT)
        record = dict(load=value, **loading, solver=stop, preflight=preflight, perturbation=perturb)
        if failure:
            record['failure'] = failure
        h.append(P, initial, lam, grad, record, trace)
        f = h.records[-1]
        print(f"{run['id']} load={value:g} g={loading['g']:.5f} area+={loading['area_excess']:.5f} "
              f"rms={f['observation']['rim_rms']:.6f} k={f['observation']['visible_k']} "
              f"force={stop['free_gradient_inf']:.3g} geometry={f['geometry']['status']}", flush=True)
        if not stop['force_converged'] or failure:
            break
    h.save(out)
    np.savez_compressed(out/'preflight.npz', **evidence)
    return h


def run_study(spec_path, out, only=None):
    spec = json.loads(Path(spec_path).read_text())
    validate_spec(spec)
    if only and only not in {r['id'] for r in spec['runs']}:
        raise ValueError('unknown --only ID')
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if (out/'spec.json').exists() and json.loads((out/'spec.json').read_text()) != spec:
        raise ValueError('destination has another spec')
    write_json(out/'spec.json', spec)
    for r in spec['runs']:
        if only and r['id'] != only:
            continue
        t = time.monotonic()
        simulate(r, out/'runs'/r['id'])
        print(f"saved {r['id']} in {time.monotonic()-t:.1f}s", flush=True)


def sources(root):
    root = Path(root)
    spec = json.loads((root/'spec.json').read_text())
    validate_spec(spec)
    for r in spec['runs']:
        yield r, root/'runs'/r['id']


def main():
    parser = argparse.ArgumentParser(__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    r = sub.add_parser('run')
    r.add_argument('--spec', type=Path, default=HERE/'sampling.json')
    r.add_argument('--out', type=Path, required=True)
    r.add_argument('--only')
    for name in ('build', 'check', 'plot'):
        sub.add_parser(name).add_argument('root', type=Path)
    args = parser.parse_args()
    if args.command == 'run':
        run_study(args.spec, args.out, args.only)
    elif args.command == 'build':
        from .report import build
        build(args.root)
    elif args.command == 'check':
        from .audit import check
        check(args.root)
    else:
        from .figures import plot
        plot(args.root)


if __name__ == '__main__':
    main()
