import pytest
import numpy as np
from .study import make_mesh, inputs

def test_staged_target_area_and_refinement():
    for n, m, diagonal in [(48, 14, 'forward'), (96, 28, 'backward')]:
        mesh = make_mesh(dict(n=n, m=m, r0=.4, grading=1.5, diagonal=diagonal))
        lb, _ = inputs(mesh, .04)
        le, info = inputs(mesh, .08)
        assert info['area_excess'] == pytest.approx(.08, abs=1e-13)
        assert (le >= lb).all()
        single, si = inputs(mesh, .08, single=True)
        assert si['target_area'] == pytest.approx(info['target_area'], abs=1e-13)
        assert not np.allclose(le, single)


@pytest.mark.parametrize('retain',[False,True])
def test_real_solve_roundtrip_and_constraints(tmp_path,retain):
    from .study import simulate
    from folds.history import load
    run=dict(id='test',model='quadratic-patch-natural-v2',coefficient=.0001,mesh=dict(n=20,m=5,r0=.4,grading=1.2,diagonal='alternating'),seed=7,perturb_rms=.002,growth=dict(broad_q=.04,broad_p=3,edge_p=12),loads=[0,.04,.06])
    run['retain_history']=retain
    h=simulate(run,tmp_path/'run')
    a,m=load(tmp_path/'run')
    assert len(a['P'])==3
    assert all(f['solver']['force_converged'] for f in m['frames'])
    np.testing.assert_array_equal(a['P'][:,a['fixed']],np.broadcast_to(a['fixed_positions'],a['P'][:,a['fixed']].shape))
    assert m['frames'][1]['preflight']['eigenvalues'][0]<0
    assert m['frames'][1]['perturbation']['status']=='energy_descent'
    assert all(f['validity']['stability']=='not_assessed' for f in m['frames'])


def test_same_final_field_different_schedule():
    mesh=make_mesh(dict(n=24,m=8,r0=.4,grading=1.5,diagonal='alternating'))
    final,info=inputs(mesh,.10,broad_q=.06,edge_p=32)
    matched,other=inputs(mesh,.10,broad_q=.06,edge_p=32,simultaneous_final_q=.10)
    np.testing.assert_allclose(final,matched,atol=1e-14)
    staged,_=inputs(mesh,.04,broad_q=.06,edge_p=32)
    together,ti=inputs(mesh,.04,broad_q=.06,edge_p=32,simultaneous_final_q=.10)
    assert not np.allclose(staged,together)
    assert ti['area_excess']==pytest.approx(.04,abs=1e-13)


def test_archive_audit_recomputes_force_after_hash_reseal(tmp_path):
    import json
    from .study import simulate,write_json,sha
    from .report import build
    from .audit import check,combine
    root=tmp_path/'evidence'
    run=dict(id='test',model='quadratic-patch-natural-v2',coefficient=.0001,mesh=dict(n=12,m=4,r0=.4,grading=1.2,diagonal='alternating'),seed=7,perturb_rms=.002,growth=dict(broad_q=.04,broad_p=3,edge_p=12),loads=[0,.04])
    simulate(run,root/'runs/test')
    write_json(root/'spec.json',dict(schema='ruffle.study/1',runs=[run]))
    build(root);result=check(root);assert result['status']=='passed'
    write_json(root/'part.json',result);assert combine(root,[root/'part.json'])['status']=='passed'
    with pytest.raises(ValueError):combine(root,[])
    with pytest.raises(ValueError):combine(root,[root/'part.json',root/'part.json'])
    file=root/'runs/test/history.npz'
    with np.load(file,allow_pickle=False) as data:arrays={k:data[k] for k in data.files}
    arrays['gradient'][-1,run['mesh']['n'],2]+=.0001
    np.savez_compressed(file,**arrays)
    index=json.loads((root/'index.json').read_text());index['runs'][0]['sha256']['history.npz']=sha(file);write_json(root/'index.json',index)
    with pytest.raises(AssertionError):check(root)


@pytest.mark.parametrize('frame,expected',[(0,0),(5,5),(-1,5),(-6,0),(6,None),(-7,None)])
def test_instability_frame_selection_and_no_false_receipt(tmp_path,monkeypatch,frame,expected):
    import sys
    from pathlib import Path
    from . import instability
    archive=Path(__file__).resolve().parent/'data/v1/runs/resolved-v2'
    out=tmp_path/'witness'
    calls=[]
    def witness(sheet,P,lam):
        calls.append(P.copy())
        return np.zeros((len(sheet.mesh.free)*3,1)),dict(directions=[])
    monkeypatch.setattr(instability,'witness',witness)
    monkeypatch.setattr(sys,'argv',['instability',str(archive),'--frame',str(frame),'--out',str(out)])
    if expected is None:
        with pytest.raises(ValueError,match='frame index'):instability.main()
        assert not out.exists() and not calls
    else:
        import json
        from folds.history import load
        instability.main()
        a,_=load(archive)
        np.testing.assert_array_equal(calls[0],a['P'][expected])
        record=json.loads((out/'witness.json').read_text())
        assert record['frame']==expected and record['model']=='quadratic-patch-natural-v2'


def test_instability_rejects_legacy_before_build_or_output(tmp_path,monkeypatch):
    import sys
    from . import instability
    import folds.history
    monkeypatch.setattr(folds.history,'load',lambda path:({},dict(config=dict(model='legacy'))))
    monkeypatch.setattr(sys,'argv',['instability',str(tmp_path/'legacy'),'--out',str(tmp_path/'witness'),'--native-dir',str(tmp_path/'native')])
    with pytest.raises(ValueError,match='requires model'):instability.main()
    assert not (tmp_path/'witness').exists() and not (tmp_path/'native').exists()


def test_historical_sources_are_exact_and_path_bound(tmp_path,monkeypatch):
    import json
    from . import audit
    from .study import sha
    manifest=json.loads((audit.HISTORICAL/'manifest.json').read_text())
    for name,digests in manifest.items():
        for digest in digests:
            assert sha(audit.HISTORICAL/(digest+'.txt'))==digest
            assert audit.verify_source(tmp_path,name,digest)
            with pytest.raises(ValueError,match='without preserved snapshot'):
                audit.verify_source(tmp_path,'src/folds/ruffle_patch_v2.py',digest)
    root=tmp_path/'snapshots';root.mkdir()
    name=next(iter(manifest));digest=manifest[name][0]
    (root/'manifest.json').write_text(json.dumps(manifest))
    (root/(digest+'.txt')).write_text('tampered source')
    monkeypatch.setattr(audit,'HISTORICAL',root)
    with pytest.raises(ValueError,match='snapshot hash mismatch'):audit.verify_source(tmp_path,name,digest)
    with pytest.raises(ValueError,match='invalid source digest'):audit.verify_source(tmp_path,name,'../bad')


def test_original_manifest_live_sources_remain_hash_resolvable():
    import json
    from pathlib import Path
    from .audit import verify_source
    archive=Path(__file__).resolve().parent/'data/v1'
    manifest=json.loads((archive/'manifest.json').read_text())
    for filename,record in manifest['files'].items():
        if filename.startswith('experiments/ruffle/data/v1/'):continue
        verify_source(archive,filename,record['sha256'])
