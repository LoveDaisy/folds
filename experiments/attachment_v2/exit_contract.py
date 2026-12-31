"""Necessary invariants of the locked solvers, not a replay of unsaved trials.

Scope: full xyz, no bounds, analytic joint energy/gradient, reset metric history.
See ITERATION_CONTRACT.md for control-flow derivations and exception boundaries.
"""
import numpy as np

METRIC = 'coordinate-block-gn-lbfgs-v3'
SCIPY = 'scipy-lbfgsb'
# SciPy 1.17.0: outer Wolfe loop <=16, plus its initial/last phi;
# at most one zoom, whose i > 10 exit permits 11 rounds. Count phi and
# derphi separately (ignoring cache savings), then the solver's validation.
WOLFE_BOUND = 2*(16+1+11)+1
ARMIJO_BOUND = 30
METRIC_SEARCH_BOUND = WOLFE_BOUND+ARMIJO_BOUND
GRADIENT_MESSAGE = 'CONVERGENCE: NORM OF PROJECTED GRADIENT <= PGTOL'
REDUCTION_MESSAGE = 'CONVERGENCE: RELATIVE REDUCTION OF F <= FACTR*EPSMCH'
ITERATION_MESSAGE = 'STOP: TOTAL NO. OF ITERATIONS REACHED LIMIT'
EVALUATION_MESSAGE = 'STOP: TOTAL NO. OF F,G EVALUATIONS EXCEEDS LIMIT'
ABNORMAL = {'ABNORMAL: '} | {'WARNING: '+x for x in [
    'ROUNDING ERRORS PREVENT PROGRESS', 'STP = STPMAX', 'STP = STPMIN', 'XTOL TEST SATISFIED'
]} | {'ERROR: '+x for x in [
    'NO FEASIBLE SOLUTION', 'FACTR < 0', 'FTOL < 0', 'GTOL < 0', 'XTOL < 0',
    'STP < STPMIN', 'STP > STPMAX', 'STPMIN < 0', 'STPMAX < STPMIN',
    'INITIAL G >= 0', 'M <= 0', 'N <= 0', 'INVALID NBD'
]}


def need(ok, label):
    if not ok:
        raise ValueError('solver exit '+label)


def check_exit(s, algorithm, force):
    """Counter/status invariants also usable without stored iteration arrays."""
    need(algorithm in [METRIC, SCIPY], 'algorithm')
    status, success, message = s['status'], s['success'], s['message']
    n, e = s['iterations'], s['evaluations']; o = s['options']
    need(type(status) is int and type(success) is bool and isinstance(message, str), 'types')
    need(type(n) is int and 0 <= n <= o['maxiter'], 'iteration budget')
    need(np.isfinite(force) and force >= 0, 'finite effective gradient')
    # Both loops have finished at maxiter, before another gradient check.
    if n == o['maxiter']:
        need(status == 1 and not success, 'iteration limit priority')
        need(message == (ITERATION_MESSAGE if algorithm == SCIPY else 'iteration limit'), 'iteration limit message priority')
    if status == -2:
        # Metric rejects DegenerateFace inside _step; all accepted states are
        # valid. An initially degenerate state fails final evaluate as well and
        # cannot return an archive with these deterministic imported models.
        need(algorithm == SCIPY and n < o['maxiter'], 'degenerate algorithm')
        need(not success and message in ['current double-area below area_floor', 'degenerate quadratic patch tangent'], 'degeneracy')
        need(e is None, 'degenerate evaluations unavailable')
        return
    # SciPy can report a final unchanged NEW_X warning step whose evaluation
    # hits its cache; only metric guarantees a distinct strictly lower state.
    need(type(e) is int and e >= (n+1 if algorithm == METRIC else max(1, n)), 'evaluations')
    need(status in [0, 1, 2] and success == (status == 0), 'success/status')
    if algorithm == METRIC:
        attempts = n+int(status == 2)
        need(attempts == 0 or attempts < o['maxfun'], 'metric search budget prefix')
        fallbacks = s['armijo_fallbacks']
        need(type(fallbacks) is int and 0 <= fallbacks <= attempts, 'Armijo fallback count')
        # Counts include rejected/exceptional evaluations, but exclude final
        # reporting evaluate and metric construction. Cache hits only lower e.
        need(e <= 1+WOLFE_BOUND*attempts+ARMIJO_BOUND*fallbacks, 'metric search evaluation bound')
        if attempts:
            need(e <= max(1, o['maxfun']-1)+METRIC_SEARCH_BOUND, 'metric budget overshoot bound')
        updates = s['metric_updates']
        need([u['iteration'] for u in updates] == list(range(0, attempts, 100)) and
             all(type(u['iteration']) is int for u in updates), 'metric update schedule')
        if status == 0:
            need(message == 'physical free gradient reached gtol' and force <= o['gtol'] and n < o['maxiter'], 'metric convergence')
        elif status == 1:
            if message == 'iteration limit':
                need(n == o['maxiter'], 'metric iteration limit')
            else:
                need(message == 'evaluation limit' and e >= o['maxfun'] and n < o['maxiter'] and force > o['gtol'], 'metric evaluation limit')
        else:
            # _step can reject a nonfinite/non-descent direction before trying
            # Armijo. The direction is unsaved, so no fabricated minimum count.
            need(message == 'line search unresolved' and n < o['maxiter'] and force > o['gtol'], 'metric line search')
    else:
        # L-BFGS-B may clear nonempty history and retry once before NEW_X.
        # Each search requests at most maxls joint f/g evaluations. Abnormal
        # termination can perform one additional, unaccepted iteration.
        attempts = n+int(message in ABNORMAL)
        need(attempts <= o['maxfun'], 'scipy search budget prefix')
        bound = 2*o['maxls']
        need(e <= 1+bound*attempts and e <= max(1, o['maxfun'])+bound, 'scipy search evaluation bound')
        if status == 0:
            need(e <= o['maxfun'] and message in [GRADIENT_MESSAGE, REDUCTION_MESSAGE], 'scipy convergence message/budget')
            if message == GRADIENT_MESSAGE:
                need(force <= o['gtol'], 'scipy gradient convergence')
            else:
                need(n > 0 and force > o['gtol'], 'scipy reduction priority')
        elif status == 1:
            if message == ITERATION_MESSAGE:
                need(n == o['maxiter'], 'scipy iteration limit')
            elif message == EVALUATION_MESSAGE:
                need(n < o['maxiter'] and e > o['maxfun'], 'scipy evaluation limit')
            else:
                need(n < o['maxiter'] and e > o['maxfun'] and message in ABNORMAL, 'scipy budget exit message')
        else:
            need(n < o['maxiter'] and e <= o['maxfun'] and message in ABNORMAL, 'scipy abnormal exit')
    if n == 0 and status == 0:
        need(e == 1 and force <= o['gtol'], 'initial gradient convergence evaluations')
        need(message == (GRADIENT_MESSAGE if algorithm == SCIPY else 'physical free gradient reached gtol'), 'initial gradient convergence message')


