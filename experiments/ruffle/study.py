"""Run portable staged radial growth without prescribed angular structure."""
import argparse
from dataclasses import asdict
import hashlib
import json
import time
from pathlib import Path
import numpy as np
from scipy.linalg import eigh
from scipy.optimize import brentq
from folds.mesh import ring, Mesh
from folds.energy import Sheet
from folds.ruffle_patch_v2 import PatchSheet
from folds.solver import SolverOptions
from folds.ruffle_solver_v1 import relax
from folds.stability import unstable_perturbation, energy_curvature, height_hessian
from folds.history import History

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OPTIONS = SolverOptions(ftol=2e-15, gtol=2e-8, maxiter=24000, maxfun=30000, maxls=40, gradient_accept=1e-7)


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+'\n')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_mesh(config):
    config = dict(config)
    grading = config.pop('grading', 1.)
    if not np.isfinite(grading) or grading <= 0: raise ValueError('positive finite grading required')
    mesh = ring(**config)
    n, m, r0 = config['n'], config['m'], config.get('r0', .4)
    t = np.linspace(0, 1, m+1)
    radii = r0+(1-r0)*(1-(1-t)**grading)
    angle = mesh.material_angles
    X = np.c_[np.cos(angle), np.sin(angle)]*np.repeat(radii, n)[:, None]
    return Mesh(X, mesh.F, mesh.fixed, mesh.fixed_positions, mesh.boundaries, angle)


def inputs(mesh, load, broad_q=.04, broad_p=3., edge_p=32., single=False, simultaneous_final_q=None):
    if not np.isfinite([load, broad_q, broad_p, edge_p]).all() or min(load, broad_q) < 0 or min(broad_p, edge_p) <= 0:
        raise ValueError('finite nonnegative loads and positive radial exponents required')
    A = np.linalg.det(mesh.X[mesh.F[:, 1:]]-mesh.X[mesh.F[:, :1]])/2
    r0 = np.linalg.norm(mesh.X[mesh.boundaries['inner'][0]])
    rho = np.clip((np.linalg.norm(mesh.X[mesh.F].mean(1), axis=1)-r0)/(1-r0), 0, 1)
    wb, we = rho**broad_p, rho**edge_p
    def amplitude(base, w, q):
        if q == 0: return 0.
        def f(g): return np.dot(A, np.exp(2*(base+g*w)))/A.sum()-1-q
        return brentq(f, 0., 8., xtol=1e-14)
    if simultaneous_final_q is not None:
        if single or not np.isfinite(simultaneous_final_q) or simultaneous_final_q<=0 or load>simultaneous_final_q:
            raise ValueError('simultaneous path requires a positive final q and load within range')
        final_lam, info=inputs(mesh,simultaneous_final_q,broad_q,broad_p,edge_p)
        final_log=np.log(final_lam)
        alpha=0. if load==0 else brentq(lambda a:np.dot(A,np.exp(2*a*final_log))/A.sum()-1-load,0.,2.,xtol=1e-14)
        gb,ge=alpha*info['g_broad'],alpha*info['g_edge']
        lam=np.exp(alpha*final_log)
        qb=float(np.dot(A,np.exp(2*gb*wb))/A.sum()-1)
        return lam,dict(load=float(load),broad_q=qb,g_broad=gb,g_edge=ge,target_area=float(np.dot(A,lam**2)),reference_area=float(A.sum()),area_excess=float(np.dot(A,lam**2)/A.sum()-1))
    qb = min(load, broad_q) if not single else 0.
    gb = amplitude(np.zeros(len(A)), wb, qb)
    ge = amplitude(gb*wb, we, load) if load > qb else 0.
    lam = np.exp(gb*wb+ge*we)
    return lam, dict(load=float(load), broad_q=float(qb), g_broad=gb, g_edge=ge,
                     target_area=float(np.dot(A, lam**2)), reference_area=float(A.sum()),
                     area_excess=float(np.dot(A, lam**2)/A.sum()-1))


def bending_field(mesh,edge_ratio=1.,width=.15):
    if not np.isfinite([edge_ratio,width]).all() or edge_ratio<=0 or not 0<width<=1:raise ValueError('positive edge ratio and width in (0,1]')
    r0=np.linalg.norm(mesh.X[mesh.boundaries['inner'][0]])
    rho=(np.linalg.norm(mesh.X,axis=1)-r0)/(1-r0)
    t=np.clip((rho-(1-width))/width,0,1)
    return np.exp(np.log(edge_ratio)*t*t*(3-2*t))


