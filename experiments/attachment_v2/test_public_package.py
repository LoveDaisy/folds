"""Only fixed process records may be absent; original numerical gates persist."""
import pytest
from . import seal


@pytest.mark.parametrize('name', sorted(seal.PUBLIC_OMITTED))
def test_process_record_identity_and_absence(name):
    digest = seal.PUBLIC_OMITTED[name]
    assert seal.public_omission(name, digest, {})
    with pytest.raises(ValueError, match='omission identity'):
        seal.public_omission(name, '0'*64, {})
    with pytest.raises(ValueError, match='reintroduced'):
        seal.public_omission(name, digest, {name:digest})


@pytest.mark.parametrize('name', [
    'experiments/attachment_v2/data/new-record.json',
    'experiments/attachment_v2/metric-data/F05-G05-alt/history.npz',
    'experiments/attachment_v2/metric-data/study.json',
    'experiments/attachment_v2/diagnostics/metric-report.json',
    'src/folds/energy.py',
])
def test_no_directory_or_scientific_omission(name):
    assert not seal.public_omission(name, '0'*64, {})


def test_original_results_document_is_preserved_exactly():
    import json
    original = json.loads((seal.ROOT/'manifest.json').read_text())['sha256']
    for name, snapshot in seal.PUBLIC_DOCUMENT_SNAPSHOTS.items():
        assert seal.digest(seal.REPO/snapshot) == original[name]
        before = (seal.REPO/snapshot).read_text()
        after = (seal.REPO/name).read_text()
        assert after == before.replace('(data/attempts.json)',
                                        '(../../docs/PUBLIC_SNAPSHOT.md#封存合同与隐私)')
