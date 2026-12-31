"""Semantic probes and archive regression, runnable without optional plot deps."""
from dataclasses import replace
from pathlib import Path
import json
import numpy as np
import pytest
from folds.energy import Sheet
from folds.mesh import Mesh
from .model import Config,make_mesh,fields,boundary_edges,growth,observations,align,segment_distance
from .collision import spatial_certificate


def test_topology_attachment_and_growth_area():
    for n,m in [(24,6),(40,8),(56,12)]:
        mesh = make_mesh(replace(Config(),n=n,m=m))
        edges,fixed = boundary_edges(mesh)
        # Independently recover topological boundary from all triangle edges.
        all_edges = np.sort(np.vstack([mesh.F[:,[0,1]],mesh.F[:,[1,2]],mesh.F[:,[2,0]]]),axis=1)
        unique,counts = np.unique(all_edges,axis=0,return_counts=True)
        actual = {tuple(e) for e in unique[counts==1]}
        assert actual == {tuple(sorted(e)) for e in np.vstack([edges,fixed])}
        assert not np.isin(edges,mesh.fixed).all(1).any()
        assert np.isin(fixed,mesh.fixed).all()
        assert np.all(mesh.fixed_positions[:,1:] == 0)
        assert len(mesh.X)-len(unique)+len(mesh.F) == 1  # disk topology
        area,_ = fields(mesh)
        for a in [.05,.4]:
            for w in [.08,.35]:
                lam,c = growth(mesh,w,a)
                assert c>0
                assert np.dot(area,lam**2)/area.sum() == pytest.approx(1+a,abs=2e-13)
        narrow,_ = growth(mesh,.08,.4); broad,_ = growth(mesh,.35,.4)
        assert np.ptp(narrow)>np.ptp(broad)


def test_distance_excludes_attached_segment():
    mesh = make_mesh()
    edges,fixed = boundary_edges(mesh)
    # Midpoint of the attached chord is not distance zero to a free edge.
    d = segment_distance(np.array([[0.,0.],[1.,0.]]),edges,mesh.X)
    assert d[0] == pytest.approx(.25)
    assert d[1] == pytest.approx(0.)
    # Distance to line SEGMENTS, not infinite lines.
    assert segment_distance(np.array([[2.,1.]]),np.array([[0,1]]),np.array([[0.,0.],[1.,0.]]))[0] == pytest.approx(np.sqrt(2))


def test_measurements_reject_rigid_tilt_and_saddle():
    mesh = make_mesh()
    flat = mesh.flat()
    a=.95
    rotation=np.array([[1,0,0],[0,np.cos(a),-np.sin(a)],[0,np.sin(a),np.cos(a)]])
    rigid = observations(mesh,flat@rotation.T)
    assert abs(rigid['cup_depth'])<1e-14
    assert rigid['rim_residual_rms']<1e-14
    assert rigid['height_span_lab']>.5
    x,y = mesh.X.T
    bowl = flat.copy(); bowl[:,2]=.2*(x*x+y*y)
    saddle = flat.copy(); saddle[:,2]=.2*(x*x-y*y)
    assert observations(mesh,bowl)['bowl_same_sign']
    assert not observations(mesh,saddle)['bowl_same_sign']
    o = observations(mesh,bowl)
    turned = observations(mesh,bowl@rotation.T+np.array([3.,-5.,1.]))
    mirror = bowl.copy(); mirror[:,2]*=-1
    reflected = observations(mesh,mirror)
    for key in ['cup_depth','rim_residual_rms','rim_dihedral_rms_deg','core_nonplanarity_rms']:
        assert o[key] == pytest.approx(turned[key],abs=2e-10)
    assert o['cup_depth'] == pytest.approx(-reflected['cup_depth'],abs=1e-12)
    assert o['rim_residual_rms'] == pytest.approx(reflected['rim_residual_rms'],abs=1e-12)