def check_iterations(s, algorithm, initial, trace, final):
    """Check every saved state against the next reachable control-flow branch.

    initial/final are independently evaluated [Es, Eb, effective free |g|inf].
    SciPy degeneracy may return its last valid *trial*, not last accepted state.
    """
    initial = np.asarray(initial); final = np.asarray(final); trace = np.asarray(trace)
    n = s['iterations']; status = s['status']; o = s['options']
    need(initial.shape == final.shape == (3,) and np.isfinite(initial).all() and
         np.isfinite(final).all() and np.all(initial >= 0) and np.all(final >= 0), 'initial/final state')
    check_exit(s, algorithm, float(final[2]))
    need(trace.shape == (n, 3) and np.isfinite(trace).all() and np.all(trace >= 0), 'trace finite nonnegative shape')
    degenerate = status == -2
    if not degenerate:
        endpoint = trace[-1] if n else initial
        need(np.allclose(endpoint, final, atol=2e-12, rtol=2e-10), 'trace endpoint/zero-step state')
    if initial[2] <= o['gtol']:
        need(n == 0 and status == 0 and s['evaluations'] == 1, 'initial gradient exit priority')
    elif n == 0 and status == 0:
        need(False, 'initial gradient convergence')
    states = np.vstack((initial, trace))
    energies = states[:, :2].sum(axis=1)
    # Every state preceding an accepted next step passed the gradient test.
    need(np.all(states[:-1, 2] > o['gtol']), 'premature gradient convergence')
    if algorithm == METRIC:
        need(np.all(np.diff(energies) < 0), 'metric accepted-step strict decrease')
    else:
        # After NEW_X the Python budget guard precedes Fortran's gradient then
        # relative-reduction guards. Thus only states which actually continued
        # must exceed ftol; a terminal warning/budget step may be flat/uphill.
        tol = (o['ftol']/np.finfo(float).eps)*np.finfo(float).eps
        scale = np.maximum(1., np.maximum(abs(energies[:-1]), abs(energies[1:])))
        reductions = energies[:-1]-energies[1:]
        continuing = n if degenerate or s['message'] in ABNORMAL else max(0, n-1)
        need(np.all(reductions[:continuing] > tol*scale[:continuing]), 'premature relative convergence')
        if s['message'] == REDUCTION_MESSAGE:
            need(n > 0 and reductions[-1] <= tol*scale[-1], 'relative reduction exit')
        if degenerate or s['message'] in ABNORMAL:
            need(states[-1, 2] > o['gtol'], 'gradient before failed search')
