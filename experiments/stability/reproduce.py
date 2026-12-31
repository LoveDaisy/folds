"""Recheck an archive in independent processes and record thread/binary identity.

No solver trajectory is regenerated. Output must be a new directory. See README.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from .study import ROOT, write_json

# Executed by the selected interpreter so main-repo and worktree environments
# are compared by installed extension bytes, not merely package version labels.
IDENTITY = '''import hashlib,json,platform,numpy,scipy
import numpy._core._multiarray_umath as n
import scipy.linalg._flapack as s
print(json.dumps(dict(python=platform.python_version(), numpy=numpy.__version__, scipy=scipy.__version__,
    numpy_extension_sha256=hashlib.sha256(open(n.__file__,'rb').read()).hexdigest(),
    scipy_lapack_sha256=hashlib.sha256(open(s.__file__,'rb').read()).hexdigest(),
    numpy_blas=numpy.show_config(mode='dicts')['Build Dependencies']['blas'])))'''


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--archive', type=Path, default=ROOT/'experiments/stability/data/v1')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--python', default=sys.executable, help='optional existing same-version interpreter')
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    archive = args.archive.resolve()
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
    identity = json.loads(subprocess.check_output([args.python, '-c', IDENTITY], env=env, cwd=ROOT, text=True))
    runs = []
    for mode, setting in [('readme', None), ('veclib-1', '1')]:
        child_env = env.copy()
        child_env.pop('VECLIB_MAXIMUM_THREADS', None)
        if setting is not None:
            child_env['VECLIB_MAXIMUM_THREADS'] = setting
        report = (args.out/(mode+'.json')).resolve()
        command = [args.python, '-m', 'experiments.stability.study', 'verify', '--out', str(archive), '--report', str(report)]
        with (args.out/(mode+'.log')).open('w') as log:
            result = subprocess.run(command, env=child_env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        runs.append(dict(mode=mode, command=command, returncode=result.returncode,
                         report=report.name, report_sha256=hashlib.sha256(report.read_bytes()).hexdigest() if report.exists() else None))
        write_json(args.out/'processes.json', dict(identity=identity, runs=runs))
        print(mode, result.returncode, flush=True)
        if result.returncode:
            raise SystemExit(result.returncode)


if __name__ == '__main__':
    main()
