"""Independent archive audit: recompute energies, gradients, geometry and spectra."""
import json
import hashlib
from pathlib import Path
import numpy as np
from scipy.linalg import eigh
from .mesh import Mesh
from .energy import Sheet
from .history import load, rim_observation
from .geometry import projection_certificate
from .stability import height_hessian, energy_curvature, height_state


def verify_history(path):
    arrays, meta = load(path)
    boundaries = {k.removeprefix("boundary_"): v for k, v in arrays.items() if k.startswith("boundary_")}
    angles = arrays["material_angles"]
    m = Mesh(arrays["X"], arrays["F"], arrays["fixed"], arrays["fixed_positions"], boundaries,
             angles if len(angles) else None)
    sheet = Sheet(m, meta["config"]["beta"])
    n = len(meta["frames"])
    for key, shape in {"P": (n, len(m.X), 3), "initial": (n, len(m.X), 3),
                       "gradient": (n, len(m.X), 3), "face_lambda": (n, len(m.F))}.items():
        if arrays[key].shape != shape:
            raise ValueError(f"frame count/shape mismatch: {key}")
    if {k for k in arrays if k.startswith("iteration_trace_")} != {f"iteration_trace_{i}" for i in range(n)}:
        raise ValueError("iteration trace frame count mismatch")
    errors, spectrum_errors, failures = [], [], []
    for i, frame in enumerate(meta["frames"]):
        P, lam = arrays["P"][i], arrays["face_lambda"][i]
        es, eb, grad = sheet.evaluate(P, lam)
        np.testing.assert_array_equal(P[m.fixed], m.fixed_positions)
        np.testing.assert_allclose(grad, arrays["gradient"][i], atol=2e-13, rtol=1e-10)
        if "solver" in frame:
            stop = frame["solver"]
            np.testing.assert_allclose([es, eb], [stop["energy_stretch"], stop["energy_bend"]], atol=1e-14, rtol=1e-10)
            force = float(np.max(np.abs(grad[m.free])))
            assert abs(force-stop["free_gradient_inf"]) < 1e-12
            assert stop["force_converged"] == (force <= stop["options"]["gradient_accept"])
            if not stop["force_converged"]:
                failures.append({"frame": i, "g": frame["g"], "kind": "force_not_converged"})
        obs = rim_observation(m, P, meta["config"].get("visibility_threshold", 1e-3))
        for key, actual in obs.items():
            recorded = frame["observation"][key]
            if isinstance(actual, float):
                np.testing.assert_allclose(actual, recorded, atol=1e-12, rtol=1e-10)
            elif actual != recorded:
                raise ValueError(f"observation mismatch: {key}")
        state = frame.get("stability", "not_assessed")
        if state != frame["validity"]["stability"]:
            raise ValueError("stability declaration mismatch")
        if state in {"negative_height_curvature", "positive_height_curvature", "unresolved_near_zero"} and "energy_curvature" not in frame:
            raise ValueError("curvature stability declaration requires spectrum/difference evidence")
        if np.max(np.abs(P[:, 2])) > 1e-13 and state != "not_assessed":
            raise ValueError("nonplanar stability must remain unassessed")
        geometry = projection_certificate(m, P)
        assert geometry["status"] == frame["geometry"]["status"]
        if geometry["status"] != "certified_no_intersection":
            failures.append({"frame": i, "g": frame["g"], "kind": "intersection_certificate_unavailable"})
        if "energy_curvature" in frame:
            with np.load(Path(path)/"spectrum.npz", allow_pickle=False) as data:
                if len(data["eigenvectors"]) != n or len(data["eigenvalues"]) != n:
                    raise ValueError("spectrum frame count mismatch")
                vectors, values = data["eigenvectors"][i], data["eigenvalues"][i]
            np.testing.assert_allclose(values, frame["eigenvalues"], atol=1e-14)
            H = height_hessian(sheet, P, lam)
            if (values.ndim != 1 or not 1 <= len(values) <= H.shape[0] or
                    vectors.shape != (H.shape[0], len(values)) or
                    not np.isfinite(values).all() or not np.isfinite(vectors).all() or
                    np.any(np.diff(values) < 0)):
                raise ValueError("invalid or unordered low spectrum")
            # Do not trust eigenpair residuals as proof that negative modes were
            # not omitted. Re-diagonalize H, using a driver distinct from the
            # producer's evr, and compare the whole requested lowest spectrum.
            lowest = eigh(H.toarray(), eigvals_only=True,
                          subset_by_index=(0, len(values)-1), driver="evx")
            if not np.allclose(values, lowest, atol=1e-11, rtol=1e-8):
                raise ValueError("saved spectrum is not the lowest spectrum of reconstructed H")
            spectrum_errors.append(float(np.max(np.abs(values-lowest))))
            assert np.max(np.linalg.norm(H @ vectors-vectors*values, axis=0)) < 1e-10
            np.testing.assert_allclose(vectors.T @ vectors, np.eye(len(values)), atol=1e-10)
            target = values[0]
            if state != height_state(lowest[0]):
                raise ValueError("height curvature stability label mismatch")
            rows = energy_curvature(sheet, P, lam, vectors[:, 0],
                                    tuple(r["epsilon"] for r in frame["energy_curvature"]))
            for actual, recorded in zip(rows, frame["energy_curvature"]):
                np.testing.assert_allclose(actual["curvature"], recorded["curvature"], atol=1e-9, rtol=1e-5)
                np.testing.assert_allclose([actual["plus_delta"], actual["minus_delta"]],
                                           [recorded["plus_delta"], recorded["minus_delta"]], atol=1e-16, rtol=1e-7)
            fd = rows[-1]["curvature"]
            # Absolute cancellation floor + relative accuracy away from zero.
            assert abs(fd-target) < 1e-7+abs(target)*1e-4
            errors.append(abs(fd-target))
    return {"path": str(path), "frames": len(meta["frames"]),
            "max_energy_curvature_error": max(errors, default=None),
            "max_low_spectrum_error": max(spectrum_errors, default=None),
            "known_limitations": failures}


