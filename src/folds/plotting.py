"""Optional standalone scientific figures, directly from audited history arrays."""
from pathlib import Path
import json
import numpy as np
from .history import load
from .runs import beta_name


def plot_results(root, out):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise RuntimeError("Install optional plotting dependencies: uv sync --locked --extra plot") from exc
    root, out = Path(root), Path(out)
    out.mkdir(parents=True, exist_ok=False)
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    betas = [5e-5, 2e-4, 8e-4]
    colors = ["#1b7979", "#ad5333", "#6357a2"]
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.2), layout="constrained")
    for b, color in zip(betas, colors):
        _, planar = load(root/"diagnosis"/beta_name(b))
        axes[0].plot([f["g"] for f in planar["frames"]], [f["eigenvalues"][0] for f in planar["frames"]],
                     ".-", color=color, label=f"beta={b:g}")
        for mode, style in [("legacy", "--"), ("improved", "-")]:
            _, meta = load(root/mode/beta_name(b))
            axes[1].plot([f["g"] for f in meta["frames"]], [f["observation"]["rim_rms"] for f in meta["frames"]],
                         style, marker="o" if mode == "improved" else ".", color=color,
                         label=f"{b:g} {mode}")
    axes[0].axhline(0, color=".35", lw=.8)
    axes[0].set(xlim=(0, .065), ylim=(-.003, .00025), xlabel="Growth g", ylabel="Lowest height curvature",
                title="Planar branch: local instability")
    axes[0].legend(fontsize=8)
    axes[1].axhline(.001, color=".4", lw=.7)
    axes[1].set(xlabel="Growth g", ylabel="Material rim RMS / initial outer radius", title="Visible response depends on loading")
    axes[1].legend(fontsize=7, ncol=2)
    for b, g, color in [(2e-4, .03, colors[1]), (8e-4, .06, colors[2]), (8e-4, .005, colors[0])]:
        _, planar = load(root/"diagnosis"/beta_name(b))
        f = next(f for f in planar["frames"] if np.isclose(f["g"], g))
        rows = f["energy_curvature"]
        axes[2].semilogx([r["epsilon"] for r in rows], [r["curvature"] for r in rows], "o-", color=color,
                         label=f"beta={b:g}, g={g:g}")
        axes[2].axhline(f["eigenvalues"][0], color=color, ls=":", lw=.8)
    axes[2].axhline(0, color=".4", lw=.7)
    axes[2].set(xlabel="Energy-difference displacement epsilon (L2)", ylabel="Curvature", title="Full energy differences vs Hessian (dots)")
    axes[2].legend(fontsize=8)
    fig.savefig(out/"branches.svg", metadata={"Date": None})
    plt.close(fig)

    fig = plt.figure(figsize=(12, 7), layout="constrained")
    for row, (b, g) in enumerate([(2e-4, .03), (8e-4, .06)]):
        raw, meta = load(root/"legacy"/beta_name(b))
        idx = next(i for i, f in enumerate(meta["frames"]) if np.isclose(f["g"], g))
        restart, _ = load(root/"diagnosis"/f"restart-{b:g}-{g:g}")
        before, after = raw["P"][idx], restart["P"][-1]
        for col, (p, name) in enumerate([(before, "Legacy near-flat stop"), (after, "Same load: current-spectrum restart")]):
            ax = fig.add_subplot(2, 3, row*3+col+1, projection="3d")
            ax.plot_trisurf(*p.T, triangles=raw["F"], color=colors[row+1], linewidth=.12,
                            edgecolor=(0, 0, 0, .18), antialiased=True)
            ax.set(xlim=(-1.15, 1.15), ylim=(-1.15, 1.15), zlim=(-1.15, 1.15),
                   title=f"{name}\nbeta={b:g}, g={g:g}")
            ax.set_box_aspect((1, 1, 1))
            ax.view_init(elev=28, azim=35)
            ax.set_axis_off()
        ax = fig.add_subplot(2, 3, row*3+3)
        outer = raw["boundary_outer"]
        angles = raw["material_angles"][outer]
        order = np.argsort(angles)
        x = np.r_[angles[order], 2*np.pi]
        ax.plot(x, np.r_[before[outer[order], 2], before[outer[order][0], 2]], "--", color=".4", label="Legacy")
        ax.plot(x, np.r_[after[outer[order], 2], after[outer[order][0], 2]], color=colors[row+1], label="Restart")
        ax.set(xlabel="Original material angle (rad)", ylabel="Height / initial outer radius", ylim=(-.07, .07), title="Rim heights (no perspective)")
        ax.legend()
    fig.savefig(out/"restarts.png", dpi=160)
    plt.close(fig)
