"""Portable full-xyz local stability experiment. See README.md for commands."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform

import numpy as np
import scipy
from scipy.linalg import eigh

from folds.energy import Sheet
from folds.geometry import projection_certificate
from folds.history import load, rim_observation
from folds.mesh import Mesh, ring, ring_growth
from folds.solver import SolverOptions, relax
from .diagnostic import (analytic_hessian, assemble, curvature_checks, displacement,
                         energy, gradient, lowest, newton_polish, phase_tangent)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCHEMA = 'folds.nonplanar-stability/1'


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def provenance():
    names = ['uv.lock', 'src/folds/energy.py', 'src/folds/mesh.py',
             'src/folds/solver.py', 'src/folds/stability.py', 'src/folds/geometry.py',
             'src/folds/history.py', 'experiments/stability/config.json',
             'experiments/stability/diagnostic.py', 'experiments/stability/study.py']
    return {s: digest(ROOT/s) for s in names}


def audit_provenance(out, manifest):
    """Keep producer identity frozen; bind an explicit verifier evolution.

    A changed implementation cannot silently re-sign old numerical evidence.
    The optional lineage binds this exact manifest, old source bytes, and all
    current implementation hashes. New runs simply match their own manifest.
    """
    current = provenance()
    if current == manifest['code_sha256']:
        return
    lineage = json.loads((out/'verification-lineage.json').read_text())
    if lineage['schema'] != 'folds.nonplanar-stability-verifier/1':
        raise ValueError('verifier lineage schema')
    if lineage['producer_manifest_sha256'] != digest(out/'manifest.json'):
        raise ValueError('verifier lineage manifest')
    compare(current, lineage['verifier_code_sha256'], 'verifier code')
    changed = {name for name in current if current[name] != manifest['code_sha256'].get(name)}
    if set(manifest['code_sha256']) != set(current) or changed != set(lineage['source_evolution']):
        raise ValueError('verifier lineage changes')
    for name, snapshot in lineage['source_evolution'].items():
        if digest(HERE/snapshot) != manifest['code_sha256'][name]:
            raise ValueError('producer source snapshot '+name)


def source(case, g):
    path = ROOT/'experiments/ring/data/v1/runs'/case
    a, meta = load(path)
    frames = [i for i, r in enumerate(meta['frames']) if abs(r['g']-g) < 1e-12]
    if len(frames) != 1:
        raise ValueError('unique requested load frame required')
    frame = frames[0]
    mesh = Mesh(a['X'], a['F'], a['fixed'], a['fixed_positions'],
                {k[9:]: v for k, v in a.items() if k.startswith('boundary_')}, a['material_angles'])
    assert np.array_equal(a['P'][frame][mesh.fixed], mesh.fixed_positions)
    ref = dict(path=path.relative_to(ROOT).as_posix(), frame_index=frame, g=meta['frames'][frame]['g'],
               beta=meta['config']['beta'], seed=meta['config']['seed'],
               files={s: digest(path/s) for s in ['history.json', 'history.npz']})
    return Sheet(mesh, ref['beta']), a['P'][frame], a['face_lambda'][frame], ref


def directional_resolution(sheet, P, lam, H, V, steps):
    """Uncolored gradient derivative, fourth-order scalar extrapolation.

    This resolves curvature along a supplied vector, not completeness of the
    minimum spectrum. The latter is separately audited from a rebuilt matrix.
    """
    reports = []
    for v in V.T:
        d = displacement(sheet.mesh, v)
        estimates = []
        for h in steps:
            hv = (gradient(sheet, P+h*d, lam)-gradient(sheet, P-h*d, lam))/(2*h)
            estimates.append(float(v@hv))
        extrap = [(4*b-a)/3 for a, b in zip(estimates, estimates[1:])]
        r = float(v@H@v)
        rounding = 100*np.finfo(float).eps*np.linalg.norm(H, np.inf)
        envelope = 10*max(abs(extrap[-1]-extrap[-2]), abs(extrap[-1]-r), rounding)
        reports.append(dict(steps=steps, gradient_estimates=estimates, fourth_order=extrap,
                            analytic_rayleigh=r, empirical_envelope=float(envelope),
                            resolved_negative=bool(r < -envelope)))
    return reports


def diagnose(sheet, P, lam, cfg, vectors=None):
    H = analytic_hessian(sheet, P, lam)
    H = (H+H.T)/2
    w, V, residuals = lowest(H, cfg['eigenpairs'])
    if vectors is not None:
        # Replay directional records in their archived basis. A fresh LAPACK
        # basis is neither a sign convention nor a material direction.
        audit_lowest(H, w, vectors)
        V = vectors
        residuals = np.linalg.norm(H@V-V*w, axis=0)
    Hfd, errors = assemble(sheet, P, lam, cfg['matrix_steps'])
    wfd = eigh(Hfd, subset_by_index=(0, len(w)-1), driver='evx', eigvals_only=True)
    diff = float(np.linalg.norm(H-Hfd, np.inf))
    matrix_envelope = max(errors['numerical_envelope'], 10*diff)
    rng = np.random.default_rng(cfg['random_check_seed'])
    random = rng.normal(size=(len(H), 2))
    random /= np.linalg.norm(random, axis=0)
    phase = phase_tangent(sheet.mesh, P)
    checks = np.column_stack([V[:, :2], phase, random])
    resolution = directional_resolution(sheet, P, lam, H, V[:, :2], cfg['direction_steps'])
    g = gradient(sheet, P, lam)
    report = dict(energy=energy(sheet, P, lam), free_gradient_inf=float(abs(g).max()),
                  free_gradient_l2=float(np.linalg.norm(g)), observation=rim_observation(sheet.mesh, P),
                  eigenvalues=w.tolist(), eigen_residual_l2=residuals.tolist(),
                  orthogonality_error=float(np.linalg.norm(V.T@V-np.eye(len(w)), np.inf)),
                  independent_fd_eigenvalues=wfd.tolist(), fd_matrix_error_inf=diff,
                  matrix_empirical_envelope=matrix_envelope, fd_convergence=errors,
                  phase_overlap=abs(phase@V).tolist(),
                  directional_resolution=resolution,
                  independent_curvature=curvature_checks(sheet, P, lam, H, checks, cfg['energy_steps']),
                  # An approximate stationary point is never an exact minimum proof.
                  curvature_status=('resolved_positive' if w[0] > matrix_envelope else
                                    'resolved_negative_direction' if resolution[0]['resolved_negative'] else
                                    'unresolved_soft_direction'),
                  geometry=projection_certificate(sheet.mesh, P))
    return report, V


def perturb(sheet, P, lam, v, steps):
    E = energy(sheet, P, lam)
    d = displacement(sheet.mesh, v)
    floor = 64*np.finfo(float).eps*E
    trials = []
    chosen = None
    for h in steps:
        ep, em = energy(sheet, P+h*d, lam), energy(sheet, P-h*d, lam)
        row = dict(amplitude_l2=h, plus_delta=ep-E, minus_delta=em-E,
                   even_delta=(ep+em)/2-E, resolution_energy=floor)
        trials.append(row)
        # Require negative even part, so linear residual alone cannot qualify.
        if chosen is None and row['even_delta'] < -floor and min(ep, em) < E-floor:
            sign = 1 if ep < em else -1
            chosen = (P+sign*h*d, dict(amplitude_l2=h, sign=sign,
                                     delta_energy=min(ep, em)-E))
    if chosen is None:
        return None, dict(status='no_resolved_energy_descent', trials=trials)
    Q, accepted = chosen
    return Q, dict(status='energy_descent', trials=trials, accepted=accepted)


def controls(cfg):
    mesh = ring(16, 3)
    sheet = Sheet(mesh, .0002)
    P = mesh.flat()
    result = []
    for label, g in [('unloaded-positive', 0.), ('grown-planar-negative', .18)]:
        lam = ring_growth(mesh, g)
        Q, _, stop, _ = relax(sheet, P, lam, SolverOptions(**cfg['relax']), planar=True)
        H = analytic_hessian(sheet, Q, lam)
        w, V, _ = lowest(H)
        # Fully independent, existing exact height block.
        from folds.stability import height_hessian
        height_error = np.linalg.norm(H[2::3, 2::3]-height_hessian(sheet, Q, lam).toarray(), np.inf)
        result.append(dict(id=label, g=g, solver=stop, eigenvalues=w.tolist(),
                           height_block_error_inf=float(height_error),
                           independent_curvature=curvature_checks(sheet, Q, lam, H, V[:, :1], steps=(.001, .0003, .0001, .00003))))
    return result


def build(out, cfg):
    if out.exists():
        raise ValueError('output exists; use a new directory')
    code_identity = provenance()
    out.mkdir(parents=True)
    write_json(out/'config.json', cfg)
    results = []
    for case in cfg['cases']:
        print('diagnosing', case, flush=True)
        sheet, P, lam, ref = source(case, cfg['g'])
        before, V = diagnose(sheet, P, lam, cfg)
        perturbation = dict(status='not_required_positive_curvature')
        initial = P.copy()
        relax_stop, trace = None, np.empty((0, 3))
        if before['directional_resolution'][0]['resolved_negative']:
            trial, perturbation = perturb(sheet, P, lam, V[:, 0], cfg['perturbation_steps'])
            if trial is not None:
                initial = trial
                Q, _, relax_stop, trace = relax(sheet, initial, lam, SolverOptions(**cfg['relax']))
            else:
                Q = P.copy()
        else:
            Q = P.copy()
        relaxed = Q.copy()
        Q, polish = newton_polish(sheet, Q, lam, **cfg['polish'])
        after, W = diagnose(sheet, Q, lam, cfg)
        Hsource, Hfinal = analytic_hessian(sheet, P, lam), analytic_hessian(sheet, Q, lam)
        change = dict(displacement_l2=float(np.linalg.norm(Q-P)),
                      max_vertex_displacement=float(np.linalg.norm(Q-P, axis=1).max()),
                      energy_delta=after['energy']-before['energy'],
                      hessian_change_inf=float(np.linalg.norm(Hfinal-Hsource, np.inf)),
                      lowest_eigenvalue_shift=after['eigenvalues'][0]-before['eigenvalues'][0],
                      energy_decreased=after['energy'] < before['energy'])
        arrays = dict(P_source=P, P_perturbed=initial, P_relaxed=relaxed, P_final=Q,
                      face_lambda=lam, free=sheet.mesh.free,
                      free_dofs=(3*sheet.mesh.free[:, None]+np.arange(3)).ravel(),
                      source_vectors=V, final_vectors=W, relax_trace=trace,
                      gradient_final=sheet.evaluate(Q, lam)[2])
        np.savez_compressed(out/(case+'.npz'), **arrays)
        result = dict(id=case, source=ref, source_diagnostic=before, final_diagnostic=after,
                      perturbation=perturbation, relax=relax_stop, polish=polish, change=change,
                      stationary_to_requested_force=after['free_gradient_inf'] <= cfg['polish']['tolerance'])
        write_json(out/(case+'.json'), result)
        results.append(result)
        print(case, before['eigenvalues'][0], '->', after['eigenvalues'][0],
              'force', after['free_gradient_inf'], 'deltaE', change['energy_delta'], flush=True)
    write_json(out/'controls.json', controls(cfg))
    if provenance() != code_identity:
        raise ValueError('code changed during execution')
    write_json(out/'manifest.json', dict(schema=SCHEMA, code_sha256=code_identity,
                                        software=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__),
                                        files={p.name:digest(p) for p in out.iterdir() if p.is_file()}))
    export(out, results)


def export(out, results):
    surfaces = []
    blocks = []
    mesh = None
    offset = 0
    for result in results:
        case = result['id']
        sheet, _, _, _ = source(case, result['source']['g'])
        mesh = sheet.mesh
        with np.load(out/(case+'.npz'), allow_pickle=False) as arrays:
            for key, label, diag in [('P_source', 'source', result['source_diagnostic']),
                                     ('P_final', 'final', result['final_diagnostic'])]:
                P = arrays[key]
                blob = P.astype('<f4').tobytes()
                blocks.append(blob)
                surfaces.append(dict(id=case+'/'+label, offset_bytes=offset, vertices=len(P),
                                     byte_length=len(blob), energy=diag['energy'],
                                     gradient_inf=diag['free_gradient_inf'],
                                     observation=diag['observation'], xyz_min=P.min(0).tolist(), xyz_max=P.max(0).tolist(),
                                     curvature_status=diag['curvature_status'], source=result['source']))
                offset += len(blob)
    (out/'surfaces.bin').write_bytes(b''.join(blocks))
    write_json(out/'display.json', dict(schema=SCHEMA, position_format='little-endian float32 xyz',
                                       binary='surfaces.bin', faces=mesh.F.tolist(), fixed=mesh.fixed.tolist(),
                                       material_angles=mesh.material_angles.tolist(), surfaces=surfaces,
                                       cases=[dict(id=r['id'], source=r['source'],
                                                   source_lowest=r['source_diagnostic']['eigenvalues'][:2],
                                                   final_lowest=r['final_diagnostic']['eigenvalues'][:2],
                                                   final_matrix_envelope=r['final_diagnostic']['matrix_empirical_envelope'],
                                                   final_status=r['final_diagnostic']['curvature_status'],
                                                   final_force=r['final_diagnostic']['free_gradient_inf'],
                                                   change=r['change']) for r in results],
                                       scope='fixed inner positions; all free xyz; discrete Euclidean nodal norm; local only; no contact'))
    display = json.loads((out/'display.json').read_text())
    write_json(out/'summary.json', dict(schema=SCHEMA, cases=display['cases'], scope=display['scope'], display='display.json'))


def compare(actual, expected, label):
    """Nested record check: numeric tolerances only, never golden result signs."""
    if isinstance(expected, dict):
        if set(actual) != set(expected):
            raise ValueError(label+' keys')
        for k, v in expected.items():
            compare(actual[k], v, label+'/'+k)
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError(label+' length')
        for i, v in enumerate(expected):
            compare(actual[i], v, label+'/'+str(i))
    elif isinstance(expected, (float, int)) and not isinstance(expected, bool):
        if not np.isclose(actual, expected, rtol=2e-6, atol=2e-13):
            raise ValueError(f'{label}: {actual} != {expected}')
    elif actual != expected:
        raise ValueError(label+' mismatch')



def audit_lowest(H, values, vectors):
    """Independently solve the minimum; Ritz residuals alone can omit modes."""
    if vectors.shape != (len(H), len(values)) or not np.isfinite(vectors).all():
        raise ValueError('eigenvector shape / finite')
    if np.linalg.norm(vectors.T@vectors-np.eye(len(values)), np.inf) > 1e-8:
        raise ValueError('eigenvector orthonormality')
    independent = eigh(H, subset_by_index=(0, len(values)-1), driver='evx', eigvals_only=True)
    difference = float(np.max(abs(independent-np.asarray(values))))
    residual = float(np.linalg.norm(H@vectors-vectors*independent, axis=0).max())
    if difference > 1e-11 or residual > 1e-10:
        raise ValueError('lowest spectrum / vectors')
    return difference, residual


def compare_polish(actual, expected):
    # A one-dimensional eigenspace has no signed orientation. The correction
    # and gauge depend on vv.T, whereas the recorded v.g changes sign with v.
    actual = json.loads(json.dumps(actual))
    expected = json.loads(json.dumps(expected))
    for record in (actual, expected):
        for row in record['trace']:
            if 'soft_force' in row:
                row['soft_force'] = abs(row['soft_force'])
    compare(actual, expected, 'polish')


def verify(out):
    code_identity = provenance()
    cfg = json.loads((out/'config.json').read_text())
    manifest = json.loads((out/'manifest.json').read_text())
    audit_provenance(out, manifest)
    for name, sha in manifest['files'].items():
        if digest(out/name) != sha:
            raise ValueError('file hash '+name)
    results = []
    audits = []
    maxima = dict(eigenvalue_difference=0., vector_residual=0., binary_error=0.)
    for case in cfg['cases']:
        print('verifying', case, flush=True)
        r = json.loads((out/(case+'.json')).read_text())
        sheet, P, lam, ref = source(case, cfg['g'])
        compare(ref, r['source'], 'source')
        with np.load(out/(case+'.npz'), allow_pickle=False) as a:
            if not np.array_equal(P, a['P_source']) or not np.array_equal(lam, a['face_lambda']):
                raise ValueError('source coordinates/load')
            mesh = sheet.mesh
            if not np.array_equal(mesh.free, a['free']) or not np.array_equal((3*mesh.free[:,None]+np.arange(3)).ravel(), a['free_dofs']):
                raise ValueError('free coordinate order')
            for key in ['P_source', 'P_perturbed', 'P_relaxed', 'P_final']:
                if not np.array_equal(a[key][mesh.fixed], mesh.fixed_positions):
                    raise ValueError('fixed positions '+key)
            for key, label, vectors in [('P_source','source_diagnostic','source_vectors'), ('P_final','final_diagnostic','final_vectors')]:
                diag, _ = diagnose(sheet, a[key], lam, cfg, vectors=a[vectors])
                compare(diag, r[label], label)
                H = analytic_hessian(sheet, a[key], lam)
                # Different LAPACK driver, freshly assembled matrix: do not merely
                # check supplied Ritz residuals (which could omit lower modes).
                difference, residual = audit_lowest(H, r[label]['eigenvalues'], a[vectors])
                maxima['eigenvalue_difference'] = max(maxima['eigenvalue_difference'], difference)
                maxima['vector_residual'] = max(maxima['vector_residual'], residual)
                audits.append(dict(case=case, stage=key, eigenvalue_difference=difference,
                                   vector_residual=residual, lowest=diag['eigenvalues'][:2],
                                   matrix_envelope=diag['matrix_empirical_envelope'],
                                   direction_envelope=diag['directional_resolution'][0]['empirical_envelope'],
                                   curvature_status=diag['curvature_status'], force_inf=diag['free_gradient_inf']))
            if not np.allclose(sheet.evaluate(a['P_final'], lam)[2], a['gradient_final'], atol=1e-14, rtol=0):
                raise ValueError('final full gradient')
            if r['perturbation']['status'] == 'energy_descent':
                Q, perturbation = perturb(sheet, P, lam, a['source_vectors'][:,0], cfg['perturbation_steps'])
                compare(perturbation, r['perturbation'], 'perturbation')
                if not np.allclose(Q, a['P_perturbed'], atol=1e-14, rtol=0):
                    raise ValueError('perturbed coordinates')
            if r['relax'] is not None:
                es, eb, grad = sheet.evaluate(a['P_relaxed'], lam)
                compare(es, r['relax']['energy_stretch'], 'relax stretch')
                compare(eb, r['relax']['energy_bend'], 'relax bend')
                compare(float(abs(grad[mesh.free]).max()), r['relax']['free_gradient_inf'], 'relax force')
                if len(a['relax_trace']) != r['relax']['iterations']:
                    raise ValueError('relax trace length')
            Q, info = newton_polish(sheet, a['P_relaxed'], lam, **cfg['polish'])
            compare_polish(info, r['polish'])
            if not np.allclose(Q, a['P_final'], rtol=0, atol=1e-10):
                raise ValueError('polish replay')
            # Recompute reported change and stationarity claims.
            expected_change = dict(displacement_l2=float(np.linalg.norm(Q-P)),
                                   max_vertex_displacement=float(np.linalg.norm(Q-P, axis=1).max()),
                                   energy_delta=energy(sheet,Q,lam)-energy(sheet,P,lam),
                                   hessian_change_inf=float(np.linalg.norm(analytic_hessian(sheet,Q,lam)-analytic_hessian(sheet,P,lam),np.inf)),
                                   lowest_eigenvalue_shift=r['final_diagnostic']['eigenvalues'][0]-r['source_diagnostic']['eigenvalues'][0],
                                   energy_decreased=energy(sheet,Q,lam)<energy(sheet,P,lam))
            compare(expected_change, r['change'], 'change')
            if (abs(gradient(sheet,Q,lam)).max() <= cfg['polish']['tolerance']) != r['stationary_to_requested_force']:
                raise ValueError('stationarity claim')
        results.append(r)
    compare(controls(cfg), json.loads((out/'controls.json').read_text()), 'controls')
    # Export into memory-equivalent temporary files is unnecessary: independently
    # check binary geometry and its index, plus summary scalars, against archives.
    summary = json.loads((out/'display.json').read_text())
    compare(json.loads((out/'summary.json').read_text()),
            dict(schema=SCHEMA, cases=summary['cases'], scope=summary['scope'], display='display.json'), 'brief summary')
    binary = (out/'surfaces.bin').read_bytes()
    mesh = source(cfg['cases'][0], cfg['g'])[0].mesh
    if summary['material_angles'] != mesh.material_angles.tolist():
        raise ValueError('display material angles')
    if summary['schema'] != SCHEMA or summary['binary'] != 'surfaces.bin' or summary['position_format'] != 'little-endian float32 xyz':
        raise ValueError('display format')
    if summary['faces'] != mesh.F.tolist() or summary['fixed'] != mesh.fixed.tolist():
        raise ValueError('display topology')
    if len(summary['surfaces']) != 2*len(results) or len(summary['cases']) != len(results):
        raise ValueError('display count')
    offset = 0
    for r, compact in zip(results, summary['cases']):
        expected = dict(id=r['id'], source=r['source'],
                        source_lowest=r['source_diagnostic']['eigenvalues'][:2],
                        final_lowest=r['final_diagnostic']['eigenvalues'][:2],
                        final_matrix_envelope=r['final_diagnostic']['matrix_empirical_envelope'],
                        final_status=r['final_diagnostic']['curvature_status'], final_force=r['final_diagnostic']['free_gradient_inf'], change=r['change'])
        compare(compact, expected, 'summary case')
        with np.load(out/(r['id']+'.npz'), allow_pickle=False) as a:
            for stage in ['source', 'final']:
                item = summary['surfaces'][offset//(len(mesh.X)*12)]
                P = a['P_'+stage]
                if item['offset_bytes'] != offset or item['byte_length'] != P.size*4 or item['vertices'] != len(P):
                    raise ValueError('binary offset')
                check = np.frombuffer(binary, dtype='<f4', count=P.size, offset=offset).reshape(P.shape)
                if not np.array_equal(check, P.astype('<f4')):
                    raise ValueError('binary coordinates')
                maxima['binary_error'] = max(maxima['binary_error'], float(abs(check-P).max()))
                diag = r[stage+'_diagnostic']
                compare(item, dict(id=r['id']+'/'+stage, offset_bytes=offset, vertices=len(P), byte_length=P.size*4,
                                   energy=diag['energy'], gradient_inf=diag['free_gradient_inf'], observation=diag['observation'],
                                   xyz_min=P.min(0).tolist(), xyz_max=P.max(0).tolist(), curvature_status=diag['curvature_status'], source=r['source']), 'surface')
                offset += P.size*4
    if offset != len(binary):
        raise ValueError('binary length')
    report = dict(schema=SCHEMA, status='passed', cases=len(results), maxima=maxima,
                  checked='source hashes/frames, free xyz, two Hessians, complete lowest spectra via evx, directional/energy curvature, perturbations, relaxed scalars, polish replay, controls, display')
    if provenance() != code_identity:
        raise ValueError('code changed during verification')
    report['audits'] = audits
    report['producer_manifest_sha256'] = digest(out/'manifest.json')
    report['verifier_code_sha256'] = code_identity
    report['software'] = dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__,
                              machine=platform.machine(), numpy_blas=np.show_config(mode='dicts')['Build Dependencies']['blas'],
                              threads={k: os.environ.get(k) for k in
                                       ['OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS']})
    return report


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('command', choices=['run', 'verify'])
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--config', type=Path, default=HERE/'config.json')
    p.add_argument('--report', type=Path, help='new verification report; existing files are refused')
    args = p.parse_args()
    if args.command == 'run':
        cfg = json.loads(args.config.read_text())
        if cfg['schema'] != SCHEMA:
            raise ValueError('schema')
        build(args.out, cfg)
    else:
        if args.report is not None and args.report.exists():
            raise ValueError('report exists; preserve previous evidence')
        report = verify(args.out)
        if args.report is not None:
            write_json(args.report, report)
        print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
