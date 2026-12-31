"""Outer production boundary; frozen numerical producers remain byte-identical.

This receipt is written once, before report/audit. It is an integrity baseline,
not a signature against an adversary replacing both data and receipts.
"""
import argparse
import json
from pathlib import Path
from .isolation import launch, sha, source_hashes, REPO, ENVELOPE

HERE = Path(__file__).resolve().parent
RAW = {'history.json', 'history.npz', 'preflight.npz', 'bending.npz'}


def inventory(root, kind):
    root = Path(root)
    if kind == 'planar':
        names = ['diagnosis.json', 'diagnosis.npz']
    elif kind == 'fork':
        names = ['spec.json', 'sources.json', 'failure.json']
        names += [str(p.relative_to(root)) for p in sorted((root/'runs').glob('*/*')) if p.is_file()]
    else:
        raise ValueError('unknown production kind')
    return {name: sha(root/name) for name in names if (root/name).is_file()}


def bind(root, kind, outcome, request=None, runtime=None):
    root = Path(root)
    # Check exclusive creation first, including calls from derived consumers.
    if (root/'production.json').exists():
        raise FileExistsError(root/'production.json')
    if runtime is None:
        raise ValueError('production binding requires child runtime observation')
    record = dict(schema='fork.production/2', mode='production-time', kind=kind, outcome=outcome,
                  raw_sha256=inventory(root, kind), request=request,
                  producer_sha256={name: runtime['source_sha256'][name] for name in ENVELOPE},
                  runtime_sha256=sha(root/'runtime.json'), software=runtime['software'],
                  scope='Private source-only snapshot; actual child observations, before derived reports. '
                        'Accidental integrity, not an adversarial signature or exact line-search replay.')
    with (root/'production.json').open('x') as f:
        f.write(json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False)+'\n')


def execute(out, native_dir=None, spec=None):
    launch('fork', out, native_dir, spec)


def diagnose(out, native_dir=None, upper=.01, bisections=8, spec=None):
    launch('planar', out, native_dir, spec, upper, bisections)


# This one pre-existing production-time receipt predates runtime observations.
# Exact bytes only: never infer/fill missing provenance or accept another /1 run.
LEGACY_SMALL = '79268a7360956feaed3339fbbed3b111dbbb425188c2ae266eda798d1933b1c1'


def verify_runtime(root, record):
    if record.get('runtime_sha256') != sha(root/'runtime.json'):
        raise ValueError('production runtime binding mismatch')
    runtime = json.loads((root/'runtime.json').read_text())
    if runtime.get('schema') != 'fork.runtime/1' or runtime.get('execution') != 'private-source-fresh-interpreter/1':
        raise ValueError('production execution boundary')
    expected = source_hashes()
    if runtime.get('source_sha256') != expected:
        raise ValueError('production physical/envelope source changed')
    if record.get('producer_sha256') != {name: expected[name] for name in ENVELOPE}:
        raise ValueError('production source changed')
    if record.get('request') != runtime.get('request'):
        raise ValueError('production request backend/spec/planar request differs from runtime')
    if record.get('software') != runtime.get('software'):
        raise ValueError('production software differs from runtime')
    software = runtime['software']
    if set(software) != {'python','numpy','scipy'} or not all(isinstance(v,str) and v for v in software.values()):
        raise ValueError('production software inventory')
    if software['scipy'] != '1.17.0':
        raise ValueError('unsupported search implementation')
    modules = runtime.get('modules', {})
    if not modules or any(name not in expected or not name.endswith('.py') for name in modules.values()):
        raise ValueError('production import ownership')
    calls = runtime.get('evaluations', {})
    backend = {'numpy':'numpy-reference','native':'serial-c11-v1'}.get(record['request'].get('backend'))
    if set(calls) != {backend} or any(type(n) is not int or n <= 0 for n in calls.values()):
        raise ValueError('production request backend differs from actual evaluation')
    builds, loaded = runtime.get('builds'), runtime.get('loaded_libraries')
    if backend == 'numpy-reference':
        if builds != [] or loaded != [] or (root/'native-library.so').exists():
            raise ValueError('unexpected native build')
        actual_backend = dict(backend=backend)
    else:
        if not isinstance(builds,list) or len(builds) != 1 or not loaded:
            raise ValueError('missing actual native build/load')
        build = builds[0]
        actual_backend = build['backend']
        if (set(actual_backend) != {'backend','compiler','flags','source_sha256'} or
            actual_backend['backend'] != backend or not actual_backend['compiler'] or
            actual_backend['flags'] != ['-O3','-std=c11','-shared','-fPIC'] or
            actual_backend['source_sha256'] != expected['src/folds/ruffle_native_v1.c'] or
            not build.get('compiler_command') or not build.get('machine') or
            set(loaded) != {build.get('library_sha256')} or
            build.get('library_sha256') != sha(root/'native-library.so')):
            raise ValueError('production native build/load identity')
    if record['kind'] == 'fork':
        for arm in ('common','edge','broad'):
            meta = json.loads((root/f'runs/{arm}/history.json').read_text())
            if meta['config']['backend'] != actual_backend:
                raise ValueError('production actual backend/history mismatch')
            if {k:meta['software'][k] for k in software} != software:
                raise ValueError('production software/history mismatch')
            if any(expected.get(k) != v for k,v in meta['config']['code_sha256'].items()):
                raise ValueError('production physical source/history mismatch')
    else:
        diagnosis = json.loads((root/'diagnosis.json').read_text())
        if diagnosis['config'] != record['request']['spec']['common']:
            raise ValueError('production planar input spec differs')
    return runtime


