"""Necessary state/exit conditions derived from the locked solver, not morphology.

No claim to recover unsaved search trials or exact evaluation/fallback counts.
"""
import numpy as np


def require(condition, message):
    if not condition:
        raise ValueError(message)


# SciPy 1.17: exhaustion has <=17 phi calls, without zoom. Entering
# zoom has <=16 outer + <=11 zoom phi calls: mutually exclusive paths. Each
# derphi follows phi at the SAME coordinates; the one-point cache makes it
# free. The final Wolfe verification and accepted-state trace also hit that
# cache. A throwing phi cannot proceed to derphi. Armijo has <=30 trials,
# allocated only to searches whose returned fallback flag is True.
WOLFE_EVALUATION_BOUND = max(17, 16 + 11)
ARMIJO_EVALUATION_BOUND = 30


def evaluation_bounds(count, fallbacks, message, status, maxfun):
    failed_tail = message == 'line search unresolved'
    if count:require(count < maxfun, 'evaluation budget before accepted search')
    if failed_tail or status == -2:
        require(count+1 < maxfun, 'evaluation budget before terminal loop entry')
    # _step returns (None, False) only before any evaluation (invalid slope).
    # If a tail used Armijo, it consumed one of the recorded True flags.
    # A DegenerateFace escaping relax happens outside _step (which catches
    # ValueError), before another counted search; it adds no search allowance.
    searches = count + int(failed_tail and fallbacks > 0)
    require(fallbacks <= count + int(failed_tail), 'fallback count search bound')
    total = 1 + searches*WOLFE_EVALUATION_BOUND + fallbacks*ARMIJO_EVALUATION_BOUND
    if status == -2 or (failed_tail and fallbacks == 0):
        budget = maxfun-1  # loop entered below budget; tail adds nothing
    else:
        last = (WOLFE_EVALUATION_BOUND + (ARMIJO_EVALUATION_BOUND if fallbacks else 0)) if count or failed_tail else 0
        budget = max(1, maxfun-1+last)
    return total, budget


SOLVER_KEYS = set('success status message iterations evaluations energy_stretch energy_bend free_gradient_inf force_converged equilibrium_claim planar_constraint options solver_version retain_history metric_updates armijo_fallbacks'.split())


def solver_contract(s, options, retain, planar, force, trace, initial_energy=None):
    require(set(s) == SOLVER_KEYS, 'solver field inventory')
    require(s['options'] == options and s['retain_history'] is retain, 'solver options/history')
    require(s['solver_version'] == 'coordinate-block-gn-lbfgs-v3', 'solver version')
    require(s['planar_constraint'] is planar, 'solver planar constraint')
    for key in ('iterations','evaluations','armijo_fallbacks'):
        require(type(s[key]) is int and s[key] >= 0, 'invalid solver count: '+key)
    count = s['iterations']; message = s['message']
    require(trace.shape == (count,3), 'iteration trace shape')
    require(np.isfinite(trace).all() and (trace >= 0).all(), 'iteration trace finite/nonnegative')
    require((np.diff(trace[:,:2].sum(axis=1)) < 0).all(), 'iteration trace total energy descent')
    require((trace[:-1,2] > options['gtol']).all(), 'trace continued after reaching gtol')
    if count and initial_energy is not None:
        require(trace[0,:2].sum() < initial_energy, 'trace first accepted energy descent')
    require(count <= options['maxiter'], 'iteration count')
    total_bound,budget_bound = evaluation_bounds(count,s['armijo_fallbacks'],message,s['status'],options['maxfun'])
    require(count+1 <= s['evaluations'] <= total_bound, 'evaluation count search bound')
    require(s['evaluations'] <= budget_bound, 'evaluation budget/search bound')
    require(type(s['success']) is bool and type(s['status']) is int, 'exit types')
    recorded_force = s['free_gradient_inf']
    require(np.isfinite(recorded_force) and recorded_force >= 0, 'invalid solver force')
    np.testing.assert_allclose(recorded_force,force,atol=3e-11,rtol=1e-7)
    require(type(s['force_converged']) is bool and s['force_converged'] == (recorded_force <= options['gradient_accept']), 'force verdict')
    require(s['equilibrium_claim'] == ('first_order_only' if s['force_converged'] else 'unverified'), 'equilibrium claim')
    for key in ('energy_stretch','energy_bend'):
        require(np.isfinite(s[key]) and s[key] >= 0, 'invalid solver energy')
    if count:
        require(np.array_equal(trace[-1], [s['energy_stretch'],s['energy_bend'],recorded_force]), 'trace final state record')
    # Last accepted step at maxiter has no following loop entry. gtol wins
    # over maxfun at every actual entry; use bound original-backend force.
    if count == options['maxiter']:
        require(not s['success'] and s['status'] == 1 and message == 'iteration limit', 'iteration limit exit')
    elif recorded_force <= options['gtol']:
        require(s['success'] and s['status'] == 0 and message == 'physical free gradient reached gtol', 'gtol exit inconsistent')
    elif s['evaluations'] >= options['maxfun'] and message != 'line search unresolved' and s['status'] != -2:
        require(not s['success'] and s['status'] == 1 and message == 'evaluation limit', 'evaluation limit exit')
    elif message == 'line search unresolved':
        require(not s['success'] and s['status'] == 2, 'line search exit')
    elif s['status'] == -2:
        require(not s['success'] and message in ('degenerate quadratic patch tangent','planar patch tangent','current double-area below area_floor','degenerate face or quadratic patch tangent'), 'degenerate exit')
    else:
        raise ValueError('unsupported exit/order')
    updates = s['metric_updates']
    expected = list(range(0,count,100))
    if message == 'line search unresolved' and count % 100 == 0:
        expected.append(count)
    if s['status'] == -2:
        require([u['iteration'] for u in updates] in (expected, expected+([count] if count % 100 == 0 else [])), 'metric update schedule')
    else:
        require([u['iteration'] for u in updates] == expected, 'metric update schedule')
    for u in updates:
        require(set(u) == {'iteration','ridge','nnz','factor_nnz','coordinate_blocks'}, 'metric fields')
        require(u['coordinate_blocks'] == (2 if planar else 3), 'metric planar dimensions')
        require(np.isfinite(u['ridge']) and u['ridge'] > 0, 'metric ridge')
        require(all(type(u[k]) is int and u[k] > 0 for k in ('nnz','factor_nnz')), 'metric counts')


def loading_contract(frame, q, arm, fork_q, gb, ge, area, reference_area, message='loading reconstruction'):
    keys = ('load','broad_q','g_broad','g_edge','target_area','reference_area','area_excess')
    qb = q if arm == 'broad' else min(q,fork_q)
    actual = [q,qb,gb,ge,area,reference_area,area/reference_area-1]
    require(np.allclose([frame[k] for k in keys],actual,atol=2e-13,rtol=1e-12), message)
