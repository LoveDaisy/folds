"""Exercise real interpreter optimization and the archived/current source boundary."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from experiments.contact import seal
from experiments.contact.audit import audit
from experiments.contact.run import write_json

V1 = REPO / "experiments/contact/data/v1"
V2 = REPO / "experiments/contact/data/v2"
VERIFIER = REPO / "experiments/contact/verification/v2.json"


def run_python(*args, optimize=None, timeout=30):
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    env.pop("PYTHONOPTIMIZE", None)
    if optimize is not None:
        env["PYTHONOPTIMIZE"] = optimize
    return subprocess.run(
        [sys.executable, *map(str, args)], cwd=REPO, env=env,
        capture_output=True, text=True, timeout=timeout,
    )


@pytest.mark.parametrize("module", ["seal", "audit"])
@pytest.mark.parametrize("flags,optimize", [(["-O"], None), (["-OO"], None), ([], "1"), ([], "2")])
@pytest.mark.parametrize("write", [False, True])
def test_optimized_cli_refuses_before_checks_or_writes(tmp_path, module, flags, optimize, write):
    # v1 is a known source mismatch; write mode uses an empty, writable directory.
    root = tmp_path if write else V1
    result = run_python(
        *flags, "-m", f"experiments.contact.{module}", root,
        *(["--write"] if write else []), optimize=optimize,
    )
    assert result.returncode != 0, result.stdout
    assert "requires assertions" in result.stderr
    assert "PYTHONOPTIMIZE" in result.stderr
    assert "verified" not in result.stdout and "audited" not in result.stdout
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("entry", ["seal.main()", "seal.verify(root)", "seal.verify(root, binding)", "audit(root)", "audit(root, write=True)"])
def test_optimized_direct_calls_cannot_bypass_cli_guard(tmp_path, entry):
    code = (
        "from experiments.contact import seal; "
        "from experiments.contact.audit import audit; "
        f"root={str(tmp_path)!r}; binding={str(VERIFIER)!r}; {entry}"
    )
    result = run_python("-O", "-c", code)
    assert result.returncode != 0
    assert "requires assertions" in result.stderr
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("module", ["seal", "audit"])
@pytest.mark.parametrize("optimize", [1, 2])
def test_separately_optimized_module_refuses_in_normal_process(tmp_path, module, optimize):
    # An optimized .pyc/embedded module can run in a process with optimize=0.
    # In audit's case the imported seal helper remains unoptimized, so the entry
    # point must supply its own compile-time __debug__ value to that helper.
    path = REPO / f"experiments/contact/{module}.py"
    namespace = dict(__name__=f"experiments.contact.{module}", __package__="experiments.contact")
    exec(compile(path.read_text(), str(path), "exec", optimize=optimize), namespace)
    with pytest.raises(RuntimeError, match="requires assertions"):
        if module == "audit":
            namespace["audit"](tmp_path, write=True)
        else:
            namespace["verify"](tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_v2_evidence_historical_sources_and_current_verifier():
    actual = seal.verify(V2, VERIFIER)
    saved = json.loads((V2 / "manifest.json").read_text())
    assert actual["files"] == saved["files"]
    assert len(actual["files"]) == 15
    # The archive alone must still reject changed checker sources.
    with pytest.raises(ValueError, match="evidence or source changed"):
        seal.verify(V2)
    with pytest.raises(ValueError, match="wrong verifier manifest"):
        seal.verify(V1, VERIFIER)
    result = run_python("-m", "experiments.contact.seal", V2, "--verifier-manifest", VERIFIER)
    assert result.returncode == 0, result.stderr
    assert "verified 15 files" in result.stdout


def test_v2_full_read_only_audit():
    result = run_python("-m", "experiments.contact.audit", V2, timeout=300)
    import numpy as np
    from experiments.contact.strip import Strip
    strip = Strip(**json.loads((V2 / "config.json").read_text())["strip"])
    differs = False
    for name in ("on", "guard_only", "off"):
        with np.load(V2 / name / "history.npz", allow_pickle=False) as a:
            differs |= not np.array_equal(a["states"], np.array([strip.positions(x) for x in a["angles"]]))
    if differs:
        assert result.returncode != 0
        assert "assert_array_equal(saved, rebuilt)" in result.stderr, result.stderr
        assert "Mismatched elements" in result.stderr, result.stderr
    else:
        assert result.returncode == 0, result.stderr
        assert all(f"audited {name}:" in result.stdout for name in ("on", "guard_only", "off"))
    portable = run_python(
        "-m", "experiments.contact.audit", V2, "--mode", "archive",
        "--verifier-manifest", VERIFIER, timeout=300,
    )
    assert portable.returncode == 0, portable.stderr
    assert all(f"audited {name}:" in portable.stdout for name in ("on", "guard_only", "off"))
    report = json.loads(portable.stdout.splitlines()[-1])
    assert report["strict_replay"] == "not_claimed_by_archive_mode"
    assert report["accepted_paths"] == "recertified_from_archived_XYZ"


@pytest.fixture
def archived_evidence(tmp_path, monkeypatch):
    """Tiny independent archive; never copy or modify delivered result data."""
    repo = tmp_path / "repo"
    for name in (
        "experiments/contact/seal.py", "experiments/contact/audit.py",
        "experiments/contact/run.py", "src/folds/contact.py",
        "tests/test_contact.py", "experiments/ear/collision.py", "uv.lock", "pyproject.toml",
    ):
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"original {name}\n")
    monkeypatch.setattr(seal, "REPO", repo)
    root = tmp_path / "evidence"
    root.mkdir()
    (root / "result.json").write_text('{"value": 1}\n')
    write_json(root / "manifest.json", seal.manifest(root))
    (repo / "experiments/contact/seal.py").write_text("new verifier\n")
    binding = tmp_path / "verifier.json"
    write_json(binding, dict(
        schema="folds.contact.verifier/1",
        archive_manifest_sha256=seal.digest(root / "manifest.json"),
        source_sha256=seal.manifest(root)["source_sha256"],
    ))
    return repo, root, binding


@pytest.mark.parametrize("change", ["evidence", "extra_evidence", "missing_evidence", "manifest", "verifier", "simulation", "geometry_checker"])
def test_changed_bytes_are_rejected(archived_evidence, change):
    repo, root, binding = archived_evidence
    seal.verify(root, binding)
    if change == "evidence":
        (root / "result.json").write_text('{"value": 2}\n')
    elif change == "extra_evidence":
        (root / "extra.json").write_text("{}")
    elif change == "missing_evidence":
        (root / "result.json").unlink()
    elif change == "manifest":
        path = root / "manifest.json"
        path.write_text(path.read_text() + "\n")
    else:
        name = {
            "verifier": "experiments/contact/seal.py",
            "simulation": "src/folds/contact.py",
            "geometry_checker": "experiments/ear/collision.py",
        }[change]
        (repo / name).write_text("changed source\n")
    with pytest.raises(ValueError):
        seal.verify(root, binding)


@pytest.mark.parametrize("name", ["src/folds/contact.py", "experiments/contact/run.py", "experiments/ear/collision.py"])
def test_sidecar_cannot_rebind_non_verifier_sources(archived_evidence, name):
    repo, root, binding = archived_evidence
    (repo / name).write_text("changed simulation or geometry\n")
    data = json.loads(binding.read_text())
    data["source_sha256"] = seal.manifest(root)["source_sha256"]
    write_json(binding, data)
    with pytest.raises(ValueError, match="archived source changed"):
        seal.verify(root, binding)


def test_fresh_manifest_still_checks_all_sources(archived_evidence):
    repo, root, _ = archived_evidence
    write_json(root / "manifest.json", seal.manifest(root))
    seal.verify(root)
    (repo / "experiments/contact/audit.py").write_text("changed verifier\n")
    with pytest.raises(ValueError, match="evidence or source changed"):
        seal.verify(root)


def test_normal_audit_rejects_wrong_simulation_source(tmp_path):
    config = json.loads((V2 / "config.json").read_text())
    config["source_sha256"]["src/folds/contact.py"] = "0" * 64
    write_json(tmp_path / "config.json", config)
    with pytest.raises(AssertionError, match="simulation sources changed"):
        audit(tmp_path, write=True)
    assert not (tmp_path / "audit.json").exists()


def test_normal_audit_rejects_changed_trial_evidence(tmp_path):
    # Link only the numerical witness; alter one transcript without copying a run.
    (tmp_path / "config.json").symlink_to(V2 / "config.json")
    (tmp_path / "on").mkdir()
    (tmp_path / "on/history.npz").symlink_to(V2 / "on/history.npz")
    meta = json.loads((V2 / "on/history.json").read_text())
    meta["trials"][0]["from_state"] += 1
    write_json(tmp_path / "on/history.json", meta)
    with pytest.raises(AssertionError, match="broken state/proposal chain"):
        audit(tmp_path, write=True)
    assert not (tmp_path / "audit.json").exists()


def test_verifier_sidecar_cannot_be_used_to_write(tmp_path):
    result = run_python(
        "-m", "experiments.contact.seal", tmp_path, "--write",
        "--verifier-manifest", VERIFIER,
    )
    assert result.returncode != 0
    assert "read-only" in result.stderr
    assert list(tmp_path.iterdir()) == []
