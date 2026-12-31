"""Scheduled real producers must never write provenance into another claim."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest
from . import production
from .isolation import REPO,SOURCES
from .test_isolation import audit_fresh,fresh


def wait_marker(path, process):
    deadline=time.monotonic()+60
    while not path.exists():
        if process.poll() is not None:raise AssertionError('producer exited before barrier: '+str(path))
        if time.monotonic()>deadline:raise AssertionError('barrier timeout: '+str(path))
        time.sleep(.01)


@pytest.mark.parametrize('kind',['fork','planar'])
@pytest.mark.parametrize('winner_mode',['numpy','native'])
def test_same_output_losing_api_never_writes_winning_cli_provenance(tmp_path,kind,winner_mode):
    spec=REPO/'experiments/fork/data/small-v2/spec.json'
    out=tmp_path/'output'
    # The loser passes worker's precheck first. Winner then claims mkdir and
    # pauses before modelling. Resuming loser forces its exclusive mkdir to fail.
    script=r'''
import json,sys,runpy
from pathlib import Path
from experiments.fork import isolation,production
root=Path(sys.argv[1]);kind=sys.argv[2];mode=sys.argv[3];role=sys.argv[4]
trace_code="""
import time
ready=Path(MARKER_READY);go=Path(MARKER_GO)
def schedule(frame,event,arg):
    if event!='line':return schedule
    filename=Path(frame.f_code.co_filename)
    if ROLE=='loser':
        match=filename.name=='isolation.py' and frame.f_code.co_name=='worker'
        if match:
            line=filename.read_text().splitlines()[frame.f_lineno-1].strip()
            match=line.startswith(('run.execute(out,','planar.diagnose(out,'))
    else:
        match=(filename.name=='planar.py' and frame.f_code.co_name=='diagnose') or (filename.name=='run.py' and frame.f_code.co_name=='execute')
        if match:
            line=filename.read_text().splitlines()[frame.f_lineno-1].strip()
            match=line.startswith(('cfg=specification()',"write_json(out/'spec.json'"))
    if match:
        sys.settrace(None);ready.touch()
        deadline=time.monotonic()+60
        while not go.exists():
            if time.monotonic()>deadline:raise RuntimeError('schedule timeout')
            time.sleep(.01)
    return schedule
sys.settrace(schedule)
"""
trace_code=trace_code.replace('MARKER_READY',repr(str(root/(role+'-ready')))).replace('MARKER_GO',repr(str(root/(role+'-go')))).replace('ROLE',repr(role))
isolation.BOOTSTRAP=isolation.BOOTSTRAP.replace('worker(Path(sys.argv[2]))',trace_code+'\nworker(Path(sys.argv[2]))')
out=root/'output';spec_path=Path(SPEC_PATH)
native=root/('build-'+role) if mode=='native' else None
if role=='loser':
    spec=json.loads(spec_path.read_text())
    if kind=='fork':production.execute(out,native,spec)
    else:production.diagnose(out,native,.05,1,spec)
else:
    sys.argv=['production',kind,'--out',str(out),'--spec',str(spec_path),'--upper','.05','--bisections','1']
    if native:sys.argv+=['--native-dir',str(native)]
    runpy.run_module('experiments.fork.production',run_name='__main__')
'''.replace('SPEC_PATH',repr(str(spec)))
    env=os.environ|dict(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
    processes=[]
    with (tmp_path/'loser.log').open('w') as loser_log,(tmp_path/'winner.log').open('w') as winner_log:
        try:
            loser=subprocess.Popen([sys.executable,'-c',script,str(tmp_path),kind,'native' if winner_mode=='numpy' else 'numpy','loser'],cwd=REPO,env=env,stdout=loser_log,stderr=subprocess.STDOUT);processes.append(loser)
            wait_marker(tmp_path/'loser-ready',loser)
            winner=subprocess.Popen([sys.executable,'-c',script,str(tmp_path),kind,winner_mode,'winner'],cwd=REPO,env=env,stdout=winner_log,stderr=subprocess.STDOUT);processes.append(winner)
            wait_marker(tmp_path/'winner-ready',winner)
            (tmp_path/'loser-go').touch()
            assert loser.wait(timeout=60)!=0
            assert list(out.iterdir())==[]  # loser wrote neither provenance nor binary
            assert not (tmp_path/'build-loser').exists()  # no build-path ownership either
            assert not (tmp_path/'build-winner').exists()  # winner has not needed native.build
            (tmp_path/'winner-go').touch()
            assert winner.wait(timeout=60)==0
        finally:
            for p in processes:
                if p.poll() is None:p.kill()
            for p in processes:p.wait()
    assert 'FileExistsError' in (tmp_path/'loser.log').read_text()
    audit_fresh(out,kind)
    record=production.verify(out,kind)
    assert record['outcome']=='returned' and record['request']['backend']==winner_mode


@pytest.mark.parametrize('name',['v1','dense-step','planar-v1'])
def test_fixed_history_cannot_be_relabelled_new_schema(tmp_path,name):
    root=tmp_path/name;shutil.copytree(REPO/'experiments/fork/data'/name,root)
    path=root/'production.json';r=json.loads(path.read_text());r['schema']='fork.production/2';path.write_text(json.dumps(r))
    with pytest.raises(ValueError,match='fixed historical schema'):production.verify(root,'planar' if name=='planar-v1' else 'fork')


@pytest.mark.parametrize('mode',['numpy','native'])
def test_common_prefix_failure_keeps_incomplete_diagnostic(tmp_path,mode):
    repo=tmp_path/'copy'
    for name in SOURCES:
        dest=repo/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(REPO/name,dest)
    path=repo/'experiments/ruffle/study.py';path.write_text(path.read_text().replace('maxiter=24000','maxiter=0'))
    (repo/'input.json').write_bytes((REPO/'experiments/fork/data/small-v2/spec.json').read_bytes())
    code='''
import json
from experiments.fork import production
from pathlib import Path
spec=json.loads(Path('input.json').read_text())
production.execute('failed',Path('build') if sys.argv[2]=='native' else None,spec)
assert Path('failed/failure.json').is_file()
assert json.loads(Path('failed/production.json').read_text())['outcome']=='returned'
assert not Path('failed/runs/edge').exists()
try:production.verify('failed','fork')
except ValueError as exc:assert 'incomplete production' in str(exc),str(exc)
else:raise AssertionError('incomplete production accepted')
'''
    fresh(repo,code,mode)
