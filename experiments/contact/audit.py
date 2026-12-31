"""Replay all trial decisions, measure gaps, and cross-check independent geometry."""

import argparse
import json
from pathlib import Path
import time
from types import SimpleNamespace
import numpy as np
from scipy.optimize import minimize
from folds.contact import PathGuard, GuardOptions, ContactPenalty
from experiments.ear.collision import spatial_certificate
from .strip import Strip
from .run import write_json, sources
from .edge import minimum_gap, audit_edge
from .intersection import proper_piercing
from .seal import require_assertions, verify, digest


def independent_distance(a, b):
    """Independent convex barycentric QP, used only on separated witnesses."""

    def fun(x):
        delta = x[:3] @ a - x[3:] @ b
        return delta @ delta, np.r_[2 * a @ delta, -2 * b @ delta]

    r = minimize(
        fun,
        np.ones(6) / 3,
        jac=True,
        method="SLSQP",
        bounds=[(0, 1)] * 6,
        constraints=[
            {
                "type": "eq",
                "fun": lambda x: np.array([x[:3].sum() - 1, x[3:].sum() - 1]),
                "jac": lambda x: np.array([[1, 1, 1, 0, 0, 0], [0, 0, 0, 1, 1, 1]]),
            }
        ],
        options={"ftol": 1e-15, "maxiter": 500},
    )
    if not r.success:
        raise AssertionError(r.message)
    return float(np.sqrt(max(0, r.fun)))


