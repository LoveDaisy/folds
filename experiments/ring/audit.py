"""Independent reconstruction of inputs, loading, Hessians and browser output."""
import json
from pathlib import Path
import numpy as np
from scipy.linalg import eigh
from folds.energy import Sheet
from folds.history import load
from folds.mesh import ring, ring_growth
from folds.stability import height_hessian, energy_curvature, unstable_perturbation
from folds.verify import verify_history
from .study import sources, write_json, digest, REPO
from .analysis import assemble


def verify_inputs(run, path):
    a, m = load(path)
    c = m["config"]
    mesh = ring(**c["mesh"])
    for key, val in dict(X=mesh.X, F=mesh.F, fixed=mesh.fixed, fixed_positions=mesh.fixed_positions,
                         boundary_inner=mesh.boundaries["inner"], boundary_outer=mesh.boundaries["outer"],
                         material_angles=mesh.material_angles).items():
        np.testing.assert_array_equal(a[key], val)
    for i, f in enumerate(m["frames"]):
        assert f["g"] == c["growth"][i], "load order mismatch"
        np.testing.assert_array_equal(a["face_lambda"][i], ring_growth(mesh, f["g"], c["mesh"]["r0"]))
    if "source" in run:
        return dict(preflights=0, source="immutable_v1_reference")
    for key, value in run.items():
        assert c[key] == value, f"config/spec mismatch: {key}"
    for name, value in c["code_sha256"].items():
        assert digest(REPO/name) == value, f"simulation source changed: {name}"
    assert len(m["frames"]) == len(run["growth"]) or not m["frames"][-1]["solver"]["force_converged"] or "failure" in m["frames"][-1]
    sheet = Sheet(mesh, c["beta"])
    rng = np.random.default_rng(c["seed"])
    n, max_eig_error, max_fd_error = 0, 0., 0.
    with np.load(path/"preflight.npz", allow_pickle=False) as evidence:
        used = set()
        for i, f in enumerate(m["frames"]):
            prev = a["P"][i-1] if i else mesh.flat()
            lam = a["face_lambda"][i]
            if i:
                assert m["frames"][i-1]["solver"]["force_converged"], "continuation from failed force"
                assert "failure" not in m["frames"][i-1]
            assert f["solver"]["options"] == (c["planar_solver"] if f.get("failure") else c["solver"]), "solver options mismatch"
            pf = f.get("preflight")
            if pf is None:
                if f.get("failure") == "planar_preflight_force":
                    np.testing.assert_array_equal(a["initial"][i], prev)
                    continue
                assert np.std(prev[mesh.free, 2]) >= .001, "missing planar diagnostic"
                np.testing.assert_array_equal(a["initial"][i], prev)
                continue
            prefix = pf["prefix"]
            keys = {prefix+k for k in ("P", "initial", "gradient", "trace", "values", "vectors")}
            used |= keys
            p, values, vectors = (evidence[prefix+k] for k in ("P", "values", "vectors"))
            np.testing.assert_array_equal(evidence[prefix+"initial"], prev)
            assert np.max(np.abs(p[:, 2])) == 0 and np.std(prev[mesh.free, 2]) < .001
            np.testing.assert_array_equal(p[mesh.fixed], mesh.fixed_positions)
            es, eb, grad = sheet.evaluate(p, lam)
            np.testing.assert_allclose(grad, evidence[prefix+"gradient"], atol=1e-14)
            ps = pf["solver"]
            assert ps["options"] == c["planar_solver"], "planar solver options mismatch"
            np.testing.assert_allclose([es, eb], [ps["energy_stretch"], ps["energy_bend"]], atol=1e-14, rtol=1e-10)
            force = float(np.max(np.abs(grad[mesh.free])))
            assert force <= ps["options"]["gradient_accept"] and ps["force_converged"]
            assert abs(force-ps["free_gradient_inf"]) < 1e-14
            H = height_hessian(sheet, p, lam)
            lowest = eigh(H.toarray(), eigvals_only=True, subset_by_index=(0, len(values)-1), driver="evx")
            np.testing.assert_allclose(values, lowest, atol=1e-11, rtol=1e-8)
            np.testing.assert_allclose(values, pf["eigenvalues"], atol=1e-14)
            assert np.all(np.diff(values) >= 0)
            np.testing.assert_allclose(vectors.T@vectors, np.eye(len(values)), atol=1e-10)
            residuals = np.linalg.norm(H@vectors-vectors*values, axis=0)
            assert np.max(residuals) < 1e-10
            np.testing.assert_allclose(residuals, pf["residuals"], atol=1e-13)
            fd = energy_curvature(sheet, p, lam, vectors[:, 0])
            for actual, recorded in zip(fd, pf["energy_curvature"], strict=True):
                np.testing.assert_allclose(list(actual.values()), list(recorded.values()), atol=1e-12, rtol=1e-7)
            assert abs(fd[-1]["curvature"]-values[0]) < 1e-7+abs(values[0])*1e-4
            expected, perturb = unstable_perturbation(sheet, p, lam, values, vectors, rng,
                                                      rms=c["perturb_free_rms"])
            np.testing.assert_allclose(a["initial"][i], expected, atol=1e-14, rtol=0)
            assert f["perturbation"] == perturb
            max_eig_error = max(max_eig_error, float(np.max(np.abs(lowest-values))))
            max_fd_error = max(max_fd_error, abs(fd[-1]["curvature"]-values[0]))
            n += 1
        assert used == set(evidence.files), "unused/missing preflight evidence"
    return dict(preflights=n, max_lowest_spectrum_error=max_eig_error, max_energy_difference_error=max_fd_error)


