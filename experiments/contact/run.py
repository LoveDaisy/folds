"""Guarded BFGS, recording EVERY proposal and its path decision."""

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from folds.contact import PathGuard, GuardOptions, ContactPenalty
from .strip import Strip

REPO = Path(__file__).resolve().parents[2]


def write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )


def solve(strip, guard, response, loads, protected=True, maxiter=1200, tolerance=2e-7):
    angles = np.zeros(strip.segments - 1)
    current = strip.positions(angles)
    start = guard.certify(current, current)
    if start["status"] != "certified":
        raise ValueError("initial flat strip not certified")
    states = [current.copy()]
    state_angles = [angles.copy()]
    trials = []
    trial_angles = []
    frames = []

    def evaluate(a, k):
        p = strip.positions(a)
        e, g = strip.elastic(a, k)
        if response is None:
            ce = 0.0
            cg = np.zeros_like(p)
            info = dict(active_pairs=0, force_norm=0.0, energy=0.0)
        else:
            ce, cg, info = response.evaluate(p)
        return e + ce, g + strip.pullback(a, cg), dict(elastic=e, contact=info)

    for load_index, k in enumerate(loads):
        e, g, parts = evaluate(angles, k)
        H = np.eye(len(angles)) * 3.0
        exit_reason = "iteration_limit"
        nit = 0
        for nit in range(maxiter):
            if np.max(abs(g)) <= tolerance:
                exit_reason = "reduced_gradient_tolerance"
                break
            direction = -H @ g
            if g @ direction >= -1e-14 * np.dot(g, g):
                direction = -g * 3.0
                H = np.eye(len(angles)) * 3.0
            # This bound is an optimizer trust cap, not a collision certificate.
            direction *= min(1.0, 0.35 / max(1e-30, np.max(abs(direction))))
            accepted = False
            for backtrack in range(32):
                alpha = 2.0 ** (-backtrack)
                candidate = angles + alpha * direction
                p = strip.positions(candidate)
                cert = (
                    guard.certify(current, p)
                    if protected
                    else dict(status="disabled", reason="diagnostic_unprotected")
                )
                safe = cert["status"] == "certified" if protected else True
                decision = "armijo_rejected" if safe else "path_rejected"
                ee = None
                gg = None
                pp = None
                if safe:
                    try:
                        ee, gg, pp = evaluate(candidate, k)
                    except ValueError:
                        safe = False
                        decision = "response_domain_rejected"
                gradient_dot_step = float(g @ (candidate - angles))
                accepted = bool(
                    safe and ee is not None and ee <= e + 1e-4 * gradient_dot_step
                )
                trials.append(
                    dict(
                        load_index=load_index,
                        iteration=nit,
                        backtrack=backtrack,
                        from_state=len(states) - 1,
                        accepted=accepted,
                        decision="accepted" if accepted else decision,
                        energy=ee,
                        from_energy=e,
                        gradient_dot_step=gradient_dot_step,
                        path=cert,
                    )
                )
                trial_angles.append(candidate.copy())
                if accepted:
                    step = candidate - angles
                    y = gg - g
                    sy = float(step @ y)
                    if sy > 1e-12 * np.linalg.norm(step) * np.linalg.norm(y):
                        rho = 1 / sy
                        identity = np.eye(len(angles))
                        V = identity - rho * np.outer(step, y)
                        H = V @ H @ V.T + rho * np.outer(step, step)
                    else:
                        H = np.eye(len(angles)) * 3.0
                    angles, current, e, g, parts = candidate, p, ee, gg, pp
                    states.append(p.copy())
                    state_angles.append(angles.copy())
                    break
            if not accepted:
                exit_reason = "line_search_failed"
                break
        static = guard.certify(current, current)
        frames.append(
            dict(
                curvature=float(k),
                state=len(states) - 1,
                total_energy=e,
                **parts,
                reduced_gradient_inf=float(np.max(abs(g))),
                force_converged=bool(np.max(abs(g)) <= tolerance),
                iterations=nit,
                exit=exit_reason,
                static=static,
                stability="not_assessed",
                equilibrium_scope="constrained_angles_only",
            )
        )
        print(
            f"k={k:.3f} state={len(states) - 1} g={np.max(abs(g)):.3g} active={parts['contact']['active_pairs']} {exit_reason}",
            flush=True,
        )
        if protected and (
            not frames[-1]["force_converged"] or static["status"] != "certified"
        ):
            break
    return dict(
        states=np.array(states),
        angles=np.array(state_angles),
        trial_angles=np.array(trial_angles).reshape(-1, len(angles)),
    ), dict(frames=frames, trials=trials, initial_certificate=start)


def sources():
    names = [
        "src/folds/contact.py",
        "src/folds/contact_geometry.py",
        "experiments/contact/strip.py",
        "experiments/contact/run.py",
        "uv.lock",
    ]
    return {n: hashlib.sha256((REPO / n).read_bytes()).hexdigest() for n in names}


def run(out, segments=24):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    strip = Strip(segments=segments)
    options = GuardOptions()
    guard = PathGuard(strip.F, len(strip.X), options)
    loads = np.linspace(0, 8.0, 17)
    config = dict(
        strip=asdict(strip),
        guard=asdict(options),
        activation=0.02,
        stiffness=10.0,
        loads=loads.tolist(),
        tolerance=2e-7,
        maxiter=1200,
        physical_thickness=None,
        source_sha256=sources(),
        path="linear XYZ between accepted iterates; rejected proposals are never executed",
        constraints="inextensible longitudinal segments; rigid transverse rails; first segment fixed; cylindrical kinematics",
    )
    write_json(out / "config.json", config)
    for name, protected, on in [
        ("on", True, True),
        ("guard_only", True, False),
        ("off", False, False),
    ]:
        start = time.perf_counter()
        path = out / name
        path.mkdir()
        arrays, meta = solve(
            strip,
            guard,
            ContactPenalty(guard, config["activation"], config["stiffness"])
            if on
            else None,
            loads,
            protected,
        )
        np.savez_compressed(path / "history.npz", X=strip.X, F=strip.F, **arrays)
        meta.update(
            name=name,
            protected=protected,
            response=on,
            seconds=time.perf_counter() - start,
        )
        write_json(path / "history.json", meta)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--segments", type=int, default=24)
    a = parser.parse_args()
    run(a.out, a.segments)


if __name__ == "__main__":
    main()