def verify_tree(root, destination=None):
    reports = [verify_history(p.parent) for p in sorted(Path(root).rglob("history.json"))]
    if not reports:
        raise ValueError("no archives found")
    probes = []
    for path in sorted(Path(root).rglob("restart-*/history.json")):
        _, meta = load(path.parent)
        probe = meta["extra"].get("future_frame_reproduction_probe_only")
        if probe is None:
            continue
        beta, g = meta["config"]["beta"], meta["config"]["g"]
        source = meta["extra"]["legacy_source"]
        from .provenance import LEGACY_LOADING
        if source["config"].get("loading") != LEGACY_LOADING:
            raise ValueError("probe source is not the legacy loading protocol")
        from .mesh import ring, ring_growth
        source_mesh = ring(**source["config"]["mesh"])
        assert source["config"]["beta"] == beta and source["target_g"] == g
        j, k = source["target_frame"], source["successor_frame"]
        assert k == j+1 and source["config"]["growth"][j] == g
        assert source["config"]["growth"][k] == source["successor_g"] > g
        with np.load(path.parent.parent/f"legacy-probe-{beta:g}-{g:g}.npz", allow_pickle=False) as data:
            np.testing.assert_array_equal(data["X"], source_mesh.X)
            np.testing.assert_array_equal(data["F"], source_mesh.F)
            np.testing.assert_array_equal(data["face_lambda"], ring_growth(source_mesh, g, source["config"]["mesh"]["r0"]))
            m = source_mesh
            sheet = Sheet(m, beta)
            before, after, lam = data["before"], data["after"], data["face_lambda"]
            np.testing.assert_array_equal(before[:, :2], after[:, :2])
            source_dir = Path(root)/"legacy"/f"beta-{beta:.8g}"
            if source_dir.exists():
                for name, digest in source["history_sha256"].items():
                    if hashlib.sha256((source_dir/name).read_bytes()).hexdigest() != digest:
                        raise ValueError("legacy source hash mismatch")
                source_arrays, source_meta = load(source_dir)
                assert source_meta["config"] == source["config"]
                np.testing.assert_array_equal(before, source_arrays["P"][j])
                np.testing.assert_array_equal(data["successor"], source_arrays["P"][k])
            z = data["successor"][:, 2]
            expected_z = z*(.001/np.std(z[m.boundaries["outer"]]))
            np.testing.assert_array_equal(after[:, 2], expected_z)
            np.testing.assert_array_equal(before[m.fixed], m.fixed_positions)
            np.testing.assert_array_equal(after[m.fixed], m.fixed_positions)
            delta = sum(sheet.evaluate(after, lam)[:2])-sum(sheet.evaluate(before, lam)[:2])
            np.testing.assert_allclose(delta, probe["delta_energy"], atol=1e-16, rtol=1e-8)
            probes.append({"beta": beta, "g": g, "recomputed_delta_energy": delta,
                           "energy_decreased": bool(delta < 0)})
    report = {"schema": "folds.verification/1", "archives": reports, "owner_probes": probes,
              "total_frames": sum(r["frames"] for r in reports), "numerical_audit": "passed"}
    if destination:
        Path(destination).write_text(json.dumps(report, indent=2)+"\n")
    return report