def test_energy_derivative_and_symmetries_on_ear():
    mesh = make_mesh(replace(Config(),n=12,m=4))
    sheet = Sheet(mesh,.0002)
    rng = np.random.default_rng(139)
    P = mesh.flat(); P[mesh.free]+=rng.normal(0,.002,(len(mesh.free),3))
    lam,_ = growth(mesh,.12,.2)
    a,b,grad = sheet.evaluate(P,lam)
    direction = rng.normal(size=P.shape); direction[mesh.fixed]=0
    eps=1e-6
    plus=sheet.evaluate(P+eps*direction,lam)
    minus=sheet.evaluate(P-eps*direction,lam)
    assert ((sum(plus[:2])-sum(minus[:2]))/(2*eps)) == pytest.approx(np.sum(grad*direction),rel=2e-5,abs=2e-8)
    mirror=P.copy(); mirror[:,2]*=-1
    assert sheet.evaluate(mirror,lam)[:2] == pytest.approx((a,b),abs=1e-14)
    theta=.7
    R=np.array([[1,0,0],[0,np.cos(theta),-np.sin(theta)],[0,np.sin(theta),np.cos(theta)]])
    assert np.max(abs((P@R.T)[mesh.fixed]-mesh.fixed_positions))<1e-14
    assert sheet.evaluate(P@R.T,lam)[:2] == pytest.approx((a,b),abs=1e-14)


def two_triangles(P):
    X=np.array([[0,0],[1,0],[0,1],[2,0],[3,0],[2,1]],dtype=float)
    mesh=Mesh(X,np.array([[0,1,2],[3,4,5]]),np.array([],int),np.empty((0,3)))
    return spatial_certificate(mesh,np.array(P,float))


def test_collision_known_crossing_and_separation():
    first=[[0,0,0],[1,0,0],[0,1,0]]
    assert two_triangles(first+[[0,0,1],[1,0,1],[0,1,1]])['status']=='certified_no_intersection'
    assert two_triangles(first+[[.2,.2,-1],[.2,.2,1],[.8,.2,0]])['status']=='unknown'
    assert two_triangles(first+[[.1,.1,0],[.8,.1,0],[.1,.8,0]])['status']=='unknown'
    assert two_triangles(first+[[2,0,0],[3,0,0],[2,1,0]])['status']=='certified_no_intersection'
    # Duplicate-position tips with distinct material IDs are unresolved contact.
    assert two_triangles(first+[[0,0,0],[-1,0,0],[0,-1,0]])['status']=='unknown'
    mesh=make_mesh(replace(Config(),n=12,m=4))
    assert spatial_certificate(mesh,mesh.flat())['status']=='certified_no_intersection'


def test_committed_archive_semantics():
    root=Path(__file__).parent/'data'/'v1'
    if not root.exists():
        pytest.skip('archive not generated yet')
    from .audit import audit
    report=audit(root,geometry=False)
    assert report['cases']==14
    assert report['failed_frames']==3
    assert report['frames']==72
    assert report['uncertified_frames']==0
    assert report['max_area_ratio_error']<1e-12
    assert max(report['mirror_max_coordinate_error'].values())<1e-12
    continuation=root.parent/'continuations-v1'
    if (continuation/'index.json').exists():
        retried=audit(continuation,geometry=False)
        assert retried['cases']==3
        assert retried['frames']==11
        assert retried['failed_frames']==1
    comparison=Path(__file__).parent/'comparison.json'
    if comparison.exists():
        from .summarize import summary
        assert json.loads(comparison.read_text())==summary(root,continuation,
            root.parent/'intervention-v1',root.parent/'intervention-continuations-v1')
        from .audit import audit_study
        complete=audit_study(root.parent,geometry=False)
        assert complete['total_frames']==96
        assert complete['failed_frames']==5
        assert complete['uncertified_frames']==0


