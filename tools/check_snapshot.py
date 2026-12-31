#!/usr/bin/env python3
"""Verify the public file inventory without git or scientific dependencies.

This is a byte/packaging check, never a numerical audit or a rights certificate.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT/'docs/public-snapshot.json'
IGNORED_DIRS = {'.git', '.venv', '__pycache__', '.pytest_cache', 'scratchpad', 'outputs'}
PRIVATE_PATH = re.compile(rb'/(?:Users|home)/[^\s"\'<>]+|[A-Z]:\\Users\\')
PRIVATE_KEY = re.compile(rb'-----BEGIN (?:OPENSSH|RSA|EC) PRIVATE KEY-----')


def file_paths():
    for path in sorted(ROOT.rglob('*')):
        relative = path.relative_to(ROOT)
        if any(part in IGNORED_DIRS or part.endswith('.egg-info') for part in relative.parts):
            continue
        if path.name == '.DS_Store' or path.suffix == '.pyc' or path == MANIFEST:
            continue
        if path.is_symlink():
            raise ValueError('unexpected symlink: '+relative.as_posix())
        if path.is_file():
            yield path


def array_headers(path):
    count = 0
    with zipfile.ZipFile(path) as archive:
        if archive.comment:
            raise ValueError('unexpected NPZ archive comment')
        for entry in archive.infolist():
            if '/' in entry.filename or not entry.filename.endswith('.npy'):
                raise ValueError('unexpected NPZ member name')
            with archive.open(entry) as stream:
                if stream.read(6) != b'\x93NUMPY':
                    raise ValueError('invalid NPY magic')
                version = stream.read(2)
                fmt = '<H' if version[0] == 1 else '<I'
                size = struct.unpack(fmt, stream.read(struct.calcsize(fmt)))[0]
                header = ast.literal_eval(stream.read(size).decode().strip())
                if 'O' in str(header['descr']):
                    raise ValueError('object/pickle array is not public numeric evidence')
            count += 1
    return count


def check(arrays=False):
    raw = MANIFEST.read_bytes()
    if PRIVATE_PATH.search(raw) or PRIVATE_KEY.search(raw):
        raise ValueError('private machine path/key pattern in manifest')
    record = json.loads(raw)
    if record['schema'] != 'folds.public-snapshot/1':
        raise ValueError('unsupported snapshot schema')
    expected = record['files']
    current = {p.relative_to(ROOT).as_posix():p for p in file_paths()}
    if set(current) != set(expected):
        raise ValueError('inventory differs: missing='+str(sorted(set(expected)-set(current)))+
                         '; unexpected='+str(sorted(set(current)-set(expected))))
    npz = members = total = 0
    for name, path in current.items():
        data = path.read_bytes()
        if len(data) != expected[name]['bytes'] or hashlib.sha256(data).hexdigest() != expected[name]['sha256']:
            raise ValueError('bytes differ: '+name)
        if PRIVATE_PATH.search(data) or PRIVATE_KEY.search(data):
            raise ValueError('private machine path/key pattern: '+name)
        if arrays and path.suffix == '.npz':
            members += array_headers(path)
            npz += 1
        total += len(data)
    print(json.dumps(dict(status='passed', scope='inventory, bytes and narrow private-path/key scan',
                          files=len(current), bytes=total, npz_headers=npz,
                          array_headers=members, numerical_audit=False)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--arrays', action='store_true', help='inspect numeric NPZ headers without loading arrays')
    check(parser.parse_args().arrays)
