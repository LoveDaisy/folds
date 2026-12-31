import copy
import json
from pathlib import Path
import numpy as np
import pytest
from folds.mesh import ring, ring_growth
from folds.energy import Sheet
from folds.history import load
from experiments.ring.analysis import rim_metrics, usable
from .study import growth, validate_spec, simulate, write_json, SCHEMA
from .report import build
from .audit import verify_run, check


def run_spec():
    return dict(id='tiny',group='area',p=8,control='area_excess',loads=[0,.02,.06],
                beta=.0001,seed=7,perturb_free_rms=.01,
                mesh=dict(n=16,m=3,r0=.4,diagonal='alternating'))


def test_original_p3_is_exact_input():
    mesh=ring()
    lam,record=growth(mesh,3,'g',.18)
    np.testing.assert_array_equal(lam,ring_growth(mesh,.18))
    sheet=Sheet(mesh,.0002)
    assert record['target_area']==float(np.dot(sheet.A,lam**2))


def test_area_control_and_rotation_invariance():
    mesh=ring(n=48,m=12)
    for p in (1,3,8,16):
        lam,record=growth(mesh,p,'area_excess',.12)
        assert abs(np.dot(Sheet(mesh,0).A,lam**2)/Sheet(mesh,0).A.sum()-1-.12)<1e-13
        # alternating diagonals repeat after two angular cells, not after one
        np.testing.assert_allclose(lam.reshape(12,48,2)[:,2:],lam.reshape(12,48,2)[:,:-2],rtol=1e-14)
        assert abs(record['area_excess']-.12)<1e-13
    _,a=growth(mesh,3,'area_excess',.12)
    _,b=growth(mesh,16,'area_excess',.12)
    assert b['g']>a['g'] and b['outer_quarter_added_area_fraction']>a['outer_quarter_added_area_fraction']
    _,a=growth(mesh,3,'g',.2);_,b=growth(mesh,16,'g',.2)
    assert a['area_excess']>b['area_excess']


@pytest.mark.parametrize('field,value',[('p',0),('p',float('nan')),('control','mode'),('loads',[0,.02,.01]),('loads',[0,float('inf')]),('id','../escape'),('beta',0)])
def test_bad_spec(field,value):
    r=run_spec();r[field]=value
    with pytest.raises((ValueError,KeyError)):
        validate_spec(dict(schema=SCHEMA,runs=[r]))


def test_low_amplitude_and_unknown_are_not_morphology():
    z=1e-5*np.sin(9*np.arange(72)*2*np.pi/72)
    assert rim_metrics(z)['visible_k'] is None
    frame=dict(solver=dict(force_converged=True),validity=dict(finite=True,fixed_position_error=0),geometry=dict(status='unknown'))
    assert not usable(frame)
    frame['geometry']['status']='certified_no_intersection'
    assert usable(frame)
    frame['solver']['force_converged']=False
    assert not usable(frame)


@pytest.fixture(scope='module')
def archive(tmp_path_factory):
    root=tmp_path_factory.mktemp('edge')
    r=run_spec()
    write_json(root/'spec.json',dict(schema=SCHEMA,runs=[r]))
    simulate(r,root/'runs'/'tiny')
    build(root)
    return root,r


def test_real_run_build_audit(archive):
    root,r=archive
    report=check(root)
    assert report['numerical_audit']=='passed'
    a,m=load(root/'runs'/'tiny')
    assert len(m['frames'])==3
    assert np.max(np.abs(a['P'][0]-np.c_[a['X'],np.zeros(len(a['X']))]))==0
    assert all(f['validity']['stability']=='not_assessed' for f in m['frames'])
    with pytest.raises(FileExistsError):simulate(r,root/'runs'/'tiny')


def test_corrupt_growth_rejected(archive,tmp_path):
    root,r=archive
    import shutil
    dest=tmp_path/'copy';shutil.copytree(root/'runs'/'tiny',dest)
    a,m=load(dest);a['face_lambda'][-1,0]*=1.01
    np.savez_compressed(dest/'history.npz',**a)
    with pytest.raises(AssertionError):verify_run(r,dest)


def test_corrupt_geometry_and_export_rejected(archive,tmp_path):
    root,r=archive
    import shutil
    dest=tmp_path/'copy';shutil.copytree(root,dest)
    index=json.loads((dest/'index.json').read_text())
    index['runs'][0]['frames'][1]['usable_equilibrium']=False
    write_json(dest/'index.json',index)
    with pytest.raises(AssertionError,match='browser index'):check(dest)


def test_omitted_low_modes_rejected(archive,tmp_path):
    root,r=archive
    import shutil
    dest=tmp_path/'copy';shutil.copytree(root/'runs'/'tiny',dest)
    with np.load(dest/'preflight.npz',allow_pickle=False) as z: a={k:z[k] for k in z.files}
    meta=json.loads((dest/'history.json').read_text())
    # Preserve internal JSON/NPZ agreement but replace the supplied minimum.
    prefix=meta['frames'][0]['preflight']['prefix']
    a[prefix+'values']=a[prefix+'values']+.01
    meta['frames'][0]['preflight']['eigenvalues']=a[prefix+'values'].tolist()
    np.savez_compressed(dest/'preflight.npz',**a);write_json(dest/'history.json',meta)
    with pytest.raises(AssertionError):verify_run(r,dest)


def test_actual_plate_labels_and_hashes(archive,tmp_path):
    pytest.importorskip('matplotlib')
    import shutil
    from .figures import plot
    root,r=archive
    dest=tmp_path/'plates';shutil.copytree(root,dest)
    # Explicitly choose an early actual frame; the plot must not label the endpoint.
    spec=json.loads((dest/'spec.json').read_text())
    spec.update(plates=[dict(run='tiny',frame=1)],rim_plate=[dict(run='tiny',frame=1)],radial_plate=dict(run='tiny',frame=1))
    write_json(dest/'spec.json',spec);build(dest);plot(dest)
    provenance=json.loads((dest/'figures/provenance.json').read_text())
    assert provenance['selections'][0]['frame']==1
    assert provenance['selections'][0]['area_excess']==pytest.approx(.02)
    assert check(dest)['figure_provenance_audit']=='passed'
    provenance['selections'][0]['frame']=2
    write_json(dest/'figures/provenance.json',provenance)
    with pytest.raises(AssertionError):check(dest)
