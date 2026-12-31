"""Measurements from material IDs, symmetry-aware rim comparisons and binary export."""
from collections import Counter
import itertools
import json
import os
from pathlib import Path
import numpy as np
from scipy.signal import resample
from folds.history import load
from .study import sources, write_json, digest, provenance


def rim_metrics(z, threshold=.001):
    z = np.asarray(z, float)
    centered = z-z.mean()
    c = np.fft.rfft(centered)/len(z)
    power = 2*np.abs(c)**2
    amplitude = 2*np.abs(c)
    if len(z) % 2 == 0:
        power[-1] /= 2
        amplitude[-1] /= 2
    power[0] = amplitude[0] = 0
    rms = float(np.sqrt(np.mean(centered**2)))
    raw = int(np.argmax(power[1:])+1)
    total = float(power.sum())
    return dict(mean_height=float(z.mean()), rim_rms=rms, peak_to_peak=float(np.ptp(z)),
                visible_k=raw if rms >= threshold else None,
                raw_spectral_peak=raw, power=power.tolist(), amplitude=amplitude.tolist(),
                phase_radians=np.angle(c).tolist(),
                peak_power_fraction=float(power[raw]/total) if total > 1e-30 else None,
                visibility_threshold=threshold)


def compare_rims(a, b, samples=1024, threshold=.001):
    """No amplitude fitting. Circular alignment and both material/z reflections.

    Alignment uses a fixed 1024-angle grid (phase resolution 2pi/1024).
    This compares rim observations, not full 3D branch equivalence.
    """
    a, b = np.asarray(a, float), np.asarray(b, float)
    a, b = resample(a-a.mean(), samples), resample(b-b.mean(), samples)
    ra, rb = float(np.std(a)), float(np.std(b))
    if min(ra, rb) < threshold:
        return dict(relation="near_flat_involved", rms_a=ra, rms_b=rb,
                    normalized_shape_distance=None, aligned_rms_distance=None)
    best = None
    # b(-theta), retaining theta=0, rather than an off-by-one array reversal.
    for reverse in (False, True):
        v = b[(-np.arange(samples)) % samples] if reverse else b
        corr = np.fft.irfft(np.fft.rfft(a)*np.conj(np.fft.rfft(v)), n=samples)/samples
        j = int(np.argmax(np.abs(corr)))
        score = float(abs(corr[j])/(ra*rb))
        if best is None or score > best[0]:
            best = score, reverse, j, 1 if corr[j] >= 0 else -1
    score, reverse, j, sign = best
    ma, mb = rim_metrics(a), rim_metrics(b)
    distance = float(np.sqrt(max(0., 2-2*min(score, 1.))))
    relation = ("different_visible_k" if ma["visible_k"] != mb["visible_k"] else
                "same_k_similar_rim_up_to_symmetry" if distance < .1 else "same_k_different_rim")
    return dict(relation=relation, rms_a=ra, rms_b=rb, amplitude_ratio=rb/ra,
                normalized_shape_distance=distance,
                aligned_rms_distance=float(np.sqrt(max(0., ra*ra+rb*rb-2*score*ra*rb))),
                material_reflection=reverse, height_reflection=sign,
                shift_samples=j, shift_radians=2*np.pi*j/samples,
                alignment_samples=samples)


class Binary:
    def __init__(self):
        self.parts, self.size = [], 0

    def add(self, a, dtype):
        a = np.ascontiguousarray(a, dtype=dtype)
        padding = (-self.size) % 8
        self.parts.append(b'\0'*padding)
        self.size += padding
        desc = dict(byte_offset=self.size, byte_length=a.nbytes,
                    shape=list(a.shape), dtype=a.dtype.str)
        self.parts.append(a.tobytes())
        self.size += a.nbytes
        return desc


def usable(frame):
    return (frame["solver"]["force_converged"] and frame["validity"]["finite"]
            and frame["validity"]["fixed_position_error"] == 0
            and frame["geometry"]["status"] == "certified_no_intersection"
            and "failure" not in frame)


