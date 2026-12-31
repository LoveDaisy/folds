import numpy as np
import pytest
from folds.coil import Coil,CoilConfig
from folds.contact import PathGuard,ContactPenalty
from .run import solve


def test_guard_before_energy_and_failed_initialization():
    s=Coil(CoilConfig(nx=4,ny=2))
    class Reject:
        calls=0
        def certify(self,p,q):
            self.calls+=1
            return dict(status='certified' if self.calls==1 else 'unknown')
    guard=Reject()
    class Count:
        calls=0
        def evaluate(self,p):
            self.calls+=1
            return 0.,np.zeros_like(p),dict(active_pairs=0,force_norm=0.,energy=0.)
    response=Count()
    arrays,m=solve(s,guard,response,[2],maxiter=2)
    assert response.calls==1
    assert len(arrays['states'])==1
    assert len(m['trials'])==28 and all(t['decision']=='path_rejected' for t in m['trials'])
    assert m['frames'][0]['exit']=='line_search_failed'
    class Invalid:
        def certify(self,p,q):return dict(status='unknown')
    with pytest.raises(ValueError,match='initial'):solve(s,Invalid(),None,[0])


def test_short_protected_free_xyz_run():
    s=Coil(CoilConfig(nx=4,ny=2))
    guard=PathGuard(s.F,len(s.X))
    a,m=solve(s,guard,ContactPenalty(guard,.018),[0,1],maxiter=600,tolerance=1e-6)
    assert m['frames'][-1]['force_converged']
    assert np.ptp(a['states'][-1,:,2])>.01
    for p,q in zip(a['states'],a['states'][1:]):
        assert guard.certify(p,q)['status']=='certified'
    np.testing.assert_array_equal(a['states'][:,s.fixed],np.broadcast_to(s.flat()[s.fixed],a['states'][:,s.fixed].shape))