def verify(root, kind):
    root = Path(root)
    record = json.loads((root/'production.json').read_text())
    if record.get('schema') not in ('fork.production/1','fork.production/2') or record.get('kind') != kind:
        raise ValueError('production identity/kind')
    actual = inventory(root, kind)
    if record.get('mode') == 'fixed-historical':
        if record['schema'] != 'fork.production/1':
            raise ValueError('fixed historical schema')
        known = json.loads((HERE/'historical-identities.json').read_text())
        entry = known[record['identity']]
        if entry['kind'] != kind or record['raw_sha256'] != entry['raw_sha256']:
            raise ValueError('fixed historical identity mismatch')
    elif record.get('mode') == 'production-time':
        if record.get('outcome') != 'returned':
            raise ValueError('production did not return normally; failure evidence retained')
        if actual != record.get('raw_sha256'):
            raise ValueError('production raw binding mismatch')
        if kind == 'fork':
            complete = {'spec.json', 'sources.json'} | {f'runs/{arm}/{name}' for arm in ('common','edge','broad') for name in RAW}
            if set(actual) != complete:
                raise ValueError('incomplete production; raw failure evidence retained')
        if record['schema'] == 'fork.production/2':
            verify_runtime(root, record)
        elif sha(root/'production.json') != LEGACY_SMALL:
            raise ValueError('unrecognized legacy production identity')
    else:
        raise ValueError('unknown production binding mode')
    if actual != record.get('raw_sha256'):
        raise ValueError('production raw binding mismatch')
    if record.get('mode') == 'production-time':
        if record['software']['scipy'] != '1.17.0':raise ValueError('unsupported search implementation')
        if kind == 'fork' and record['request']['spec'] != json.loads((root/'spec.json').read_text()):
            raise ValueError('production input spec differs')
    if kind == 'fork':
        complete = {'spec.json', 'sources.json'} | {f'runs/{arm}/{name}' for arm in ('common','edge','broad') for name in RAW}
        if set(actual) != complete:
            raise ValueError('incomplete production; raw failure evidence retained')
    elif set(actual) != {'diagnosis.json','diagnosis.npz'}:
        raise ValueError('incomplete planar production')
    return record


if __name__ == '__main__':
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('kind', choices=['fork','planar']); p.add_argument('--out', type=Path, required=True)
    p.add_argument('--spec', type=Path); p.add_argument('--native-dir', type=Path)
    p.add_argument('--upper', type=float, default=.01); p.add_argument('--bisections', type=int, default=8)
    a = p.parse_args()
    if a.kind == 'fork':
        execute(a.out, a.native_dir, json.loads(a.spec.read_text()) if a.spec else None)
    else:
        diagnose(a.out, a.native_dir, a.upper, a.bisections, json.loads(a.spec.read_text()) if a.spec else None)
