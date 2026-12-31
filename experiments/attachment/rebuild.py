"""Reconstruct the complete bounded study into a NEW directory inside this repo."""
import argparse
import json
from pathlib import Path
from .model import cases
from .run import run_case

STUDY={'schema':'folds.attachment.study/1','matrices':[
    {'directory':'v1','matrix':'primary'},
    {'directory':'restarts-v1','restart_of':'v1'},
    {'directory':'controls-v1','matrix':'controls'},
    {'directory':'control-restarts-v1','restart_of':'controls-v1'},
    {'directory':'diagonal-v1','matrix':'diagonal'},
    {'directory':'diagonal-restarts-v1','restart_of':'diagonal-v1'}]}


def main():
    p=argparse.ArgumentParser(__doc__); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--plot',action='store_true'); a=p.parse_args()
    out=a.out; out.mkdir(parents=True,exist_ok=False); root=out/'data'; root.mkdir()
    for spec in STUDY['matrices']:
        target=root/spec['directory']; target.mkdir()
        if 'restart_of' in spec:
            source=root/spec['restart_of']
            old=json.loads((source/'index.json').read_text())
            names=[x['case'] for x in old['cases'] if not x['frames'][-1]['solver']['force_converged']]
        else: names=list(cases(spec['matrix'])); source=None
        rows=[run_case(cases()[n],target/n,source/n if source else None) for n in names]
        (target/'index.json').write_text(json.dumps({'schema':'folds.attachment.matrix/1','cases':rows},indent=2)+'\n')
    (root/'study.json').write_text(json.dumps(STUDY,indent=2)+'\n')
    from .summarize import summarize
    (out/'comparison.json').write_text(json.dumps(summarize(root),indent=2)+'\n')
    if a.plot:
        from .plot import figures
        figures(root,out/'figures')
    from .audit import audit
    (out/'audit-report.json').write_text(json.dumps(audit(root),indent=2)+'\n')

if __name__=='__main__': main()
