"""Write-time byte binding for fresh runs; semantic verification is separate."""
import hashlib
import json
from pathlib import Path

FILES = ('history.json', 'history.npz', 'inputs.npz')
SCHEMA = 'folds.attachment-v2.run-bytes/1'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bind_run(path):
    """Called only by run_case after all raw files have been written."""
    path = Path(path)
    payload = dict(schema=SCHEMA, sha256={f: digest(path/f) for f in FILES})
    # Exclusive creation prevents silently re-sealing an existing record.
    with (path/'integrity.json').open('x') as stream:
        stream.write(json.dumps(payload, indent=2, allow_nan=False)+'\n')


def check_run_bytes(path, contract):
    path = Path(path); receipt = path/'integrity.json'
    if contract not in ['folds.attachment-v2/1', 'folds.attachment-v2/2']:
        raise ValueError('run byte integrity contract')
    if contract == 'folds.attachment-v2/1' and not receipt.exists():
        return  # Frozen pre-binding archives keep their original bytes.
    if not receipt.is_file():
        raise ValueError('run byte integrity receipt missing')
    saved = json.loads(receipt.read_text())
    if saved != dict(schema=SCHEMA, sha256={f: digest(path/f) for f in FILES}):
        raise ValueError('run byte integrity mismatch')


def check_source_bytes(path, meta):
    # Select by configuration identity as well as receipt presence, so changing
    # only the source's contract marker cannot bypass its write-time binding.
    if (meta['config'].get('schema') == 'folds.attachment-v2.config/1' or
            (Path(path)/'integrity.json').exists()):
        check_run_bytes(path, meta['extra'].get('contract'))
