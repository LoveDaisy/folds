"""Re-run one archived configuration from flat, compare full candidate/state paths."""
import argparse
import json
from pathlib import Path
import numpy as np
from folds.coil import CoilConfig
from .run import run,write_json
from .audit import require


def recompute(reference,out):
    reference,out=Path(reference),Path(out)
    c=json.loads((reference/'config.json').read_text())
    meta=run(out,CoilConfig(**c['sheet']),c['loads'],c['response'],c['maxiter'],c['tolerance'],c['step_cap'])
    original=json.loads((reference/'history.json').read_text())
    with np.load(reference/'history.npz') as a,np.load(out/'history.npz') as b:
        errors={}
        for key in a.files:
            require(a[key].shape==b[key].shape,'path count changed; inspect independent runs')
            errors[key]=float(np.max(abs(a[key]-b[key]))) if a[key].size else 0.
            require(errors[key]<1e-10,'recompute path differs; audit independently before acceptance')
    for data in (meta,original):data.pop('seconds')
    require(meta==original,'recomputed transcript differs')
    result=dict(reference_case=reference.name,model=c['model'],source_sha256=c['source_sha256'],
                max_absolute_array_errors=errors,transcript_equal=True,
                command=f'uv run --locked python -m experiments.coil.recompute {reference.as_posix()} --out outputs/coil-recompute')
    write_json(out/'recompute.json',result)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('reference',type=Path);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();print(recompute(a.reference,a.out))
