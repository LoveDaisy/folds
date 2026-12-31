"""Bind delivery and dependency bytes; semantic products must reconstruct first."""
import argparse
import json
from pathlib import Path
from .run import REPO, digest, write
from .verify import require, equal, equal_geometry
import numpy as np
from .diagnose import probes, legacy_sources
from .report import summarize, operator_readings
from .frozen import HISTORICAL_SHA256

ROOT = Path(__file__).resolve().parent


def inventory():
    files = {p for p in ROOT.rglob('*') if p.is_file() and p.name not in ('manifest.json', 'verifier-manifest.json') and '__pycache__' not in p.parts and not p.relative_to(ROOT).parts[0].startswith('recomputed')}
    files |= {REPO/'uv.lock', REPO/'pyproject.toml'}
    for directory, pattern in [('src/folds', '*.py'), ('experiments/attachment', '*.py'), ('experiments/ear', '*.py')]:
        files |= set((REPO/directory).glob(pattern))
    files |= {p for p in (REPO/'experiments/attachment/data').rglob('*') if p.is_file()}
    return {str(p.relative_to(REPO)): digest(p) for p in sorted(files)}


def equal_report(actual, expected, label):
    """Stored records/decisions are exact; only freshly derived readouts round."""
    require(set(actual) == set(expected), label+' keys')
    for key in actual:
        if key not in ('rows', 'target_rows'):
            require(actual[key] == expected[key], label+'/'+key)
            continue
        require(len(actual[key]) == len(expected[key]), label+' row count')
        for a, b in zip(actual[key], expected[key]):
            require(set(a) == set(b), label+' row keys')
            for field in a:
                if field == 'aligned_projection':
                    equal_geometry(a[field], b[field], label+'/'+field)
                elif field == 'max_core_aligned_face_tilt_deg':
                    equal(a[field], b[field], label+'/'+field, atol=0, rtol=64*np.finfo(float).eps)
                elif field in ('initial_energy', 'initial_force_inf', 'delta_energy'):
                    # Re-evaluation of the archived initial state, not a stored
                    # solver value/configuration/threshold. Original replay budget.
                    equal(a[field], b[field], label+'/'+field)
                else:
                    require(a[field] == b[field], label+'/'+field)


def semantic_products():
    equal(json.loads((ROOT/'diagnostics/calibration.json').read_text()), probes(), 'calibration product')
    require(json.loads((ROOT/'diagnostics/legacy.json').read_text()) == legacy_sources(), 'legacy identities/readout product')
    equal(json.loads((ROOT/'diagnostics/operator.json').read_text()), operator_readings(), 'operator readings')
    for directory, label in [('data', 'scipy'), ('metric-data', 'metric'), ('cross-data', 'cross')]:
        equal_report(json.loads((ROOT/f'diagnostics/{label}-report.json').read_text()), summarize(ROOT/directory), label+' report product')
    from .plot import panel_data
    panels, _ = panel_data(ROOT/'metric-data')
    saved = json.loads((ROOT/'figures/provenance.json').read_text())['panels']
    require(len(saved) == len(panels), 'panel count')
    for a, b in zip(saved, panels):
        require(set(a) == set(b), 'panel keys')
        require({k:v for k,v in a.items() if k != 'shallow'} ==
                {k:v for k,v in b.items() if k != 'shallow'}, 'actual panel source/label/frame')
        a, b = a['shallow'], b['shallow']
        require(set(a) == set(b), 'panel policy keys')
        for key in a:
            if key == 'aligned_projection':
                equal_geometry(a[key], b[key], 'panel projection')
            elif key == 'max_core_aligned_face_tilt_deg':
                equal(a[key], b[key], 'panel tilt', atol=0, rtol=64*np.finfo(float).eps)
            else:
                require(a[key] == b[key], 'panel policy '+key)


# These historical source files are intentionally superseded by this verifier.
# Every other historical file (including raw results, receipts, dependencies,
# figures and old experiments) must retain its original bytes even on --write.
SUPERSEDED = {
    'experiments/attachment_v2/'+name for name in (
        'model.py', 'seal.py', 'verify.py', 'provenance.py', 'run.py', 'test_attachment_v2.py', 'README.md',
    )
}


# Only these execution records are excluded from the public projection.
# Raw numerical failures and every other historical byte remain mandatory.
PUBLIC_OMITTED = {'experiments/attachment_v2/data/attempts.json': '8a63eaec407bf3c38f92bafe72b663a9341ed1502f8e4c91fc9759c1c64e4555',
 'experiments/attachment_v2/data/scipy-batch.log': '679e0a80cb5369ec53b44b8ee2baa72021f156b8057dacd0f8d1941ecf22fcfd',
 'experiments/attachment_v2/data/scipy-probe.log': 'bb471e3c47516fec4f2e47566c723ea78599209b64a11bb6e12b98951e9a0ec8'}


def public_omission(path, sha, current):
    if path not in PUBLIC_OMITTED:
        return False
    require(sha == PUBLIC_OMITTED[path], 'public omission identity: '+path)
    require(path not in current, 'excluded private record reintroduced: '+path)
    return True


# A documentation-link correction retains its exact original scientific prose.
PUBLIC_DOCUMENT_SNAPSHOTS = {
    'experiments/attachment_v2/RESULTS.md': 'experiments/attachment_v2/historical-documents/a658408061a1233406cde3c98acf322dbb0c73e98d43b6a4b0fed20854ecea2b.txt'
}


def seal(create=False):
    manifest = ROOT/'manifest.json'
    require(digest(manifest) == HISTORICAL_SHA256, 'historical manifest bytes')
    saved = json.loads(manifest.read_text())
    require(saved['schema'] == 'folds.attachment-v2.manifest/1', 'manifest schema')
    current = inventory()
    for path, sha in saved['sha256'].items():
        if public_omission(path, sha, current):
            continue
        if path in PUBLIC_DOCUMENT_SNAPSHOTS:
            require(current.get(PUBLIC_DOCUMENT_SNAPSHOTS[path]) == sha, 'historical document bytes: '+path)
            continue
        if path not in SUPERSEDED:
            require(current.get(path) == sha, 'historical delivery/dependency hash or inventory mismatch: '+path)
    receipt = ROOT/'verifier-manifest.json'
    payload = dict(schema='folds.attachment-v2.verifier-manifest/1',
                   historical_manifest_sha256=HISTORICAL_SHA256, sha256=current)
    if create:
        semantic_products()
        write(receipt, payload)
    else:
        require(json.loads(receipt.read_text()) == payload, 'current verifier hash or inventory mismatch')
    return dict(files=len(current), historical_sha256=digest(manifest),
                verifier_sha256=digest(receipt), checked=True)


def main():
    p = argparse.ArgumentParser(__doc__); p.add_argument('--write', action='store_true')
    args = p.parse_args(); print(json.dumps(seal(args.write), indent=2))

if __name__ == '__main__':
    main()
