"""Independent counterexamples and differential checks for the new path guard."""
import numpy as np
import pytest
from folds.contact import PathGuard, GuardOptions, ContactPenalty
from .guard import Guard


@pytest.fixture
def factory(tmp_path):
    return lambda f,n,**kw: Guard(np.array(f),n,tmp_path,GuardOptions(**kw))


def triangles(z):
    return np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.],[.2,.2,z],[.5,.2,z],[.2,.5,z]])


def test_endpoint_safe_midpoint_crossing(factory):
    f=[[0,1,2],[3,4,5]];g=factory(f,6,clearance=.002,max_depth=12)
    p=triangles(.1);q=triangles(-.1)
    assert g.certify(p,p)['status']=='certified'
    assert g.certify(q,q)['status']=='certified'
    bad=g.certify(p,q)
    assert bad['status']=='unknown' and bad['failed_interval'] is not None
    assert PathGuard(f,6).certify(p,q)['status']=='unknown'


def test_edge_vertex_overlap_and_degeneracy(factory):
    for f,p,q in [
        ([[0,1,2],[1,0,3]], np.array([[0.,0,0],[1,0,0],[0,1,0],[0,-1,0]]), np.array([[0.,0,0],[1,0,0],[0,1,0],[0,.5,0]])),
        ([[0,1,2],[0,3,4]], np.array([[0.,0,0],[1,0,0],[0,1,0],[-1,0,0],[0,-1,0]]), np.array([[0.,0,0],[1,0,0],[0,1,0],[.4,.1,0],[.1,.4,0]])),
        ([[0,1,2]], np.array([[0.,0,0],[1,0,0],[0,1,0]]), np.array([[0.,0,0],[1,0,0],[0,-1,0]]))]:
        g=factory(f,len(p),clearance=.0001,max_depth=10)
        assert g.certify(p,p)['status']=='certified'
        assert g.certify(p,q)['status']=='unknown'


def test_sharp_incident_fold_is_not_excluded(factory):
    f=[[0,1,2],[1,0,3]]
    p=np.array([[0.,0,0],[1,0,0],[0,1,0],[0,-1,0]])
    q=p.copy();q[3]=[0,.7,.7]
    assert factory(f,4).certify(p,q)['status']=='certified'
    assert PathGuard(f,4).certify(p,q)['status']=='certified'


def test_strict_gap_invalid_coordinates_and_budget(factory):
    f=[[0,1,2],[3,4,5]];g=factory(f,6,clearance=.002)
    assert g.certify(triangles(.002),triangles(.002))['status']=='unknown'
    p=triangles(.01);p[0,0]=np.nan
    assert g.certify(p,p)['status']=='invalid'
    g=factory(f,6,clearance=.002,max_nodes=1)
    assert g.certify(triangles(.1),triangles(-.1))['status']=='unknown'


def test_true_response_trigger_gradient_and_switch(factory):
    f=[[0,1,2],[3,4,5]];g=factory(f,6,clearance=.002);p=triangles(.01)
    assert g.certify(p,p)['status']=='certified'
    e,grad,info=g.response(p,activation=.018)
    re,rg,ri=ContactPenalty(PathGuard(f,6),.018).evaluate(p)
    assert e>0 and info['active_pairs']==1 and np.array_equal(grad,rg) and e==re
    v=np.random.default_rng(11).normal(size=p.shape);h=1e-6
    # The upper triangle is strictly over the face. Pure normal movement avoids
    # witness ties in tangential directions.
    v[:]=0;v[3:,2]=1
    fd=(g.response(p+h*v,.018)[0]-g.response(p-h*v,.018)[0])/(2*h)
    assert np.isclose(fd,np.sum(v*grad),atol=1e-10,rtol=1e-7)
    assert g.response(p,.005)[0]==0
    q=triangles(.03);e,gg,ii=g.response(q,.018)
    assert e==0 and np.array_equal(gg,np.zeros_like(q)) and ii['active_pairs']==0


def test_differential_small_fan(factory):
    from experiments.frond.study import mesh_for
    m=mesh_for(8,4);g=factory(m.F,len(m.X),clearance=1e-5);r=PathGuard(m.F,len(m.X),g.options)
    rng=np.random.default_rng(4);p=m.flat()
    for _ in range(8):
        q=p+rng.normal(size=p.shape)*.003;q[m.fixed]=m.fixed_positions
        a=g.certify(p,q);b=r.certify(p,q)
        assert a['status']=='certified'
        if b['status']!='certified':
            # The old axis proposal can fail at the exactly planar start.
            # Cross-check independent static predicates along this whole small
            # segment; the native fixed-axis interval proof covers between.
            from experiments.ear.collision import spatial_certificate
            for t in np.linspace(0,1,9):
                assert spatial_certificate(m,(1-t)*p+t*q)['status']=='certified_no_intersection'
        p=q


def test_translated_near_coplanar_incident_overlap(factory):
    f=[[0,1,2],[1,0,3]]
    p=np.array([[0.,0,0],[1,0,0],[.1,1,0],[.4,.5,1e-13]])+6
    # Two overlapping nearly coplanar faces must not gain a separator from
    # cancellation around a large coordinate origin (within the supported box).
    cert=factory(f,4).certify(p,p)
    assert cert['status']=='unknown'


def test_float32_configuration_margin_is_not_rounded_away(factory):
    from folds.contact import GuardOptions
    f=[[0,1,2],[3,4,5]];value=np.float32(.002)
    g=factory(f,6,clearance=value,length_epsilon=np.float32(1e-10))
    p=triangles(float(value)+.5e-10)
    assert g.certify(p,p)['status']=='unknown'
    with pytest.raises(ValueError):factory([[0.,1.,2.]],3)
