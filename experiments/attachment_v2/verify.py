"""Recompute archives and independent input/readout chains. Checks survive -O."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import numpy as np
from .frozen import same_bits
from scipy import linalg
from folds.history import load
from folds.geometry import projection_certificate
from folds.ruffle_check_v1 import independent_energy
from experiments.attachment.audit import independent_fields, edge_set
from experiments.attachment.run import certificate
from experiments.ear.model import align
from .model import Config, inputs, measure, sheet_for, roster, OPTIONS, calibration
from .run import source_path, digest, write
from .exit_contract import check_iterations
from .integrity import check_run_bytes, check_source_bytes
from .provenance import validate_cross


def require(value, message):
    if not value:
        raise ValueError(message)


def equal(actual, expected, label, atol=2e-12, rtol=2e-10):
    if isinstance(expected, dict):
        require(set(actual) == set(expected), label+' keys')
        for key in expected:
            equal(actual[key], expected[key], label+'/'+key, atol, rtol)
    elif isinstance(expected, (list, tuple)):
        require(isinstance(actual, (list, tuple, np.ndarray)) and len(actual) == len(expected), label+' sequence')
        for i, value in enumerate(expected):
            equal(actual[i], value, label+'/'+str(i), atol, rtol)
    elif isinstance(expected, (str, bool)) or expected is None:
        require(actual == expected, label)
    else:
        require(np.allclose(actual, expected, atol=atol, rtol=rtol), label)


def equal_geometry(actual, expected, label):
    """Compare decisions exactly; allow rounding only in two derived summaries.

    The proper 3x3 Kabsch SVD, extent normalization and 2x2 determinants can
    differ across LAPACK implementations. 64 binary64 eps at unit scale covers
    their rounding (observed extent < 1e-15, determinant < 2e-19). This budget
    never changes the certificate algorithm's threshold or recomputed verdict.
    """
    require(set(actual) == set(expected), label+' keys')
    for key in expected:
        if key in ('projection_scale', 'min_normalized_projected_double_area'):
            a, b = actual[key], expected[key]
            require(np.isfinite(a) and np.isfinite(b) and
                    abs(a-b) <= 64*np.finfo(float).eps*max(1., abs(a), abs(b)), label+'/'+key)
        else:
            require(actual[key] == expected[key], label+'/'+key)


def independent_readout(c, mesh, P):
    """gesvd rigid fit, gelsy weighted regression, atan2 dihedrals; no ear metrics."""
    X, F = mesh.X, mesh.F
    area, distance, *_ = independent_fields(c, mesh)
    r = np.hypot(X[:, 0], X[:, 1]/c.aspect)
    core = (r <= .55) & (X[:, 1] >= .12)
    flat = np.column_stack((X, np.zeros(len(X))))
    left = flat[core].mean(0); right = P[core].mean(0)
    u, _, vt = linalg.svd((flat[core]-left).T@(P[core]-right), lapack_driver='gesvd')
    R = vt.T@np.diag([1, 1, np.linalg.det(vt.T@u.T)])@u.T
    aligned = (P-right)@R+left
    z = aligned[:, 2]; x, y = X.T
    B = np.column_stack((np.ones(len(X)), x, y, x*x, x*y, y*y))
    lump = np.bincount(F.ravel(), weights=np.repeat(area/3, 3), minlength=len(X))
    coef = linalg.lstsq(np.sqrt(lump)[:, None]*B, np.sqrt(lump)*z, lapack_driver='gelsy')[0]
    eig = linalg.eigvalsh([[2*coef[3], coef[4]], [coef[4], 2*coef[5]]], driver='evx')
    rim = mesh.boundaries['rim']; background = B@coef
    N = np.cross(P[F[:, 1]]-P[F[:, 0]], P[F[:, 2]]-P[F[:, 0]])
    norm = np.linalg.norm(N, axis=1); N /= norm[:, None]
    L, J = mesh.pairs.T
    angle = np.arctan2(np.linalg.norm(np.cross(N[L], N[J]), axis=1), (N[L]*N[J]).sum(1))
    narrow = Config(**{**c.dictionary(), 'attachment': .25, 'growth_attachment': .25})
    _, common_d, *_ = independent_fields(narrow, mesh)
    band = (common_d[L]+common_d[J])/2 < .12
    return dict(quadratic_eigenvalues=eig.tolist(), bowl_same_sign=bool(eig.prod() > 0),
                cup_depth=float(background[rim].mean()-background[core].mean()),
                rim_residual_rms=float(np.sqrt(np.mean((z-background)[rim]**2))),
                common_band_dihedral_rms_deg=float(np.degrees(np.sqrt(np.mean(angle[band]**2)))),
                common_interior_dihedral_rms_deg=float(np.degrees(np.sqrt(np.mean(angle[~band]**2)))),
                actual_area=float(norm.sum()/2)), aligned


def shallow_policy(mesh, P, record):
    """Conservative display restriction, not a collision/path/stability certificate."""
    aligned, _, _ = align(mesh, P)
    F = mesh.F
    normal = np.cross(aligned[F[:, 1]]-aligned[F[:, 0]], aligned[F[:, 2]]-aligned[F[:, 0]])
    tilt = float(np.degrees(np.arccos(np.clip(normal[:, 2]/np.linalg.norm(normal, axis=1), -1, 1))).max())
    projection = projection_certificate(mesh, aligned)
    shallow = (tilt <= 60 and record['ear_observation']['max_dihedral_deg'] <= 45 and
               projection['status'] == 'certified_no_intersection')
    return dict(shallow_candidate=bool(record['display_valid'] and shallow),
                max_core_aligned_face_tilt_deg=tilt, aligned_projection=projection,
                limit='tilt<=60deg, adjacent dihedral<=45deg, injective aligned projection; static zero thickness only')


def verify_run(root, spec, geometry=True):
    name = spec['name']; c = Config(**spec['config']); mesh, expected = inputs(c)
    registered = roster()
    base = name.split('-cross-')[0]
    if base.endswith('-restart'):
        base = base[:-8]
    require(base in registered, name+' registered case identity')
    require(spec['config'] == json.loads(json.dumps(registered[base].dictionary())), name+' registered configuration')
    path = Path(root)/name; a, meta = load(path)
    require(meta['config'] == spec['config'], name+' configuration')
    require(meta['extra']['contract'] in ['folds.attachment-v2/1', 'folds.attachment-v2/2'], name+' contract')
    require(meta['software']['scipy'] == '1.17.0', name+' locked search implementation')
    require(meta['extra']['energy'] == c.bending, name+' energy identity')
    algorithm = spec.get('algorithm', 'scipy-lbfgsb')
    require(algorithm in ['scipy-lbfgsb', 'coordinate-block-gn-lbfgs-v3'], name+' algorithm identity')
    require(meta['extra'].get('algorithm', 'scipy-lbfgsb') == algorithm, name+' algorithm agreement')
    require(meta['extra']['solver_options'] == asdict(OPTIONS), name+' solver options')
    require(meta['extra']['perturbation'] == c.noise_policy, name+' noise policy')
    require(meta['extra']['path_contact'] == 'not_checked', name+' contact boundary')
    with np.load(path/'inputs.npz', allow_pickle=False) as archive:
        require(set(archive.files) == set(expected), name+' input inventory')
        for key in expected:
            require(same_bits(archive[key], expected[key]), name+' input '+key)
    for key, value in dict(X=mesh.X, F=mesh.F, fixed=mesh.fixed, fixed_positions=mesh.fixed_positions).items():
        require(same_bits(a[key], value), name+' '+key)
    for key, value in mesh.boundaries.items():
        require(same_bits(a['boundary_'+key], value), name+' boundary '+key)
    area, distance, fixed, reference, schedule, boundary, excluded = independent_fields(c, mesh)
    equal(expected['face_area0'], area, name+' independent area')
    equal(expected['face_distance'], distance, name+' independent distance')
    require(same_bits(expected['fixed_mask'], fixed), name+' independent fixed mask')
    require(same_bits(expected['growth_reference_fixed_mask'], reference), name+' independent reference mask')
    require(edge_set(expected['growth_reference_edges']) == edge_set(boundary[~excluded]), name+' reference edges')
    require(edge_set(expected['growth_excluded_edges']) == edge_set(boundary[excluded]), name+' excluded edges')
    equal(expected['face_lambda_schedule'], schedule, name+' independent target', atol=3e-14, rtol=1e-14)
    equal(schedule**2@area, (1+np.asarray(c.area_excess))*area.sum(), name+' equal target area')
    source = meta['extra']['source']; require(source == spec.get('source', {}), name+' source agreement')
    require(('-cross-' in name) == (source.get('mode') == 'cross'), name+' cross label/mode')
    require(name.endswith('-restart') == (source.get('mode') == 'restart'), name+' restart label/mode')
    offset = 0; initial = mesh.flat()
    if source:
        source_dir = source_path(root, source); sa, sm = load(source_dir); j = source['frame']
        require(source['sha256'] == {f: digest(source_dir/f) for f in ['history.npz', 'history.json']}, name+' source hashes')
        check_source_bytes(source_dir, sm)
        require(same_bits(sa['X'], mesh.X), name+' common material source')
        require(0 <= j < len(sm['frames']), name+' source frame')
        initial = sa['P'][j].copy(); initial[mesh.fixed] = mesh.fixed_positions
        if source['mode'] == 'restart':
            require(source['scope'] == 'study', name+' restart scope')
            require(j == len(sm['frames'])-1 and not sm['frames'][j]['solver']['force_converged'], name+' failed terminal restart')
            require(sm['config'] == meta['config'], name+' restart same config')
            require(sm['extra'].get('source', {}).get('mode') != 'restart', name+' once only')
            offset = sm['frames'][j]['load_index']
        else:
            require(source['mode'] == 'cross', name+' source mode')
            validate_cross(name, source, source_dir, sa, sm)
            offset = len(c.area_excess)-1
            require(sm['frames'][j]['area_excess'] == c.area_excess[offset], name+' cross load')
    records = meta['frames']; count = len(records)
    require(0 < count <= len(c.area_excess)-offset, name+' count')
    for key, shape in dict(P=(count, len(mesh.X), 3), initial=(count, len(mesh.X), 3),
                           gradient=(count, len(mesh.X), 3), face_lambda=(count, len(mesh.F))).items():
        require(a[key].shape == shape and np.isfinite(a[key]).all(), name+' finite shape '+key)
    sheet = sheet_for(c, mesh); errors = []; independent_errors = []; safe = []
    for j, rec in enumerate(records):
        i = offset+j; P = a['P'][j]; lam = a['face_lambda'][j]
        require(rec['load_index'] == i and rec['area_excess'] == c.area_excess[i], name+' load')
        if j:
            initial = a['P'][j-1].copy()
        if i == 1 and not source:
            initial[:, 2] += expected['noise_applied_z']
        require(same_bits(initial, a['initial'][j]), name+' actual initialization')
        require(same_bits(P[mesh.fixed], mesh.fixed_positions), name+' fixed positions')
        require(same_bits(lam, expected['face_lambda_schedule'][i]), name+' actual target')
        equal(rec['target_area'], float(lam**2@area), name+' target area')
        equal(rec['growth_amplitude'], expected['growth_amplitudes'][i], name+' growth amplitude')
        es, eb, grad = sheet.evaluate(P, lam); force = float(abs(grad[mesh.free]).max())
        # Cross-LAPACK quadratic stencil SVDs accumulate cancellation near
        # equilibrium. Unit-scale 128eps covers the measured 1.46e-14 maximum
        # across all four refined paths; inputs/P and force decisions stay exact.
        gradient_atol = 128*np.finfo(float).eps if c.bending == 'quadratic-patch-natural-v2' else 1e-14
        equal(a['gradient'][j], grad, name+' full gradient', atol=gradient_atol, rtol=1e-11)
        stop = rec['solver']; equal(stop['energy_stretch'], es, name+' Es')
        equal(stop['energy_bend'], eb, name+' Eb'); equal(stop['free_gradient_inf'], force, name+' force')
        require(stop['options'] == asdict(OPTIONS), name+' per-load solver contract')
        require(stop.get('solver_version', 'scipy-lbfgsb') == algorithm, name+' solver implementation')
        if algorithm == 'coordinate-block-gn-lbfgs-v3':
            require(stop['retain_history'] is False, name+' metric history reset')
        converged = force <= OPTIONS.gradient_accept
        require(stop['force_converged'] == converged, name+' force claim')
        require(stop['equilibrium_claim'] == ('first_order_only' if converged else 'unverified'), name+' first order boundary')
        require(not stop['planar_constraint'], name+' full xyz solve')
        trace = a[f'iteration_trace_{j}']
        ies, ieb, ig = sheet.evaluate(initial, lam)
        initial_force = float(abs(ig[mesh.free]).max())
        check_iterations(stop, algorithm, [ies, ieb, initial_force], trace, [es, eb, force])
        if stop['iterations'] == 0 and stop['status'] != -2:
            require(same_bits(P, initial), name+' zero-step coordinates')
        equal(rec['ear_observation'], measure(c, mesh, P), name+' original metric')
        independent, _ = independent_readout(c, mesh, P)
        for key, value in independent.items():
            equal(rec['ear_observation'][key], value, name+' independent '+key, atol=1e-7, rtol=1e-8)
        require(rec['stability'] == 'not_assessed' and rec['validity']['stability'] == 'not_assessed', name+' stability')
        require(rec['validity']['finite'] and rec['validity']['fixed_position_error'] == 0 and rec['validity']['contact'] == 'not_modeled', name+' validity')
        if geometry:
            equal_geometry(rec['ear_geometry'], certificate(mesh, P), name+' static geometry')
            equal_geometry(rec['geometry'], projection_certificate(mesh, P), name+' lab geometry')
        certified = rec['ear_geometry']['status'] == 'certified_no_intersection'
        require(rec['display_valid'] == (converged and certified), name+' historical display criterion')
        require(rec['invalid_reasons'] == ([] if converged else ['force_not_converged'])+
                ([] if certified else ['intersection_unresolved']), name+' invalid reasons')
        if not converged:
            require(j == count-1, name+' stop at failure')
        if geometry:
            safe.append(shallow_policy(mesh, P, rec)['shallow_candidate'])
        # A different numerical chain for analytic force: central directional energy differences.
        rng = np.random.default_rng(20261229+j)
        direction = rng.normal(size=P.shape); direction[mesh.fixed] = 0
        direction /= np.linalg.norm(direction); eps = 2e-6
        ep = sum(sheet.evaluate(P+eps*direction, lam)[:2])
        em = sum(sheet.evaluate(P-eps*direction, lam)[:2])
        error = abs((ep-em)/(2*eps)-float(np.sum(grad*direction)))
        require(error < 3e-8, name+' finite-difference directional gradient')
        errors.append(error)
        if c.bending == 'quadratic-patch-natural-v2':
            independent = independent_energy(mesh, P, lam, c.kappa)
            equal([es, eb], independent, name+' dense independent energy', atol=2e-12, rtol=2e-10)
            independent_errors.append(float(np.max(abs(independent-[es, eb]))))
            if j == count-1:
                ep = independent_energy(mesh, P+eps*direction, lam, c.kappa).sum()
                em = independent_energy(mesh, P-eps*direction, lam, c.kappa).sum()
                error = abs((ep-em)/(2*eps)-float(np.sum(grad*direction)))
                require(error < 3e-8, name+' dense independent directional gradient')
                errors.append(error)
    require(count == len(c.area_excess)-offset or not records[-1]['solver']['force_converged'], name+' no unexplained missing frames')
    # Semantic checks above run even when a file digest would also fail.
    check_run_bytes(path, meta['extra']['contract'])
    return dict(name=name, frames=count, failed_frames=sum(not r['solver']['force_converged'] for r in records),
                q_reached=records[-1]['area_excess'], shallow_candidates=sum(safe),
                max_directional_gradient_error=max(errors), max_independent_energy_error=max(independent_errors, default=0.), geometry_recomputed=geometry)


def verify(root, geometry=True):
    root = Path(root); plan = json.loads((root/'study.json').read_text())
    require(plan['schema'] == 'folds.attachment-v2.study/1', 'study schema')
    require(type(plan.get('bounded_restart')) is bool, 'study bounded_restart must be a boolean')
    require(plan['bounded_restart'] or all(s.get('source', {}).get('mode') != 'restart' for s in plan['runs']),
            'study bounded_restart disabled but restart source present')
    require(plan['calibration'] == calibration(), 'exact calibration identity')
    names = [s['name'] for s in plan['runs']]
    require(len(names) == len(set(names)) and bool(names), 'distinct nonempty roster')
    require(set(names) == {p.name for p in root.iterdir() if p.is_dir()}, 'directory roster')
    reports = [verify_run(root, s, geometry) for s in plan['runs']]
    return dict(runs=reports, frames=sum(r['frames'] for r in reports),
                failed_frames=sum(r['failed_frames'] for r in reports),
                geometry_recomputed=geometry, stability='not_assessed', path_contact='not_checked')


def main():
    p = argparse.ArgumentParser(__doc__); p.add_argument('root', type=Path)
    p.add_argument('--out', type=Path); p.add_argument('--skip-geometry', action='store_true')
    args = p.parse_args(); report = verify(args.root, not args.skip_geometry)
    if args.out:
        write(args.out, report)
    print(json.dumps(report, indent=2))

if __name__ == '__main__':
    main()
