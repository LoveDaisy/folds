"""Final file/source inventory; first sealing also checks display semantics."""
import argparse
import json
from pathlib import Path
from .audit import require
from .report import verify_display
from .study import sha,write,HERE,REPO


def inventory(root):
    root=Path(root)
    return dict(files={str(p.relative_to(root)):sha(p) for p in sorted(root.rglob('*')) if p.is_file() and p!=root/'manifest.json'},
                sources={p.name:sha(p) for p in sorted(HERE.iterdir()) if p.suffix in ('.py','.c','.html','.md','.mjs') and p.is_file()})


def seal(root,create=False):
    root=Path(root)
    # Bind the starting inventory, then prove it is exactly the checked snapshot.
    # An end inventory is only a comparison, never the material being signed.
    current=inventory(root);verified=verify_display(root)
    require(all(current['files'].get(n)==h for n,h in verified['files'].items()),'seal evidence snapshot mismatch')
    for n,h in verified['sources'].items():
        p=REPO/n
        if p.parent==HERE:require(current['sources'].get(p.name)==h,'seal source snapshot mismatch')
        require(sha(p)==h,'source changed during sealing')
    require(inventory(root)==current,'files/sources changed during sealing')
    manifest=root/'manifest.json'
    if create:
        require(not manifest.exists(),'refuse resealing an existing archive')
        write(manifest,current)
    else:require(json.loads(manifest.read_text())==current,'file/source seal mismatch')
    return dict(files=len(current['files']),sources=len(current['sources']))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--write',action='store_true');a=p.parse_args();print(seal(a.root,a.write))
