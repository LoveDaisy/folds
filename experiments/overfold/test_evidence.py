"""Bad motion evidence cannot flow through the reader or display entry point."""
import json
from pathlib import Path
import shutil
import numpy as np
import pytest
from .study import default_run,simulate,write,sha
from .audit import check,replay


@pytest.fixture(scope='module')
def archive(tmp_path_factory):
    root=tmp_path_factory.mktemp('overfold')
    run=default_run('small');run['mesh'].update(n=8,m=4);run['loads']=[0.]
    simulate(run,root/'case',root/'native')
    replay(root/'case',root/'proof')
    return root/'case'


def test_full_replay_and_no_stale_receipt(archive,tmp_path):
    assert check(archive)[0]['frames'][0]['candidate']
    p=tmp_path/'copy';shutil.copytree(archive,p);(p/'replay.json').unlink()
    with pytest.raises((ValueError,FileNotFoundError)):check(p)


def test_missing_trial_even_when_file_binding_is_updated(archive,tmp_path):
    p=tmp_path/'copy';shutil.copytree(archive,p)
    rows=(p/'trials.jsonl').read_text().splitlines();del rows[2]
    (p/'trials.jsonl').write_text('\n'.join(rows)+'\n')
    b=json.loads((p/'binding.json').read_text());b['trials']=sha(p/'trials.jsonl');write(p/'binding.json',b)
    with pytest.raises(ValueError,match='missing trial index'):check(p,require_replay=False)


def test_bad_path_and_stale_anchor_are_rejected(archive,tmp_path):
    for mutation in ['leaf','anchor','force','version','source']:
        p=tmp_path/mutation;shutil.copytree(archive,p)
        rows=[json.loads(x) for x in (p/'trials.jsonl').read_text().splitlines()]
        if mutation=='leaf':rows[2]['path']['leaves'][0]['t']=[.1,1.]
        elif mutation=='anchor':rows[2]['anchor']=99
        elif mutation=='force':
            m=json.loads((p/'history.json').read_text());m['frames'][0]['solver']['free_gradient_inf']=3.;write(p/'history.json',m)
        else:
            c=json.loads((p/'config.json').read_text());c.pop('path_version' if mutation=='version' else 'sources');write(p/'config.json',c)
        (p/'trials.jsonl').write_text(''.join(json.dumps(x,sort_keys=True,separators=(',',':'))+'\n' for x in rows))
        b=json.loads((p/'binding.json').read_text())
        for k,file in [('config','config.json'),('history','history.json'),('trials','trials.jsonl')]:b[k]=sha(p/file)
        write(p/'binding.json',b)
        with pytest.raises((ValueError,KeyError)):check(p,require_replay=False)


def test_guard_rejection_prevents_objective_and_acceptance(tmp_path):
    from .guard import Guard
    from .solver import Motion,Transcript
    from .test_guard import triangles
    from folds.contact import GuardOptions
    class NeverEnergy:
        def evaluate(self,*args):raise AssertionError('unsafe objective reached')
    guard=Guard(np.array([[0,1,2],[3,4,5]]),6,tmp_path,GuardOptions(clearance=.002,max_depth=8))
    log=Transcript(tmp_path/'motion.jsonl');motion=Motion(guard,NeverEnergy(),log)
    p=triangles(.1);motion.accept(p,'test')
    with pytest.raises(ValueError,match='path rejected'):motion.trial(triangles(-.1),np.ones(2),'test')
    assert np.array_equal(motion.anchor,p) and motion.anchor_id==0 and motion.rejections==1
    log.close()


def test_python_optimization_cannot_disable_audit(archive,tmp_path):
    import subprocess,sys
    p=tmp_path/'bad';shutil.copytree(archive,p);(p/'replay.json').unlink()
    result=subprocess.run([sys.executable,'-O','-m','experiments.overfold.audit',str(p)],capture_output=True)
    assert result.returncode!=0


def test_display_entry_points_require_path_credential(archive,tmp_path):
    from .report import export,surfaces
    p=tmp_path/'case';shutil.copytree(archive,p);(p/'replay.json').unlink()
    with pytest.raises(FileNotFoundError):surfaces([(p,0,'bad')],tmp_path/'bad.png')
    assert not (tmp_path/'bad.png').exists()
    with pytest.raises(FileNotFoundError):export(tmp_path)
    assert not (tmp_path/'display.json').exists()


def test_display_metrics_are_recomputed_including_gap(archive,tmp_path):
    from .report import export,verify_display
    p=tmp_path/'case';shutil.copytree(archive,p);export(tmp_path)
    payload=json.loads((tmp_path/'display.json').read_text())
    payload['runs'][0]['frames'][0]['metrics']['gaps']['minimum_lower_bound']=0.
    write(tmp_path/'display.json',payload)
    with pytest.raises(ValueError,match='display mismatch'):verify_display(tmp_path)


def test_first_seal_cannot_certify_bad_export(archive,tmp_path):
    from .report import export
    from .seal import seal
    p=tmp_path/'case';shutil.copytree(archive,p);export(tmp_path)
    payload=json.loads((tmp_path/'display.json').read_text());payload['runs'][0]['frames'][0]['force']=8.
    write(tmp_path/'display.json',payload)
    with pytest.raises(ValueError,match='display mismatch'):seal(tmp_path,create=True)
    assert not (tmp_path/'manifest.json').exists()


def test_replay_credential_binds_transitive_hessian_source(archive,tmp_path):
    p=tmp_path/'case';shutil.copytree(archive,p)
    proof=json.loads((p/'replay.json').read_text());proof['verification_sources']['src/folds/stability.py']='0'*64
    write(p/'replay.json',proof)
    with pytest.raises(ValueError,match='stale replay credential'):check(p)


def test_export_verification_rejects_missing_run(archive,tmp_path):
    from .report import export,verify_display
    p=tmp_path/'case';shutil.copytree(archive,p);export(tmp_path)
    payload=json.loads((tmp_path/'display.json').read_text());payload['runs']=[];write(tmp_path/'display.json',payload)
    with pytest.raises(ValueError,match='run inventory mismatch'):verify_display(tmp_path)
