"""Validate legacy material/model identity before using any frame as evidence."""
import hashlib
from pathlib import Path
import numpy as np
from .history import load
from .mesh import ring, ring_growth


LEGACY_LOADING = "legacy-six-step-noise"


def legacy_inputs(config, root):
    mesh = ring(**config["mesh"])
    result = {}
    for beta in config["betas"]:
        path = Path(root)/f"beta-{beta:.8g}"
        raw, meta = load(path)
        def require(condition, name):
            if not condition:
                raise ValueError(f"incompatible legacy {path.name}: {name}")
        require(meta["config"].get("loading") == LEGACY_LOADING, "loading protocol")
        require(meta["config"]["beta"] == beta, "beta")
        for key, expected in dict(X=mesh.X, F=mesh.F, fixed=mesh.fixed,
                                  fixed_positions=mesh.fixed_positions,
                                  material_angles=mesh.material_angles).items():
            require(np.array_equal(raw[key], expected), key)
        groups = {f"boundary_{k}": v for k, v in mesh.boundaries.items()}
        require({k for k in raw if k.startswith("boundary_")} == set(groups), "boundary groups")
        for key, expected in groups.items():
            require(np.array_equal(raw[key], expected), key)
        n = len(meta["frames"])
        require(n > 0, "empty history")
        for key, shape in {"P": (n, len(mesh.X), 3), "initial": (n, len(mesh.X), 3),
                           "gradient": (n, len(mesh.X), 3), "face_lambda": (n, len(mesh.F))}.items():
            require(raw[key].shape == shape and np.isfinite(raw[key]).all(), key+" shape/finite")
        gs = [f["g"] for f in meta["frames"]]
        require(np.isfinite(gs).all() and np.all(np.diff(gs) > 0), "load ordering")
        require(np.array_equal(gs, meta["config"]["growth"]), "source schedule")
        require(meta["config"]["mesh"] == config["mesh"], "source mesh configuration")
        for i, g in enumerate(gs):
            require(np.array_equal(raw["face_lambda"][i], ring_growth(mesh, g, config["mesh"]["r0"])), "face_lambda")
            require(np.array_equal(raw["P"][i, mesh.fixed], mesh.fixed_positions), "frame fixed positions")
        targets = [.03] if beta == .0002 else [.06] if beta == .0008 else []
        for g in targets:
            ids = np.flatnonzero(np.isclose(gs, g, rtol=0, atol=1e-12))
            require(len(ids) == 1 and ids[0]+1 < n, "target frame / successor unavailable")
            j = int(ids[0])
            require(np.array_equal(raw["face_lambda"][j], ring_growth(mesh, g, config["mesh"]["r0"])), "target frame load")
            require(np.std(raw["P"][j+1, mesh.boundaries["outer"], 2]) > 0, "successor rim amplitude")
        source = {"config": meta["config"], "software": meta["software"],
                  "history_sha256": {name: hashlib.sha256((path/name).read_bytes()).hexdigest()
                                     for name in ("history.json", "history.npz")}}
        result[beta] = (raw, meta, source)
    return result
