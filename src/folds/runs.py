"""Reproducible drivers built entirely on the public shared API."""
import json
from pathlib import Path
import numpy as np
from .mesh import ring, ring_growth
from .energy import Sheet
from .solver import relax, SolverOptions
from .history import History, load
from .provenance import legacy_inputs, LEGACY_LOADING
from .stability import spectrum, energy_curvature, unstable_perturbation, height_state

STRICT = SolverOptions(ftol=0., gtol=2e-8, maxiter=24000, maxfun=30000, maxls=40, gradient_accept=1e-7)
PLANAR = SolverOptions(ftol=0., gtol=1e-10, maxiter=18000, maxfun=24000, maxls=40, gradient_accept=1e-8)


def beta_name(beta):
    return f"beta-{beta:.8g}"


def validate_config(config):
    if config.get("schema") != "folds.config/1":
        raise ValueError("unsupported config schema")
    gs = np.asarray(config["growth"], dtype=float)
    if len(gs) < 1 or not np.isfinite(gs).all() or np.any(np.diff(gs) <= 0) or gs[0] < 0:
        raise ValueError("growth must be a finite increasing nonnegative schedule")
    if not config["betas"] or any(b < 0 or not np.isfinite(b) for b in config["betas"]):
        raise ValueError("invalid betas")


def baseline(config, out):
    validate_config(config)
    out = Path(out)
    for beta in config["betas"]:
        mesh = ring(**config["mesh"])
        sheet = Sheet(mesh, beta)
        rng = np.random.default_rng(config["seed"])
        P = mesh.flat()
        history = History(mesh, dict(config, beta=beta, loading=LEGACY_LOADING))
        for g in config["growth"]:
            initial = P.copy()
            initial[mesh.free, 2] += rng.normal(0, config["legacy_noise_sigma"], len(mesh.free))
            lam = ring_growth(mesh, g, config["mesh"]["r0"])
            P, grad, stop, trace = relax(sheet, initial, lam)
            history.append(P, initial, lam, grad, dict(g=g, solver=stop), trace)
            print(f"legacy beta={beta:g} g={g:g} E={stop['energy_stretch']+stop['energy_bend']:.8g} "
                  f"grad={stop['free_gradient_inf']:.3g} rms={history.records[-1]['observation']['rim_rms']:.7g} "
                  f"k={history.records[-1]['observation']['visible_k']} stop={stop['message']}", flush=True)
            if not stop["success"]:
                break
        history.save(out/beta_name(beta))


def improved(config, out):
    validate_config(config)
    params = config["improved"]
    for beta in config["betas"]:
        mesh = ring(**config["mesh"])
        sheet = Sheet(mesh, beta)
        rng = np.random.default_rng(config["seed"])
        P = mesh.flat()
        history = History(mesh, dict(config, beta=beta, loading="current-load-negative-curvature-v1"))
        for g in config["growth"]:
            lam = ring_growth(mesh, g, config["mesh"]["r0"])
            perturb = {"status": "continued_nonplanar_branch"}
            preflight = None
            if np.std(P[mesh.free, 2]) < config["visibility_threshold"]:
                planar, planar_grad, planar_stop, planar_trace = relax(sheet, P, lam, PLANAR, planar=True)
                if not planar_stop["force_converged"]:
                    history.append(planar, P, lam, planar_grad,
                                   dict(g=g, solver=planar_stop, stability="invalid_planar_preflight"), planar_trace)
                    history.save(Path(out)/beta_name(beta))
                    raise RuntimeError("failed planar preflight retained in history")
                values, vectors, residuals = spectrum(sheet, planar, lam, params["eigenpairs"])
                preflight = {"solver": planar_stop, "eigenvalues": values.tolist(), "residuals": residuals.tolist()}
                P, perturb = unstable_perturbation(sheet, planar, lam, values, vectors, rng,
                                                  rms=params["perturb_free_rms"],
                                                  cluster_atol=params["cluster_atol"],
                                                  cluster_rtol=params["cluster_rtol"])
                if perturb["status"] == "descent_unresolved":
                    history.append(planar, planar, lam, planar_grad,
                                   dict(g=g, solver=planar_stop, perturbation=perturb,
                                        stability="unresolved_negative_curvature_descent"), planar_trace)
                    history.save(Path(out)/beta_name(beta))
                    raise RuntimeError("negative curvature found but resolvable descent not obtained")
            initial = P.copy()
            P, grad, stop, trace = relax(sheet, initial, lam, STRICT)
            history.append(P, initial, lam, grad, dict(g=g, solver=stop, perturbation=perturb, preflight=preflight), trace)
            print(f"improved beta={beta:g} g={g:g} rms={history.records[-1]['observation']['rim_rms']:.7g} "
                  f"grad={stop['free_gradient_inf']:.3g} force_ok={stop['force_converged']}", flush=True)
            if not stop["force_converged"]:
                break
        history.save(Path(out)/beta_name(beta))
        if not stop["force_converged"]:
            raise RuntimeError("history retained; force convergence failed, no continuation")