class Recheck:
    """Explicit archive recheck; strict equality remains the default contract.

    Numeric envelopes apply only to independent binary64 derivations, never to
    discrete decisions, topology, angle witnesses, or clearance comparisons.
    """

    def __init__(self, portable=False):
        self.portable = portable
        self.unavailable = []
        self.numeric_max_errors = {}

    def positions(self, saved, rebuilt, strip):
        if not self.portable:
            np.testing.assert_array_equal(saved, rebuilt)
            return
        # Sequential sums of n increments and a few libm ulps: an empirical
        # portability envelope, not a libm correctness/interval guarantee.
        bound = 2 * (strip.segments + 4) * np.finfo(float).eps * strip.length
        np.testing.assert_array_equal(saved[..., 1], rebuilt[..., 1])
        np.testing.assert_allclose(saved, rebuilt, atol=bound, rtol=0)
        self.numeric_max_errors["coordinates"] = max(
            self.numeric_max_errors.get("coordinates", 0.0),
            float(np.max(np.abs(saved - rebuilt))),
        )

    def derived(self, saved, actual, path=""):
        if not self.portable:
            assert saved == actual, f"{path} mismatch"
            return
        # Only named derived quantities are approximate. All other fields,
        # including times on certificate partitions, IDs and input constants,
        # retain exact equality. Schema/key/length changes are never numeric.
        numeric = {
            "gap_lower_bound", "minimum_gap_lower_bound", "minimum_path_gap_lower_bound",
            "force_norm", "energy",
            "contact_force_norm", "contact_energy", "reduced_gradient_inf",
            "elastic_only_gradient_inf", "measured_minimum_gap", "barycentric",
            "direction", "derivative_on", "derivative_off", "elastic_energy_change",
            "total_energy_change",
        }
        def visit(a, b, key, label):
            if isinstance(a, dict):
                assert isinstance(b, dict) and a.keys() == b.keys(), label
                for k in a:
                    visit(a[k], b[k], k, label + "." + k)
            elif isinstance(a, list):
                assert isinstance(b, list) and len(a) == len(b), label
                for x, y in zip(a, b, strict=True):
                    visit(x, y, key, label + "[]")
            elif key in {
                "max_independent_distance_error", "max_contact_directional_difference_error"
            }:
                limit = 2e-7 if key == "max_independent_distance_error" else 1e-7
                assert 0 <= a < limit and 0 <= b < limit, label
            elif key in numeric and a is not None and b is not None:
                np.testing.assert_allclose(a, b, atol=2e-14, rtol=0, err_msg=label)
                self.numeric_max_errors[key] = max(
                    self.numeric_max_errors.get(key, 0.0), abs(float(a) - float(b))
                )
            else:
                assert type(a) is type(b) and a == b, label
        visit(saved, actual, "", path)

    def certificate(self, saved, actual, guard, label):
        if not self.portable:
            assert saved == actual, f"{label}: path transcript mismatch"
            return
        assert saved.keys() == actual.keys(), label + ": certificate fields"
        for cert in (saved, actual):
            if cert["status"] in {"disabled", "invalid"}:
                continue
            assert cert["status"] in {"certified", "unknown"}, label + ": path status"
            assert type(cert["nodes"]) is int and 0 < cert["nodes"] <= guard.options.max_nodes
            leaves = cert["leaves"]
            end = 0.0
            bounds = []
            for leaf in leaves:
                t0, t1 = leaf["t"]
                assert t0 == end and 0 <= t0 < t1 <= 1, label + ": path prefix"
                end = t1
                bound = leaf["gap_lower_bound"]
                if bound is None:
                    assert not len(guard.pairs), label + ": missing path gap"
                else:
                    assert np.isfinite(bound) and bound > guard.options.gap_threshold, (
                        label + ": path gap hard threshold"
                    )
                    bounds.append(bound)
            assert len(leaves) <= cert["nodes"], label + ": path node count"
            if cert["status"] == "certified":
                assert end == 1 and cert["failed_interval"] is None, label + ": path coverage"
                assert cert["minimum_gap_lower_bound"] == (min(bounds) if bounds else None), (
                    label + ": path minimum inconsistent"
                )
            else:
                t0, t1 = cert["failed_interval"]
                assert t0 == end and 0 <= t0 < t1 <= 1, label + ": path failed prefix"
                assert cert["minimum_gap_lower_bound"] is None, label + ": path minimum inconsistent"
        # A changed failure interval is NOT approximate identity. Preserve both
        # complete transcripts and report exact replay as unavailable. Status,
        # failure reason and scope must still match; no unsupported success.
        for key in ("status", "reason", "scope"):
            assert saved.get(key) == actual.get(key), label + ": path " + key
        partition = lambda c: (c.get("nodes"), c.get("failed_interval"),
                               [x["t"] for x in c.get("leaves", [])])
        if partition(saved) != partition(actual):
            partition_keys = {"nodes", "failed_interval", "leaves"}
            self.derived(
                {k: v for k, v in saved.items() if k not in partition_keys},
                {k: v for k, v in actual.items() if k not in partition_keys}, label,
            )
            old = {tuple(x["t"]): x for x in saved.get("leaves", [])}
            new = {tuple(x["t"]): x for x in actual.get("leaves", [])}
            for interval in old.keys() & new.keys():
                self.derived(old[interval], new[interval], label + f".interval{interval}")
            self.unavailable.append(dict(
                location=label, reason="certificate_partition_not_reproducible",
                archived=saved, recomputed=actual,
                unmatched_archived_intervals=[list(t) for t in old if t not in new],
                unmatched_recomputed_intervals=[list(t) for t in new if t not in old],
            ))
        else:
            self.derived(saved, actual, label)


def check_chain(a, m):
    """Check raw accepted-state witnesses before platform-dependent rebuilding."""
    assert len(m["trials"]) == len(a["trial_angles"])
    accepted = 0
    for trial, angles in zip(m["trials"], a["trial_angles"], strict=True):
        assert trial["from_state"] == accepted, "broken state/proposal chain"
        assert type(trial["accepted"]) is bool, "invalid accepted flag"
        if trial["accepted"]:
            accepted += 1
            assert accepted < len(a["states"]), "broken accepted-state chain"
            np.testing.assert_array_equal(a["angles"][accepted], angles)
    assert accepted + 1 == len(a["states"]), "broken accepted-state chain"


