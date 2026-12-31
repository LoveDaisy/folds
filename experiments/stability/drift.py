"""Measure fresh-basis versus archived-basis drift without modifying evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform

import numpy as np
import scipy

from . import study


def differences(actual, expected, path=''):
    """List fields rejected by the original numeric comparator."""
    if isinstance(expected, dict):
        return [d for k, v in expected.items() for d in differences(actual[k], v, path+'/'+k)]
    if isinstance(expected, list):
        return [d for i, v in enumerate(expected) for d in differences(actual[i], v, path+'/'+str(i))]
    try:
        study.compare(actual, expected, path)
    except ValueError:
        return [dict(path=path, fresh=actual, archived=expected)]
    return []


def measure(out):
    cfg = json.loads((out/'config.json').read_text())
    rows = []
    for case in cfg['cases']:
        sheet, _, lam, _ = study.source(case, cfg['g'])
        record = json.loads((out/(case+'.json')).read_text())
        with np.load(out/(case+'.npz'), allow_pickle=False) as a:
            for stage in ('source', 'final'):
                P, W = a['P_'+stage], a[stage+'_vectors']
                fresh, V = study.diagnose(sheet, P, lam, cfg)
                archived = record[stage+'_diagnostic']
                replay, _ = study.diagnose(sheet, P, lam, cfg, vectors=W)
                study.compare(replay, archived, case+'/'+stage)
                H = study.analytic_hessian(sheet, P, lam)
                w = np.array(fresh['eigenvalues'])
                # Group only gaps below the existing numerical roundoff scale.
                # Individual projections within these groups have no fixed basis.
                scale = 100*np.finfo(float).eps*np.linalg.norm(H, np.inf)
                groups = np.split(np.arange(len(w)), np.where(np.diff(w) > scale)[0]+1)
                phase = study.phase_tangent(sheet.mesh, P)
                rows.append(dict(case=case, stage=stage,
                    matrix_sha256=hashlib.sha256(H.tobytes()).hexdigest(),
                    eigenvalue_max_delta=float(abs(w-archived['eigenvalues']).max()),
                    archived_vector_residual=float(np.linalg.norm(H@W-W*np.array(archived['eigenvalues']), axis=0).max()),
                    sign_aligned_column_distances=np.minimum(np.linalg.norm(V-W, axis=0), np.linalg.norm(V+W, axis=0)).tolist(),
                    subspace_distance=float(np.linalg.norm(V-W@(W.T@V), 2)),
                    roundoff_clusters=[dict(indices=g.tolist(), archived_projection=float(np.linalg.norm(phase@W[:, g])),
                        fresh_projection=float(np.linalg.norm(phase@V[:, g]))) for g in groups if len(g)>1],
                    old_comparator_failures=differences(fresh, archived), archived_basis_replay='passed'))
                print(case, stage, len(rows[-1]['old_comparator_failures']), flush=True)
    return dict(software=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__),
                threads={k: os.environ.get(k) for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','VECLIB_MAXIMUM_THREADS']},
                producer_manifest_sha256=study.digest(out/'manifest.json'), cases=rows)


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--archive', type=Path, default=study.HERE/'data/v1')
    p.add_argument('--report', type=Path, required=True)
    args = p.parse_args()
    if args.report.exists():
        raise ValueError('report exists; use a new path')
    study.write_json(args.report, measure(args.archive))


if __name__ == '__main__':
    main()