def verify(root):
    root = Path(root)
    reports = []
    for run, path in sources(root):
        report = verify_history(path)
        report.pop("path")  # portable evidence, no checkout-dependent absolute path
        report.update(id=run["id"], **verify_inputs(run, path))
        reports.append(report)
        print(f"audited {run['id']}: {report['frames']} frames, {len(report['known_limitations'])} limitations", flush=True)
    expected, binary = assemble(root)
    actual = json.loads((root/"map.json").read_text())
    assert actual == expected, "derived measurements/index mismatch"
    assert (root/"geometry.bin").read_bytes() == binary, "browser geometry mismatch"
    expected_sources = {r["id"]: p.resolve() for r, p in sources(root)}
    for run in actual["runs"]:
        path = (root/run["archive"]).resolve()
        assert path == expected_sources[run["id"]], "archive back-link mismatch"
        for name, value in run["archive_sha256"].items():
            assert digest(path/name) == value
        assert run["max_position_quantization_error"] < 1e-6
    from .report import collect_statistics
    assert json.loads((root/"statistics.json").read_text()) == collect_statistics(root), "statistics mismatch"
    manifest = json.loads((root/"manifest.json").read_text())
    for name, value in manifest["code_sha256"].items():
        assert digest(REPO/name) == value, f"export/audit source changed: {name}"
    for name, value in manifest["files"].items():
        assert digest(root/name) == value
    result = dict(schema="ring.audit/1", numerical_audit="passed", runs=reports,
                  total_histories=len(reports), total_frames=sum(r["frames"] for r in reports),
                  total_preflights=sum(r["preflights"] for r in reports),
                  browser_bytes=len(binary),
                  max_position_quantization_error=max(r["max_position_quantization_error"] for r in actual["runs"]),
                  artifact_sha256={name: digest(root/name) for name in ("map.json", "geometry.bin", "manifest.json")},
                  limitations="nonplanar stability not assessed; static zero-thickness certificates; no contact or continuous collision check")
    write_json(root/"verification.json", result)
    print(json.dumps({k:v for k,v in result.items() if k != "runs"}, indent=2), flush=True)
    return result