def audit(root, write=False, *, mode="strict", verifier_manifest=None):
    require_assertions(__debug__)
    if mode not in {"strict", "archive"}:
        raise ValueError("unsupported audit mode")
    if mode == "archive" and write:
        raise ValueError("archive mode is read-only")
    if mode == "strict" and verifier_manifest is not None:
        raise ValueError("verifier manifest is only for archive mode")
    root = Path(root)
    recheck = Recheck(mode == "archive")
    if recheck.portable:
        verify(root, verifier_manifest)
    start = time.perf_counter()
    c = json.loads((root / "config.json").read_text())
    assert c["source_sha256"] == sources(), (
        "simulation sources changed; regenerate results"
    )
    s = Strip(**c["strip"])
    g = PathGuard(s.F, len(s.X), GuardOptions(**c["guard"]))
    penalty = ContactPenalty(g, c["activation"], c["stiffness"])
    mesh = SimpleNamespace(X=s.X, F=s.F)
    reports = []
    max_distance_error = 0.0
    max_difference_error = 0.0
    final_arrays = {}
    for name in ["on", "guard_only", "off"]:
        with np.load(root / name / "history.npz", allow_pickle=False) as z:
            a = {k: z[k] for k in z.files}
        m = json.loads((root / name / "history.json").read_text())
        final_arrays[name] = a
        check_chain(a, m)
        np.testing.assert_array_equal(a["X"], s.X)
        np.testing.assert_array_equal(a["F"], s.F)
        np.testing.assert_array_equal(
            a["states"][0], s.positions(np.zeros(s.segments - 1))
        )
        recheck.positions(a["states"], np.array([s.positions(x) for x in a["angles"]]), s)
        assert len(m["trials"]) == len(a["trial_angles"])
        assert m["protected"] == (name != "off") and m["response"] == (name == "on")
        assert m["initial_certificate"] == g.certify(a["states"][0], a["states"][0])
        accepted = 0
        rejected_paths = 0
        all_bounds = []
        previous_load = -1
        for ti, (trial, angles) in enumerate(zip(m["trials"], a["trial_angles"], strict=True)):
            assert trial["from_state"] == accepted, "broken state/proposal chain"
            li = trial["load_index"]
            assert previous_load <= li < len(c["loads"])
            previous_load = li
            k = c["loads"][li]
            P = s.positions(angles)
            if recheck.portable and trial["accepted"]:
                recheck.positions(a["states"][accepted + 1], P, s)
                P = a["states"][accepted + 1]  # actual archived executed XYZ
            before = a["states"][accepted]
            ba = a["angles"][accepted]
            e, bg = s.elastic(ba, k)
            if m["response"]:
                ce, cg, _ = penalty.evaluate(before)
                e += ce
                bg += s.pullback(ba, cg)
            np.testing.assert_allclose(trial["from_energy"], e, atol=2e-14)
            dot = float(bg @ (angles - ba))
            np.testing.assert_allclose(trial["gradient_dot_step"], dot, atol=2e-14)
            cert = (
                g.certify(before, P)
                if m["protected"]
                else dict(status="disabled", reason="diagnostic_unprotected")
            )
            recheck.certificate(trial["path"], cert, g, f"{name}.trial[{ti}]")
            safe = cert["status"] == "certified" if m["protected"] else True
            ee = None
            decision = "armijo_rejected" if safe else "path_rejected"
            if safe:
                try:
                    ee, _ = s.elastic(angles, k)
                    if m["response"]:
                        ee += penalty.evaluate(P)[0]
                except ValueError:
                    safe = False
                    decision = "response_domain_rejected"
            expected = bool(safe and ee is not None and ee <= e + 1e-4 * dot)
            assert expected == trial["accepted"], "incorrect line search decision"
            assert trial["decision"] == ("accepted" if expected else decision)
            if ee is None:
                assert trial["energy"] is None
            else:
                np.testing.assert_allclose(trial["energy"], ee, atol=2e-14)
            if expected:
                accepted += 1
                np.testing.assert_array_equal(a["states"][accepted], P)
                np.testing.assert_array_equal(a["angles"][accepted], angles)
                if m["protected"]:
                    leaves = cert["leaves"]
                    assert leaves[0]["t"][0] == 0 and leaves[-1]["t"][1] == 1
                    assert all(
                        x["t"][1] == y["t"][0] for x, y in zip(leaves, leaves[1:])
                    )
                    assert cert["minimum_gap_lower_bound"] > c["guard"]["clearance"]
                    all_bounds.append(cert["minimum_gap_lower_bound"])
            elif cert["status"] == "unknown":
                rejected_paths += 1
        assert accepted + 1 == len(a["states"])
        assert 1 <= len(m["frames"]) <= len(c["loads"])
        if len(m["frames"]) < len(c["loads"]):
            assert not m["frames"][-1]["force_converged"]
        frames = []
        for fi, f in enumerate(m["frames"]):
            assert f["curvature"] == c["loads"][fi]
            ids = [
                t["from_state"] + 1
                for t in m["trials"]
                if t["load_index"] == fi and t["accepted"]
            ]
            previous = m["frames"][fi - 1]["state"] if fi else 0
            assert f["state"] == (ids[-1] if ids else previous)
            state = f["state"]
            P = a["states"][state]
            angles = a["angles"][state]
            e, eg = s.elastic(angles, f["curvature"])
            ce, cg, info = (
                penalty.evaluate(P)
                if m["response"]
                else (
                    0.0,
                    np.zeros_like(P),
                    dict(active_pairs=0, force_norm=0.0, energy=0.0),
                )
            )
            grad = eg + s.pullback(angles, cg)
            force = float(np.max(abs(grad)))
            np.testing.assert_allclose(
                [f["elastic"], f["total_energy"], f["reduced_gradient_inf"]],
                [e, e + ce, force],
                atol=2e-14,
            )
            recheck.derived(f["contact"], info, f"{name}.frame[{fi}].contact")
            assert f["force_converged"] == (force <= c["tolerance"])
            assert f["stability"] == "not_assessed"
            recheck.certificate(f["static"], g.certify(P, P), g, f"{name}.frame[{fi}]")
            independent = spatial_certificate(mesh, P)
            if m["protected"]:
                assert independent["status"] == "certified_no_intersection"
            gap = minimum_gap(P, s.F)
            if independent["status"] == "certified_no_intersection":
                i, j = gap["face_pair"]
                qp = independent_distance(P[s.F[i]], P[s.F[j]])
                max_distance_error = max(
                    max_distance_error, abs(qp - gap["measured_minimum_gap"])
                )
                assert abs(qp - gap["measured_minimum_gap"]) < 2e-7
            if info["active_pairs"]:
                rng = np.random.default_rng(121)
                v = rng.normal(size=angles.shape)
                v /= np.linalg.norm(v)
                h = 1e-6
                fd = (
                    penalty.evaluate(s.positions(angles + h * v))[0]
                    - penalty.evaluate(s.positions(angles - h * v))[0]
                ) / (2 * h)
                error = abs(fd - s.pullback(angles, cg) @ v)
                max_difference_error = max(max_difference_error, error)
                assert error < 1e-7
            i, j = gap["face_pair"]
            piercing = (
                proper_piercing(P[s.F[i]], P[s.F[j]])
                if independent["status"] != "certified_no_intersection"
                else None
            )
            frames.append(
                dict(
                    proper_intersection_witness=piercing,
                    curvature=f["curvature"],
                    state=state,
                    independent_static=independent,
                    **gap,
                    active_pairs=info["active_pairs"],
                    contact_energy=ce,
                    contact_force_norm=info["force_norm"],
                    reduced_gradient_inf=force,
                    elastic_only_gradient_inf=float(np.max(abs(eg))),
                    exit=f["exit"],
                )
            )
        # Independent static cross-check of EVERY accepted protected solver iterate.
        if m["protected"]:
            for P in a["states"]:
                assert (
                    spatial_certificate(mesh, P)["status"]
                    == "certified_no_intersection"
                )
        reports.append(
            dict(
                name=name,
                states=len(a["states"]),
                trials=len(m["trials"]),
                rejected_paths=rejected_paths,
                minimum_path_gap_lower_bound=min(all_bounds) if all_bounds else None,
                frames=frames,
                seconds=m["seconds"],
            )
        )
        print(
            f"audited {name}: {len(a['states'])} states, {len(m['trials'])} trials",
            flush=True,
        )
    # Actual intervention: turning response off preserves identical coordinates
    # but exposes an elastic downhill direction at the active constrained state.
    last = reports[0]["frames"][-1]
    assert last["active_pairs"] > 0
    angle = final_arrays["on"]["angles"][last["state"]]
    k = last["curvature"]
    _, eg = s.elastic(angle, k)
    P = s.positions(angle)
    ce, cg, _ = penalty.evaluate(P)
    cg = s.pullback(angle, cg)
    v = -eg / np.linalg.norm(eg)
    h = 1e-6
    derivative_on = float((eg + cg) @ v)
    derivative_off = float(eg @ v)
    release = s.positions(angle + h * v)
    release_path = g.certify(P, release)
    assert release_path["status"] == "certified" and derivative_off < 0
    assert abs(derivative_on) < c["tolerance"] * np.sqrt(len(angle))
    before_on = s.elastic(angle, k)[0] + ce
    after_on = s.elastic(angle + h * v, k)[0] + penalty.evaluate(release)[0]
    after_off = s.elastic(angle + h * v, k)[0]
    data = dict(
        schema="folds.contact.audit/1",
        runs=reports,
        max_independent_distance_error=max_distance_error,
        max_contact_directional_difference_error=max_difference_error,
        intervention=dict(
            curvature=k,
            state=last["state"],
            direction=v.tolist(),
            step=h,
            derivative_on=derivative_on,
            derivative_off=derivative_off,
            elastic_energy_change=after_off - s.elastic(angle, k)[0],
            total_energy_change=after_on - before_on,
            certified_release_step=release_path,
        ),
        seconds=time.perf_counter() - start,
    )
    edge = audit_edge(None)
    saved_edge = json.loads((root / "edge.json").read_text())
    for result in (edge, saved_edge):
        for frame in result["frames"]:
            frame.pop("seconds")
    recheck.derived(saved_edge, edge, "edge static recheck")
    if recheck.portable:
        # Trial certificates have already been checked individually. The report
        # contains a newly derived intervention certificate as well.
        saved_report = json.loads((root / "audit.json").read_text())
        recheck.certificate(saved_report["intervention"]["certified_release_step"],
                            data["intervention"]["certified_release_step"], g, "release")
    if write:
        if (root / "audit.json").exists():
            raise FileExistsError(
                "audit exists; use read-only audit or a fresh output directory"
            )
        write_json(root / "audit.json", data)
    else:
        saved = json.loads((root / "audit.json").read_text())
        saved.pop("seconds")
        compare = dict(data)
        compare.pop("seconds")
        recheck.derived(saved, compare, "audit report")
    if recheck.portable:
        data["verification"] = dict(
            mode="archive", archive_manifest_sha256=digest(root / "manifest.json"),
            verifier_source_sha256=verify(root, verifier_manifest)["source_sha256"],
            accepted_paths="recertified_from_archived_XYZ",
            rejected_proposals="reconstructed_from_archived_angles",
            strict_replay="not_claimed_by_archive_mode",
            certificate_partition_replay=not recheck.unavailable,
            numeric_max_errors=recheck.numeric_max_errors,
            unavailable=recheck.unavailable,
            numerical_comparison="derived quantities only; atol=2e-14, rtol=0; "
                "coordinates: 2*(segments+4)*eps*length; hard thresholds exact",
        )
    return data


def write_report(path, result):
    # Recheck at creation: an earlier exists() check cannot reserve this path.
    with Path(path).open("x") as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    require_assertions(__debug__)
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--write",
        action="store_true",
        help="create first audit report in a new result directory",
    )
    parser.add_argument("--mode", choices=["strict", "archive"], default="strict")
    parser.add_argument("--verifier-manifest", type=Path)
    parser.add_argument("--report", type=Path, help="new external report (archive mode only)")
    args = parser.parse_args()
    if args.report is not None:
        if args.mode != "archive" or args.report.resolve().is_relative_to(args.root.resolve()):
            parser.error("--report requires archive mode and a path outside the archive")
        if args.report.exists():
            raise FileExistsError("report exists; choose a new output")
    result = audit(args.root, args.write, mode=args.mode, verifier_manifest=args.verifier_manifest)
    if args.mode == "archive":
        print(json.dumps(result["verification"], ensure_ascii=False), flush=True)
    if args.report is not None:
        write_report(args.report, result)
