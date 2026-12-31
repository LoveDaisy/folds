"""The independent byte inventory must reject additions, edits and path leaks."""
import hashlib
import importlib.util
import json
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location('snapshot_check', Path(__file__).resolve().parents[1]/'tools/check_snapshot.py')
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


@pytest.fixture
def public_tree(tmp_path, monkeypatch):
    manifest = tmp_path/'docs/public-snapshot.json'
    manifest.parent.mkdir()
    data = b'public research fixture\n'
    (tmp_path/'fixture.txt').write_bytes(data)
    manifest.write_text(json.dumps(dict(schema='folds.public-snapshot/1', files={
        'fixture.txt':dict(bytes=len(data),sha256=hashlib.sha256(data).hexdigest())})))
    monkeypatch.setattr(check, 'ROOT', tmp_path)
    monkeypatch.setattr(check, 'MANIFEST', manifest)
    return tmp_path, manifest


def test_independent_of_git_and_environment(public_tree):
    check.check()


@pytest.mark.parametrize('action', ['add', 'edit', 'remove', 'symlink'])
def test_inventory_tamper_rejected(public_tree, action):
    root, _ = public_tree
    path = root/'fixture.txt'
    if action == 'add':
        (root/'unexpected.txt').write_text('unlisted')
    elif action == 'edit':
        path.write_text('changed')
    elif action == 'remove':
        path.unlink()
    else:
        (root/'unexpected-link').symlink_to(path)
    with pytest.raises(ValueError, match='inventory|bytes|symlink'):
        check.check()


def test_manifest_cannot_carry_machine_path(public_tree):
    _, manifest = public_tree
    record = json.loads(manifest.read_text())
    record['note'] = '/'+'Users'+'/private/record'
    manifest.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='private machine path'):
        check.check()