def simulate(run, out, native_dir=None):
    out = Path(out)
    if out.exists(): raise FileExistsError(out)
    mesh = make_mesh(run['mesh'])
    cls = {'legacy':Sheet, 'quadratic-patch-natural-v2':PatchSheet}[run['model']]
    coefficient=run['coefficient']
    if run.get('bending_field'):
        if run['model']=='legacy':raise ValueError('legacy beta remains scalar')
        coefficient=coefficient*bending_field(mesh,**run['bending_field'])
    sheet = cls(mesh, coefficient)
    backend = dict(backend='numpy-reference')
    if native_dir and run.get('model') == 'quadratic-patch-natural-v2':
        from folds.ruffle_native_v1 import build, NativePatchSheet
        library, backend = build(native_dir)
        sheet = NativePatchSheet(sheet, library)
    names = ['src/folds/ruffle_precondition_v1.py', 'src/folds/ruffle_solver_v1.py', 'src/folds/ruffle_patch_v2.py', 'src/folds/ruffle_native_v1.c', 'src/folds/ruffle_native_v1.py', 'src/folds/energy.py', 'src/folds/mesh.py', 'src/folds/solver.py',
             'src/folds/stability.py', 'src/folds/history.py', 'src/folds/geometry.py', 'experiments/ruffle/study.py', 'experiments/ear/collision.py', 'uv.lock']
    config = dict(run, schema='ruffle.run/1', backend=backend, solver=asdict(OPTIONS), visibility_threshold=.001,
                  code_sha256={n:sha(REPO/n) for n in names})
    h = History(mesh, config)
    rng = np.random.default_rng(run['seed'])
    P = mesh.flat()
    evidence = {}
    for i, q in enumerate(run['loads']):
        lam, loading = inputs(mesh, q, **run['growth'])
        preflight = None
        perturb = dict(status='continued_nonplanar')
        if np.std(P[mesh.free, 2]) < 1e-5 and q > 0:
            planar, pg, ps, pt = relax(sheet, P, lam, OPTIONS, planar=True, retain_history=run.get('retain_history',False))
            if not ps['force_converged']:
                h.append(planar, P, lam, pg, dict(**loading, solver=ps, failure='planar_force', stability='not_assessed'), pt)
                break
            H = height_hessian(sheet, planar, lam) if run.get('model') == 'legacy' else sheet.height_hessian(planar, lam)
            count = min(16, len(mesh.free))
            while True:
                vals, vecs = eigh(H.toarray(), subset_by_index=(0, count-1), driver='evr')
                active = (vals < -1e-9) & (vals <= vals[0]+max(1e-7, .05*abs(vals[0])))
                if not active.all() or count == len(mesh.free): break
                count = min(count*2, len(mesh.free))
            preflight = dict(solver=ps, eigenvalues=vals.tolist(),
                             residuals=np.linalg.norm(H@vecs-vecs*vals, axis=0).tolist(),
                             energy_curvature=energy_curvature(sheet, planar, lam, vecs[:, 0]))
            evidence.update({f'p{i}_P':planar, f'p{i}_gradient':pg, f'p{i}_values':vals, f'p{i}_vectors':vecs, f'p{i}_trace':pt})
            P, perturb = unstable_perturbation(sheet, planar, lam, vals, vecs, rng, rms=run.get('perturb_rms', .001))
        if perturb['status'] == 'energy_descent':
            perturb['actual_free_rms'] = perturb['amplitude_l2']/np.sqrt(len(mesh.free))
        initial = P.copy()
        start = time.monotonic()
        P, grad, stop, trace = relax(sheet, initial, lam, OPTIONS, retain_history=run.get('retain_history',False))
        record = dict(**loading, solver=stop, preflight=preflight, perturbation=perturb, stability='not_assessed')
        h.append(P, initial, lam, grad, record, trace)
        f = h.records[-1]
        f['projection_geometry'] = f['geometry']
        if f['geometry']['status'] == 'unknown':
            from experiments.ear.collision import spatial_certificate
            f['geometry'] = spatial_certificate(mesh, P)
        print(f"{run['id']} f{i} q={q:g} rms={f['observation']['rim_rms']:.5f} k={f['observation']['visible_k']} "
              f"force={stop['free_gradient_inf']:.3g} it={stop['iterations']} geometry={f['geometry']['status']} t={time.monotonic()-start:.1f}", flush=True)
        # Persist every actual state, including failures. No geometric fallback.
        if not stop['force_converged']: break
    h.save(out)
    np.savez_compressed(out/'bending.npz', kappa=np.broadcast_to(coefficient,(len(mesh.X),)))
    np.savez_compressed(out/'preflight.npz', **evidence)
    return h


def validate_spec(spec):
    if spec.get('schema') != 'ruffle.study/1' or not spec.get('runs'): raise ValueError('unsupported or empty spec')
    seen=set()
    for r in spec['runs']:
        name=r['id']
        if name in seen or not name or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-' for c in name):raise ValueError('unique safe run IDs required')
        seen.add(name)
        if r['model'] not in ('legacy','quadratic-patch-natural-v2'):raise ValueError('unknown model')
        if not np.isfinite(r['coefficient']) or r['coefficient']<=0:raise ValueError('positive finite coefficient required')
        if not isinstance(r['seed'],int) or r['seed']<0:raise ValueError('nonnegative integer seed')
        if not np.isfinite(r['perturb_rms']) or r['perturb_rms']<=0:raise ValueError('positive finite perturbation')
        loads=np.asarray(r['loads'],float)
        if loads.ndim!=1 or len(loads)<2 or loads[0]!=0 or not np.isfinite(loads).all() or np.any(np.diff(loads)<=0):raise ValueError('strict increasing loads from flat required')
        mesh=make_mesh(r['mesh'])
        for q in loads:inputs(mesh,q,**r['growth'])


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--spec', type=Path, default=HERE/'sampling.json')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--only')
    p.add_argument('--native-dir', type=Path)
    args = p.parse_args()
    spec = json.loads(args.spec.read_text())
    selected = [r for r in spec['runs'] if args.only is None or r['id'] == args.only]
    if not selected: raise ValueError('no matching run')
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out/'spec.json'
    if dest.exists() and json.loads(dest.read_text()) != spec: raise ValueError('another spec')
    write_json(dest, spec)
    validate_spec(spec)
    for run in selected: simulate(run, args.out/'runs'/run['id'], args.native_dir)


if __name__ == '__main__': main()
