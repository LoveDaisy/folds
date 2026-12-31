"""Same-q cross initialization, with exact source coordinates and target inputs."""
import argparse
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from folds.history import load
from .model import Config, roster, calibration
from .provenance import cross_identity
from .run import run_case, source_ref, write, REPO


def cross(root, algorithm='coordinate-block-gn-lbfgs-v3', new_base=None, jobs=1):
    root = Path(root); root.mkdir(parents=True, exist_ok=False)
    specs = []; configs = roster()
    for target in ['F05-G10-alt', 'F10-G10-alt', 'F05-G10-back', 'F10-G10-back']:
        case = target[:7]
        for diag, directory, suffix in [('alt', 'v1', ''), ('back', 'diagonal-v1', '-diagonal')]:
            _, _, _, path = cross_identity(target+'-cross-old-'+diag)
            _, meta = load(REPO/path)
            j = next(i for i, r in enumerate(meta['frames']) if r['area_excess'] == .4)
            ref = source_ref(root, 'repository', path, j, 'cross')
            specs.append(dict(name=target+'-cross-old-'+diag, config=configs[target].dictionary(),
                              source=ref, algorithm=algorithm))
            if target.endswith(diag):
                legacy = replace(configs[target], bending='legacy-unweighted-beta')
                specs.append(dict(name=target+'-legacy-cross-old-'+diag, config=legacy.dictionary(),
                                  source=ref, algorithm=algorithm))
        if new_base:
            other = cross_identity(target+'-cross-new-'+('back' if target.endswith('alt') else 'alt'))[1]
            for source in [target, other]:
                available = []
                for candidate in [source, source+'-restart']:
                    path = Path(new_base)/candidate
                    if not path.exists():
                        continue
                    _, meta = load(path)
                    available += [(path, i, r) for i, r in enumerate(meta['frames']) if r['area_excess'] == .4 and r['display_valid']]
                if not available:
                    continue  # missing remains explicit in the original report, never synthesized
                path, j, _ = available[0]
                ref = source_ref(root, 'repository', str(path.resolve().relative_to(REPO)), j, 'cross')
                specs.append(dict(name=target+'-cross-new-'+source.split('-')[-1], config=configs[target].dictionary(),
                                  source=ref, algorithm=algorithm))
    write(root/'study.json', dict(schema='folds.attachment-v2.study/1', calibration=calibration(),
                                 runs=specs, bounded_restart=False))
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(run_case, s['name'], Config(**s['config']),
                               root, s['source'], algorithm) for s in specs]
        for task in as_completed(futures):
            task.result()


def main():
    p = argparse.ArgumentParser(__doc__); p.add_argument('--out', type=Path, required=True)
    p.add_argument('--new-base', type=Path)
    p.add_argument('--algorithm', choices=['scipy-lbfgsb', 'coordinate-block-gn-lbfgs-v3'], default='coordinate-block-gn-lbfgs-v3')
    p.add_argument('--jobs', type=int, choices=range(1,5), default=1)
    args = p.parse_args(); cross(args.out, args.algorithm, args.new_base, args.jobs)

if __name__ == '__main__':
    main()
