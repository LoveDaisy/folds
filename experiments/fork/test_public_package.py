"""Public metadata omissions are finite; they never authorize numerical edits."""
import pytest
from . import package_seal as package


@pytest.mark.parametrize('name', sorted(package.PUBLIC_OMITTED))
def test_omission_requires_original_digest_and_absence(tmp_path, monkeypatch, name):
    monkeypatch.setattr(package, 'REPO', tmp_path)
    digest, absent = package.PUBLIC_OMITTED[name]
    assert package.public_omission(name, digest)
    with pytest.raises(ValueError, match='omission identity'):
        package.public_omission(name, '0'*64)
    path = tmp_path/absent
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('reintroduced record')
    with pytest.raises(ValueError, match='reintroduced'):
        package.public_omission(name, digest)


@pytest.mark.parametrize('name', [
    'experiments/fork/data/v1/spec.json',
    'experiments/fork/data/v1/runs/edge/history.npz',
    'experiments/fork/data/v1/verification.json',
    'src/folds/ruffle_patch_v2.py',
    'experiments/fork/evidence/not-registered.log',
])
def test_no_directory_or_scientific_omission(name):
    assert not package.public_omission(name, '0'*64)
