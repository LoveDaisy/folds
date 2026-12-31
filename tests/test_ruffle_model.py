import numpy as np
import pytest
from folds.mesh import ring, Mesh
from folds.ruffle_patch_v2 import PatchSheet
from folds.stability import energy_curvature


from folds.ruffle_check_v1 import independent_energy


def test_independent_energy_and_all_force_components():
    mesh = ring(n=8, m=2)
    sheet = PatchSheet(mesh, .001)
    rng = np.random.default_rng(83)
    P = mesh.flat()+rng.normal(0, .015, (len(mesh.X), 3))
    lam = rng.uniform(1., 1.05, len(mesh.F))
    es, eb, g = sheet.evaluate(P, lam)
    np.testing.assert_allclose([es, eb], independent_energy(mesh, P, lam, .001), atol=1e-16, rtol=1e-11)
    fd = np.empty_like(P)
    for index in np.ndindex(P.shape):
        d = np.zeros_like(P); d[index] = 2e-6
        fd[index] = (independent_energy(mesh, P+d, lam, .001).sum()-independent_energy(mesh, P-d, lam, .001).sum())/4e-6
    np.testing.assert_allclose(g, fd, atol=2e-10, rtol=2e-6)


def test_flat_rigid_scale_and_material_rotation():
    mesh = ring(n=16, m=4)
    sheet = PatchSheet(mesh, .0001)
    P = mesh.flat(); P[:, 2] = .05*np.sin(3*mesh.material_angles)
    lam = np.ones(len(mesh.F))
    e = sheet.evaluate(P, lam)
    rot, _ = np.linalg.qr(np.random.default_rng(22).normal(size=(3, 3)))
    es, eb, g = sheet.evaluate(P @ rot+[3, 4, 5], lam)
    np.testing.assert_allclose([es, eb], e[:2], rtol=1e-11, atol=1e-14)
    np.testing.assert_allclose(g, e[2] @ rot, atol=1e-13)
    scaled = Mesh(mesh.X*2, mesh.F, mesh.fixed, mesh.fixed_positions*2)
    se = PatchSheet(scaled, .0001).evaluate(P*2, lam)
    np.testing.assert_allclose([se[0], se[1]], [4*e[0], e[1]], rtol=1e-11)
    np.testing.assert_allclose(sheet.evaluate(mesh.flat(), lam)[:2], [0, 0], atol=1e-16)
    a = .723; R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    rotated = Mesh(mesh.X @ R, mesh.F, mesh.fixed, mesh.fixed_positions)
    re = PatchSheet(rotated, .0001).evaluate(P, lam)
    np.testing.assert_allclose(re[:2], e[:2], atol=1e-16, rtol=1e-11)


def test_planar_hessian_by_independent_force_difference():
    mesh = ring(n=12, m=3)
    sheet = PatchSheet(mesh, .00003)
    P = mesh.flat(); P[mesh.free, :2] *= 1.01
    lam = np.full(len(mesh.F), 1.04)
    H = sheet.height_hessian(P, lam)
    v = np.random.default_rng(2).normal(size=len(mesh.free)); v /= np.linalg.norm(v)
    d = np.zeros_like(P); d[mesh.free, 2] = v
    fd = (sheet.evaluate(P+1e-6*d, lam)[2]-sheet.evaluate(P-1e-6*d, lam)[2])[mesh.free, 2]/2e-6
    np.testing.assert_allclose(H @ v, fd, atol=1e-9, rtol=2e-6)



def test_native_matches_reference(tmp_path):
    from folds.ruffle_native_v1 import build, NativePatchSheet as NativeSheet
    library, info = build(tmp_path)
    mesh = ring(n=14, m=3)
    reference = PatchSheet(mesh, .00003)
    native = NativeSheet(reference, library)
    rng = np.random.default_rng(8)
    for _ in range(4):
        P = mesh.flat()+rng.normal(0, .01, (len(mesh.X), 3))
        lam = rng.uniform(1, 1.1, len(mesh.F))
        a, b, g = reference.evaluate(P, lam)
        x, y, f = native.evaluate(P, lam)
        np.testing.assert_allclose([x, y], [a, b], rtol=1e-11, atol=1e-15)
        np.testing.assert_allclose(f, g, rtol=1e-11, atol=1e-14)
    with pytest.raises(ValueError): native.evaluate(P[:1], lam)
    with pytest.raises(ValueError): native.evaluate(P, -lam)


def test_known_geometry_direction_bias_decreases():
    # Independent grid and continuum cylinder integral; no fitted coefficient.
    from pathlib import Path
    import importlib.util
    # Load experiment helper without relying on pytest's import path ordering.
    path=Path(__file__).resolve().parents[1]/'experiments/ruffle/calibration.py'
    import sys
    sys.path.insert(0,str(path.parents[2]))
    from experiments.ruffle.calibration import square,cylinder
    errors=[]
    for n in (8,16):
        level=[]
        for diagonal in ('forward','backward','alternating'):
            mesh=square(n,diagonal);s=PatchSheet(mesh,1.)
            for angle in (0,30,45,90):
                eb=s.evaluate(cylinder(mesh,angle),np.ones(len(mesh.F)))[1]
                level.append(abs(eb/.125-1))
        errors.append(max(level))
    assert errors[0]<.005 and errors[1]<errors[0]/3


