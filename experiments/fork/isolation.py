"""One source-only snapshot and one fresh interpreter per production call.

The interpreter, installed dependencies, compiler and local OS are trusted. This
is a stale-state/accidental-integrity boundary, not a hostile-process sandbox.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[2]
# All local modules reachable by the frozen producers, plus the envelope itself.
# No bytecode, shared libraries, data archives or caller modules are copied.
PHYSICAL = tuple('src/folds/'+n for n in (
    '__init__.py', 'energy.py', 'mesh.py', 'solver.py', 'stability.py',
    'history.py', 'geometry.py', 'ruffle_patch_v2.py', 'ruffle_solver_v1.py',
    'ruffle_precondition_v1.py', 'ruffle_native_v1.py', 'ruffle_native_v1.c',
    'ruffle_check_v1.py')) + (
    'experiments/ruffle/__init__.py', 'experiments/ruffle/study.py',
    'experiments/ear/__init__.py', 'experiments/ear/collision.py', 'uv.lock')
ENVELOPE = tuple('experiments/fork/'+n for n in (
    '__init__.py', 'run.py', 'planar.py', 'production.py', 'isolation.py'))
SOURCES = PHYSICAL + ENVELOPE


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_hashes(repo=REPO):
    return {name: sha(repo/name) for name in SOURCES}


# -I ignores PYTHONPATH/user site/cwd; -B plus a source-only private tree also
# prevents reading an old same-path pyc. Reject site-startup local preimports.
BOOTSTRAP = '''
import sys, types
from pathlib import Path
root = Path(sys.argv[1]).resolve()
if any(n == 'folds' or n.startswith('folds.') or n == 'experiments' or n.startswith('experiments.') for n in sys.modules):
    raise RuntimeError('local modules preloaded by interpreter startup')
sys.path[:0] = [str(root/'src'), str(root)]
pkg = types.ModuleType('experiments')
pkg.__path__ = [str(root/'experiments')]
sys.modules['experiments'] = pkg
from experiments.fork.isolation import worker
worker(Path(sys.argv[2]))
'''


def launch(kind, out, native_dir=None, spec=None, upper=.01, bisections=8):
    out = Path(out).absolute()
    if out.exists():
        raise FileExistsError(out)
    # Resolve explicit values to JSON before execution; no live objects cross.
    payload = dict(kind=kind, out=str(out), native=bool(native_dir), spec=spec,
                   upper=upper, bisections=bisections)
    if native_dir:
        payload['build_dir'] = str(Path(native_dir).absolute())
    encoded = json.dumps(payload, allow_nan=False)
    with tempfile.TemporaryDirectory(prefix='fork-source-') as tmp:
        root = Path(tmp)
        hashes = {}
        for name in SOURCES:
            data = (REPO/name).read_bytes()
            target = root/name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            hashes[name] = hashlib.sha256(data).hexdigest()
        # Reject a checkout edited while taking the snapshot; use the copied
        # bytes throughout execution and check them again before binding.
        if hashes != source_hashes():
            raise ValueError('source changed during snapshot')
        (root/'source.json').write_text(json.dumps(hashes))
        (root/'request.json').write_text(encoded)
        _invoke(root)


def _invoke(root):
    subprocess.run([sys.executable, '-I', '-B', '-c', BOOTSTRAP,
                    str(root), str(root/'request.json')], cwd=root, check=True)


class Observation:
    """Observe actual model evaluation and native loading, not requested labels."""
    def __init__(self, out):
        import platform
        import numpy
        import scipy
        from folds import ruffle_patch_v2 as patch, ruffle_native_v1 as native
        self.out = out
        self.software = dict(python=platform.python_version(), numpy=numpy.__version__, scipy=scipy.__version__)
        self.evaluations = {}
        self.builds = []
        self.loaded = []
        self.build_directory = None
        original_build = native.build
        def build(directory):
            # The frozen producer has already claimed its output. Let the OS
            # resolve directory ownership/aliases now, without pre-creating an
            # output ancestor or guessing aliases of still-missing paths.
            if self.build_directory is None:
                # Resolve the complete hint only after output claim: symlinks
                # and '..' in a missing suffix affect its actual destination.
                # Use this same target for both ownership and any mkdir.
                directory = Path(directory).resolve()
                ancestor = directory
                while not ancestor.exists():
                    ancestor = ancestor.parent
                # Only existing filesystem identities can establish ownership.
                # Inspect that target's existing ancestor without pre-creating
                # any of the missing subtrees
                # the producer or its receipts will later need exclusively.
                existing = ancestor.resolve(strict=True)
                if any(path.samefile(self.out) for path in (existing, *existing.parents)):
                    # tempfile must receive the real claimed root too: on
                    # Python 3.12 its returned absolute path collapses '..'
                    # lexically, which can otherwise change a symlink target.
                    directory = self.out.resolve(strict=True)
                else:
                    directory.mkdir(parents=True, exist_ok=True)
                self.build_directory = tempfile.TemporaryDirectory(prefix='fork-build-', dir=directory)
            library, backend = original_build(self.build_directory.name)
            info = dict(backend=backend, library_sha256=sha(library),
                        machine=platform.machine(), compiler_command=os.environ.get('CC', 'cc'))
            if info not in self.builds:
                self.builds.append(info)
            return library, backend
        native.build = build
        original_init = native.NativePatchSheet.__init__
        def init(sheet, reference, library):
            digest = sha(library)
            original_init(sheet, reference, library)
            self.loaded.append(digest)
            # Preserve the exact loaded binary as a provenance artifact, without
            # changing the frozen history backend's schema.
            self.library = Path(library)
        native.NativePatchSheet.__init__ = init
        for cls, label in ((patch.PatchSheet, 'numpy-reference'), (native.NativePatchSheet, 'serial-c11-v1')):
            evaluate = cls.evaluate
            def counted(sheet, *args, _evaluate=evaluate, _label=label, **kwargs):
                self.evaluations[_label] = self.evaluations.get(_label, 0)+1
                return _evaluate(sheet, *args, **kwargs)
            cls.evaluate = counted

    def close(self):
        if self.build_directory is not None:
            self.build_directory.cleanup()

    def finish(self, request, hashes):
        if source_hashes() != hashes:
            raise ValueError('private source changed during production')
        modules = {}
        for name, module in tuple(sys.modules.items()):
            if not (name == 'folds' or name.startswith('folds.') or name.startswith('experiments.')):
                continue
            path = getattr(module, '__file__', None)
            if path is None:
                raise ValueError('local module without source: '+name)
            path = Path(path).resolve()
            relative = str(path.relative_to(REPO))  # rejects another checkout
            if relative not in hashes or path.suffix != '.py':
                raise ValueError('unbound local import: '+name)
            modules[name] = relative
        if self.loaded:
            (self.out/'native-library.so').write_bytes(self.library.read_bytes())
        return dict(schema='fork.runtime/1', execution='private-source-fresh-interpreter/1',
                    source_sha256=hashes, modules=modules, request=request,
                    software=self.software, evaluations=self.evaluations,
                    builds=self.builds, loaded_libraries=self.loaded)


def worker(payload_path):
    """Private child entry; default specification is evaluated here only."""
    from . import run, planar, production
    payload = json.loads(payload_path.read_text())
    hashes = json.loads((REPO/'source.json').read_text())
    if source_hashes() != hashes:
        raise ValueError('private source snapshot mismatch')
    out = Path(payload['out'])
    if out.exists():
        raise FileExistsError(out)
    spec = run.specification() if payload['spec'] is None else payload['spec']
    request = dict(spec=spec, backend='native' if payload['native'] else 'numpy')
    kind = payload['kind']
    if kind == 'planar':
        request.update(upper=payload['upper'], bisections=payload['bisections'])
        # Explicit input adapter around the unchanged historical producer.
        planar.specification = lambda: spec
    observed = Observation(out)
    outcome = 'exception'
    claimed = False
    mkdir = Path.mkdir
    def claim_directory(path, mode=0o777, parents=False, exist_ok=False):
        nonlocal claimed
        result = mkdir(path, mode=mode, parents=parents, exist_ok=exist_ok)
        # Only a successful exclusive mkdir by this producer grants ownership.
        # Existence alone may belong to a competing invocation.
        if not exist_ok and path.absolute() == out.absolute():
            claimed = True
        return result
    Path.mkdir = claim_directory
    try:
        if kind == 'fork':
            run.execute(out, payload.get('build_dir'), spec)
        elif kind == 'planar':
            planar.diagnose(out, payload.get('build_dir'), payload['upper'], payload['bisections'])
        else:
            raise ValueError('unknown production kind')
        outcome = 'returned'
    finally:
        Path.mkdir = mkdir
        try:
            if claimed:
                runtime = observed.finish(request, hashes)
                with (out/'runtime.json').open('x') as f:
                    f.write(json.dumps(runtime, indent=2, allow_nan=False)+'\n')
                production.bind(out, kind, outcome, request, runtime)
        finally:
            # finish must still be able to read the exact loaded library, even
            # on producer failure. Cleanup also runs if observation/binding fails.
            observed.close()
