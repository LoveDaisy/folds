"""Thin orchestration only: all solving and credentials belong to overfold."""
import argparse
import json
import os
from pathlib import Path
import time

from experiments.overfold.study import simulate, write
from experiments.overfold.audit import replay, independent

HERE = Path(__file__).resolve().parent


def single_thread():
    if any(os.environ.get(k) != '1' for k in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS')):
        raise ValueError('set OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 before Python starts')


def run(out, work):
    single_thread()
    out, work = Path(out), Path(work)
    out.mkdir(parents=True, exist_ok=False)
    work.mkdir(parents=True, exist_ok=False)
    spec = json.loads((HERE / 'spec.json').read_text())
    times = {}
    for name, operation in [
        ('production', lambda: simulate(spec, out / 'narrow', work / 'native')),
        ('full_replay', lambda: replay(out / 'narrow', work / 'verification')),
        ('independent', lambda: independent(out / 'narrow')),
    ]:
        start = time.monotonic()
        operation()
        times[name] = time.monotonic() - start
        write(out / 'timing.json', times)
    from .compare import generate
    generate(out / 'narrow', out / 'comparison')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, required=True, help='new result directory')
    p.add_argument('--work', type=Path, required=True, help='new directory outside delivery for native/replay')
    args = p.parse_args()
    run(args.out, args.work)


if __name__ == '__main__':
    main()