def test_vertex_coefficient_field_force():
    mesh=ring(n=10,m=3);rng=np.random.default_rng(28)
    kappa=np.linspace(.00001,.0001,len(mesh.X));sheet=PatchSheet(mesh,kappa)
    P=mesh.flat()+rng.normal(0,.01,(len(mesh.X),3));lam=np.full(len(mesh.F),1.03)
    d=rng.normal(size=P.shape);d/=np.linalg.norm(d)
    g=sheet.evaluate(P,lam)[2]
    fd=(sum(sheet.evaluate(P+1e-6*d,lam)[:2])-sum(sheet.evaluate(P-1e-6*d,lam)[:2]))/2e-6
    assert np.sum(g*d)==pytest.approx(fd,abs=2e-10)
    with pytest.raises(ValueError):PatchSheet(mesh,np.ones(len(mesh.X)-1))


def test_nonfinite_bending_is_rejected():
    mesh=ring(n=8,m=2);sheet=PatchSheet(mesh,1e308)
    P=mesh.flat()+np.random.default_rng(92).normal(0,.5,(len(mesh.X),3))
    with np.errstate(over='ignore',invalid='ignore'):
        with pytest.raises(ValueError,match='nonfinite'):sheet.evaluate(P,np.ones(len(mesh.F)))


def test_float32_inputs_are_evaluated_as_exact_float64_values(tmp_path):
    from folds.ruffle_native_v1 import build,NativePatchSheet
    mesh=ring(n=10,m=3);s=PatchSheet(mesh,.00003)
    rng=np.random.default_rng(51);P=(mesh.flat()+rng.normal(0,.01,(len(mesh.X),3))).astype(np.float32);lam=rng.uniform(1,1.05,len(mesh.F)).astype(np.float32)
    a,b,g=s.evaluate(P,lam);x,y,f=s.evaluate(P.astype(float),lam.astype(float))
    np.testing.assert_array_equal([a,b],[x,y]);np.testing.assert_array_equal(g,f)
    lib,_=build(tmp_path);u,v,w=NativePatchSheet(s,lib).evaluate(P,lam)
    np.testing.assert_allclose([u,v],[a,b],atol=1e-15,rtol=1e-11);np.testing.assert_allclose(w,g,atol=1e-13)
    with pytest.raises(ValueError):s.height_hessian(mesh.flat(),-np.ones(len(mesh.F)))


def test_independent_three_ring_fit_and_force():
    X=np.array([(0,0),(1,0),(0,1),(1,1),(2,0),(2,1),(2,2),(1,2)],float)
    F=np.array([(0,1,2),(1,3,2),(1,4,3),(4,5,3),(3,5,6),(3,6,7)])
    mesh=Mesh(X,F,np.array([],int),np.empty((0,3)))
    P=mesh.flat();P[:,2]=.1*X[:,0]**2+.2*X[:,1]**2
    lam=np.ones(len(F));sheet=PatchSheet(mesh,1.)
    assert sheet.stencil['max_rings']==3
    es,eb,g=sheet.evaluate(P,lam)
    assert eb==pytest.approx(.245350977,abs=5e-10)
    np.testing.assert_allclose(independent_energy(mesh,P,lam,1.),[es,eb],rtol=1e-12,atol=1e-14)
    fd=np.empty_like(P)
    for index in np.ndindex(P.shape):
        d=np.zeros_like(P);d[index]=1e-6
        fd[index]=(independent_energy(mesh,P+d,lam,1.).sum()-independent_energy(mesh,P-d,lam,1.).sum())/2e-6
    np.testing.assert_allclose(g,fd,rtol=2e-6,atol=2e-9)


def test_independent_refuses_unmodellable_components():
    X=np.array([(0,0),(1,0),(0,1)],float)
    for x in (X,np.r_[X,[[2,2]]]):
        mesh=Mesh(x,np.array([[0,1,2]]),np.array([],int),np.empty((0,3)))
        with pytest.raises(ValueError,match='rank-five|unreferenced'):
            independent_energy(mesh,mesh.flat(),np.ones(1),1.)
    mesh=ring(8,3);P=np.zeros_like(mesh.flat())
    with pytest.raises(ValueError,match='degenerate'):
        independent_energy(mesh,P,np.ones(len(mesh.F)),1.)


def test_native_fortran_material_layout(tmp_path):
    from folds.ruffle_native_v1 import build,NativePatchSheet
    original=ring(8,3)
    mesh=Mesh(np.asfortranarray(original.X),original.F,original.fixed,original.fixed_positions)
    assert mesh.X.flags.f_contiguous and not mesh.X.flags.c_contiguous
    reference=PatchSheet(mesh,.001);library,_=build(tmp_path)
    native=NativePatchSheet(reference,library)
    rng=np.random.default_rng(35)
    for P in (mesh.flat(),mesh.flat()+rng.normal(0,.01,(len(mesh.X),3))):
        lam=np.linspace(1,1.04,len(mesh.F))
        es,eb,g=reference.evaluate(P,lam);ns,nb,ng=native.evaluate(P,lam)
        np.testing.assert_allclose([ns,nb],[es,eb],atol=1e-15,rtol=1e-11)
        np.testing.assert_allclose(ng,g,atol=1e-13,rtol=1e-11)


def test_independent_refuses_rank_deficient_connected_2d_domain():
    X=np.array([(0,0),(1,0),(0,1),(1,1),(0,2),(1,2)],float)
    F=np.array([(0,1,2),(1,3,2),(2,3,4),(3,5,4)])
    mesh=Mesh(X,F,np.array([],int),np.empty((0,3)))
    with pytest.raises(ValueError,match='rank-five'):
        independent_energy(mesh,mesh.flat(),np.ones(len(F)),1.)
