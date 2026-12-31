import numpy as np
import pytest
from folds.coil import Coil, CoilConfig
from folds.contact import PathGuard, ContactPenalty


@pytest.mark.parametrize('diagonal',['forward','backward','alternating'])
def test_energy_direction_and_rigid_covariance(diagonal):
    s=Coil(CoilConfig(nx=6,ny=2,diagonal=diagonal,angle=.19,edge_growth=.03))
    rng=np.random.default_rng(41)
    p=s.flat()+.006*rng.normal(size=s.flat().shape)
    v=rng.normal(size=p.shape)
    e,g,_=s.elastic(p,5.)
    h=1e-7
    fd=(s.elastic(p+h*v,5)[0]-s.elastic(p-h*v,5)[0])/(2*h)
    assert abs(fd-np.sum(g*v)) < 2e-8
    Q,_=np.linalg.qr(rng.normal(size=(3,3)))
    if np.linalg.det(Q)<0: Q[:,0]*=-1
    ee,gg,_=s.elastic(p@Q+np.array([.8,-.2,.3]),5)
    np.testing.assert_allclose(ee,e,atol=1e-14)
    np.testing.assert_allclose(gg,g@Q,atol=1e-13)
    np.testing.assert_allclose(g.sum(0),0,atol=1e-14)
    np.testing.assert_allclose(np.cross(p,g).sum(0),0,atol=1e-14)


def test_flat_zero_and_signed_preference():
    s=Coil(CoilConfig(nx=12,ny=2))
    p=s.flat()
    assert s.elastic(p,0)[0] < 1e-30
    k=2.
    # Test fixture for constitutive sign, never used to initialize a solver.
    plus=np.c_[np.sin(k*s.X[:,0])/k,s.X[:,1],(1-np.cos(k*s.X[:,0]))/k]
    minus=plus.copy();minus[:,2]*=-1
    assert s.elastic(plus,k)[0] < s.elastic(minus,k)[0]
    assert len(s.pack(p))==3*(len(p)-3)
    q=s.pack(p);q[1]+=.003
    assert s.positions(q)[s.free[0],1] != p[s.free[0],1]
