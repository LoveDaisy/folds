"""Source/file binding plus display-to-NPZ coordinate verification; no -O bypass."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from .run import REPO,SOURCE_NAMES,write_json
from .audit import require


def hashes(paths,base):
    return {p.relative_to(base).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def check_display(root):
    path=root/'display.json'
    if not path.exists():return
    display=json.loads(path.read_text());require(display['schema']=='folds.coil.display/1','display schema')
    for name,d in display['cases'].items():
        case=root/name;c=json.loads((case/'config.json').read_text());m=json.loads((case/'history.json').read_text())
        require(c==d['config'],'display config binding')
        audit=json.loads((case/'audit.json').read_text())
        require(hashlib.sha256((case/'history.npz').read_bytes()).hexdigest()==d['history_sha256'],'display history binding')
        with np.load(case/'history.npz',allow_pickle=False) as z:
            require(np.array_equal(z['X'],d['X']) and np.array_equal(z['F'],d['F']),'display material/topology')
            require(len(d['frames'])==len(m['frames']),'display missing frames')
            for f,source in zip(d['frames'],m['frames'],strict=True):
                require((f['curvature'],f['state'],f['converged'],f['exit'],f['gradient'],f['active'])==
                    (source['curvature'],source['state'],source['force_converged'],source['exit'],source['free_gradient_inf'],source['contact']['active_pairs']),'display provenance')
                expected_faces=sorted(set(i for pair in audit['frames'][m['frames'].index(source)]['geometry']['active'] for i in pair['face_pair'])) if c['response'] else []
                require(f['active_faces']==expected_faces,'display response activation binding')
                require(np.array_equal(f['xyz'],z['states'][f['state']]) if f['converged'] else f['xyz'] is None,
                        'display XYZ changed or failed geometry exposed')


def seal(root,write=False):
    require(__debug__,'seal refuses optimized Python')
    root=Path(root);check_display(root)
    source_paths={REPO/n for n in SOURCE_NAMES}
    source_paths.update((REPO/'experiments/coil').glob('*.py'))
    source_paths.add(REPO/'experiments/coil/viewer.html')
    source_paths.add(REPO/'experiments/coil/check-browser.mjs')
    source_paths.add(REPO/'experiments/ear/collision.py')
    data=dict(schema='folds.coil.manifest/1',sources=hashes(source_paths,REPO),
              files=hashes([p for p in root.rglob('*') if p.is_file() and p.name!='manifest.json'],root))
    target=root/'manifest.json'
    if write:
        require(not target.exists(),'manifest exists; refusing overwrite');write_json(target,data)
    else:require(json.loads(target.read_text())==data,'manifest/source mismatch')
    print(f'verified {len(data["files"])} files and {len(data["sources"])} sources')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--write',action='store_true')
    a=p.parse_args();seal(a.root,a.write)
