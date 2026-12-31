"""Seal this delivery and its shared dependencies; never overwrite an existing seal."""
import argparse
import json
from pathlib import Path
import subprocess
from .run import digest


def main():
    p=argparse.ArgumentParser(__doc__); p.add_argument('--out',type=Path,required=True); a=p.parse_args()
    local=Path(__file__).resolve().parent; repo=local.parents[1]; ear=local.parent/'ear'
    files=[repo/'uv.lock',repo/'pyproject.toml',ear/'manifest.json',ear/'comparison.json']
    files+=list((repo/'src'/'folds').glob('*.py'))
    files+=list(ear.glob('*.py'))+list(ear.glob('*.md'))
    files+=list(local.glob('*.py'))+list(local.glob('*.md'))+[local/'comparison.json']
    files+=[p for folder in ['data','figures'] for p in (local/folder).rglob('*') if p.is_file()]
    result={'schema':'folds.attachment.manifest/1',
            'base_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip(),
            'scope':'all attachment delivery except seal/audit-report; shared sources/lock and ear seal',
            'sha256':{str(p.relative_to(repo)):digest(p) for p in sorted(set(files))}}
    with a.out.open('x') as f: f.write(json.dumps(result,indent=2)+'\n')

if __name__=='__main__': main()
