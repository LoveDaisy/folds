from types import SimpleNamespace
import numpy as np
import pytest
from folds.energy import DegenerateFace
from folds.solver import SolverOptions
from folds import ruffle_solver_v1 as solver


def polynomial(x):
    t=x[0]/50000
    return t**4-t**2-.01*t,np.array([(4*t**3-2*t-.01)/50000])


def test_actual_scipy_exhaustion_does_not_accept_increase():
    x=np.zeros(1);direction=np.ones(1);E,g=polynomial(x)
    with pytest.warns(Warning):
        raw=solver.line_search(lambda z:polynomial(z)[0],lambda z:polynomial(z)[1],x,direction,g,E,c1=1e-4,c2=.9,maxiter=16)
    assert raw[0]==65536 and raw[-1] is None and raw[3]>E
    accepted,fallback=solver._step(polynomial,x,direction,E,g)
    assert fallback and accepted is not None
    xn,(En,gn)=accepted
    assert xn[0]==1 and En<E
    assert En<=E+1e-4*xn[0]*np.dot(g,direction)


@pytest.mark.parametrize('result',[
    (65536,18,16,1.22038,0,None),
    (np.nan,0,0,0,0,np.ones(1)),
    (-1,0,0,0,0,np.ones(1)),
    (65536,0,0,1.22038,0,np.ones(1)),
    (1,0,0,0,0,np.array([np.nan])),
])
def test_invalid_wolfe_results_use_verified_armijo(monkeypatch,result):
    monkeypatch.setattr(solver,'line_search',lambda *a,**k:result)
    x=np.zeros(1);E,g=polynomial(x)
    accepted,fallback=solver._step(polynomial,x,np.ones(1),E,g)
    assert fallback and accepted[1][0]<E


@pytest.mark.parametrize('bad',[np.nan,np.inf])
def test_nonfinite_trial_cannot_pass_armijo(monkeypatch,bad):
    monkeypatch.setattr(solver,'line_search',lambda *a,**k:(None,0,0,0,0,None))
    def evaluate(x):return bad,np.array([bad])
    assert solver._step(evaluate,np.zeros(1),np.ones(1),0.,-np.ones(1))==(None,True)


@pytest.mark.parametrize('direction',[np.zeros(1),-np.ones(1),np.array([np.inf]),np.array([np.nan])])
def test_only_finite_descent_directions_are_searched(direction):
    def evaluate(x):raise AssertionError('must not evaluate an invalid direction')
    assert solver._step(evaluate,np.zeros(1),direction,0.,-np.ones(1))[0] is None


class ScalarSheet:
    def __init__(self,valid=None):
        self.mesh=SimpleNamespace(free=np.array([0]),fixed=np.array([],int),fixed_positions=np.empty((0,3)))
        self.valid=valid

    def evaluate(self,P,lam):
        x=P[0,0]
        if self.valid is not None and x not in self.valid:raise DegenerateFace('rejected trial')
        g=np.zeros_like(P);g[0,0]=x-1
        return .5*(x-1)**2,0.,g


@pytest.mark.parametrize('retain',[False,True])
@pytest.mark.parametrize('valid',[(0.,),(0.,.25)])
def test_failed_degenerate_search_returns_last_accepted_state(monkeypatch,retain,valid):
    monkeypatch.setattr(solver,'metric',lambda *a:(lambda v:v.copy(),{}))
    calls=0
    def search(*a,**k):
        nonlocal calls
        calls+=1
        if len(valid)>1 and calls==1:return (.25,1,1,.28125,.5,np.array([-.75,0,0]))
        raise DegenerateFace('rejected Wolfe trial')
    monkeypatch.setattr(solver,'line_search',search)
    P,g,stop,trace=solver.relax(ScalarSheet(valid),np.zeros((1,3)),np.ones(1),SolverOptions(maxiter=3),retain_history=retain)
    assert stop['status']==2 and not stop['success']
    assert P[0,0]==valid[-1] and len(trace)==len(valid)-1
    assert stop['energy_stretch']==.5*(valid[-1]-1)**2
    assert stop['solver_version']=='coordinate-block-gn-lbfgs-v3'
    np.testing.assert_array_equal(g,[[valid[-1]-1,0,0]])


@pytest.mark.parametrize('solve',[
    lambda v:-v,
    lambda v:np.full_like(v,np.nan),
    lambda v:np.zeros_like(v),
])
def test_invalid_metric_direction_falls_back_to_gradient(monkeypatch,solve):
    monkeypatch.setattr(solver,'metric',lambda *a:(solve,{}))
    P,g,stop,trace=solver.relax(ScalarSheet(),np.zeros((1,3)),np.ones(1),SolverOptions(maxiter=3))
    assert stop['success'] and P[0,0]==pytest.approx(1.)
    assert trace[0,0]<.5


def test_armijo_requires_sufficient_decrease_and_recovers_degenerate_trials(monkeypatch):
    monkeypatch.setattr(solver,'line_search',lambda *a,**k:(None,0,0,0,0,None))
    for degenerate in (False,True):
        def evaluate(x):
            if degenerate and x[0]>.5:raise DegenerateFace('too far')
            return -x[0]+.99999*x[0]**2,np.array([-1+1.99998*x[0]])
        accepted,fallback=solver._step(evaluate,np.zeros(1),np.ones(1),0.,-np.ones(1))
        assert fallback and accepted[0][0]==.5
        assert accepted[1][0]<=-1e-4*.5


def test_decreasing_but_invalid_wolfe_curvature_uses_armijo(monkeypatch):
    E,g=polynomial(np.zeros(1))
    monkeypatch.setattr(solver,'line_search',lambda *a,**k:(1,1,1,polynomial(np.ones(1))[0],E,polynomial(np.ones(1))[1]))
    accepted,fallback=solver._step(polynomial,np.zeros(1),np.ones(1),E,g)
    assert fallback and accepted[1][0]<E


def test_valid_wolfe_step_is_used():
    def quadratic(x):return .5*(x[0]-1)**2,np.array([x[0]-1])
    accepted,fallback=solver._step(quadratic,np.zeros(1),np.ones(1),.5,-np.ones(1))
    assert not fallback and accepted[0][0]==1 and accepted[1][0]==0
