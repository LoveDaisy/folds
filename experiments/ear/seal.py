"""Create a new byte manifest after generation; never overwrite an old seal."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    repo=Path(__file__).resolve().parents[2]
    ear=repo/'experiments'/'ear'
    files=[repo/'uv.lock',repo/'pyproject.toml']
    files+=list((repo/'src'/'folds').glob('*.py'))
    files+=list(ear.glob('*.py'))+list(ear.glob('*.md'))
    if (ear/'comparison.json').exists():
        files.append(ear/'comparison.json')
    files+=[p for p in (ear/'data').rglob('*') if p.is_file()]
    files+=[p for p in (ear/'figures').rglob('*') if p.is_file()]
    result={'schema':'folds.ear.manifest/1',
            'base_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip(),
            'scope':'delivery data, sources, figures and shared implementation/lock; audit reports excluded to avoid self-reference',
            'sha256':{str(p.relative_to(repo)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(set(files))}}
    with args.out.open('x') as f:
        f.write(json.dumps(result,indent=2)+'\n')

if __name__=='__main__':
    main()