def assemble(root):
    """Pure deterministic assembly, also used to audit saved derived artifacts."""
    root = Path(root)
    binary, meshes, runs, cells, archive_data = Binary(), {}, [], {}, {}
    for spec, path in sources(root):
        a, m = load(path)
        order = np.argsort(a["material_angles"][a["boundary_outer"]])
        outer = a["boundary_outer"][order]
        theta = a["material_angles"][outer]
        if not np.allclose(np.diff(np.r_[theta, theta[0]+2*np.pi]), 2*np.pi/len(theta), atol=1e-10):
            raise ValueError("full uniform material-angle boundary required")
        key = digest(path/"history.npz")
        # Mesh identity includes topology and material IDs, not just resolution.
        import hashlib
        mesh_key = hashlib.sha256(a["X"].tobytes()+a["F"].tobytes()).hexdigest()[:16]
        if mesh_key not in meshes:
            meshes[mesh_key] = {"X": binary.add(a["X"], "<f8"),
                                "F": binary.add(a["F"], "<u4"),
                                "fixed": binary.add(a["fixed"], "<u4"),
                                "outer": binary.add(outer, "<u4"),
                                "material_angles": binary.add(a["material_angles"], "<f8")}
        frames = []
        for i, f in enumerate(m["frames"]):
            obs = rim_metrics(a["P"][i, outer, 2])
            ok = usable(f)
            frames.append(dict(frame=i, g=f["g"], **obs,
                               energy_stretch=f["solver"]["energy_stretch"],
                               energy_bend=f["solver"]["energy_bend"],
                               free_gradient_inf=f["solver"]["free_gradient_inf"],
                               force_converged=f["solver"]["force_converged"],
                               scipy_success=f["solver"]["success"],
                               stop_reason=f["solver"]["message"],
                               geometry=f["geometry"]["status"], stability="not_assessed",
                               usable_equilibrium=ok,
                               display_class=("failed_or_unverified" if not ok else
                                              "near_flat" if obs["visible_k"] is None else "resolved_wave")))
            # All observations retained; exclusions are visible, never erased.
            if spec["group"] in ("map", "legacy", "reference-guided"):
                cell_key = f"{m['config']['beta']:.8g}:{f['g']:.8g}"
                cell = cells.setdefault(cell_key, dict(beta=m["config"]["beta"], g=f["g"], members=[]))
                cell["members"].append(dict(run=spec["id"], frame=i))
        P32 = a["P"].astype("<f4")
        runs.append(dict(id=spec["id"], group=spec["group"], mesh=mesh_key,
                         beta=m["config"]["beta"], seed=m["config"]["seed"],
                         loading=m["config"]["loading"], config=m["config"],
                         archive=Path(os.path.relpath(path.resolve(), root.resolve())).as_posix(),
                         # Archive paths are relative to data root; no absolute path.
                         archive_sha256={"history.json": digest(path/"history.json"), "history.npz": key},
                         positions=binary.add(P32, "<f4"),
                         max_position_quantization_error=float(np.max(np.abs(a["P"]-P32))), frames=frames))
        archive_data[spec["id"]] = (a, m, outer)
    comparisons = []
    # All map seeds and legacy/reference protocols at same beta; sensitivities
    # each compared with the main seed-7 path, never pooled as seed replicates.
    for ra, rb in itertools.combinations(runs, 2):
        if ra["beta"] != rb["beta"]:
            continue
        sens = ra["group"] == "sensitivity" or rb["group"] == "sensitivity"
        if sens and not ((ra["group"] == "map" and ra["seed"] == 7 and rb["group"] == "sensitivity") or
                         (rb["group"] == "map" and rb["seed"] == 7 and ra["group"] == "sensitivity")):
            continue
        da, _, oa = archive_data[ra["id"]]
        db, _, ob = archive_data[rb["id"]]
        matches = []
        for fa in ra["frames"]:
            for fb in rb["frames"]:
                if abs(fa["g"]-fb["g"]) > 1e-10:
                    continue
                matches.append(dict(g=fa["g"], frame_a=fa["frame"], frame_b=fb["frame"],
                                    usable_pair=fa["usable_equilibrium"] and fb["usable_equilibrium"],
                                    energy_delta_b_minus_a=(fb["energy_stretch"]+fb["energy_bend"]-
                                                           fa["energy_stretch"]-fa["energy_bend"]),
                                    **compare_rims(da["P"][fa["frame"], oa, 2], db["P"][fb["frame"], ob, 2])))
        comparisons.append(dict(a=ra["id"], b=rb["id"], kind="sensitivity" if sens else "paths", frames=matches))
    byid = {r["id"]: r for r in runs}
    for cell in cells.values():
        members = [(byid[x["run"]], byid[x["run"]]["frames"][x["frame"]]) for x in cell["members"]]
        cohort = [f for r, f in members if r["group"] == "map"]
        cell["map_statistics"] = dict(n=len(cohort), usable=sum(f["usable_equilibrium"] for f in cohort),
            near_flat=sum(f["display_class"] == "near_flat" for f in cohort),
            visible_k_counts=dict(Counter("null" if f["visible_k"] is None else str(f["visible_k"]) for f in cohort if f["usable_equilibrium"])),
            rms_range=[min(f["rim_rms"] for f in cohort), max(f["rim_rms"] for f in cohort)] if cohort else None)
    meta = dict(schema="ring.browser/1", binary="geometry.bin", byte_order="little", length_unit="initial_outer_radius=1",
                growth_is_time=False, meshes=meshes, runs=runs,
                cells=sorted(cells.values(), key=lambda c: (c["beta"], c["g"])),
                comparisons=comparisons,
                classification=dict(rim_rms_threshold=.001, similar_normalized_rim_distance=.1,
                                    note="observational thresholds, no Hessian/branch-equivalence claim"))
    return meta, b''.join(binary.parts)


def build(root):
    root = Path(root)
    meta, data = assemble(root)
    (root/"geometry.bin").write_bytes(data)
    write_json(root/"map.json", meta)
    from .report import statistics
    statistics(root)
    write_json(root/"manifest.json", dict(schema="ring.manifest/1", code_sha256=dict(provenance(), **{
        "experiments/ring/"+name: digest(Path(__file__).parent/name)
        for name in ("analysis.py", "audit.py", "figures.py", "browser.mjs", "report.py")}),
        files={name: digest(root/name) for name in ("spec.json", "map.json", "geometry.bin", "statistics.json")}))
    print(f"built {len(meta['runs'])} paths, {len(meta['cells'])} cells, {len(data)} binary bytes", flush=True)