def test_shared_vertex_and_edge_collision_cases():
    X=np.array([[0,0],[1,0],[0,1],[-1,0],[0,-1]],float)
    mesh=Mesh(X,np.array([[0,1,2],[0,3,4]]),np.array([],int),np.empty((0,3)))
    P=mesh.flat()
    assert spatial_certificate(mesh,P)['status']=='certified_no_intersection'
    P[3]=[.8,0,0]; P[4]=[0,.8,0]
    assert spatial_certificate(mesh,P)['status']=='unknown'
    # Shared origin with extra intersections along a ray in 3D.
    P[3]=[.5,.5,1]; P[4]=[.5,.5,-1]
    assert spatial_certificate(mesh,P)['status']=='unknown'
    X=np.array([[0,0],[1,0],[0,1],[1,1]],float)
    mesh=Mesh(X,np.array([[0,1,2],[1,3,2]]),np.array([],int),np.empty((0,3)))
    P=mesh.flat(); P[3]=[.2,.2,0]
    assert spatial_certificate(mesh,P)['status']=='unknown'
    P[3]=[1,1,.3]
    assert spatial_certificate(mesh,P)['status']=='certified_no_intersection'


def test_failed_frame_is_archived_flagged_and_stops(tmp_path,monkeypatch):
    from . import run
    def failing_relax(sheet,initial,lam,options):
        es,eb,gradient=sheet.evaluate(initial,lam)
        force=float(np.max(abs(gradient[sheet.mesh.free])))
        converged=force<=options.gradient_accept
        stop={'force_converged':converged,'success':False,'status':1,
              'message':'test resource limit','iterations':0,'evaluations':1,
              'energy_stretch':es,'energy_bend':eb,'free_gradient_inf':force,
              'equilibrium_claim':'first_order_only' if converged else 'unverified'}
        return initial.copy(),gradient,stop,np.empty((0,3))
    monkeypatch.setattr(run,'relax',failing_relax)
    result=run.run_case(replace(Config(),n=12,m=4),tmp_path/'failed')
    assert len(result['frames'])==2
    last=result['frames'][-1]
    assert not last['display_valid']
    assert 'force_not_converged' in last['invalid_reasons']
    stored=json.loads((tmp_path/'failed'/'trajectory.json').read_text())
    assert len(stored['P'])==2
    assert stored['frames'][-1]['stability']=='not_assessed'
    resumed=run.run_case(replace(Config(),n=12,m=4),tmp_path/'resumed',source=tmp_path/'failed')
    assert len(resumed['frames'])==1
    with np.load(tmp_path/'resumed'/'history.npz') as raw:
        assert np.array_equal(raw['initial'][0],stored['P'][-1])
    with pytest.raises(ValueError,match='only one bounded restart'):
        run.run_case(replace(Config(),n=12,m=4),tmp_path/'third',source=tmp_path/'resumed')


def test_spatial_certificate_precision_and_rigid_invariance():
    mesh=make_mesh(replace(Config(),n=12,m=4))
    P=mesh.flat()
    rng=np.random.default_rng(89)
    R,_=np.linalg.qr(rng.normal(size=(3,3)))
    assert spatial_certificate(mesh,P@R.T+np.array([4.,-3.,2.]))['status']=='certified_no_intersection'
    assert spatial_certificate(mesh,P+1e15)['status']=='unknown'
    with pytest.raises(ValueError):
        spatial_certificate(mesh,P,tol=-1)


def test_comparison_never_substitutes_a_different_load(tmp_path):
    from .summarize import summary
    # A pretty terminal state at a different load cannot fill the q=.40 slot.
    record={'area_excess':.3,'display_valid':True}
    root=tmp_path/'matrix'; root.mkdir()
    (root/'index.json').write_text(json.dumps({'cases':[{'case':'example','frames':[record]}]}))
    rows=summary(root)['rows']
    assert all(not r['display_valid'] for r in rows)
    assert all(r['invalid_reasons']==['no_frame_at_this_load'] for r in rows)


@pytest.mark.parametrize('corruption,expected',[
    ('stability','no stability inflation'),('force','force claim'),
    ('perturbation','actual perturbation'),('display','display validity'),('area','area ratio')])
