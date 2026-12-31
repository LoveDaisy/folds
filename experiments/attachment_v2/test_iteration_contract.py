"""Control-flow counterexamples, real solver exits, and fresh-run byte binding."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from folds.history import load
from folds.solver import SolverOptions
from . import verify as audit
from .exit_contract import check_exit, check_iterations, METRIC, SCIPY

ROOT = Path(__file__).parent


def spec_for(directory, name='F05-G05-alt'):
    return next(s for s in json.loads((ROOT/directory/'study.json').read_text())['runs'] if s['name'] == name)


@pytest.mark.parametrize('directory,frame,mutation', [
    ('metric-data', 1, 'gradient'), ('metric-data', 1, 'energy'),
    ('metric-data', 1, 'evaluations'), ('metric-data', 1, 'fallbacks'),
    ('metric-data', 1, 'updates'), ('metric-data', 1, 'negative'),
    ('metric-data', 0, 'fallbacks'), ('metric-data', 0, 'updates'),
    ('metric-data', -1, 'failure_gradient'), ('metric-data', -1, 'failure_energy'),
    ('metric-data', -1, 'failure_evaluations'), ('metric-data', -1, 'failure_fallbacks'),
    ('data', -1, 'gradient'), ('data', -1, 'energy'), ('data', -1, 'evaluations'),
])
def test_real_archives_semantic_corruption_through_full_reader(monkeypatch, directory, frame, mutation):
    original = audit.load
    spec = spec_for(directory, 'F05-G10-alt-legacy' if mutation.startswith('failure_') else 'F05-G05-alt')
    mutation = mutation.removeprefix('failure_')
    def corrupt(path):
        arrays, meta = original(path)
        stop = meta['frames'][frame]['solver']
        i = frame % len(meta['frames']); trace = arrays[f'iteration_trace_{i}']
        if mutation == 'gradient':
            trace[0, 2] = 0
        elif mutation == 'energy':
            trace[1, 0] = 100
        elif mutation == 'negative':
            trace[0, 2] = -1
        elif mutation == 'updates':
            stop['metric_updates'].append({'iteration': stop['iterations']})
        else:
            stop['armijo_fallbacks' if mutation == 'fallbacks' else 'evaluations'] = 99999999
        return arrays, meta
    monkeypatch.setattr(audit, 'load', corrupt)
    # No file or digest is changed; rejection must come from semantics.
    with pytest.raises(ValueError, match='solver exit'):
        audit.verify_run(ROOT/directory, spec, geometry=True)


def test_all_real_metric_failed_counters_have_bounded_searches():
    checked = 0
    for path in (ROOT/'metric-data').glob('*/history.json'):
        for frame in json.loads(path.read_text())['frames']:
            s = frame['solver']
            if s['status'] == 0:
                continue
            check_exit(s, METRIC, s['free_gradient_inf'])
            for field in ['evaluations', 'armijo_fallbacks']:
                with pytest.raises(ValueError, match='bound|count'):
                    check_exit({**s, field: 99999999}, METRIC, s['free_gradient_inf'])
            checked += 1
    assert checked == 8  # six evaluation exits and two unresolved searches


def test_locked_scipy_wolfe_and_zoom_are_finite():
    import scipy
    from scipy.optimize._linesearch import scalar_search_wolfe2, _zoom
    assert scipy.__version__ == '1.17.0'
    calls = [0, 0]
    def phi(a):
        calls[0] += 1
        return -a
    def derphi(a):
        calls[1] += 1
        return -1.
    with pytest.warns(Warning):
        result = scalar_search_wolfe2(phi, derphi, phi0=0., derphi0=-1., maxiter=16)
    assert calls == [17, 16] and result[-1] is None
    zoom_calls = []
    result = _zoom(0., 1., 0., 1., -1., lambda a: zoom_calls.append(a) or 1.,
                   lambda a: -1., 0., -1., 1e-4, .9, lambda a, f: True)
    assert len(zoom_calls) == 11 and result[0] is None


class QuadraticSheet:
    def __init__(self, constant=False, valid=None):
        self.mesh = SimpleNamespace(free=np.array([0]), fixed=np.array([], int),
                                    fixed_positions=np.empty((0, 3)))
        self.constant = constant; self.valid = valid

    def evaluate(self, P, lam):
        from folds.energy import DegenerateFace
        if self.valid is not None and not self.valid(P):
            raise DegenerateFace('current double-area below area_floor')
        g = (P-1)*np.array([1., 4., 16.])
        return (.5 if self.constant else float(.5*np.sum((P-1)*g))), 0., g


def evaluated(sheet, P):
    es, eb, g = sheet.evaluate(P, np.ones(1))
    return [es, eb, float(abs(g).max())]


@pytest.mark.parametrize('algorithm', [METRIC, SCIPY])
@pytest.mark.parametrize('mode', ['initial', 'success', 'iterations', 'evaluations', 'initial_budget', 'search'])
def test_actual_solvers_zero_and_nonzero_exit_boundaries(monkeypatch, algorithm, mode):
    from folds import solver as scipy_solver, ruffle_solver_v1 as metric_solver
    monkeypatch.setattr(metric_solver, 'metric', lambda *a: (lambda g: g.copy(), {}))
    sheet = QuadraticSheet(constant=mode == 'search')
    initial = np.ones((1, 3)) if mode == 'initial' else np.zeros((1, 3))
    options = SolverOptions(ftol=0., gtol=1e-10, maxiter=1 if mode == 'iterations' else 100,
                            maxfun=1 if mode == 'initial_budget' else (2 if mode == 'evaluations' else 1000), maxls=5)
    solve = metric_solver.relax if algorithm == METRIC else scipy_solver.relax
    P, g, s, trace = solve(sheet, initial, np.ones(1), options)
    check_iterations(s, algorithm, evaluated(sheet, initial), trace, evaluated(sheet, P))
    assert s['status'] == {'initial': 0, 'success': 0, 'iterations': 1, 'evaluations': 1, 'initial_budget': 1, 'search': 2}[mode]
    assert (s['iterations'] == 0) == (mode in ['initial', 'search'] or (mode == 'initial_budget' and algorithm == METRIC))
    if mode in ['success', 'evaluations', 'search']:
        with pytest.raises(ValueError, match='bound'):
            check_exit({**s, 'evaluations': 99999999}, algorithm, s['free_gradient_inf'])


def test_scipy_degenerate_exit_can_return_last_valid_unaccepted_trial(monkeypatch):
    from folds import solver
    sheet = QuadraticSheet(valid=lambda p: p[0, 0] < .75)
    initial = np.zeros((1, 3))
    def minimize(fun, x, **kw):
        fun(x)
        accepted = np.full(3, .25); fun(accepted); kw['callback'](accepted)
        fun(np.full(3, .5))  # last valid trial, not an accepted callback
        fun(np.full(3, .75))
    monkeypatch.setattr(solver, 'minimize', minimize)
    P, _, s, trace = solver.relax(sheet, initial, np.ones(1))
    assert s['status'] == -2 and s['evaluations'] is None and s['iterations'] == 1
    assert P[0, 0] == .5 and trace[-1, 0] != evaluated(sheet, P)[0]
    check_iterations(s, SCIPY, evaluated(sheet, initial), trace, evaluated(sheet, P))
    # All accepted states still had to pass convergence before the next trial.
    bad = trace.copy(); bad[-1, 2] = 0
    with pytest.raises(ValueError, match='gradient before failed search'):
        check_iterations(s, SCIPY, evaluated(sheet, initial), bad, evaluated(sheet, P))


def test_actual_scipy_zero_step_degeneracy():
    from folds.solver import relax
    sheet = QuadraticSheet(valid=lambda p: np.array_equal(p, np.zeros((1, 3))))
    initial = np.zeros((1, 3))
    P, _, s, trace = relax(sheet, initial, np.ones(1))
    assert s['status'] == -2 and s['iterations'] == 0 and s['evaluations'] is None
    check_iterations(s, SCIPY, evaluated(sheet, initial), trace, evaluated(sheet, P))


def test_actual_metric_invalid_slope_can_fail_without_armijo(monkeypatch):
    from folds import ruffle_solver_v1 as solver
    class QuarticSheet(QuadraticSheet):
        def evaluate(self, P, lam):
            return float(np.sum(P**4)), 0., 4*P**3
    monkeypatch.setattr(solver, 'metric', lambda *a: (lambda g: g.copy(), {}))
    sheet = QuarticSheet(); initial = np.full((1, 3), 1e70)
    # Finite energy and gradient, but the directional dot product overflows.
    with np.errstate(over='ignore'):
        P, _, s, trace = solver.relax(sheet, initial, np.ones(1), SolverOptions())
    assert s['status'] == 2 and s['armijo_fallbacks'] == 0 and s['evaluations'] == 1
    check_iterations(s, METRIC, evaluated(sheet, initial), trace, evaluated(sheet, P))


def test_metric_exit_priorities_and_failed_search_overshoot():
    _, m = load(ROOT/'metric-data/F05-G05-alt'); s = deepcopy(m['frames'][1]['solver'])
    s.update(iterations=1, evaluations=2, armijo_fallbacks=0, metric_updates=[{'iteration': 0}])
    s['options'] = {**s['options'], 'maxfun': 2}
    # Gradient precedes budget at the next loop head.
    check_iterations(s, METRIC, [1., 0., 1.], [[.5, 0., 0.]], [.5, 0., 0.])
    # At maxiter the next loop head is never entered.
    s['options']['maxiter'] = 1
    with pytest.raises(ValueError, match='iteration limit priority'):
        check_exit(s, METRIC, 0.)
    s.update(status=1, success=False, message='iteration limit')
    check_iterations(s, METRIC, [1., 0., 1.], [[.5, 0., 0.]], [.5, 0., 0.])
    # Search may itself cross the budget and fail before the next budget guard.
    s['options'].update(maxiter=10, maxfun=2)
    s.update(iterations=0, evaluations=5, status=2, message='line search unresolved', armijo_fallbacks=1)
    check_iterations(s, METRIC, [1., 0., 1.], np.empty((0, 3)), [1., 0., 1.])


def test_initial_gradient_and_energy_anchor_are_enforced():
    arrays, meta = load(ROOT/'metric-data/F05-G05-alt')
    s = meta['frames'][1]['solver']; trace = arrays['iteration_trace_1']
    final = trace[-1]
    with pytest.raises(ValueError, match='initial gradient exit priority'):
        check_iterations(s, METRIC, [1., 0., 0.], trace, final)
    with pytest.raises(ValueError, match='strict decrease'):
        check_iterations(s, METRIC, [0., 0., 1.], trace, final)


def test_scipy_terminal_warning_step_and_reduction_priority():
    # Necessary recorded-state invariants, not fabricated optimizer evidence:
    # a terminal accepted warning step can be flat/uphill, and ftol handles it.
    _, m = load(ROOT/'data/F05-G05-alt'); s = deepcopy(m['frames'][0]['solver'])
    s.update(iterations=1, evaluations=2, message='CONVERGENCE: RELATIVE REDUCTION OF F <= FACTR*EPSMCH')
    initial = [1., 0., 1.]; trace = np.array([[2., 0., 1.]])
    check_iterations(s, SCIPY, initial, trace, trace[-1])
    # An unchanged terminal NEW_X can hit ScalarFunction's x cache. Do not
    # require metric's n+1 distinct evaluations from SciPy in this case.
    check_iterations({**s, 'evaluations': 1}, SCIPY, initial, [[1., 0., 1.]], initial)
    with pytest.raises(ValueError, match='reduction priority'):
        check_iterations(s, SCIPY, initial, [[2., 0., 0.]], [2., 0., 0.])
    # Budget takes precedence over both force and relative reduction.
    s.update(status=1, success=False, message='STOP: TOTAL NO. OF ITERATIONS REACHED LIMIT')
    s['options'] = {**s['options'], 'maxiter': 1}
    check_iterations(s, SCIPY, initial, [[2., 0., 0.]], [2., 0., 0.])
    with pytest.raises(ValueError, match='strict decrease'):
        metric = {**s, 'message': 'iteration limit', 'armijo_fallbacks': 0,
                  'metric_updates': [{'iteration': 0}]}
        check_iterations(metric, METRIC, initial, [[2., 0., 0.]], [2., 0., 0.])


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    from .model import Config, calibration
    from .run import run_case
    c = Config(n=8, m=4, area_excess=(0., .01), kappa=calibration()['kappa'])
    spec = dict(name='fresh', config=json.loads(json.dumps(c.dictionary())), algorithm=METRIC)
    monkeypatch.setattr(audit, 'roster', lambda: {'fresh': c})
    run_case('fresh', c, tmp_path, algorithm=METRIC)
    return tmp_path, spec


@pytest.mark.parametrize('field', ['metadata', 'configuration_bytes', 'trace', 'receipt_missing', 'downgrade',
                                   'evaluations_within_bound', 'fallbacks_within_bound'])
def test_new_run_binding_rejects_semantically_unrecoverable_byte_changes(fresh, field):
    root, spec = fresh; path = root/'fresh'
    audit.verify_run(root, spec, geometry=False)
    if field == 'receipt_missing':
        (path/'integrity.json').unlink()
    elif field == 'trace':
        arrays, meta = load(path)
        trace = arrays['iteration_trace_1']; assert len(trace) > 1
        trace[0, 2] *= 1.00001  # still finite/nonzero, interior gradient not reconstructible
        np.savez_compressed(path/'history.npz', **arrays)
    else:
        m = json.loads((path/'history.json').read_text())
        if field == 'metadata':
            m['extra']['seconds'] += 1
        elif field == 'downgrade':
            m['extra']['contract'] = 'folds.attachment-v2/1'
        elif field.endswith('_within_bound'):
            stop = m['frames'][-1]['solver']
            key = 'evaluations' if field.startswith('evaluations') else 'armijo_fallbacks'
            stop[key] += 1
            check_exit(stop, METRIC, stop['free_gradient_inf'])
        # Reformatting alone changes configuration bytes with identical semantics.
        (path/'history.json').write_text(json.dumps(m)+'\n')
    with pytest.raises(ValueError, match='run byte integrity'):
        audit.verify_run(root, spec, geometry=False)


@pytest.mark.parametrize('field', ['seconds', 'contract'])
def test_restart_cannot_bless_changed_fresh_source_bytes(fresh, field):
    from .model import Config
    from .run import run_case, source_ref, write
    root, spec = fresh; path = root/'fresh/history.json'
    meta = json.loads(path.read_text())
    meta['extra'][field] = meta['extra']['seconds']+1 if field == 'seconds' else 'unknown'
    write(path, meta)
    # Even rebuilding the source reference from changed files must not erase
    # the original write-time binding. Rejection precedes any new solve.
    ref = source_ref(root, 'study', 'fresh', 0, 'restart')
    with pytest.raises(ValueError, match='run byte integrity'):
        run_case('fresh-restart', Config(**spec['config']), root, ref, algorithm=METRIC)
    assert not (root/'fresh-restart').exists()


def test_fresh_cross_from_frozen_old_source_keeps_legacy_path(tmp_path):
    from .model import Config
    from .run import run_case
    name = 'F05-G10-alt-legacy-cross-old-alt'
    spec = spec_for('cross-data', name)
    run_case(name, Config(**spec['config']), tmp_path, spec['source'], algorithm=METRIC)
    assert (tmp_path/name/'integrity.json').is_file()
    audit.verify_run(tmp_path, spec, geometry=True)
