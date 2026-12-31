"""Bounded L-BFGS-B paths; stop and archive failures, never invent missing loads."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
import json
from pathlib import Path
import time
import numpy as np
from .frozen import same_bits
from folds.history import History, load
from folds.solver import relax
from folds.ruffle_solver_v1 import relax as metric_relax
from experiments.attachment.run import certificate
from .model import inputs, measure, sheet_for, roster, calibration, OPTIONS
from .integrity import digest, bind_run, check_source_bytes

REPO = Path(__file__).resolve().parents[2]


def write(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')


def source_path(root, ref):
    if ref['scope'] not in ['repository', 'study']:
        raise ValueError('unknown source scope')
    base = REPO if ref['scope'] == 'repository' else Path(root)
    relative = Path(ref['path'])
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('source must be contained and relative')
    return base/relative


def source_ref(root, scope, path, frame, mode):
    ref = dict(scope=scope, path=path, frame=frame, mode=mode)
    directory = source_path(root, ref)
    ref['sha256'] = {f: digest(directory/f) for f in ['history.npz', 'history.json']}
    return ref


def run_case(name, c, root, source=None, algorithm='scipy-lbfgsb'):
    path = Path(root)/name
    if algorithm not in ['scipy-lbfgsb', 'coordinate-block-gn-lbfgs-v3']:
        raise ValueError('unknown algorithm')
    if path.exists():
        raise FileExistsError(path)
    if ('-cross-' in name) != ((source or {}).get('mode') == 'cross'):
        raise ValueError('cross label/mode')
    if name.endswith('-restart') != ((source or {}).get('mode') == 'restart'):
        raise ValueError('restart label/mode')
    mesh, fields = inputs(c); sheet = sheet_for(c, mesh)
    h = History(mesh, c.dictionary()); P = mesh.flat(); offset = 0
    if source:
        a, m = load(source_path(root, source)); j = source['frame']
        check_source_bytes(source_path(root, source), m)
        if not same_bits(a['X'], mesh.X):
            raise ValueError('cross initialization must use identical material points')
        P = a['P'][j].copy(); P[mesh.fixed] = mesh.fixed_positions
        if source['mode'] == 'restart':
            if m['extra'].get('source', {}).get('mode') == 'restart':
                raise ValueError('only one bounded restart')
            if m['frames'][j]['solver']['force_converged'] or j != len(m['frames'])-1:
                raise ValueError('restart requires failed terminal frame')
            offset = m['frames'][j]['load_index']
        elif source['mode'] == 'cross':
            from .provenance import validate_cross
            validate_cross(name, source, source_path(root, source), a, m)
            offset = len(c.area_excess)-1
            if m['frames'][j]['area_excess'] != c.area_excess[offset]:
                raise ValueError('cross initialization must match actual load')
        else:
            raise ValueError('unknown source mode')
    started = time.monotonic()
    for i in range(offset, len(c.area_excess)):
        initial = P.copy()
        if i == 1 and not source:
            initial[:, 2] += fields['noise_applied_z']
        lam = fields['face_lambda_schedule'][i]
        solve = relax if algorithm == 'scipy-lbfgsb' else metric_relax
        P, grad, stop, trace = solve(sheet, initial, lam, OPTIONS)
        cert = certificate(mesh, P)
        valid = stop['force_converged'] and cert['status'] == 'certified_no_intersection'
        rec = dict(load_index=i, area_excess=c.area_excess[i], solver=stop,
                   target_area=float(fields['target_area_schedule'][i]),
                   growth_amplitude=float(fields['growth_amplitudes'][i]),
                   ear_observation=measure(c, mesh, P), ear_geometry=cert,
                   display_valid=valid, stability='not_assessed',
                   invalid_reasons=([] if stop['force_converged'] else ['force_not_converged'])+
                   ([] if cert['status'] == 'certified_no_intersection' else ['intersection_unresolved']))
        h.append(P, initial, lam, grad, rec, trace)
        print(name, 'q=', c.area_excess[i], 'force=', stop['free_gradient_inf'],
              'eig=', rec['ear_observation']['quadratic_eigenvalues'],
              'seconds=', round(time.monotonic()-started, 1), flush=True)
        if not stop['force_converged']:
            break
    h.save(path, extra=dict(contract='folds.attachment-v2/2', source=source or {},
                           energy=c.bending, solver_options=asdict(OPTIONS), algorithm=algorithm,
                           seconds=time.monotonic()-started,
                           perturbation=c.noise_policy, path_contact='not_checked',
                           restart_policy='at most once per original failed path; no new noise'))
    np.savez_compressed(path/'inputs.npz', **fields)
    bind_run(path)
    return h.records


def run_and_restart(name, c, root, restarts, algorithm='scipy-lbfgsb'):
    records = run_case(name, c, root, algorithm=algorithm)
    if restarts and not records[-1]['solver']['force_converged']:
        ref = source_ref(root, 'study', name, len(records)-1, 'restart')
        restart = name+'-restart'
        run_case(restart, c, root, ref, algorithm=algorithm)
        return dict(name=restart, config=c.dictionary(), source=ref, algorithm=algorithm)
    return None


def run(root, names=None, restarts=True, jobs=1, algorithm='scipy-lbfgsb'):
    root = Path(root)
    selected = list(roster()) if names is None else names; configs = roster()
    if not selected or len(set(selected)) != len(selected):
        raise ValueError('select distinct nonempty cases')
    root.mkdir(parents=True, exist_ok=False)
    plan = {'schema': 'folds.attachment-v2.study/1', 'calibration': calibration(),
            'runs': [{'name': n, 'config': configs[n].dictionary(), 'algorithm': algorithm} for n in selected],
            'bounded_restart': restarts}
    write(root/'study.json', plan)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(run_and_restart, name, configs[name], root, restarts, algorithm) for name in selected]
        for task in as_completed(futures):
            restart = task.result()
            if restart:
                plan['runs'].append(restart)
                write(root/'study.json', plan)
    return plan


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--no-restart', action='store_true')
    p.add_argument('--algorithm', choices=['scipy-lbfgsb', 'coordinate-block-gn-lbfgs-v3'], default='scipy-lbfgsb')
    p.add_argument('--jobs', type=int, choices=range(1, 5), default=1)
    p.add_argument('--exclude', action='append', choices=list(roster()), default=[])
    p.add_argument('--case', action='append', choices=list(roster()))
    args = p.parse_args(); run(args.out, [n for n in (args.case or list(roster())) if n not in args.exclude], restarts=not args.no_restart, jobs=args.jobs, algorithm=args.algorithm)

if __name__ == '__main__':
    main()
