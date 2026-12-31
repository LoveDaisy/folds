"""Cheap flat-trial probe; does not forecast folded guard cost or iteration count."""
import argparse
import json
from pathlib import Path
import time
from experiments.overfold.study import write
from experiments.overfold.guard import Guard
from experiments.overfold.policy import semantics
from experiments.frond.study import mesh_for, fields, target
from folds.contact import GuardOptions
from folds.ruffle_patch_v2 import PatchSheet
from folds.ruffle_native_v1 import build, NativePatchSheet
from folds.ruffle_precondition_v1 import metric
from .study import single_thread, HERE


def probe(out, work):
    single_thread()
    require_new = Path(out)
    if require_new.exists():
        raise FileExistsError(require_new)
    run = json.loads((HERE/'spec.json').read_text())
    rows = []
    for n, m in [(96, 28), (144, 42)]:
        t = time.monotonic()
        mesh = mesh_for(**dict(run['mesh'], n=n, m=m))
        _, _, kf = fields(mesh, **run['fields'])
        ref = PatchSheet(mesh, run['kappa']*kf)
        lib, _ = build(work)
        sheet = NativePatchSheet(ref, lib)
        p = mesh.flat()
        lam, _ = target(mesh, .04, run['fields'], **run['growth'])
        setup = time.monotonic()-t
        safety = semantics()
        guard = Guard(mesh.F, len(mesh.X), work, GuardOptions(**safety['guard']),
                      certified_clearance=safety['certified_clearance'])
        t = time.monotonic()
        for _ in range(3):
            guard.certify(p, p)
            sheet.evaluate(p, lam)
        trial = (time.monotonic()-t)/3
        t = time.monotonic()
        metric(sheet, p, lam, False)
        rows.append(dict(n=n, m=m, vertices=len(mesh.X), faces=len(mesh.F),
                         setup_seconds=setup, flat_trial_seconds=trial,
                         metric_seconds=time.monotonic()-t))
    write(out, dict(threads=1, rows=rows,
                    limitation='flat static trial only; folded guards and iteration count can cost more'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    probe(args.out, args.work)
