"""Versioned sampling, provenance and current-load-only continuation.

Run as `uv run --locked python -m experiments.ring.study --help`.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from folds.energy import Sheet
from folds.history import History, load
from folds.mesh import ring, ring_growth
from folds.runs import PLANAR, STRICT
from folds.solver import relax
from folds.stability import spectrum, energy_curvature, unstable_perturbation

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
VERSION = "ring.study/1"


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, allow_nan=False)+"\n")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def provenance():
    # Content identity survives checkout, commit, and installation location.
    names = ["src/folds/"+s+".py" for s in
             ("energy", "mesh", "solver", "stability", "history", "geometry")]
    names += ["uv.lock", "experiments/ring/study.py"]
    return {name: digest(REPO/name) for name in names}


def validate_spec(spec):
    if spec["schema"] != VERSION:
        raise ValueError("unsupported study schema")
    ids = [r["id"] for r in spec["runs"]]
    if len(ids) != len(set(ids)) or any(not s or not all(c.isalnum() or c == '-' for c in s) for s in ids):
        raise ValueError("unique safe run IDs required")
    for r in spec["runs"]:
        if "source" in r:
            p = (REPO/r["source"]).resolve()
            if not p.is_relative_to(REPO) or not p.is_dir():
                raise ValueError("source must be an existing in-repository history")
            continue
        gs = np.asarray(r["growth"], float)
        if (len(gs) < 2 or gs[0] != 0 or not np.isfinite(gs).all() or np.any(np.diff(gs) <= 0)
                or not np.isfinite(r["beta"]) or r["beta"] <= 0 or r["perturb_free_rms"] <= 0):
            raise ValueError("invalid growth/beta/perturbation")
        ring(**r["mesh"])


def simulate(run, out):
    mesh = ring(**run["mesh"])
    sheet = Sheet(mesh, run["beta"])
    config = dict(run, schema="folds.config/1", study_schema=VERSION,
                  loading="current-load-negative-curvature-v1", visibility_threshold=.001,
                  growth_definition="exp(g*clip((norm(material_face_centroid)-r0)/(1-r0),0,1)^3)",
                  solver=asdict(STRICT), planar_solver=asdict(PLANAR),
                  eigenpairs=12, cluster_atol=1e-7, cluster_rtol=.05,
                  code_sha256=provenance())
    h = History(mesh, config)
    rng = np.random.default_rng(run["seed"])
    P = mesh.flat()
    evidence = {}
    for i, g in enumerate(run["growth"]):
        lam = ring_growth(mesh, g, run["mesh"]["r0"])
        preflight = None
        perturb = {"status": "continued_nonplanar_branch"}
        before = P.copy()
        if np.std(P[mesh.free, 2]) < .001:
            planar, pg, ps, pt = relax(sheet, P, lam, PLANAR, planar=True)
            if not ps["force_converged"]:
                h.append(planar, before, lam, pg,
                         dict(g=g, solver=ps, failure="planar_preflight_force"), pt)
                break
            values, vectors, residuals = spectrum(sheet, planar, lam, 12)
            prefix = f"p{i}_"
            evidence.update({prefix+"P": planar, prefix+"initial": before,
                             prefix+"gradient": pg, prefix+"trace": pt,
                             prefix+"values": values, prefix+"vectors": vectors})
            preflight = dict(prefix=prefix, solver=ps, eigenvalues=values.tolist(),
                             residuals=residuals.tolist(),
                             energy_curvature=energy_curvature(sheet, planar, lam, vectors[:, 0]))
            P, perturb = unstable_perturbation(sheet, planar, lam, values, vectors, rng,
                                              rms=run["perturb_free_rms"])
            if perturb["status"] == "descent_unresolved":
                h.append(planar, planar, lam, pg,
                         dict(g=g, solver=ps, preflight=preflight, perturbation=perturb,
                              failure="unresolved_negative_descent"), pt)
                break
        initial = P.copy()
        P, grad, stop, trace = relax(sheet, initial, lam, STRICT)
        h.append(P, initial, lam, grad,
                 dict(g=g, solver=stop, preflight=preflight, perturbation=perturb), trace)
        print(f"{run['id']} g={g:.3f} rms={h.records[-1]['observation']['rim_rms']:.6f} "
              f"k={h.records[-1]['observation']['visible_k']} grad={stop['free_gradient_inf']:.2g} "
              f"geometry={h.records[-1]['geometry']['status']}", flush=True)
        if not stop["force_converged"]:
            break
    # Failed histories are evidence too; never continue a failed equilibrium.
    h.save(out)
    np.savez_compressed(Path(out)/"preflight.npz", **evidence)
    return len(h.records)


def run_study(spec_path, out, only=None):
    spec = json.loads(Path(spec_path).read_text())
    validate_spec(spec)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    dest = out/"spec.json"
    if dest.exists() and json.loads(dest.read_text()) != spec:
        raise ValueError("destination already contains a different spec")
    write_json(dest, spec)
    for r in spec["runs"]:
        if "source" in r or (only and r["id"] != only):
            continue
        path = out/"runs"/r["id"]
        if path.exists():
            raise FileExistsError(f"refuse overwrite: {path}; use --only for a fresh run")
        t = time.monotonic()
        simulate(r, path)
        print(f"saved {r['id']} in {time.monotonic()-t:.1f}s", flush=True)


def sources(root):
    root = Path(root)
    spec = json.loads((root/"spec.json").read_text())
    validate_spec(spec)
    for run in spec["runs"]:
        path = REPO/run["source"] if "source" in run else root/"runs"/run["id"]
        yield run, path


def main():
    p = argparse.ArgumentParser(__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("--spec", type=Path, default=HERE/"sampling.json")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--only", help="run exactly one new trajectory from the spec")
    for name in ("build", "verify", "plot"):
        c = sub.add_parser(name)
        c.add_argument("root", type=Path)
    args = p.parse_args()
    if args.command == "run":
        run_study(args.spec, args.out, args.only)
    elif args.command == "build":
        from .analysis import build
        build(args.root)
    elif args.command == "verify":
        from .audit import verify
        verify(args.root)
    else:
        from .figures import plot
        plot(args.root)


if __name__ == "__main__":
    main()