def compare(legacy, reference, destination):
    ref = json.loads(Path(reference).read_text())
    report = []
    for row in ref["rows"]:
        _, meta = load(Path(legacy)/beta_name(row["beta"]))
        result = {"beta": row["beta"], "rms": []}
        for g, key in [(0.03, "g003_rms"), (0.06, "g006_rms"), (0.18, "g018_rms")]:
            frame = next(f for f in meta["frames"] if np.isclose(f["g"], g, rtol=0, atol=1e-12))
            actual = frame["observation"]["rim_rms"]
            result["rms"].append({"g": g, "reference": row[key], "actual": actual,
                                  "delta": actual-row[key], "matches_rounding": abs(actual-row[key]) <= 5e-6})
        k = meta["frames"][-1]["observation"]["visible_k"]
        result.update(final_k=k, reference_k=row["final_k"], k_match=k == row["final_k"], software=meta["software"])
        report.append(result)
    Path(destination).write_text(json.dumps({"schema": "folds.comparison/1", "rows": report}, indent=2)+"\n")
    return report


def diagnose(config, out, legacy=None):
    """Track planar equilibrium, bracket first negative eigenvalue and relax probes."""
    validate_config(config)
    sources = legacy_inputs(config, legacy) if legacy is not None else {}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    all_summary = []
    for beta in config["betas"]:
        mesh = ring(**config["mesh"])
        sheet = Sheet(mesh, beta)
        P = mesh.flat()
        history = History(mesh, dict(config, beta=beta, loading="constrained-planar-branch"))
        values_all, vectors_all = [], []
        points = sorted(set([0., .005, .01, .015, .02, .025, .03, .04, .05, .06] + config["growth"]))
        sign_bracket, previous = None, None
        for g in points:
            lam = ring_growth(mesh, g, config["mesh"]["r0"])
            initial = P.copy()
            P, grad, stop, trace = relax(sheet, P, lam, PLANAR, planar=True)
            values, vectors, residuals = spectrum(sheet, P, lam, config["improved"]["eigenpairs"])
            if not stop["force_converged"]:
                history.append(P, initial, lam, grad, dict(g=g, solver=stop, stability="invalid_planar_preflight"), trace)
                history.save(out/beta_name(beta))
                raise RuntimeError("failed planar branch retained in history")
            fd = energy_curvature(sheet, P, lam, vectors[:, 0])
            state = height_state(values[0])
            record = dict(g=g, solver=stop, stability=state, eigenvalues=values.tolist(), residuals=residuals.tolist(), energy_curvature=fd)
            history.append(P, initial, lam, grad, record, trace)
            values_all.append(values)
            vectors_all.append(vectors)
            if previous is not None and previous[1] > 0 and values[0] < 0 and sign_bracket is None:
                sign_bracket = [previous[0], g]
            previous = (g, values[0])
            print(f"planar beta={beta:g} g={g:g} min_eig={values[0]:.8g} grad={stop['free_gradient_inf']:.3g}", flush=True)
        history.save(out/beta_name(beta))
        np.savez_compressed(out/beta_name(beta)/"spectrum.npz", eigenvalues=values_all, eigenvectors=vectors_all)
        refined = []
        refinement_history = History(mesh, dict(config, beta=beta, loading="planar-sign-bracket-refinement"))
        refinement_values, refinement_vectors = [], []
        if sign_bracket:
            low, high = sign_bracket
            for _ in range(10):
                mid = (low+high)/2
                lm = ring_growth(mesh, mid, config["mesh"]["r0"])
                pm, gm, sm, tm = relax(sheet, mesh.flat(), lm, PLANAR, planar=True)
                eig, vm, residual = spectrum(sheet, pm, lm, 2)
                refinement_history.append(pm, mesh.flat(), lm, gm,
                    {"g": mid, "solver": sm, "eigenvalues": eig.tolist(), "residuals": residual.tolist(),
                     "stability": height_state(eig[0]),
                     "energy_curvature": energy_curvature(sheet, pm, lm, vm[:, 0])}, tm)
                refinement_values.append(eig)
                refinement_vectors.append(vm)
                refined.append({"g": mid, "eigenvalues": eig.tolist(), "residuals": residual.tolist(),
                                "free_gradient_inf": sm["free_gradient_inf"], "force_converged": sm["force_converged"]})
                if not sm["force_converged"]:
                    raise RuntimeError("critical bracket force tolerance failed")
                if eig[0] < 0:
                    high = mid
                else:
                    low = mid
            sign_bracket = [low, high]
            refinement_path = out/f"refinement-{beta_name(beta)}"
            refinement_history.save(refinement_path)
            np.savez_compressed(refinement_path/"spectrum.npz", eigenvalues=refinement_values, eigenvectors=refinement_vectors)
        all_summary.append({"beta": beta, "first_height_sign_change_bracket": sign_bracket, "refinement": refined})
    (out/"summary.json").write_text(json.dumps({"schema": "folds.diagnosis/1", "branches": all_summary}, indent=2)+"\n")
    # Independent descent/relaxation experiments at the two suspect frames and
    # a stable control. Saved as ordinary full histories, not just scalar claims.
    for beta, g in [(0.0002, .03), (0.0008, .06), (0.0008, .005)]:
        if beta not in config["betas"]:
            continue
        branch, meta = load(out/beta_name(beta))
        i = next(i for i, f in enumerate(meta["frames"]) if np.isclose(f["g"], g, rtol=0, atol=1e-12))
        mesh = ring(**config["mesh"])
        sheet = Sheet(mesh, beta)
        p, lam = branch["P"][i], branch["face_lambda"][i]
        values, vectors, residuals = spectrum(sheet, p, lam, config["improved"]["eigenpairs"])
        h = History(mesh, dict(config, beta=beta, loading="diagnostic-restart", g=g))
        es, eb, grad = sheet.evaluate(p, lam)
        h.append(p, branch["initial"][i], lam, grad,
                 {"g": g, "kind": "planar_base", "energy": es+eb,
                  "solver": meta["frames"][i]["solver"], "source_planar_frame": i,
                  "eigenvalues": values.tolist(), "residuals": residuals.tolist()},
                 branch[f"iteration_trace_{i}"])
        # Stable control gets a generic random perturbation; unstable frames use
        # the current-load eigenspace. Neither reads any later frame.
        candidate, perturb = unstable_perturbation(sheet, p, lam, values, vectors, np.random.default_rng(config["seed"]))
        if perturb["status"] == "no_resolved_negative_mode":
            candidate[mesh.free, 2] += np.random.default_rng(config["seed"]).normal(0, 1e-3, len(mesh.free))
            perturb["control_noise_sigma"] = 1e-3
        q, grad, stop, trace = relax(sheet, candidate, lam, STRICT)
        h.append(q, candidate, lam, grad, {"g": g, "kind": "relaxed", "solver": stop, "perturbation": perturb}, trace)
        extra = {}
        if legacy is not None and (beta, g) != (0.0008, .005):
            raw, raw_meta, source = sources[beta]
            j = next(j for j, f in enumerate(raw_meta["frames"]) if np.isclose(f["g"], g, rtol=0, atol=1e-12))
            source = dict(source, target_frame=j, successor_frame=j+1,
                          target_g=raw_meta["frames"][j]["g"], successor_g=raw_meta["frames"][j+1]["g"])
            extra["legacy_source"] = source
            before = raw["P"][j].copy()
            after = before.copy()
            z = raw["P"][j+1, :, 2]
            after[:, 2] = z*(.001/np.std(z[mesh.boundaries["outer"]]))
            # Fixed original heights are exactly zero.
            a, b, _ = sheet.evaluate(before, lam)
            c, d, _ = sheet.evaluate(after, lam)
            extra["future_frame_reproduction_probe_only"] = {"delta_energy": c+d-a-b,
                                                               "rim_rms": float(np.std(after[mesh.boundaries["outer"], 2])),
                                                               "xy_max_change": float(np.max(np.abs(after[:, :2]-before[:, :2])))}
            np.savez_compressed(out/f"legacy-probe-{beta:g}-{g:g}.npz", before=before, after=after, successor=raw["P"][j+1], X=mesh.X, F=mesh.F, face_lambda=raw["face_lambda"][j])
            # Also re-relax from a current-load eigenvector perturbation of the
            # actual near-flat legacy frame, retaining its in-plane coordinates.
            seeded, seed_record = unstable_perturbation(sheet, p, lam, values, vectors, np.random.default_rng(config["seed"]))
            seeded[:, :2] = before[:, :2]
            seed_record["direction_source"] = "current_load_planar_branch"
            seed_record["applied_to"] = "legacy_xy"
            seed_record["applied_delta_energy"] = sum(sheet.evaluate(seeded, lam)[:2])-sum(sheet.evaluate(before, lam)[:2])
            actual, grad, actual_stop, trace = relax(sheet, seeded, lam, STRICT)
            h.append(actual, seeded, lam, grad, {"g": g, "kind": "legacy_xy_restart", "solver": actual_stop, "perturbation": seed_record}, trace)
        h.save(out/f"restart-{beta:g}-{g:g}", extra=extra)
