"""Real small-grid probes across the process boundary, including valid old pyc.

Only private copies are edited. No pre-existing numeric archive is rewritten.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest
from . import production
from .isolation import REPO, SOURCES


def fresh(repo, code, *args):
    boot = "import sys; from pathlib import Path; r=Path(sys.argv[1]); sys.path[:0]=[str(r/'src'),str(r)]; "
    return subprocess.run([sys.executable, '-I', '-B', '-c', boot+code, str(repo), *map(str,args)],
                          cwd=repo, env=os.environ|dict(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'),
                          check=True, capture_output=True, text=True)


def audit_fresh(root, kind):
    if kind == 'fork':
        code = "from experiments.fork.report import build; from experiments.fork.audit import check; build(sys.argv[2]); check(sys.argv[2],deep=True)"
    else:
        code = "from experiments.fork.audit_planar import check; check(sys.argv[2])"
    return fresh(REPO, code, root)


@pytest.fixture(scope='module')
def clean_runs(tmp_path_factory):
    root = tmp_path_factory.mktemp('isolation-baseline')
    spec = json.loads((REPO/'experiments/fork/data/small-v2/spec.json').read_text())
    results = {}
    for mode in ('numpy','native'):
        for kind in ('fork','planar'):
            out = root/f'{kind}-{mode}'
            native = root/'build' if mode == 'native' else None
            if kind == 'fork':
                production.execute(out,native,spec)
            else:
                production.diagnose(out,native,.05,1,spec)
            audit_fresh(out, kind)
            results[kind,mode] = out
    return spec, results


@pytest.mark.parametrize('kind',['fork','planar'])
@pytest.mark.parametrize('mode',['numpy','native'])
@pytest.mark.parametrize('change',['backend','python','numpy','physical','producer','build'])
def test_single_provenance_edits_rejected(clean_runs,tmp_path,kind,mode,change):
    _, runs = clean_runs
    root=tmp_path/'changed';shutil.copytree(runs[kind,mode],root)
    path=root/'production.json';record=json.loads(path.read_text())
    if change == 'backend':
        record['request']['backend'] = 'native' if mode=='numpy' else 'numpy'
    elif change in ('python','numpy'):
        record['software'][change] = 'incorrect'
    elif change == 'producer':
        record['producer_sha256']['experiments/fork/planar.py']='0'*64
    else:
        path=root/'runtime.json';record=json.loads(path.read_text())
        if change == 'physical':record['source_sha256']['src/folds/ruffle_patch_v2.py']='0'*64
        elif mode == 'native':record['builds'][0]['backend']['compiler']='incorrect'
        else:record['builds']=[{'backend':'invented native build'}]
    path.write_text(json.dumps(record))
    # An independent interpreter exercises the real audit entry (no gate mock).
    with pytest.raises(subprocess.CalledProcessError):audit_fresh(root,kind)


@pytest.mark.parametrize('kind',['fork','planar'])
def test_native_binary_is_bound(clean_runs,tmp_path,kind):
    root=tmp_path/'changed';shutil.copytree(clean_runs[1][kind,'native'],root)
    path=root/'native-library.so';path.write_bytes(path.read_bytes()+b'changed')
    with pytest.raises(ValueError,match='build/load'):production.verify(root,kind)


# Parent state differs from the bytes restored on disk. These are the three
# review rounds plus a timestamp-valid old pyc and another checkout's module.
STALE = {
    'rcond': ('src/folds/ruffle_patch_v2.py','rcond=1e-12','rcond=1e-10','folds.ruffle_patch_v2'),
    'brenth': ('experiments/ruffle/study.py','from scipy.optimize import brentq','from scipy.optimize import brenth as brentq','experiments.ruffle.study'),
    'evd': ('experiments/fork/planar.py',"driver='evr'","driver='evd'",'experiments.fork.planar'),
    'OPTIONS': ('experiments/ruffle/study.py','gtol=2e-8','gtol=1e-8','experiments.ruffle.study'),
    'pyc': ('src/folds/ruffle_patch_v2.py','rcond=1e-12','rcond=1e-10','folds.ruffle_patch_v2'),
    'foreign': ('src/folds/ruffle_patch_v2.py','rcond=1e-12','rcond=1e-10','folds.ruffle_patch_v2'),
}


@pytest.mark.parametrize('stale',list(STALE))
@pytest.mark.parametrize('mode',['numpy','native'])
@pytest.mark.parametrize('kind',['fork','planar'])
def test_old_parent_state_and_cli_execute_current_bytes(clean_runs,tmp_path,stale,mode,kind):
    spec, runs = clean_runs
    repo=tmp_path/'checkout'
    for name in SOURCES+('experiments/fork/replay.py',):
        dest=repo/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(REPO/name,dest)
    # Explicit input is data, never a function override of the frozen producer.
    (repo/'input.json').write_text(json.dumps(spec))
    filename,old,new,module=STALE[stale]
    details=dict(filename=filename,old=old,new=new,module=module,stale=stale,mode=mode,kind=kind)
    (repo/'probe.json').write_text(json.dumps(details))
    code = '''
import importlib, json, os, py_compile
from pathlib import Path
p=json.loads(Path('probe.json').read_text()); f=Path(p['filename'])
original=f.read_bytes(); modified=original.replace(p['old'].encode(),p['new'].encode())
assert modified != original
if p['stale']=='foreign':
    other=Path('other/src/folds');other.mkdir(parents=True)
    import shutil
    for src in Path('src/folds').glob('*.py'):shutil.copyfile(src,other/src.name)
    f=Path('other')/p['filename'];f.write_bytes(modified)
    sys.path.insert(0,str(Path('other/src').resolve()))
    loaded=importlib.import_module(p['module'])
else:
    stat=f.stat();f.write_bytes(modified)
    if p['stale']=='pyc':
        # Same size + original mtime makes Python accept this stale timestamp pyc.
        os.utime(f,ns=(stat.st_atime_ns,stat.st_mtime_ns))
        py_compile.compile(str(f),doraise=True,invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        f.write_bytes(original);os.utime(f,ns=(stat.st_atime_ns,stat.st_mtime_ns))
        loaded=importlib.import_module(p['module'])
    else:
        loaded=importlib.import_module(p['module']);f.write_bytes(original)
if p['stale'] in ('rcond','pyc','foreign'):assert 1e-10 in loaded.patch_operators.__code__.co_consts
elif p['stale']=='brenth':assert loaded.brentq.__name__=='brenth'
elif p['stale']=='OPTIONS':assert loaded.OPTIONS.gtol==1e-8
elif p['stale']=='evd':assert 'evd' in loaded.angular_minimum.__code__.co_consts
from experiments.fork import production
spec=json.loads(Path('input.json').read_text());native=Path('build') if p['mode']=='native' else None
out=Path('api')
if p['kind']=='fork':production.execute(out,native,spec)
else:production.diagnose(out,native,.05,1,spec)
production.verify(out,p['kind'])
print('parent stale state confirmed; isolated API succeeded',p)
'''
    result=fresh(repo,code)
    # Exercise both production CLI kinds and replay alias with identical bytes.
    cli = 'experiments.fork.replay' if kind=='fork' else 'experiments.fork.production'
    args = [sys.executable,'-B','-m',cli]
    if kind=='planar':args+=['planar','--upper','.05','--bisections','1']
    args+=['--spec','input.json','--out','cli']
    if mode=='native':args+=['--native-dir','build']
    subprocess.run(args,cwd=repo,env=os.environ|dict(PYTHONPATH=str(repo/'src')+os.pathsep+str(repo),
                   OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'),check=True,capture_output=True,text=True)
    for entry in ('api','cli'):
        actual=repo/entry
        audit_fresh(actual,kind)
        baseline=runs[kind,mode]
        for name in (['diagnosis.npz'] if kind=='planar' else [f'runs/{a}/history.npz' for a in ('common','edge','broad')]):
            with np.load(actual/name) as a,np.load(baseline/name) as b:
                assert set(a.files)==set(b.files)
                for key in a.files:np.testing.assert_array_equal(a[key],b[key],err_msg=key)
        runtime=json.loads((actual/'runtime.json').read_text());clean=json.loads((baseline/'runtime.json').read_text())
        for key in ('source_sha256','software','request','evaluations','modules'):
            assert runtime[key]==clean[key]
    assert 'parent stale state confirmed' in result.stdout


@pytest.mark.parametrize('kind',['fork','planar'])
def test_default_spec_and_options_are_evaluated_in_child(tmp_path,kind):
    repo=tmp_path/'checkout'
    for name in SOURCES:
        dest=repo/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(REPO/name,dest)
    # Only this private copy has small *source defaults*. No parent-supplied spec
    # is sent, and the parent's live default/OPTIONS are deliberately unusable.
    path=repo/'experiments/fork/run.py'
    path.write_text(path.read_text().replace('n=192,m=40','n=12,m=3'))
    code = '''
from experiments.fork import run, production
from experiments.ruffle import study
run.specification=lambda: (_ for _ in ()).throw(RuntimeError('parent default used'))
study.OPTIONS=None
if sys.argv[2]=='fork':production.execute('stale-default')
else:production.diagnose('stale-default',upper=.05,bisections=1)
production.verify('stale-default',sys.argv[2])
'''
    fresh(repo,code,kind)
    code = '''
from experiments.fork import production
if sys.argv[2]=='fork':production.execute('clean-default')
else:production.diagnose('clean-default',upper=.05,bisections=1)
production.verify('clean-default',sys.argv[2])
'''
    fresh(repo,code,kind)
    a=json.loads((repo/'stale-default/runtime.json').read_text())
    b=json.loads((repo/'clean-default/runtime.json').read_text())
    assert a==b
    assert a['request']['spec']['common']['mesh']['n']==12
    for name in (['diagnosis.npz'] if kind=='planar' else [f'runs/{arm}/history.npz' for arm in ('common','edge','broad')]):
        with np.load(repo/'stale-default'/name) as x,np.load(repo/'clean-default'/name) as y:
            for key in x.files:np.testing.assert_array_equal(x[key],y[key])


def test_production_fork_cli_uses_shared_boundary(clean_runs,tmp_path):
    spec,runs=clean_runs
    path=tmp_path/'spec.json';path.write_text(json.dumps(spec));out=tmp_path/'fork'
    subprocess.run([sys.executable,'-m','experiments.fork.production','fork','--spec',str(path),'--out',str(out)],
                   cwd=REPO,check=True,capture_output=True,text=True,
                   env=os.environ|dict(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'))
    audit_fresh(out,'fork')
    assert json.loads((out/'runtime.json').read_text())==json.loads((runs['fork','numpy']/'runtime.json').read_text())


def test_no_other_legacy_receipt_is_accepted(clean_runs,tmp_path):
    root=tmp_path/'legacy';shutil.copytree(clean_runs[1]['fork','numpy'],root)
    path=root/'production.json';record=json.loads(path.read_text())
    record['schema']='fork.production/1';record.pop('runtime_sha256')
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError,match='legacy production identity'):production.verify(root,'fork')
    old=REPO/'experiments/fork/data/small-v2'
    shutil.rmtree(root);shutil.copytree(old,root)
    record=json.loads((root/'production.json').read_text());record['software']['python']='incorrect'
    (root/'production.json').write_text(json.dumps(record))
    with pytest.raises(ValueError,match='legacy production identity'):production.verify(root,'fork')


def test_existing_native_cache_is_never_loaded(clean_runs,tmp_path):
    from folds.ruffle_native_v1 import build
    from .isolation import sha
    directory=tmp_path/'build';library,_=build(directory)
    # Exact cache name that the frozen builder would otherwise reuse unchecked.
    library.write_bytes(b'old or damaged cached shared object')
    before=library.read_bytes();out=tmp_path/'planar'
    production.diagnose(out,directory,.05,1,clean_runs[0])
    audit_fresh(out,'planar')
    assert library.read_bytes()==before
    runtime=json.loads((out/'runtime.json').read_text())
    assert set(runtime['loaded_libraries'])=={sha(out/'native-library.so')}
    assert sha(library)!=runtime['builds'][0]['library_sha256']
    assert list(directory.iterdir())==[library]  # private build dir cleaned


@pytest.mark.parametrize('kind',['fork','planar'])
@pytest.mark.parametrize('mode',['numpy','native'])
@pytest.mark.parametrize('change',['scipy','missing_runtime','downgrade'])
def test_additional_provenance_single_edits(clean_runs,tmp_path,kind,mode,change):
    root=tmp_path/'changed';shutil.copytree(clean_runs[1][kind,mode],root)
    path=root/'production.json';record=json.loads(path.read_text())
    if change=='scipy':record['software']['scipy']='incorrect'
    elif change=='downgrade':record['schema']='fork.production/1'
    else:(root/'runtime.json').unlink()
    path.write_text(json.dumps(record))
    with pytest.raises(subprocess.CalledProcessError):audit_fresh(root,kind)
    with pytest.raises((ValueError,FileNotFoundError)):production.verify(root,kind)


@pytest.mark.parametrize('kind',['fork','planar'])
@pytest.mark.parametrize('change',['physical','software','flags','c_source','binary','loaded_library','actual_backend'])
def test_provenance_semantics_after_refreshing_only_outer_hash(clean_runs,tmp_path,kind,change):
    from .isolation import sha
    root=tmp_path/'changed';shutil.copytree(clean_runs[1][kind,'native'],root)
    path=root/'runtime.json';runtime=json.loads(path.read_text())
    if change=='physical':runtime['source_sha256']['src/folds/ruffle_patch_v2.py']='0'*64
    elif change=='software':runtime['software']['python']='incorrect'
    elif change=='flags':runtime['builds'][0]['backend']['flags']=['-O0']
    elif change=='c_source':runtime['builds'][0]['backend']['source_sha256']='0'*64
    elif change=='binary':(root/'native-library.so').write_bytes(b'wrong library')
    elif change=='loaded_library':runtime['loaded_libraries'][0]='0'*64
    else:runtime['evaluations']={'numpy-reference':1}
    path.write_text(json.dumps(runtime))
    path=root/'production.json';record=json.loads(path.read_text())
    # Deliberately bypass just the new checksum gate; source/build/software and
    # actual-backend consistency must still refuse. No production code is mocked.
    record['runtime_sha256']=sha(root/'runtime.json');path.write_text(json.dumps(record))
    with pytest.raises(ValueError,match='source changed|software differs|build/load|actual evaluation'):
        production.verify(root,kind)


def test_verify_is_readonly_and_uses_saved_software(clean_runs,monkeypatch):
    import platform
    from .isolation import sha
    monkeypatch.setattr(platform,'python_version',lambda:'different audit environment')
    monkeypatch.setattr(np,'__version__','different audit environment')
    for (kind,_),root in clean_runs[1].items():
        before={str(p.relative_to(root)):sha(p) for p in root.rglob('*') if p.is_file()}
        production.verify(root,kind)
        assert before=={str(p.relative_to(root)):sha(p) for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('kind',['fork','planar'])
@pytest.mark.parametrize('mode',['numpy','native'])
def test_parent_backend_overrides_cannot_cross_boundary(clean_runs,tmp_path,monkeypatch,kind,mode):
    from . import run,planar
    from experiments.ruffle import study
    def forbidden(*args,**kwargs):raise RuntimeError('parent numerical override used')
    monkeypatch.setattr(run,'sheet_for',forbidden)
    monkeypatch.setattr(planar,'sheet_for',forbidden)
    monkeypatch.setattr(study,'simulate',forbidden)
    out=tmp_path/'current';native=tmp_path/'build' if mode=='native' else None
    if kind=='fork':production.execute(out,native,clean_runs[0])
    else:production.diagnose(out,native,.05,1,clean_runs[0])
    audit_fresh(out,kind)
    actual=json.loads((out/'runtime.json').read_text())
    expected=json.loads((clean_runs[1][kind,mode]/'runtime.json').read_text())
    for key in ('source_sha256','software','request','evaluations','modules'):assert actual[key]==expected[key]


def test_failure_after_actual_native_evaluation_retains_observation(tmp_path):
    repo=tmp_path/'checkout'
    for name in SOURCES:
        dest=repo/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(REPO/name,dest)
    (repo/'input.json').write_bytes((REPO/'experiments/fork/data/small-v2/spec.json').read_bytes())
    code = '''
import json, subprocess
from pathlib import Path
p=Path('experiments/fork/planar.py');original=p.read_text()
needle="np.savez_compressed(out/'diagnosis.npz',**arrays)"
assert needle in original
p.write_text(original.replace(needle,"raise RuntimeError('injected archive failure')"))
from experiments.fork import production,planar
from folds import ruffle_native_v1 as native,ruffle_patch_v2 as patch
before=(native.build,native.NativePatchSheet.__init__,patch.PatchSheet.evaluate,planar.relax)
spec=json.loads(Path('input.json').read_text())
try:production.diagnose('failed','build',.05,1,spec)
except subprocess.CalledProcessError:pass
else:raise AssertionError('archive failure did not propagate')
assert before==(native.build,native.NativePatchSheet.__init__,patch.PatchSheet.evaluate,planar.relax)
r=json.loads(Path('failed/runtime.json').read_text())
assert r['evaluations']['serial-c11-v1']>0 and r['builds'] and r['loaded_libraries']
assert Path('failed/native-library.so').is_file()
assert Path('failed/diagnosis.json').is_file() and not Path('failed/diagnosis.npz').exists()
assert json.loads(Path('failed/production.json').read_text())['outcome']=='exception'
assert list(Path('build').iterdir())==[]  # loaded library copied before temp cleanup
try:production.verify('failed','planar')
except ValueError as exc:assert 'did not return normally' in str(exc)
else:raise AssertionError('failed production was accepted')
# Leave the old failing function cached in the parent, restore only disk bytes.
p.write_text(original)
production.diagnose('recovered','build',.05,1,spec)
production.verify('recovered','planar')
assert list(Path('build').iterdir())==[]
assert before==(native.build,native.NativePatchSheet.__init__,patch.PatchSheet.evaluate,planar.relax)
'''
    fresh(repo,code)
    audit_fresh(repo/'recovered','planar')


@pytest.mark.parametrize('kind',['fork','planar'])
@pytest.mark.parametrize('location',['same','nested','alias'])
def test_native_location_inside_new_output_preserves_exclusive_creation(clean_runs,tmp_path,kind,location):
    out=tmp_path/'new'
    directory=out/'native/cache' if location=='nested' else out
    if location=='alias':
        alias=tmp_path/'alias';alias.symlink_to(tmp_path,target_is_directory=True)
        directory=alias/'new/native'
    if kind=='fork':production.execute(out,directory,clean_runs[0])
    else:production.diagnose(out,directory,.05,1,clean_runs[0])
    audit_fresh(out,kind)
    assert (out/'native-library.so').is_file()
