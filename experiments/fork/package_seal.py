"""Current package bytes and exact historical bytes; no numerical re-signing.

The local interpreter and manifest implementation are trusted, as in seal.py.
Only the fixed old package may use the archived source substitution table.
"""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BINDING = 'package-binding.json'
LEGACY_SHA = 'c2a25e2ff9f90a52da63a44ec82fa860f5196a8d15ecfe8d3e2edff8d25dc6d6'
REPLACED = {'experiments/fork/SOURCE-BOUNDARY.md': '96b0b5e6f018c1d6bcd445539a8b128d70c8e9a7c941d3265ce05f2aa759ac16', 'experiments/fork/VERIFICATION.md': '1fd8e4c97007ef5bd810b6f98e42a8771f707ddd6a01eb99845cedf8b74d0c64', 'experiments/fork/isolation.py': 'd598995b87a06624ea2425a7467319d4f2e2e117520baa2e38a2961263ee9a4d', 'experiments/fork/test_integrity.py': 'f2174f1b2ac9df249d10a43be3ccb6d3fe83c57e8ddf8f09111e1067286600fd', 'experiments/fork/test_isolation.py': '71b5b16bf119c83de41196b47910299154f39696f6af67fb7a8f41ecfcbc0a9c', 'experiments/fork/test_ownership.py': '5fbfe02e38b0dfc01dd1fd916c0618c1e5f3f0ec3375fc52c71b7586645c2812', 'experiments/fork/seal.py': '44adcaa6b67eb699b2c0fff4502d5cc75490345a985d61d359d8dfebcca215bf'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# Finite, pinned metadata projection. No archive, solver, input, trial, figure,
# numerical receipt or physical dependency may use this path. Reintroduction of
# an excluded record is rejected even if a current package binding is rewritten.
PUBLIC_OMITTED = {'experiments/fork/VERIFICATION.md': ('1fd8e4c97007ef5bd810b6f98e42a8771f707ddd6a01eb99845cedf8b74d0c64',
                                      'experiments/fork/historical-sources/1fd8e4c97007ef5bd810b6f98e42a8771f707ddd6a01eb99845cedf8b74d0c64.txt'),
 'experiments/fork/evidence/current-review-01.md': ('99a1484efdf9837af62f1e0a4b9e7f3a58ea38c5d304f4a51ba07d76373db782',
                                                    'experiments/fork/evidence/current-review-01.md'),
 'experiments/fork/evidence/current-review-02.md': ('22d6fb0278bb54447a2879cc24c8a0d87074b7837d53cccf9f5ca5297f242bb1',
                                                    'experiments/fork/evidence/current-review-02.md'),
 'experiments/fork/evidence/git-free.json': ('54d27c74b28afbaff6de8d11bed7cee3e76fa7bb004594c4736dc9090e82668b',
                                             'experiments/fork/evidence/git-free.json'),
 'experiments/fork/evidence/owner-gate.log': ('5814581598281d199333896bc8d4190169a0ef70c5b4808053e22c20970d394c',
                                              'experiments/fork/evidence/owner-gate.log'),
 'experiments/fork/evidence/owner-probe.log': ('bb8069bada92f236d2c58354547c762ad578b94d4f644bf69f322520e58c1dad',
                                               'experiments/fork/evidence/owner-probe.log'),
 'experiments/fork/evidence/owner-probe.py': ('b7006ec58f6bc9a687beadc011668131aa7a1a5f588d164442ec804fb017fee2',
                                              'experiments/fork/evidence/owner-probe.py'),
 'experiments/fork/evidence/owner-shape.log': ('32c752650180859133c3e14cea8aff94753b54baf8e70bf7c92d718e6a5584f4',
                                               'experiments/fork/evidence/owner-shape.log'),
 'experiments/fork/evidence/owner-shape.py': ('350ca12e48092ec108f886af5c86fe0ab885c25ed436361efed91e240ab04e74',
                                              'experiments/fork/evidence/owner-shape.py'),
 'experiments/fork/evidence/prior-review-01.md': ('dba9a2a79867957cdf08dc36728ae0559340afacfe6223b0097c18b0c3a9fb97',
                                                  'experiments/fork/evidence/prior-review-01.md'),
 'experiments/fork/evidence/prior-review-02.md': ('20da5a7afeb893095293614715e3b5c724950f322ebd13c23ae313b3de45d1dd',
                                                  'experiments/fork/evidence/prior-review-02.md'),
 'experiments/fork/evidence/prior-review-03.md': ('9001d783faa2295c547553bdf943145019192e4989b633a62418b4eaa8d963ee',
                                                  'experiments/fork/evidence/prior-review-03.md'),
 'experiments/fork/evidence/pytest-fork-r1-initial.log': ('2f680edd4f08ee77a60eb100a3b987ea254c097157422134afddd145c58f0d0d',
                                                          'experiments/fork/evidence/pytest-fork-r1-initial.log'),
 'experiments/fork/evidence/pytest-fork-r1.log': ('a5ca8fb29cc4b23f31c7617a30a1e8af98de1535ef6262b1255bfab631420058',
                                                  'experiments/fork/evidence/pytest-fork-r1.log'),
 'experiments/fork/evidence/pytest-fork-r2.log': ('5d4d80164e06f974da0ea862afb5763f8fac0cb70baf58a14a715e8c0d84bb8e',
                                                  'experiments/fork/evidence/pytest-fork-r2.log'),
 'experiments/fork/evidence/pytest-fork.log': ('bffa2d09881606deb5ee6cb59d7e086fc2137cca641cda73b1069b0b4acc3da2',
                                               'experiments/fork/evidence/pytest-fork.log'),
 'experiments/fork/evidence/pytest-research.log': ('83994537212e3a7520740b7daefd82e2d213f7d1f835039fc957a635b9f027db',
                                                   'experiments/fork/evidence/pytest-research.log'),
 'experiments/fork/evidence/shape-rechecked.log': ('32c752650180859133c3e14cea8aff94753b54baf8e70bf7c92d718e6a5584f4',
                                                   'experiments/fork/evidence/shape-rechecked.log'),
 'experiments/fork/evidence/source-isolation-fork.log': ('9fefcb7360b2e40f74ce79d0629a59939b48b54d3af60d67123830ac1ea120f3',
                                                         'experiments/fork/evidence/source-isolation-fork.log'),
 'experiments/fork/evidence/source-isolation-history.json': ('f0f8c55886e8ece06568b364656d7214a7ab5a1a176eac436622abae74a1c0ba',
                                                             'experiments/fork/evidence/source-isolation-history.json'),
 'experiments/fork/evidence/source-isolation-observations.json': ('379c4e7a6a22daca9702c83147f32872aecf1345a54866e57b2428a11cb5e3f3',
                                                                  'experiments/fork/evidence/source-isolation-observations.json'),
 'experiments/fork/evidence/source-isolation-research.log': ('b790f5d65d997b5c1a2e3909290ac1d5e9d0b7d648b572c6e0be33acee96c6ae',
                                                             'experiments/fork/evidence/source-isolation-research.log'),
 'experiments/fork/evidence/source-isolation.log': ('982d0e5f7a9249e063c7cfa38f58d55dc0334537151b5dd3af0134ab72d2d8ee',
                                                    'experiments/fork/evidence/source-isolation.log'),
 'experiments/fork/evidence/source-ownership.log': ('b3233adb1a2c3948805692142cbe6280ff2cb74507780fe7b7d533a9d4674d4f',
                                                    'experiments/fork/evidence/source-ownership.log'),
 'experiments/fork/evidence/verification-summary.json': ('63391077c8510e8bf19e1614e362e8114a58ced062bdd7100b4219a2c79e7599',
                                                         'experiments/fork/evidence/verification-summary.json')}
REPLACED['experiments/fork/README.md'] = '5c95be5bda914a9cfda0b65fc3fed21621a9d77805c645342197c7858068fbd7'


def public_omission(name, digest):
    if name not in PUBLIC_OMITTED:
        return False
    expected, absent = PUBLIC_OMITTED[name]
    require(digest == expected, 'public omission identity: '+name)
    require(not (REPO/absent).exists(), 'excluded private record reintroduced: '+name)
    return True


def historical():
    require(sha(HERE/'manifest.json') == LEGACY_SHA, 'unrecognized historical manifest')
    old = json.loads((HERE/'manifest.json').read_text())
    require(old['schema'] == 'fork.manifest/1', 'historical schema')
    for name, digest in old['files'].items():
        if public_omission(name, digest):
            continue
        if name in REPLACED:
            require(digest == REPLACED[name], 'historical source identity')
            path = HERE/'historical-sources'/(digest+'.txt')
        else:
            path = REPO/name
        require(sha(path) == digest, 'historical bytes changed: '+name)
    require(set(REPLACED) <= set(old['files']), 'historical replacement inventory')
    for name, digest in old['dependencies'].items():
        require(sha(REPO/name) == digest, 'historical dependency changed: '+name)
    for dataset in ('v1', 'dense-step', 'small-v2', 'planar-v1'):
        receipt = json.loads((HERE/'data'/dataset/'verification.json').read_text())
        require(receipt['status'] == 'passed', 'historical receipt status')
        if dataset != 'planar-v1':
            require(receipt['deep'] is True, 'historical receipt depth')
        for name, digest in receipt['verification_code_sha256'].items():
            require(old['files'].get('experiments/fork/'+name) == digest,
                    'historical audit source identity: '+name)
    return old


def snapshot():
    old = historical()
    files = {}
    for path in sorted(HERE.rglob('*')):
        if '__pycache__' in path.parts:
            continue
        require(not path.is_symlink(), 'package symlink: '+str(path))
        if path.is_file() and path != HERE/BINDING:
            files[str(path.relative_to(REPO))] = sha(path)
    return dict(schema='fork.package-bytes/1', historical_manifest_sha256=LEGACY_SHA,
                files=files, dependencies=old['dependencies'],
                scope='Public package bytes with finite pinned workflow-record omissions; all historical numerical bytes, audits and dependencies retain their exact old version.')


def verify():
    expected = json.loads((HERE/BINDING).read_text())
    require(expected == snapshot(), 'current package bytes changed')
    return expected


def write():
    # This creates only a package byte binding, never a numerical receipt.
    record = snapshot()
    (HERE/BINDING).write_text(json.dumps(record, indent=2)+'\n')
    verify()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    if args.write:
        write()
    else:
        verify()
    print('current package bytes verified; historical numerical audit version retained')
