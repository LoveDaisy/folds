"""Bind saved evidence and independent checker sources; read-only verification."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from .run import REPO, write_json


def require_assertions(caller_debug):
    """Check the caller's compilation too, including separately optimized modules."""
    if not caller_debug or not __debug__ or sys.flags.optimize:
        raise RuntimeError(
            "contact verification requires assertions; remove -O/-OO and unset "
            "PYTHONOPTIMIZE, then rerun with uv run --locked python "
            "(see experiments/contact/README.md)"
        )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(root):
    code = sorted(
        set(
            list((REPO / "experiments/contact").glob("*.py"))
            + list((REPO / "src/folds").glob("contact*.py"))
            + [
                REPO / "tests/test_contact.py",
                REPO / "experiments/ear/collision.py",
                REPO / "uv.lock",
                REPO / "pyproject.toml",
            ]
            + list((REPO / "tests").glob("test_contact_verification*.py"))
        )
    )
    return dict(
        schema="folds.contact.manifest/1",
        source_sha256={str(p.relative_to(REPO)): digest(p) for p in code},
        files={
            str(p.relative_to(root)): digest(p)
            for p in sorted(root.rglob("*"))
            if p.is_file() and p.name != "manifest.json"
        },
    )


def verify(root, verifier_manifest=None):
    """Check evidence and sources, optionally binding a newer verifier separately."""
    require_assertions(__debug__)
    root = Path(root)
    path = root / "manifest.json"
    saved = json.loads(path.read_text())
    actual = manifest(root)
    if verifier_manifest is not None:
        binding = json.loads(Path(verifier_manifest).read_text())
        if binding["schema"] != "folds.contact.verifier/1":
            raise ValueError("unsupported verifier manifest schema")
        if digest(path) != binding["archive_manifest_sha256"]:
            raise ValueError("archive manifest changed or wrong verifier manifest")
        # Only verifier sources may differ from the frozen archive. In particular,
        # a new sidecar cannot authorize changed simulation or geometry sources.
        verifier_sources = {
            "experiments/contact/seal.py",
            "experiments/contact/audit.py",
        }
        verifier_sources.update(
            str(p.relative_to(REPO))
            for p in (REPO / "tests").glob("test_contact_verification*.py")
        )
        old = saved["source_sha256"]
        new = actual["source_sha256"]
        for name in old.keys() | new.keys():
            if name not in verifier_sources and old.get(name) != new.get(name):
                raise ValueError(f"archived source changed: {name}")
        saved = dict(saved, source_sha256=binding["source_sha256"])
    if saved != actual:
        raise ValueError("evidence or source changed")
    return actual


def main():
    require_assertions(__debug__)
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--write", action="store_true")
    p.add_argument(
        "--verifier-manifest", type=Path,
        help="read-only binding of an archived manifest to current verifier sources",
    )
    a = p.parse_args()
    path = a.root / "manifest.json"
    if a.write:
        if a.verifier_manifest is not None:
            p.error("--verifier-manifest is read-only and cannot be used with --write")
        if path.exists():
            raise FileExistsError("manifest exists; verify or choose a new output")
        write_json(path, manifest(a.root))
    else:
        actual = verify(a.root, a.verifier_manifest)
        print(
            f"verified {len(actual['files'])} files and {len(actual['source_sha256'])} sources"
        )


if __name__ == "__main__":
    main()
