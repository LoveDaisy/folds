"""Versioned, pickle-free archives; replay needs only delivery files + NumPy."""
import json
import platform
from pathlib import Path
import numpy as np
import scipy
from . import __version__
from .geometry import projection_certificate

SCHEMA = "folds.history/1"


def rim_observation(mesh, P, threshold=1e-3):
    outer = mesh.boundaries.get("outer")
    if outer is None or mesh.material_angles is None:
        return {"rim_rms": None, "visible_k": None, "reason": "no_material_angle_rim"}
    angles = mesh.material_angles[outer]
    order = np.argsort(angles)
    theta, z = angles[order], P[outer[order], 2]
    # FFT allowed only for uniformly sampled material angles on the whole circle.
    gaps = np.diff(np.r_[theta, theta[0]+2*np.pi])
    rms = float(np.std(z))
    uniform = np.allclose(gaps, 2*np.pi/len(z), atol=1e-10, rtol=1e-8)
    raw_k = int(np.abs(np.fft.rfft(z-z.mean()))[1:].argmax()+1) if uniform else None
    return {"rim_rms": rms, "visible_k": raw_k if rms >= threshold else None,
            "raw_spectral_peak": raw_k, "visibility_threshold": threshold,
            "reason": "uniform_material_angle_fft" if uniform else "nonuniform_angles_no_fft"}


class History:
    def __init__(self, mesh, config):
        self.mesh, self.config = mesh, config
        self.frames, self.initial, self.lambdas, self.gradients, self.records, self.traces = [], [], [], [], [], []

    def append(self, P, initial, lam, grad, record, trace):
        self.frames.append(P.copy())
        self.initial.append(initial.copy())
        self.lambdas.append(lam.copy())
        self.gradients.append(grad.copy())
        record = dict(record)
        record["observation"] = rim_observation(self.mesh, P, self.config.get("visibility_threshold", 1e-3))
        record["geometry"] = projection_certificate(self.mesh, P)
        record["validity"] = {"finite": bool(np.isfinite(P).all()),
                              "fixed_position_error": float(np.max(np.abs(P[self.mesh.fixed]-self.mesh.fixed_positions))) if len(self.mesh.fixed) else 0.,
                              "stability": record.get("stability", "not_assessed"),
                              "contact": "not_modeled"}
        self.records.append(record)
        self.traces.append(trace.copy())

    def save(self, path, extra=None):
        path = Path(path)
        path.mkdir(parents=True, exist_ok=False)
        m = self.mesh
        arrays = dict(X=m.X, F=m.F, fixed=m.fixed, fixed_positions=m.fixed_positions,
                      P=np.array(self.frames), initial=np.array(self.initial),
                      face_lambda=np.array(self.lambdas), gradient=np.array(self.gradients),
                      material_angles=m.material_angles if m.material_angles is not None else np.array([]))
        arrays.update({f"boundary_{k}": np.asarray(v) for k, v in m.boundaries.items()})
        for i, trace in enumerate(self.traces):
            arrays[f"iteration_trace_{i}"] = trace
        np.savez_compressed(path/"history.npz", **arrays)
        meta = {"schema": SCHEMA, "config": self.config, "frames": self.records,
                "software": {"folds": __version__, "python": platform.python_version(),
                             "numpy": np.__version__, "scipy": scipy.__version__},
                "extra": extra or {}}
        (path/"history.json").write_text(json.dumps(meta, indent=2, allow_nan=False)+"\n")


def load(path):
    path = Path(path)
    meta = json.loads((path/"history.json").read_text())
    if meta["schema"] != SCHEMA:
        raise ValueError("unsupported history schema")
    with np.load(path/"history.npz", allow_pickle=False) as data:
        arrays = {k: data[k] for k in data.files}
    return arrays, meta
