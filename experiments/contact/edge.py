"""Independent static recheck of named edge frames; never a path claim."""

import argparse
import hashlib
from pathlib import Path
import time
import numpy as np
from folds.mesh import ring
from folds.history import load
from folds.contact_geometry import triangle_distance
from experiments.ear.collision import spatial_certificate
from .run import REPO, write_json


def minimum_gap(P, F):
    """All nonincident pairs, AABB-pruned against a decreasing upper bound.

    This is a measured float64 distance, NOT a conservative CCD lower bound.
    """
    T = P[F]
    lo, hi = T.min(1), T.max(1)
    best = float("inf")
    pair = None
    witness = None
    for i in range(len(F) - 1):
        js = np.arange(i + 1, len(F))
        delta = np.maximum(0, np.maximum(lo[i] - hi[js], lo[js] - hi[i]))
        js = js[(delta * delta).sum(1) <= best * best]
        js = js[~np.any(F[js, :, None] == F[i, None, :], axis=(1, 2))]
        if not len(js):
            continue
        a = np.broadcast_to(T[i], (len(js), 3, 3))
        d, wa, wb = triangle_distance(a, T[js])
        k = int(d.argmin())
        if d[k] < best:
            best = float(d[k])
            pair = [int(i), int(js[k])]
            witness = [wa[k].tolist(), wb[k].tolist()]
    return dict(measured_minimum_gap=best, face_pair=pair, barycentric=witness)


def audit_edge(out):
    path = REPO / "experiments/edge/data/v1/runs/area-p16-b10"
    arrays, meta = load(path)
    mesh = ring(**meta["config"]["mesh"])
    report = []
    for i in [2, 3, 4]:
        start = time.perf_counter()
        P = arrays["P"][i]
        T = P[mesh.F]
        normal = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        certificate = spatial_certificate(mesh, P)
        report.append(
            dict(
                frame=i,
                q=meta["frames"][i]["load"],
                downward_face_ids=np.flatnonzero(normal[:, 2] < 0).tolist(),
                static_certificate=certificate,
                **minimum_gap(P, mesh.F),
                seconds=time.perf_counter() - start,
                interpretation="static_no_intersection"
                if certificate["status"] == "certified_no_intersection"
                else "unresolved",
                path_status="not_assessed",
                physical_contact="not_modeled",
            )
        )
    data = dict(
        source=str(path.relative_to(REPO)),
        sha256=hashlib.sha256((path / "history.npz").read_bytes()).hexdigest(),
        checker_sha256=hashlib.sha256(
            (REPO / "experiments/ear/collision.py").read_bytes()
        ).hexdigest(),
        frames=report,
    )
    if out is not None:
        out = Path(out)
        if out.exists():
            raise FileExistsError("edge report exists; choose a new output")
        write_json(out, data)
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    audit_edge(a.out)
