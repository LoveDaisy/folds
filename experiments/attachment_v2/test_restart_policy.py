"""Study policy counterexamples use byte-preserving copies of real archives."""
import json
from pathlib import Path
import shutil

import pytest

from .run import write
from .verify import verify

ROOT = Path(__file__).parent
FAILED = 'F05-G10-alt-legacy'


def copy_study(root, directory, names):
    source = ROOT/directory
    plan = json.loads((source/'study.json').read_text())
    plan['runs'] = [s for s in plan['runs'] if s['name'] in names]
    assert {s['name'] for s in plan['runs']} == set(names)
    for spec in plan['runs']:
        shutil.copytree(source/spec['name'], root/spec['name'])
    write(root/'study.json', plan)
    return plan


@pytest.mark.parametrize('geometry', [False, True])
def test_disabled_policy_rejects_real_restart_with_only_plan_field_changed(tmp_path, geometry):
    plan = copy_study(tmp_path, 'metric-data', [FAILED, FAILED+'-restart'])
    original = verify(tmp_path, geometry=geometry)
    assert original['frames'] == 3 and original['failed_frames'] == 2
    plan['bounded_restart'] = False
    write(tmp_path/'study.json', plan)
    with pytest.raises(ValueError, match='bounded_restart.*disabled'):
        verify(tmp_path, geometry=geometry)


@pytest.mark.parametrize('geometry', [False, True])
@pytest.mark.parametrize('value', ['missing', None, 0, 1, 0.0, 1.0, 'false', 'true', [], {}])
def test_policy_requires_present_json_boolean(tmp_path, geometry, value):
    plan = copy_study(tmp_path, 'data', ['F05-G10-alt'])
    if value == 'missing':
        del plan['bounded_restart']
    else:
        plan['bounded_restart'] = value
    write(tmp_path/'study.json', plan)
    with pytest.raises(ValueError, match='bounded_restart.*boolean'):
        verify(tmp_path, geometry=geometry)


@pytest.mark.parametrize('geometry', [False, True])
@pytest.mark.parametrize('directory,names,policy,frames,failed', [
    ('metric-data', [FAILED, FAILED+'-restart'], True, 3, 2),
    ('metric-data', [FAILED], False, 2, 1),
    # Enabled policy allows a failed original before a restart has been appended.
    ('metric-data', [FAILED], True, 2, 1),
    ('metric-data', ['F05-G05-alt'], False, 6, 0),
    ('metric-data', ['F05-G05-alt'], True, 6, 0),
    ('data', ['F05-G10-alt'], False, 2, 1),
    ('cross-data', ['F05-G10-alt-cross-old-alt', 'F05-G10-alt-cross-new-alt'], False, 2, 0),
])
def test_valid_policy_and_provenance_combinations(tmp_path, geometry, directory, names, policy, frames, failed):
    plan = copy_study(tmp_path, directory, names)
    plan['bounded_restart'] = policy
    write(tmp_path/'study.json', plan)
    report = verify(tmp_path, geometry=geometry)
    assert report['frames'] == frames and report['failed_frames'] == failed
    assert report['geometry_recomputed'] == geometry