def test_archive_audit_rejects_false_claims(tmp_path,corruption,expected):
    from .audit import audit
    from folds.history import load
    import shutil
    source=Path(__file__).parent/'data'/'v1'/'narrow'
    if not source.exists():
        pytest.skip('archive not generated yet')
    root=tmp_path/'matrix'; root.mkdir()
    shutil.copytree(source,root/'narrow')
    arrays,meta=load(root/'narrow')
    if corruption=='stability':
        meta['frames'][0]['stability']='stable'
        meta['frames'][0]['validity']['stability']='stable'
    elif corruption=='force':
        meta['frames'][0]['solver']['force_converged']=False
    elif corruption=='perturbation':
        arrays['initial'][1,1,2]+=.001
        np.savez_compressed(root/'narrow'/'history.npz',**arrays)
    elif corruption=='display':
        meta['frames'][0]['display_valid']=False
    else:
        meta['frames'][1]['target_area_ratio']+=.001
    (root/'narrow'/'history.json').write_text(json.dumps(meta))
    browser=json.loads((root/'narrow'/'trajectory.json').read_text())
    browser['frames']=meta['frames']
    (root/'narrow'/'trajectory.json').write_text(json.dumps(browser))
    (root/'index.json').write_text(json.dumps({'schema':'folds.ear.matrix/1','cases':[
        {'case':'narrow','config':meta['config'],'frames':meta['frames']}]}))
    with pytest.raises(ValueError,match=expected):
        audit(root,geometry=False)


def test_documented_relative_audit_path(monkeypatch):
    from .audit import audit
    repo=Path(__file__).resolve().parents[2]
    monkeypatch.chdir(repo)
    root=Path('experiments/ear/data/v1')
    if not (root/'index.json').exists():
        pytest.skip('archive not generated yet')
    report=audit(root,geometry=False)
    assert report['frames']==72


@pytest.mark.parametrize('power',[25,27,30])
@pytest.mark.parametrize('permutation',[(0,1,2),(2,0,1)])
def test_shared_edge_cancellation_overlap_regression(power,permutation):
    # Exact integer construction: D-C parallel to B, both opposite points on
    # the same side of the common edge. Unit normals formerly disagreed.
    X=np.array([[0,0],[1,0],[0,1],[0,-1]],float)
    mesh=Mesh(X,np.array([[0,1,2],[1,0,3]]),np.array([],int),np.empty((0,3)))
    B=np.array([4,8,12])*10**7
    C=B//2+[1,0,0]; D=C+B//4
    P=np.array([[0]*3,B,C,D],float)[:,permutation]/2**power
    assert spatial_certificate(mesh,P)['status']=='unknown'
    # A coplanar point on the opposite side must still be certified.
    P[3]=(B-C)[list(permutation)]/2**power
    assert spatial_certificate(mesh,P)['status']=='certified_no_intersection'


def test_exact_shared_edge_plane_and_margin():
    from fractions import Fraction as Q
    from .collision import _shared_edge_separated
    def point(*xyz):
        return [Q(x) for x in xyz]
    a=point(0,0,0); b=point(1,0,0); c=point(0,1,0)
    tol=Q(1,10**10)
    # Same side with unresolved tiny plane distance cannot get a certificate.
    assert not _shared_edge_separated(a,b,c,point(0,1,tol/2),tol)
    assert _shared_edge_separated(a,b,c,point(0,1,tol*2),tol)
    assert not _shared_edge_separated(a,b,c,point(0,-tol/2,0),tol)
    assert _shared_edge_separated(a,b,c,point(0,-tol*2,0),tol)


def test_attachment_plate_marks_actual_history_source():
    svg=(Path(__file__).parent/'figures'/'attachment-followup.svg').read_text()
    assert 'narrow-wide-base | restart | q=0.40' in svg
    assert 'narrow-wide-base-mirror | restart | q=0.40' in svg
    assert 'narrow-wide-base-seed43 | original | q=0.40' in svg
