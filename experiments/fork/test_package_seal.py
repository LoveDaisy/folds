"""Exact historical permission and complete current-package tamper checks."""
import json
import shutil
from pathlib import Path
import pytest
from . import package_seal as package
from . import seal


@pytest.fixture
def copy_package(tmp_path, monkeypatch):
    root = tmp_path/'experiments/fork'
    shutil.copytree(package.HERE, root, ignore=shutil.ignore_patterns('__pycache__'))
    old = json.loads((root/'manifest.json').read_text())
    for name in old['dependencies']:
        target = tmp_path/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(package.REPO/name, target)
    monkeypatch.setattr(package, 'HERE', root)
    monkeypatch.setattr(package, 'REPO', tmp_path)
    return root


@pytest.mark.parametrize('action', ['add', 'delete', 'change'])
@pytest.mark.parametrize('target', ['production.py', 'test_package_seal.py',
                                  'data/v1/verification.json', 'data/small-v2/spec.json',
                                  'manifest.json', 'historical-sources'])
def test_tampering_rejected(copy_package, action, target):
    root = copy_package
    package.write()
    seal.seal()  # original public read-only entry uses the same complete gate
    path = root/target
    if path.is_dir():
        path = next(path.iterdir())
    if action == 'add':
        path = path.parent/(path.name+'.extra')
        path.write_bytes(b'added')
    elif action == 'delete':
        path.unlink()
    else:
        path.write_bytes(path.read_bytes()+b'changed')
    with pytest.raises((ValueError, FileNotFoundError)):
        seal.seal()


def test_physical_dependency_and_historical_permission(copy_package):
    root = copy_package
    package.write()
    old = json.loads((root/'manifest.json').read_text())
    dependency = package.REPO/next(iter(old['dependencies']))
    dependency.write_bytes(dependency.read_bytes()+b'changed')
    with pytest.raises(ValueError, match='dependency'):
        package.write()  # regeneration cannot bless changed physical bytes


def test_rebinding_cannot_bless_changed_old_archive(copy_package):
    path = copy_package/'data/v1/spec.json'
    path.write_bytes(path.read_bytes()+b'changed')
    with pytest.raises(ValueError, match='historical bytes'):
        package.write()


def test_strict_numeric_write_still_rejects_stale_sources():
    before = (package.HERE/'manifest.json').read_bytes()
    with pytest.raises(ValueError, match='stale verification code'):
        seal.seal(write=True)
    assert (package.HERE/'manifest.json').read_bytes() == before
