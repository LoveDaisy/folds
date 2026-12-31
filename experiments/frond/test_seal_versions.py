"""Historical permission is limited to one exact seal, with both source eras bound."""
import json
from pathlib import Path
import shutil
import pytest
from .test_frond import archive, converged_archive
from .study import write
from . import seal

HERE=Path(__file__).parent


@pytest.fixture
def isolated_sources(tmp_path,monkeypatch):
    repo=tmp_path/'repo';here=repo/'experiments/frond';here.mkdir(parents=True)
    for p in seal.source_files():
        out=here/p.relative_to(HERE.resolve());out.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,out)
    monkeypatch.setattr(seal,'REPO',repo)
    monkeypatch.setattr(seal,'HERE',here)
    monkeypatch.setattr(seal,'HISTORICAL',here/'historical-sources')
    monkeypatch.setattr(seal,'BINDING',here/'source-binding.json')
    return here


@pytest.mark.parametrize('kind',['current','snapshot','catalogue'])
def test_current_and_historical_source_damage_rejected(isolated_sources,kind):
    seal.verify_sources()
    if kind=='current':p=isolated_sources/'compare.py'
    elif kind=='snapshot':p=next((isolated_sources/'historical-sources').glob('*.txt'))
    else:p=isolated_sources/'historical-sources/manifest.json'
    p.write_bytes(p.read_bytes()+b'\n')
    with pytest.raises(ValueError,match='source binding changed'):seal.verify_sources()


def test_snapshot_hash_checked_even_if_current_binding_rebuilt(isolated_sources):
    p=next((isolated_sources/'historical-sources').glob('*.txt'));p.write_bytes(p.read_bytes()+b'\n')
    current=seal.source_map();current.pop(seal.BINDING.relative_to(seal.REPO).as_posix())
    write(seal.BINDING,dict(schema='frond.source-binding/1',sources=current))
    with pytest.raises(ValueError,match='snapshot changed'):seal.verify_sources()


def test_original_seal_exact_and_not_a_license_for_new_outputs(tmp_path):
    root=tmp_path/'v1';shutil.copytree(HERE/'data/v1',root)
    assert seal.verify(root)['schema']=='frond.seal/1'
    p=root/'main/history.json';raw=p.read_bytes();p.write_bytes(raw+b'\n')
    with pytest.raises(ValueError,match='manifest changed'):seal.verify(root)
    # Updating old file hashes does not allow resealing new output with old sources.
    m=json.loads((root/'manifest.json').read_text());m['files']=seal.file_map(root);write(root/'manifest.json',m)
    with pytest.raises(ValueError,match='unrecognized historical manifest'):seal.verify(root)


def test_new_seal_binds_current_code_and_rejects_legacy_sources(archive,tmp_path):
    from .report import export
    root=archive.parent;export(root);m=seal.manifest(root)
    assert m['schema']=='frond.seal/2'
    assert 'experiments/frond/pairing.py' in m['sources']
    assert 'experiments/frond/source-binding.json' in m['sources']
    write(root/'manifest.json',m);assert seal.verify(root)==m
    old=json.loads((HERE/'data/v1/manifest.json').read_text())
    m['sources']=old['sources'];write(root/'manifest.json',m)
    with pytest.raises(ValueError,match='manifest changed'):seal.verify(root)
    m['schema']='frond.seal/1';write(root/'manifest.json',m)
    with pytest.raises(ValueError,match='unrecognized historical manifest'):seal.verify(root)
