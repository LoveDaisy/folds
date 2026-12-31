"""Unmodified XYZ, orthographic camera and equal metric scales in every panel."""

import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from .run import REPO, write_json

CAMERA = dict(elev=16, azim=-76, projection="ortho")
LIMITS = [[-0.25, 1.05], [-0.65, 0.65], [-0.4, 0.9]]


def surface(ax, P, F, X, title, limits=LIMITS, down=False):
    material = X[F, 0].mean(1)
    v = (material - material.min()) / max(1e-30, np.ptp(material))
    colors = plt.get_cmap("viridis")(0.15 + 0.7 * v)
    if down:
        T = P[F]
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        colors[n[:, 2] < 0] = [0.9, 0.15, 0.12, 1]
    ax.add_collection3d(
        Poly3DCollection(
            P[F], facecolors=colors, edgecolors=(0.08, 0.15, 0.2, 0.45), linewidths=0.2
        )
    )
    for dim, lim in zip("xyz", limits):
        getattr(ax, f"set_{dim}lim")(lim)
        getattr(ax, f"set_{dim}label")(dim, labelpad=-2)
    ax.set_box_aspect([1, 1, 1])
    ax.set_proj_type("ortho")
    ax.view_init(elev=CAMERA["elev"], azim=CAMERA["azim"])
    ax.set_title(title, fontsize=9, y=0.93, pad=0)
    ax.tick_params(labelsize=7, pad=-2)


def plot(root):
    root = Path(root)
    out = root / "figures"
    report = json.loads((root / "audit.json").read_text())
    out.mkdir(exist_ok=False)
    data = {}
    meta = {}
    selections = []
    for name in ["on", "guard_only", "off"]:
        data[name] = np.load(root / name / "history.npz", allow_pickle=False)
        meta[name] = json.loads((root / name / "history.json").read_text())
    fig = plt.figure(figsize=(12, 8))
    for col, load in enumerate([0, 2.0, 4.0, 6.0, 6.5, 8.0]):
        name = "on"
        f = next(f for f in meta[name]["frames"] if f["curvature"] == load)
        a = data[name]
        state = f["state"]
        surface(
            fig.add_subplot(2, 3, col + 1, projection="3d"),
            a["states"][state],
            a["F"],
            a["X"],
            f"Protected + response: curvature={load:g}, state={state}",
        )
        selections.append(
            dict(figure="sequence.png", name=name, curvature=load, state=state)
        )
    fig.suptitle(
        "Local rest curvature input; actual triangulated XYZ. Same camera and equal xyz scale.",
        fontsize=12,
    )
    fig.tight_layout()
    fig.savefig(out / "sequence.png", dpi=170)
    plt.close(fig)
    detail_limits = [[-0.18, 0.32], [-0.25, 0.25], [-0.1, 0.4]]
    fig = plt.figure(figsize=(12, 4))
    for col, name in enumerate(["on", "guard_only", "off"]):
        f = meta[name]["frames"][-1]
        a = data[name]
        state = f["state"]
        gap = report["runs"][col]["frames"][-1]["measured_minimum_gap"]
        title = f"{name}: curvature={f['curvature']:g}, measured gap={gap:.4g}"
        if name == "off":
            title += "\nUNPROTECTED DIAGNOSTIC"
        if name == "guard_only":
            title += "\nSTOPPED; force not converged"
        surface(
            fig.add_subplot(1, 3, col + 1, projection="3d"),
            a["states"][state],
            a["F"],
            a["X"],
            title,
            limits=detail_limits,
        )
        selections.append(
            dict(
                figure="contact_detail.png",
                name=name,
                curvature=f["curvature"],
                state=state,
            )
        )
    fig.tight_layout()
    fig.savefig(out / "contact_detail.png", dpi=170)
    plt.close(fig)
    fig = plt.figure(figsize=(12, 4))
    for col, name in enumerate(["on", "guard_only", "off"]):
        f = meta[name]["frames"][-1]
        a = data[name]
        state = f["state"]
        title = f"{name}: curvature={f['curvature']:g}\n{f['exit']}"
        if name == "off":
            witness = report["runs"][col]["frames"][-1]["proper_intersection_witness"]
            title += "\nUNPROTECTED DIAGNOSTIC"
            if witness is not None:
                title += "; INTERSECTION CONFIRMED"
        surface(
            fig.add_subplot(1, 3, col + 1, projection="3d"),
            a["states"][state],
            a["F"],
            a["X"],
            title,
        )
        selections.append(
            dict(
                figure="comparison.png",
                name=name,
                curvature=f["curvature"],
                state=state,
            )
        )
    fig.tight_layout()
    fig.savefig(out / "comparison.png", dpi=170)
    plt.close(fig)
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.5))
    for r in report["runs"]:
        k = [f["curvature"] for f in r["frames"]]
        axes[0].plot(
            k, [f["measured_minimum_gap"] for f in r["frames"]], ".-", label=r["name"]
        )
        axes[1].plot(
            k, [f["contact_force_norm"] for f in r["frames"]], ".-", label=r["name"]
        )
        axes[2].semilogy(
            k,
            [max(1e-12, f["reduced_gradient_inf"]) for f in r["frames"]],
            ".-",
            label=r["name"],
        )
    c = json.loads((root / "config.json").read_text())
    axes[0].axhline(
        c["guard"]["clearance"], color="r", ls=":", label="numerical clearance"
    )
    axes[0].axhline(c["activation"], color="k", ls=":", label="response activation")
    axes[2].axhline(c["tolerance"], color="k", ls=":")
    for ax, title in zip(
        axes,
        [
            "Measured nonincident gap (not path bound)",
            "Contact gradient norm (XYZ)",
            "Constrained gradient infinity norm",
        ],
    ):
        ax.set_title(title, fontsize=9)
        ax.set_xlabel("Input natural curvature")
        ax.legend(fontsize=7)
        ax.grid(alpha=0.2)
    fig.tight_layout()
    fig.savefig(out / "diagnostics.png", dpi=170)
    plt.close(fig)
    edge = json.loads((root / "edge.json").read_text())
    a = np.load(REPO / edge["source"] / "history.npz", allow_pickle=False)
    fig = plt.figure(figsize=(12, 4))
    for col, f in enumerate(edge["frames"]):
        surface(
            fig.add_subplot(1, 3, col + 1, projection="3d"),
            a["P"][f["frame"]],
            a["F"],
            a["X"],
            f"edge q={f['q']:g}: {len(f['downward_face_ids'])} downward faces\nStatic separated; historical path unassessed",
            limits=[[-1.4, 1.4]] * 3,
            down=True,
        )
    fig.tight_layout()
    fig.savefig(out / "edge.png", dpi=170)
    plt.close(fig)
    write_json(
        out / "provenance.json",
        dict(
            camera=CAMERA,
            xyz_limits=LIMITS,
            box_aspect=[1, 1, 1],
            coordinate_transform="none",
            detail_xyz_limits=detail_limits,
            selections=selections,
            archives={
                name: hashlib.sha256(
                    (root / name / "history.npz").read_bytes()
                ).hexdigest()
                for name in data
            },
            edge_archive=edge["sha256"],
            edge_xyz_limits=[[-1.4, 1.4]] * 3,
            figures={
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(out.glob("*.png"))
            },
        ),
    )
    for a in data.values():
        a.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    a = p.parse_args()
    plot(a.root)
