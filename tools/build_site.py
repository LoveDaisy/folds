#!/usr/bin/env python3
"""Copy a reviewed static allowlist; no solver, git, npm or network required."""
import argparse
from html import escape
import json
from pathlib import Path, PurePosixPath
import shutil

from check_snapshot import ROOT, check
from story_media import build_media

DIRECTORY_INDEXES = ['experiments/ear/figures/index.html']


def site_files():
    record = json.loads((ROOT/'tools/site-files.json').read_text())
    if record['schema'] != 'folds.static-files/1':
        raise ValueError('unsupported site allowlist')
    names = record['files']
    if names != sorted(set(names)):
        raise ValueError('site allowlist must be sorted and unique')
    for name in names:
        path = PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or any(part.startswith('.') for part in path.parts):
            raise ValueError('unsafe site path: '+name)
        if not (ROOT/name).is_file() or any((ROOT/Path(*path.parts[:i])).is_symlink() for i in range(1, len(path.parts)+1)):
            raise ValueError('missing or symlink site file: '+name)
    return names


def build(out):
    check()  # Byte/privacy gate against the public inventory, not a science audit.
    names = site_files()
    out = out.resolve()
    if out == ROOT or ROOT in out.parents and not out.is_relative_to(ROOT/'outputs'):
        raise ValueError('in-repository output must be under outputs/')
    if out.exists() and any(out.iterdir()):
        raise ValueError('output must be absent or empty; choose a new directory')
    out.mkdir(parents=True, exist_ok=True)
    for name in names:
        target = out/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT/name, target)
    for name in DIRECTORY_INDEXES:
        directory = str(PurePosixPath(name).parent)
        links = [n for n in names if str(PurePosixPath(n).parent) == directory]
        body = '\n'.join(f'<li><a href="{escape(PurePosixPath(n).name)}">{escape(PurePosixPath(n).name)}</a></li>' for n in links)
        (out/name).write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                              '<meta name="viewport" content="width=device-width,initial-scale=1">'
                              '<title>局部附着 · 原图版</title><h1>局部附着 · 原图版</h1><ul>'+body+'</ul></html>')
    generated = build_media(out)
    (out/'.nojekyll').write_text('')
    print(json.dumps(dict(status='built', files=len(names)+1+len(DIRECTORY_INDEXES)+generated,
                          bytes=sum(p.stat().st_size for p in out.rglob('*') if p.is_file()))))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--out', type=Path, default=ROOT/'outputs/site')
    build(parser.parse_args().out)
