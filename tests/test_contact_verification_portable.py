"""Narrow archive portability boundaries; shared physics is never patched."""

from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pytest

from experiments.contact.audit import Recheck, audit, check_chain
from experiments.contact.strip import Strip
from experiments.contact.run import solve, sources, write_json
from folds.contact import GuardOptions, PathGuard


def small_record():
    s = Strip(segments=4)
    g = PathGuard(s.F, len(s.X))
    a, m = solve(s, g, None, [0, 1], maxiter=1)
    return s, g, a, m


def test_tiny_current_host_strict_trial_replay(tmp_path):
    # Only the on trial phase is needed: the missing guard_only witness stops
    # after real strict replay. No archived/native platform exception here.
    s, g, a, m = small_record()
    write_json(tmp_path / 'config.json', dict(
        strip=asdict(s), guard=asdict(g.options), activation=.02, stiffness=10,
        loads=[0, 1], tolerance=2e-7, source_sha256=sources(),
    ))
    # on has no active contact at this curvature, so this transcript is shared.
    m.update(protected=True, response=True, seconds=0.0)
    (tmp_path / 'on').mkdir()
    np.savez(tmp_path / 'on/history.npz', X=s.X, F=s.F, **a)
    write_json(tmp_path / 'on/history.json', m)
    # No final report is possible until every arm and edge is audited.
    with pytest.raises(FileNotFoundError, match='guard_only'):
        audit(tmp_path, write=True)
    assert not (tmp_path / 'audit.json').exists()


@pytest.mark.parametrize('change', ['from_state', 'accepted', 'angle'])
def test_raw_chain_rejects_before_rebuilding(change):
    _, _, a, m = small_record()
    if change == 'from_state':
        m['trials'][0]['from_state'] += 1
    elif change == 'accepted':
        m['trials'][0]['accepted'] = False
    else:
        a['angles'][1, 0] += 1e-15
    with pytest.raises(AssertionError):
        check_chain(a, m)


def test_only_derived_coordinates_have_portability_envelope():
    s = Strip(segments=4)
    p = s.positions(np.array([.1, .2, .3]))
    q = p.copy()
    q[4, 0] = np.nextafter(q[4, 0], np.inf)
    with pytest.raises(AssertionError):
        Recheck().positions(p, q, s)
    Recheck(True).positions(p, q, s)
    q[4, 0] += 1e-10
    with pytest.raises(AssertionError):
        Recheck(True).positions(p, q, s)
    with pytest.raises(AssertionError):
        Recheck(True).derived({'active_pairs': 0}, {'active_pairs': 1})


@pytest.mark.parametrize('field', ['status', 'reason', 'gap', 'partition'])
def test_path_boundary_and_failure_identity(field):
    s = Strip(segments=4)
    g = PathGuard(s.F, len(s.X))
    p = s.positions(np.zeros(3))
    saved = g.certify(p, p)
    changed = deepcopy(saved)
    r = Recheck(True)
    if field == 'partition':
        changed['nodes'] += 1
        r.certificate(saved, changed, g, 'trial[0]')
        assert not r.unavailable == []
        assert r.unavailable[0]['archived'] == saved
        assert r.unavailable[0]['recomputed'] == changed
        with pytest.raises(AssertionError, match='path transcript mismatch'):
            Recheck().certificate(saved, changed, g, 'trial[0]')
        return
    if field in {'status', 'reason'}:
        changed[field] = 'wrong'
    else:
        # Even a below-threshold difference much smaller than atol must fail.
        saved['leaves'][0]['gap_lower_bound'] = g.options.gap_threshold + 1e-16
        changed['leaves'][0]['gap_lower_bound'] = g.options.gap_threshold
    with pytest.raises(AssertionError, match='path'):
        r.certificate(saved, changed, g, 'trial[0]')


def test_archive_mode_cannot_write_or_bypass_optimized_guard(tmp_path):
    with pytest.raises(ValueError, match='read-only'):
        audit(tmp_path, write=True, mode='archive')
    assert not list(tmp_path.iterdir())


def real_partition_pair():
    root = Path(__file__).resolve().parents[1] / 'experiments/contact'
    saved = json.loads((root / 'data/v2/guard_only/history.json').read_text())['trials'][553]['path']
    receipt = json.loads((root / 'verification/archive-platform.json').read_text())
    actual = receipt['original_archive']['independent_recheck']['unavailable'][0]['recomputed']
    c = json.loads((root / 'data/v2/config.json').read_text())
    s = Strip(**c['strip'])
    return saved, actual, PathGuard(s.F, len(s.X), GuardOptions(**c['guard']))


def test_real_different_partition_compares_common_gap():
    saved, actual, g = real_partition_pair()
    r = Recheck(True)
    r.certificate(saved, actual, g, 'guard_only.trial[553]')
    assert r.numeric_max_errors['gap_lower_bound'] > 0
    assert len(r.unavailable) == 1
    assert r.unavailable[0]['unmatched_archived_intervals'] == [saved['leaves'][-1]['t']]
    assert r.unavailable[0]['unmatched_recomputed_intervals'] == []
    actual['leaves'][0]['gap_lower_bound'] = 1.0
    with pytest.raises(AssertionError, match='gap_lower_bound'):
        Recheck(True).certificate(saved, actual, g, 'guard_only.trial[553]')


@pytest.mark.parametrize('change', ['prefix', 'minimum', 'scope'])
def test_different_partition_retains_other_checks(change):
    saved, actual, g = real_partition_pair()
    if change == 'prefix':
        actual['leaves'][1]['t'][0] += .01
    elif change == 'minimum':
        actual['minimum_gap_lower_bound'] = 1.0
    else:
        actual['scope'] = 'wrong'
    with pytest.raises(AssertionError):
        Recheck(True).certificate(saved, actual, g, 'guard_only.trial[553]')


def test_report_creation_preserves_path_claimed_after_precheck(tmp_path):
    from experiments.contact.audit import write_report
    p = tmp_path / 'report.json'
    assert not p.exists()
    p.write_text('other execution evidence')
    with pytest.raises(FileExistsError):
        write_report(p, {'result': 'new'})
    assert p.read_text() == 'other execution evidence'
