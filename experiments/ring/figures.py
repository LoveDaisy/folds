"""Measured, equal-scale plates. No smoothing, thickening or z exaggeration."""
import json
from pathlib import Path
import numpy as np
from folds.history import load
from .study import write_json, digest


def plot(root):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    root = Path(root)
    meta = json.loads((root/"map.json").read_text())
    runs = {r["id"]: r for r in meta["runs"]}
    cache = {r["id"]: load(root/r["archive"])[0] for r in runs.values()}
    out = root/"figures"
    out.mkdir(exist_ok=True)
    chosen = []
    def surface(ax, r, f):
        a = cache[r["id"]]
        p, faces = a["P"][f["frame"]], a["F"]
        colors = plt.colormaps["coolwarm"](Normalize(-.45, .45)(p[faces, 2].mean(1)))
        ax.add_collection3d(Poly3DCollection(p[faces], facecolors=colors, edgecolors="none", linewidth=0,
                                             rasterized=True))
        outer = a["boundary_outer"]
        ids = np.r_[outer, outer[0]]
        ax.plot(*p[ids].T, color="#253441", lw=.45)
        ax.set(xlim=(-1.3, 1.3), ylim=(-1.3, 1.3), zlim=(-.65, .65))
        ax.set_box_aspect((2.6, 2.6, 1.3))
        ax.view_init(elev=31, azim=-64)
        ax.set_axis_off()
        k = f["visible_k"] if f["visible_k"] is not None else "flat"
        flag = "" if f["usable_equilibrium"] else " UNVERIFIED"
        ax.set_title(f"RMS {f['rim_rms']:.4f} | k {k}{flag}", fontsize=7, pad=-6)
        chosen.append(dict(run=r["id"], frame=f["frame"], g=f["g"], beta=r["beta"]))

    main = sorted([r for r in runs.values() if r["group"] == "map" and r["seed"] == 7], key=lambda r:r["beta"])
    gs = [0., .03, .06, .12, .18, .24, .30]
    fig = plt.figure(figsize=(14, 13))
    for row, r in enumerate(main):
        for col, g in enumerate(gs):
            ax = fig.add_subplot(len(main), len(gs), row*len(gs)+col+1, projection="3d")
            f = next((f for f in r["frames"] if abs(f["g"]-g) < 1e-10), None)
            if f:
                surface(ax, r, f)
            else:
                ax.set_axis_off()
                ax.text2D(.15, .4, "no equilibrium frame", transform=ax.transAxes)
            if row == 0:
                ax.text2D(.4, 1.08, f"g = {g:g}", transform=ax.transAxes, fontsize=10)
            if col == 0:
                ax.text2D(-.08, .5, f"beta\n{r['beta']:g}", transform=ax.transAxes, fontsize=10, ha="right")
    fig.suptitle("Ring map | seed 7 | initial outer radius = 1 | identical xyz scale and camera", y=.994, fontsize=13)
    fig.text(.5, .006, "Measured PL surfaces; color z in [-0.45,0.45]. k hidden below RMS .001. Nonplanar stability unassessed.", ha="center", fontsize=9)
    fig.subplots_adjust(left=.07, right=.99, top=.95, bottom=.035, hspace=.26, wspace=-.12)
    fig.savefig(out/"map.png", dpi=150)
    plt.close(fig)

    fig = plt.figure(figsize=(10, 8))
    for row, beta in enumerate([5e-5, 2e-4, 8e-4]):
        for col, seed in enumerate([7, 19, 41]):
            r = next(r for r in runs.values() if r["group"] == "map" and r["beta"] == beta and r["seed"] == seed)
            f = next(f for f in r["frames"] if abs(f["g"]-.18) < 1e-10)
            ax = fig.add_subplot(3, 3, row*3+col+1, projection="3d")
            surface(ax, r, f)
            ax.text2D(.13, 1.12, f"beta {beta:g} | seed {seed}", transform=ax.transAxes, fontsize=10)
    fig.suptitle("Same-condition seed comparisons | g=.18 | identical xyz scale and camera", fontsize=12)
    fig.subplots_adjust(left=.02, right=.98, top=.91, bottom=.02, hspace=.25, wspace=0)
    fig.savefig(out/"seeds.png", dpi=160)
    plt.close(fig)

    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8), sharex=True, sharey=True)
    for ax, beta in zip(axes, [5e-5, 2e-4, 8e-4]):
        for r in runs.values():
            if r["beta"] != beta or r["group"] == "sensitivity" or r["group"] == "reference-guided":
                continue
            x = [f["g"] for f in r["frames"]]
            y = [f["rim_rms"] for f in r["frames"]]
            label = "legacy seed7" if r["group"] == "legacy" else f"guided seed{r['seed']}"
            ax.plot(x,y,"o--" if r["group"] == "legacy" else ".-",label=label, lw=1,ms=3)
            for f in r["frames"]:
                if not f["usable_equilibrium"]:
                    ax.plot(f["g"],f["rim_rms"],"rx",ms=9)
        ax.set(title=f"beta = {beta:g}",xlabel="g (load coordinate)", xlim=(0,.305),ylim=(0,.32))
        ax.grid(alpha=.2)
    axes[0].set_ylabel("material-rim height RMS / initial radius")
    axes[-1].legend(fontsize=8)
    fig.suptitle("Load history, multiple seeds | red x = force/certificate unavailable")
    fig.tight_layout()
    fig.savefig(out/"paths.svg")
    plt.close(fig)

    candidate = [runs["legacy-b200u-s7"], runs["map-b200u-s7"],runs["map-b200u-s19"],runs["map-b200u-s41"],
                 runs["sensitivity-halfstep"],runs["sensitivity-fine"]]
    fig = plt.figure(figsize=(12,7))
    axrim = fig.add_subplot(2,2,3)
    axspec = fig.add_subplot(2,2,4)
    for j,r in enumerate(candidate):
        f = next(f for f in r["frames"] if abs(f["g"]-.18) < 1e-10)
        a=cache[r["id"]]
        outer = a["boundary_outer"]
        theta = a["material_angles"][outer]
        if j < 2:
            ax = fig.add_subplot(2,2,j+1,projection="3d")
            surface(ax,r,f)
            ax.text2D(.12,.92,r["id"]+" | g=.18", transform=ax.transAxes,fontsize=10)
        axrim.plot(theta,a["P"][f["frame"],outer,2],label=r["id"],lw=1)
        power = np.array(f["power"])
        axspec.plot(np.arange(1,13), power[1:13]/power.sum(),".-",lw=1,ms=3)
    axrim.set(xlabel="material angle (rad)", ylabel="z / initial radius",xlim=(0,2*np.pi),ylim=(-.4,.4))
    axrim.legend(fontsize=7,loc="lower left")
    axspec.set(xlabel="Fourier k (measured)",ylabel="fraction of rim variance",xlim=(1,12),ylim=(0,1.05))
    axrim.grid(alpha=.2)
    axspec.grid(alpha=.2)
    fig.suptitle("beta=.0002 counterexample | equal-scale surfaces and unaligned material-angle waveforms")
    fig.tight_layout()
    fig.savefig(out/"counterexample.png",dpi=160)
    plt.close(fig)
    write_json(out/"provenance.json",dict(schema="ring.plates/1",source_map_sha256=digest(root/"map.json"),
        xyz_limits=[[-1.3,1.3],[-1.3,1.3],[-.65,.65]],box_aspect=[2.6,2.6,1.3],
        elevation=31,azimuth=-64,z_color_limits=[-.45,.45],surface_frames=chosen,
        files={n:digest(out/n) for n in ("map.png","seeds.png","paths.svg","counterexample.png")}))
    print(f"saved measured plates to {out}")
