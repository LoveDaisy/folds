"""Real native compilation after output claim, with observable temp lifetimes.

Run the case-alias rows on a case-insensitive volume as well as normal /tmp.
The compiler shim only records/forwards commands (or injects a compile failure);
all successful numerical production and deep audits use the frozen code.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from . import production
from .isolation import REPO, sha
from .test_isolation import audit_fresh


@pytest.fixture
def spec():
    return json.loads((REPO/'experiments/fork/data/small-v2/spec.json').read_text())


def invoke(kind, out, directory, spec, entry='api'):
    if entry == 'api':
        if kind == 'fork':
            production.execute(out, directory, spec)
        else:
            production.diagnose(out, directory, .05, 1, spec)
    else:
        path = out.parent/'input.json'
        path.write_text(json.dumps(spec))
        subprocess.run([sys.executable, '-m', 'experiments.fork.production', kind,
                        '--out', str(out), '--native-dir', str(directory),
                        '--spec', str(path), '--upper', '.05', '--bisections', '1'],
                       cwd=REPO, check=True, capture_output=True, text=True)


def compiler_probe(tmp_path, monkeypatch, out, fail=False):
    """Observe the *actual* directory given to cc, rather than a guessed glob."""
    compiler = shutil.which(os.environ.get('CC', 'cc'))
    assert compiler
    log = tmp_path/'compiler.jsonl'
    shim = tmp_path/'compiler'
    shim.write_text(f'#!{sys.executable}\n'+r'''
import hashlib,json,subprocess,sys
from pathlib import Path
args=sys.argv[1:]
if '-o' not in args:
    raise SystemExit(subprocess.call([REAL_COMPILER,*args]))
library=Path(args[args.index('-o')+1])
record=dict(directory=str(library.parent),output_exists=Path(OUTPUT).is_dir(),
            directory_exists=library.parent.is_dir())
rc=23 if FAIL else subprocess.call([REAL_COMPILER,*args])
record['returncode']=rc
if library.is_file():record['library_sha256']=hashlib.sha256(library.read_bytes()).hexdigest()
with Path(LOG).open('a') as f:f.write(json.dumps(record)+'\n')
raise SystemExit(rc)
'''.replace('REAL_COMPILER', repr(compiler)).replace('OUTPUT', repr(str(out)))
       .replace('FAIL', repr(fail)).replace('LOG', repr(str(log))))
    shim.chmod(0o755)
    monkeypatch.setenv('CC', str(shim))
    return log


def compiled_once_and_released(log, out, failed=False):
    records = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(records) == 1  # common and both continuations reuse this build
    record = records[0]
    assert record['output_exists'] and record['directory_exists']
    directory = Path(record['directory'])
    assert directory.name.startswith('fork-build-')
    assert not directory.exists()  # actual cc path, including aliases
    assert record['returncode'] == (23 if failed else 0)
    if not failed:
        assert record['library_sha256'] == sha(out/'native-library.so')
    return directory


@pytest.mark.parametrize('kind', ['fork', 'planar'])
@pytest.mark.parametrize('location', ['existing', 'same', 'nested', 'alias', 'case-alias',
                                      'history-path', 'receipt-path', 'missing-history',
                                      'missing-receipt', 'symlink-receipt'])
def test_actual_native_build_directory_follows_claim_and_is_released(tmp_path, monkeypatch, spec, kind, location):
    out = tmp_path/'Out'
    directory = tmp_path/'build'
    if location == 'existing':
        directory.mkdir()
        (directory/'sentinel').write_bytes(b'existing cache stays untouched')
    elif location == 'same':
        directory = out
    elif location == 'nested':
        directory = out/'native/cache'
    elif location == 'alias':
        alias = tmp_path/'alias'
        alias.symlink_to(tmp_path, target_is_directory=True)
        directory = alias/'Out/native'
    elif location == 'history-path':
        directory = out/'runs/common/build'
    elif location == 'receipt-path':
        directory = out/'runtime.json/build'
    elif location in ('missing-history', 'missing-receipt'):
        suffix = 'runs/common/build' if location == 'missing-history' else 'runtime.json/build'
        directory = tmp_path/'missing'/'..'/'Out'/suffix
    elif location == 'symlink-receipt':
        target = tmp_path/'real/child';target.mkdir(parents=True)
        alias = tmp_path/'link';alias.symlink_to(target, target_is_directory=True)
        directory = alias/'..'/'..'/'Out/runtime.json/build'
    else:
        directory = tmp_path/'out/build'
    # Both Out and out are missing here, including on a case-insensitive disk.
    assert not out.exists()
    log = compiler_probe(tmp_path, monkeypatch, out)
    invoke(kind, out, directory, spec)
    actual = compiled_once_and_released(log, out)
    # Embedded hints must not allocate any future producer/receipt subtree.
    embedded = location != 'existing' and (location != 'case-alias' or (tmp_path/'out').samefile(out))
    assert actual.parent.samefile(out if embedded else directory)
    if location == 'existing':
        assert [(p.name, p.read_bytes()) for p in directory.iterdir()] == [('sentinel', b'existing cache stays untouched')]
    elif not embedded:
        assert list(directory.iterdir()) == []
    elif location != 'same':
        assert not directory.exists()
    assert not (tmp_path/'missing').exists()
    audit_fresh(out, kind)
    assert production.verify(out, kind)['outcome'] == 'returned'


@pytest.mark.parametrize('kind', ['fork', 'planar'])
def test_output_symlink_parent_build_stays_in_claimed_root(tmp_path, monkeypatch, spec, kind):
    target = tmp_path/'real/sub'
    target.mkdir(parents=True)
    alias = tmp_path/'link'
    alias.symlink_to(target, target_is_directory=True)
    out = alias/'..'/'Out'
    real_out = tmp_path/'real/Out'
    lexical_out = tmp_path/'Out'
    assert not real_out.exists() and not lexical_out.exists()
    log = compiler_probe(tmp_path, monkeypatch, out)
    invoke(kind, out, out/'build', spec)
    actual = compiled_once_and_released(log, out)
    # Check the claimed filesystem root independently of cc's returned path:
    # a lexical tempfile path can be removed while leaking its real sibling.
    assert out.samefile(real_out)
    assert actual.parent == real_out.resolve(strict=True)
    assert not list(real_out.glob('fork-build-*'))
    assert not (real_out/'build').exists()
    assert not lexical_out.exists()
    audit_fresh(out, kind)
    assert production.verify(out, kind)['outcome'] == 'returned'


@pytest.mark.parametrize('kind', ['fork', 'planar'])
@pytest.mark.parametrize('entry', ['api', 'cli'])
@pytest.mark.parametrize('failure', ['file', 'file-parent', 'compile'])
def test_native_build_failure_keeps_owned_output_and_exception_receipt(tmp_path, monkeypatch, capfd, spec, kind, entry, failure):
    out = tmp_path/'output'
    directory = tmp_path/'build'
    file_failure = failure in ('file', 'file-parent')
    if file_failure:
        file_path = tmp_path/'file'
        file_path.write_bytes(b'ordinary file sentinel')
        directory = file_path if failure == 'file' else out/'temp'/'..'/'..'/'file'
    else:
        directory.mkdir()
        log = compiler_probe(tmp_path, monkeypatch, out, fail=True)
    with pytest.raises(subprocess.CalledProcessError) as error:
        invoke(kind, out, directory, spec, entry)
    diagnostic = error.value.stderr if entry == 'cli' else capfd.readouterr().err
    assert ('FileExistsError' if file_failure else 'CalledProcessError') in diagnostic
    assert str(file_path if file_failure else directory) in diagnostic
    # This is an actual child exception, not a parent-side mkdir refusal.
    assert out.is_dir()
    runtime = json.loads((out/'runtime.json').read_text())
    record = json.loads((out/'production.json').read_text())
    assert record['outcome'] == 'exception' and record['request']['backend'] == 'native'
    assert runtime['builds'] == runtime['loaded_libraries'] == []
    assert runtime['evaluations'] == {} and not (out/'native-library.so').exists()
    assert record['runtime_sha256'] == sha(out/'runtime.json')
    if kind == 'fork':
        assert json.loads((out/'spec.json').read_text()) == spec
        assert set(record['raw_sha256']) == {'spec.json'}
    else:
        assert record['request']['spec'] == spec and record['raw_sha256'] == {}
    with pytest.raises(ValueError, match='did not return normally'):
        production.verify(out, kind)
    if file_failure:
        assert file_path.read_bytes() == b'ordinary file sentinel'
        assert not (out/'temp').exists()
    else:
        compiled_once_and_released(log, out, failed=True)
        assert list(directory.iterdir()) == []
    # This invocation may not overwrite even its own failed production.
    before = {str(p.relative_to(out)): sha(p) for p in out.rglob('*') if p.is_file()}
    with pytest.raises(FileExistsError):
        invoke(kind, out, directory, spec)
    assert before == {str(p.relative_to(out)): sha(p) for p in out.rglob('*') if p.is_file()}


@pytest.mark.parametrize('kind', ['fork', 'planar'])
def test_existing_output_alias_rejected_without_creating_build_parent(tmp_path, spec, kind):
    out = tmp_path/'output'
    out.mkdir()
    (out/'sentinel').write_bytes(b'owned elsewhere')
    alias = tmp_path/'alias'
    alias.symlink_to(out, target_is_directory=True)
    directory = tmp_path/'must-not-create/build'
    with pytest.raises(FileExistsError):
        invoke(kind, alias, directory, spec)
    assert not directory.parent.exists()
    assert [(p.name, p.read_bytes()) for p in out.iterdir()] == [('sentinel', b'owned elsewhere')]
