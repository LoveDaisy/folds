#!/usr/bin/env python3
"""Bounded source/CLI/build/I-O checks; no CUDA, Blender or production simulation."""

import argparse
import ast
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from types import SimpleNamespace
import zlib

HERE = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(cmd, log):
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
    log.write_text(result.stdout, encoding="utf-8")
    require(result.returncode == 0, f"Command failed; see {log}")
    return result.stdout


def inspect_obj(path):
    vertices, faces = [], []
    for line in path.read_text().splitlines():
        parts = line.split()
        if parts and parts[0] == "v":
            xyz = [float(x) for x in parts[1:]]
            require(len(xyz) == 3 and all(math.isfinite(x) for x in xyz), "Nonfinite vertex")
            vertices.append(xyz)
        elif parts and parts[0] == "f":
            faces.append([int(x.split("/")[0]) for x in parts[1:]])
    require(vertices and faces, f"Empty mesh: {path}")
    for face in faces:
        require(len(face) == 3 and len(set(face)) == 3, "Invalid triangle")
        require(all(1 <= x <= len(vertices) for x in face), "Invalid OBJ index")
    return {"vertices": len(vertices), "triangles": len(faces)}


def png(path, rgb):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\0" + bytes(rgb) * 16 for _ in range(16))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New directory outside studio")
    parser.add_argument("--cxx", default="c++", help="C++17 compiler; serial build")
    args = parser.parse_args()
    out = args.out.resolve()
    require(out != HERE and HERE not in out.parents, "Choose an output outside studio")
    out.mkdir(parents=True, exist_ok=False)
    report = {"checks": [], "samples": {}, "not_run": ["CUDA compile/run", "Blender render", "production solves", "scientific/browser suites"]}

    hashes = json.loads((HERE / "source-hashes.json").read_text())
    for name, expected in hashes.items():
        require(hashlib.sha256((HERE / "src" / name).read_bytes()).hexdigest() == expected, f"Source hash mismatch: {name}")
    report["checks"].append("six source hashes")
    for path in HERE.rglob("*.py"):
        compile(path.read_text(), str(path), "exec")
    report["checks"].append("Python compile without importing bpy or writing caches")

    # Load only the entry module, keeping bytecode outside the delivery tree.
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("studio_run", HERE / "run.py")
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    for case, recipe in entry.RECIPES.items():
        solver_text = (HERE / "src" / (recipe["solver"] + (".cu" if recipe["solver"] == "brain_fem" else ".cpp"))).read_text()
        for value in recipe["args"]:
            if value.startswith("--"):
                require(f'"{value}"' in solver_text, f"Unknown solver flag {value}")
        for step in ("build", "solve", "still", "encode", "sequence"):
            options = SimpleNamespace(case=case, step=step, out=out / "planned", serial=True,
                                      cuda_arch="sm_120", device="cpu")
            try:
                cmd, _, _ = entry.command(options)
            except ValueError:
                require(step == "sequence" and case not in ("sparassis", "wood-ear", "walnut", "brain"), "Unexpected rejected recipe")
                continue
            if step in ("still", "sequence"):
                # Exercise the real original argument parser without importing Blender.
                tree = ast.parse((HERE / "src" / recipe["renderer"]).read_text())
                nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "parse_args"]
                globals_ = {"argparse": argparse, "sys": SimpleNamespace(argv=cmd)}
                for n in tree.body:
                    if isinstance(n, ast.Assign) and all(isinstance(t, ast.Name) for t in n.targets):
                        try:
                            value = ast.literal_eval(n.value)
                        except (ValueError, TypeError):
                            continue
                        for t in n.targets:
                            globals_[t.id] = value
                exec(compile(ast.Module(body=nodes, type_ignores=[]), "<renderer-parser>", "exec"), globals_)
                globals_["parse_args"]()
    require(not (out / "planned").exists(), "Planning unexpectedly wrote outputs")
    report["checks"].append("all recipe command plans and real renderer parsers; no planning writes")

    for solver, presets in (("diff_growth", ("sparassis", "wood_ear", "wood_ear_cluster", "collision_on", "collision_off")),
                            ("walnut_growth", ("walnut_hero", "cage_off", "thick_from_start"))):
        binary = out / solver
        run([args.cxx, "-std=c++17", "-O1", str(HERE / "src" / f"{solver}.cpp"), "-o", str(binary)], out / f"{solver}-build.log")
        for preset in presets:
            folder = out / preset
            is_control = preset in ("collision_on", "collision_off", "cage_off", "thick_from_start")
            count = 1 if is_control else 2
            cmd = [str(binary), "--preset", preset, "--steps", "2", "--frames", str(count),
                   "--max-tris", "1600", "--out-dir", str(folder)]
            if solver == "walnut_growth":
                cmd.append("--no-shell-export")
            run(cmd, out / f"{preset}-sample.log")
            meshes = sorted(folder.glob("frame_*.obj"))
            require(len(meshes) == (0 if is_control else 2), "Frame schedule mismatch")
            final = inspect_obj(folder / "final.obj")
            for mesh in meshes:
                inspect_obj(mesh)
            if solver == "diff_growth":
                stats = dict(line.split("=", 1) for line in (folder / "stats.txt").read_text().splitlines())
                require(stats["preset"] == preset and int(stats["frames"]) == len(meshes), "Stats mismatch")
                require(int(stats["final_tris"]) == final["triangles"], "Triangle count mismatch")
            else:
                meta = json.loads((folder / "meta.json").read_text())
                require(meta["preset"] == preset and len(meta["frame_r_rep"]) == len(meshes), "Metadata mismatch")
                require(meta["use_cage"] == (preset != "cage_off"), "Cage mismatch")
                require(meta["tris"] == final["triangles"], "Triangle count mismatch")
                if meshes:
                    require(meshes[-1].read_bytes() == (folder / "final.obj").read_bytes(), "Walnut terminal frame mismatch")
            report["samples"][preset] = {**final, "sequence_frames": len(meshes)}
    report["checks"].append("two serial C++17 builds, eight tiny preset runs and OBJ/metadata readback")

    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        frames = out / "codec" / "sparassis" / "frames"
        frames.mkdir(parents=True)
        png(frames / "frame_0000.png", (220, 30, 20))
        png(frames / "frame_0001.png", (20, 30, 220))
        run([sys.executable, str(HERE / "run.py"), "encode", "sparassis", "--out", str(out / "codec"), "--execute"], out / "encode.log")
        movie = frames.parent / "growth.mp4"
        probe = json.loads(run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(movie)], out / "ffprobe.json"))
        streams = probe["streams"]
        require(len(streams) == 1 and streams[0]["codec_name"] == "h264", "Unexpected streams")
        require(streams[0]["pix_fmt"] == "yuv420p" and streams[0]["nb_read_frames"] == "2", "Encoding mismatch")
        require(streams[0]["r_frame_rate"] == "24/1", "Frame rate mismatch")
        rejected = subprocess.run([sys.executable, str(HERE / "run.py"), "encode", "sparassis", "--out", str(out / "codec"), "--execute"], capture_output=True, text=True, timeout=10)
        require(rejected.returncode != 0 and "already exists" in rejected.stderr, "Existing output not refused")
        report["checks"].append("two synthetic PNGs encoded through entry: H.264, 24fps, yuv420p, no audio; overwrite refused")
    else:
        report["not_run"].append("codec fixture: ffmpeg/ffprobe unavailable")
    report["status"] = "passed"
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
