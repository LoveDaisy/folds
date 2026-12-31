"""Interleaved disk replacement must never acquire a display seal or new provenance."""
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import numpy as np
import pytest
from .audit import check,replay
from .study import default_run,simulate,write
from .report import export,verify_display,surfaces,input_fields
from .seal import seal


@pytest.fixture(scope='module')
def archive(tmp_path_factory):
    root=tmp_path_factory.mktemp('snapshot')
    run=default_run('case');run['mesh'].update(n=8,m=4);run['loads']=[0.]
    simulate(run,root/'case',root/'native');replay(root/'case',root/'proof')
    return root/'case'


def viewer(root):
    result=subprocess.run(['node',str(Path(__file__).with_name('test-viewer.mjs')),str(root)],
                          check=True,capture_output=True,text=True)
    return json.loads(result.stdout)


@pytest.mark.parametrize('replacement',['display','history','replay','source','new_run'])
def test_first_seal_rejects_replacement_after_real_verification(archive,tmp_path,monkeypatch,replacement):
    module=importlib.import_module(seal.__module__)
    shutil.copytree(archive,tmp_path/'case');export(tmp_path)
    original=module.verify_display;called=[]
    # Use a local inventory source for the non-evidence source race. Never edit
    # the repository's real sources while concurrent tests/replays are running.
    if replacement=='source':
        source_dir=tmp_path/'inventory-sources';source_dir.mkdir();(source_dir/'note.md').write_text('original')
        monkeypatch.setattr(module,'HERE',source_dir)
    def replace(root):
        verified=original(root);called.append(True)
        if replacement=='display':
            payload=json.loads((root/'display.json').read_text());f=payload['runs'][0]['frames'][0]
            assert f['candidate'];f['P'][-1][2]=3.;f['force']=8.;write(root/'display.json',payload)
        elif replacement=='source':(source_dir/'note.md').write_text('replaced')
        elif replacement=='new_run':shutil.copytree(archive,root/'another')
        else:
            name='history.json' if replacement=='history' else 'replay.json'
            # Even a semantically equivalent, unverified byte version must fail.
            with (root/'case'/name).open('a') as f:f.write(' ')
        return verified
    monkeypatch.setattr(module,'verify_display',replace)
    with pytest.raises(ValueError,match='changed during sealing'):seal(tmp_path,create=True)
    assert called==[True] and not (tmp_path/'manifest.json').exists()
    if replacement=='display':
        with pytest.raises(ValueError,match='display mismatch'):original(tmp_path)
        rendered=viewer(tmp_path)
        assert rendered['fills']==0 and '不展示' in rendered['status']


def test_seal_returns_checked_display_and_viewer_draws_only_valid_bytes(archive,tmp_path):
    shutil.copytree(archive,tmp_path/'case');payload=export(tmp_path)
    sealed=seal(tmp_path,create=True);assert sealed['files']>0
    seal(tmp_path)
    rendered=viewer(tmp_path)
    assert rendered['fills']==len(payload['runs'][0]['F'])==64
    assert '已核对' in rendered['status']
    payload['runs'][0]['frames'][0]['P'][-1][2]=3.
    payload['runs'][0]['frames'][0]['force']=8.
    write(tmp_path/'display.json',payload)
    rendered=viewer(tmp_path)
    assert rendered['fills']==0 and '不展示' in rendered['status']


@pytest.mark.parametrize('entry',['export','surfaces','input_fields','verify_display'])
@pytest.mark.parametrize('replacement',['history.json','replay.json'])
def test_report_rejects_evidence_replaced_after_check(archive,tmp_path,monkeypatch,entry,replacement):
    module=importlib.import_module(export.__module__)
    shutil.copytree(archive,tmp_path/'narrow');shutil.copytree(archive,tmp_path/'spread')
    export(tmp_path);(tmp_path/'display.json').rename(tmp_path/'original.json')
    if entry=='verify_display':shutil.copyfile(tmp_path/'original.json',tmp_path/'display.json')
    original=module.check;called=[]
    def replace(path,**kwargs):
        result=original(path,**kwargs);called.append(Path(path).name)
        with (Path(path)/replacement).open('a') as f:f.write(' ')
        return result
    monkeypatch.setattr(module,'check',replace)
    with pytest.raises(ValueError,match='changed during read'):
        if entry=='export':export(tmp_path)
        elif entry=='surfaces':surfaces([(tmp_path/'narrow',0,'case')],tmp_path/'plot.png')
        elif entry=='input_fields':input_fields(tmp_path)
        else:verify_display(tmp_path)
    assert called and not (tmp_path/'plot.png').exists() and not (tmp_path/'figures'/'inputs.png').exists()
    if entry=='export':assert not (tmp_path/'display.json').exists()


def test_report_provenance_is_the_checked_snapshot(archive,tmp_path):
    for name in ['narrow','spread']:shutil.copytree(archive,tmp_path/name)
    evidence=check(tmp_path/'narrow')[0]['evidence'];payload=export(tmp_path)
    surfaces([(tmp_path/'narrow',0,'case')],tmp_path/'plot.png');input_fields(tmp_path)
    caption=json.loads((tmp_path/'plot.json').read_text())['selections'][0]
    inputs=json.loads((tmp_path/'figures'/'inputs.json').read_text())
    for record in [payload['runs'][0],caption]:
        assert record['files']==evidence['files'] and record['replay_sha256']==evidence['replay_sha256']
    assert inputs['files']['narrow']==evidence['files'] and inputs['replay_sha256']['narrow']==evidence['replay_sha256']


def test_check_rejects_replay_replaced_after_captured_bytes(archive,tmp_path,monkeypatch):
    module=importlib.import_module(check.__module__)
    shutil.copytree(archive,tmp_path/'case');original=module.transcript;called=[]
    def replace(*args,**kwargs):
        result=original(*args,**kwargs);called.append(True)
        with (tmp_path/'case'/'replay.json').open('a') as f:f.write(' ')
        return result
    monkeypatch.setattr(module,'transcript',replace)
    with pytest.raises(ValueError,match='replay credential changed during read'):check(tmp_path/'case')
    assert called==[True]


def test_topology_is_owned_and_read_only(tmp_path):
    from .guard import Guard
    faces=np.array([[0,1,2],[1,0,3]],dtype=np.int64)
    p=np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.],[0.,.5,0.]])
    guard=Guard(faces,4,tmp_path/'native');before=guard.certify(p,p)
    assert before['status']=='unknown' and before['reason']==2
    faces[1]=[0,1,3]
    assert guard.certify(p,p)==before and not np.shares_memory(guard.F,faces)
    with pytest.raises(ValueError):guard.F[1]=[0,1,3]
    assert guard.certify(p,p)==before
