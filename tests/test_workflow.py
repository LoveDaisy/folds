"""Small complete runs exercise the contract without duplicating the 80x9 baseline."""
import json
from pathlib import Path
import numpy as np
from folds.runs import baseline, improved, validate_config
from folds.history import load
from folds.verify import verify_tree


def test_baseline_and_current_load_workflow(tmp_path):
    config = json.loads(Path("configs/ring-v1.json").read_text())
    config["mesh"].update(n=12, m=2)
    config["betas"] = [.0002]
    config["growth"] = [.03, .06]
    config["improved"]["eigenpairs"] = 8
    baseline(config, tmp_path/"legacy")
    # Improved does not receive a legacy path; it must be independently usable.
    improved(config, tmp_path/"improved")
    arrays, meta = load(tmp_path/"improved/beta-0.0002")
    assert arrays["P"].shape == (2, 36, 3)
    assert all(f["solver"]["force_converged"] for f in meta["frames"])
    np.testing.assert_array_equal(arrays["P"][:, :12, :], np.broadcast_to(arrays["fixed_positions"], (2, 12, 3)))
    audit = verify_tree(tmp_path)
    assert audit["total_frames"] == 4
    assert audit["numerical_audit"] == "passed"


def test_failed_preflight_is_retained_and_not_continued(tmp_path, monkeypatch):
    import pytest
    from folds import runs
    from folds.solver import SolverOptions
    config = json.loads(Path("configs/ring-v1.json").read_text())
    config["mesh"].update(n=12, m=2)
    config["betas"] = [.0002]
    monkeypatch.setattr(runs, "PLANAR", SolverOptions(ftol=0, gtol=1e-14, maxiter=1, gradient_accept=1e-14))
    with pytest.raises(RuntimeError, match="retained"):
        improved(config, tmp_path/"failed")
    arrays, meta = load(tmp_path/"failed/beta-0.0002")
    assert len(meta["frames"]) == 1
    assert not meta["frames"][0]["solver"]["force_converged"]
    assert meta["frames"][0]["validity"]["stability"] == "invalid_planar_preflight"
