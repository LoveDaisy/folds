"""Replay an explicit archived schedule; never silently choose another history."""
import argparse
import json
from pathlib import Path
from .production import execute

if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__)
    p.add_argument('--spec',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--native-dir',type=Path)
    a=p.parse_args()
    execute(a.out,a.native_dir,json.loads(a.spec.read_text()))
