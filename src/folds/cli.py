"""Local CLI; single-thread BLAS set before importing numerical modules."""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Recomputable discrete growing sheets")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("baseline", "diagnose", "improved"):
        p = sub.add_parser(name)
        p.add_argument("--config", default="configs/ring-v1.json")
        p.add_argument("--out", required=True, help="new directory (never overwrite)")
        if name == "diagnose":
            p.add_argument("--legacy", help="baseline output for owner's independent future-frame probe")
    p = sub.add_parser("compare")
    p.add_argument("--legacy", required=True)
    p.add_argument("--reference", default="data/reference/original-table.json")
    p.add_argument("--out", required=True)
    p = sub.add_parser("plot")
    p.add_argument("path")
    p.add_argument("--out", required=True)
    p = sub.add_parser("verify")
    p.add_argument("path")
    p.add_argument("--out")
    p = sub.add_parser("inspect")
    p.add_argument("path")
    args = parser.parse_args()
    from . import runs
    if args.command in {"baseline", "diagnose", "improved"}:
        config = json.loads(Path(args.config).read_text())
        kwargs = {"legacy": args.legacy} if args.command == "diagnose" else {}
        getattr(runs, args.command)(config, args.out, **kwargs)
    elif args.command == "compare":
        print(json.dumps(runs.compare(args.legacy, args.reference, args.out), indent=2))
    elif args.command == "plot":
        from .plotting import plot_results
        plot_results(args.path, args.out)
    elif args.command == "verify":
        from .verify import verify_tree
        print(json.dumps(verify_tree(args.path, args.out), indent=2))
    else:
        from .history import load
        arrays, metadata = load(args.path)
        print(json.dumps(metadata, indent=2))
        print("arrays:", {key: list(val.shape) for key, val in arrays.items()})


if __name__ == "__main__":
    main()
