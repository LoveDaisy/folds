#!/usr/bin/env python3
"""Print portable commands by default; execute only the selected step on request."""

import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
RECIPES = json.loads((HERE / "recipes.json").read_text(encoding="utf-8"))


def command(args):
    recipe = RECIPES[args.case]
    root = args.out.resolve()
    case_dir = root / args.case
    mesh_dir = case_dir / "meshes"
    frames = case_dir / "frames"
    solver = recipe["solver"]
    binary = root / "bin" / solver
    required = []
    target = None
    if args.step == "build":
        target = binary
        if solver == "brain_fem":
            cmd = [os.environ.get("NVCC", "nvcc"), "-O3", "-std=c++17",
                   f"-arch={args.cuda_arch}", str(HERE / "src" / "brain_fem.cu"),
                   "-o", str(binary)]
        else:
            cmd = [os.environ.get("CXX", "g++"), "-O3", "-std=c++17"]
            if not args.serial:
                cmd.append("-fopenmp")
            cmd += [str(HERE / "src" / f"{solver}.cpp"), "-o", str(binary)]
    elif args.step == "solve":
        cmd = [str(binary), *recipe["args"], "--out-dir", str(mesh_dir)]
        required = [binary]
        target = mesh_dir
    elif args.step in ("still", "sequence"):
        renderer = recipe["renderer"]
        target = case_dir / "hero.png" if args.step == "still" else frames
        required = [mesh_dir / "final.obj"]
        cmd = [os.environ.get("BLENDER", "blender"), "--background", "--factory-startup",
               "--python-exit-code", "1", "--python", str(HERE / "src" / renderer),
               "--", *recipe["render_args"], "--device", args.device,
               "--res", "1080x1080", "--samples", "64"]
        if args.step == "still":
            cmd += ["--mesh", str(mesh_dir / "final.obj"), "--out", str(target)]
        else:
            # Control presets deliberately save no sequence; do not manufacture one.
            values = recipe["args"]
            count = int(values[values.index("--frames") + 1]) if "--frames" in values else None
            if count in (0, 1) or args.case in ("collision-on", "collision-off", "cage-off", "thick-from-start"):
                raise ValueError("This recipe exports final.obj only; use 'still'.")
            if renderer == "render_brain.py":
                cmd += ["--mode", "sequence"]
            cmd += ["--sequence-dir", str(mesh_dir), "--out-dir", str(frames),
                    "--ref-mesh", str(mesh_dir / "final.obj")]
            required.append(mesh_dir / "frame_0000.obj")
            if renderer == "render_walnut.py":
                # New presentation choice: per-frame visual thickness, not a physical shell.
                cmd += ["--meta-json", str(mesh_dir / "meta.json"), "--thickness-ratio", "0.46"]
                required.append(mesh_dir / "meta.json")
    else:
        target = case_dir / "growth.mp4"
        required = [frames / "frame_0000.png"]
        cmd = [os.environ.get("FFMPEG", "ffmpeg"), "-nostdin", "-n", "-framerate", "24",
               "-start_number", "0", "-i", str(frames / "frame_%04d.png"),
               "-an", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
               "-movflags", "+faststart", str(target)]
    return cmd, target, required


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("build", "solve", "still", "sequence", "encode"))
    parser.add_argument("case", choices=tuple(RECIPES))
    parser.add_argument("--out", type=Path, required=True, help="New output root, separate from source")
    parser.add_argument("--execute", action="store_true", help="Run this step (can be expensive)")
    parser.add_argument("--serial", action="store_true", help="Compile C++ without OpenMP")
    parser.add_argument("--cuda-arch", default="sm_120", help="nvcc target; match your GPU/toolkit")
    parser.add_argument("--device", choices=("auto", "cuda", "optix", "cpu"), default="cpu")
    args = parser.parse_args()
    try:
        cmd, target, required = command(args)
        if args.out.resolve() == HERE or HERE in args.out.resolve().parents:
            raise ValueError("Choose an output root outside studio/.")
        print(shlex.join(cmd), flush=True)
        if not args.execute:
            return
        if target.exists():
            raise ValueError(f"Output already exists: {target}; choose a new output root.")
        for path in required:
            if not path.is_file():
                raise ValueError(f"Missing input: {path}")
        # Leave the solver's output directory absent until the solver creates it.
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(cmd, check=True)
        if not target.exists():
            raise ValueError(f"Command returned without expected output: {target}")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
