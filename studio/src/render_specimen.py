#!/usr/bin/env python3
"""Headless Blender 4.x Cycles museum-grade specimen renderer for folds Nature Showcase.

Supports:
  1. Single-frame museum renders (--mesh ... --out ...)
  2. Batch growth-sequence renders in a single Blender process (--sequence-dir ... --out-dir ...)
  3. Material presets: wood_ear (dark wet gelatinous), sparassis (creamy ivory), walnut, brain
  4. Lighting modes: studio, backlit
  5. Visual styles: organic, wireframe, split
  6. Shared camera framing via --camera-ref for apples-to-apples A/B comparisons
"""

import argparse
import glob
import math
import os
import sys
import time
import bpy
from mathutils import Vector


PRESETS = ("wood_ear", "sparassis", "walnut", "brain")
LIGHTINGS = ("studio", "backlit")
STYLES = ("organic", "wireframe", "split")


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    p = argparse.ArgumentParser(description="Render 3D fold specimens or growth sequences with Blender Cycles.")
    p.add_argument("--mesh", help="Input single mesh path (.obj or .ply)")
    p.add_argument("--out", help="Output single PNG path")
    p.add_argument("--sequence-dir", help="Directory containing frame_*.obj for batch rendering")
    p.add_argument("--out-dir", help="Output directory for batch PNG frames")
    p.add_argument("--ref-mesh", help="Reference mesh for grounding, lights & camera framing (optional)")
    p.add_argument("--camera-ref", help="Alias for --ref-mesh in single-frame mode (locks camera/grounding)")
    p.add_argument("--frame-pattern", default="frame_*.obj", help="Glob pattern inside --sequence-dir")
    p.add_argument("--frame-step", type=int, default=1, help="Render every Nth frame in sequence mode")
    p.add_argument("--orbit-deg", type=float, default=0.0, help="Total azimuth orbit degrees across sequence")
    p.add_argument("--zoom-start", type=float, default=1.0, help="Initial camera distance multiplier for sequence")

    p.add_argument("--preset", choices=PRESETS, default="wood_ear", help="Material/lighting preset")
    p.add_argument("--lighting", choices=LIGHTINGS, default="studio", help="Lighting mood")
    p.add_argument("--style", choices=STYLES, default="organic", help="Visual shader style")
    p.add_argument("--samples", type=int, default=64, help="Cycles render samples")
    p.add_argument("--res", default="1280x960", help="Resolution WxH, e.g. 1280x960")
    p.add_argument(
        "--thickness",
        type=float,
        default=0.012,
        help="Solidify modifier thickness in mesh units (<=0 disables solidify)",
    )
    p.add_argument(
        "--subsurf",
        type=int,
        default=1,
        help="Catmull-Clark subdivision levels after solidify (0 disables)",
    )
    p.add_argument(
        "--device",
        choices=("auto", "optix", "cuda", "cpu"),
        default="auto",
        help="Cycles compute backend",
    )
    p.add_argument("--azimuth", type=float, default=38.0, help="Camera azimuth in degrees")
    p.add_argument("--elevation", type=float, default=34.0, help="Camera elevation in degrees")
    p.add_argument("--lens", type=float, default=55.0, help="Camera focal length (mm)")
    p.add_argument("--fill-ratio", type=float, default=0.80, help="Target fraction of viewport filled")
    p.add_argument("--exposure", type=float, default=None, help="Override AgX exposure")
    p.add_argument(
        "--up-axis",
        choices=("Z", "Y"),
        default="Z",
        help="Source mesh up axis (Z preserves raw XY-plane scientific meshes)",
    )
    p.add_argument("--no-floor", action="store_true", help="Disable studio floor plane")
    p.add_argument("--transparent", action="store_true", help="Transparent film background")
    p.add_argument("--no-denoise", action="store_true", help="Disable Cycles denoising")
    return p.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def configure_cycles_device(requested: str, use_denoise: bool):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences

    def try_backend(backend_type: str):
        try:
            prefs.compute_device_type = backend_type
            prefs.refresh_devices()
        except Exception as exc:
            print(f"[cycles] Backend {backend_type} unavailable: {exc}", flush=True)
            return None

        matching = [d for d in prefs.devices if d.type == backend_type]
        if not matching:
            return None

        for d in prefs.devices:
            d.use = d.type == backend_type
        scene.cycles.device = "GPU"
        return [d.name for d in matching]

    active_backend = "CPU"
    active_devices = ["CPU"]

    if requested == "auto":
        order = ("OPTIX", "CUDA")
    elif requested == "optix":
        order = ("OPTIX",)
    elif requested == "cuda":
        order = ("CUDA",)
    else:
        order = ()

    for backend in order:
        names = try_backend(backend)
        if names:
            active_backend = backend
            active_devices = names
            break
    else:
        if requested in ("optix", "cuda"):
            raise RuntimeError(f"Requested Cycles backend '{requested}' is not available.")
        prefs.compute_device_type = "NONE"
        scene.cycles.device = "CPU"
        active_backend = "CPU"
        active_devices = [f"CPU ({os.cpu_count() or 1} threads)"]

    scene.cycles.use_denoising = use_denoise
    if use_denoise:
        if active_backend == "OPTIX":
            try:
                scene.cycles.denoiser = "OPTIX"
            except Exception:
                scene.cycles.denoiser = "OPENIMAGEDENOISE"
        else:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"

    print(
        f"[cycles] Active backend={active_backend} devices={active_devices} "
        f"denoise={scene.cycles.use_denoising} ({getattr(scene.cycles, 'denoiser', 'N/A')})",
        flush=True,
    )
    return active_backend, active_devices


def import_mesh_object(mesh_path: str, up_axis: str, name: str = "Specimen"):
    before = set(bpy.context.scene.objects)
    ext = os.path.splitext(mesh_path)[1].lower()
    if ext == ".obj":
        if up_axis == "Z":
            bpy.ops.wm.obj_import(filepath=mesh_path, forward_axis="Y", up_axis="Z")
        else:
            bpy.ops.wm.obj_import(filepath=mesh_path, forward_axis="NEGATIVE_Z", up_axis="Y")
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=mesh_path)
    else:
        raise ValueError(f"Unsupported mesh extension: {ext}")

    added = [obj for obj in bpy.context.scene.objects if obj not in before and obj.type == "MESH"]
    if not added:
        raise RuntimeError(f"No mesh objects imported from {mesh_path}")

    bpy.ops.object.select_all(action="DESELECT")
    for obj in added:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = added[0]
    if len(added) > 1:
        bpy.ops.object.join()

    obj = bpy.context.view_layer.objects.active
    obj.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    mesh = obj.data
    mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()
    return obj


def add_organic_modifiers(obj, thickness: float, subsurf: int):
    if thickness > 0.0:
        mod_solid = obj.modifiers.new(name="Solidify", type="SOLIDIFY")
        mod_solid.thickness = thickness
        mod_solid.offset = 0.0
        # IMPORTANT: use_even_offset=False prevents extreme vertex-normal spikes at sharp creases!
        mod_solid.use_even_offset = False
        mod_solid.use_rim = True
        mod_solid.use_rim_only = False

    if subsurf > 0:
        mod_sub = obj.modifiers.new(name="Subsurf", type="SUBSURF")
        mod_sub.subdivision_type = "CATMULL_CLARK"
        mod_sub.levels = subsurf
        mod_sub.render_levels = subsurf


def get_evaluated_world_verts(obj):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph)
    eval_mesh = eval_obj.to_mesh()
    mat = eval_obj.matrix_world
    verts = [mat @ v.co for v in eval_mesh.vertices]
    eval_obj.to_mesh_clear()
    return verts


def compute_ground_offset(obj):
    verts = get_evaluated_world_verts(obj)
    xs = [v.x for v in verts]
    ys = [v.y for v in verts]
    zs = [v.z for v in verts]
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    min_z = min(zs)
    return Vector((-cx, -cy, -min_z))


def apply_offset_and_measure(obj, offset: Vector):
    obj.location = offset
    bpy.context.view_layer.update()
    verts = get_evaluated_world_verts(obj)
    vmin = Vector((min(v.x for v in verts), min(v.y for v in verts), min(v.z for v in verts)))
    vmax = Vector((max(v.x for v in verts), max(v.y for v in verts), max(v.z for v in verts)))
    center = 0.5 * (vmin + vmax)
    extent = vmax - vmin
    radius = max(0.5 * extent.length, 1e-4)
    return verts, vmin, vmax, center, extent, radius


def set_bsdf_input(bsdf, name: str, value):
    sock = bsdf.inputs.get(name)
    if sock is not None:
        sock.default_value = value
    else:
        print(f"[material] Warning: Principled BSDF socket '{name}' not found", flush=True)


def build_organic_shader_branch(nt, tex_coord, preset: str, lighting: str):
    """Builds the organic shader subgraph and returns its output Shader socket."""
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (350, 120)

    noise_broad = nt.nodes.new("ShaderNodeTexNoise")
    noise_broad.location = (-680, 260)
    noise_broad.inputs["Detail"].default_value = 4.5
    noise_broad.inputs["Roughness"].default_value = 0.55

    noise_micro = nt.nodes.new("ShaderNodeTexNoise")
    noise_micro.location = (-680, -240)
    noise_micro.inputs["Detail"].default_value = 8.0
    noise_micro.inputs["Roughness"].default_value = 0.65

    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.location = (-360, 420)
    ao.samples = 16
    ao.only_local = True

    mix_col = nt.nodes.new("ShaderNodeMix")
    mix_col.data_type = "RGBA"
    mix_col.location = (-40, 320)

    map_rough = nt.nodes.new("ShaderNodeMapRange")
    map_rough.location = (-40, 40)
    map_rough.inputs["From Min"].default_value = 0.25
    map_rough.inputs["From Max"].default_value = 0.75

    # Combine two scales of organic relief for soft fleshy bump (never smooth polished stone!)
    mix_bump_h = nt.nodes.new("ShaderNodeMix")
    mix_bump_h.data_type = "FLOAT"
    mix_bump_h.location = (-260, -240)
    mix_bump_h.inputs["Factor"].default_value = 0.35

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (60, -240)
    bump.inputs["Distance"].default_value = 0.012

    nt.links.new(tex_coord.outputs["Object"], noise_broad.inputs["Vector"])
    nt.links.new(tex_coord.outputs["Object"], noise_micro.inputs["Vector"])
    nt.links.new(noise_broad.outputs["Fac"], map_rough.inputs["Value"])
    nt.links.new(noise_broad.outputs["Fac"], mix_bump_h.inputs["A"])
    nt.links.new(noise_micro.outputs["Fac"], mix_bump_h.inputs["B"])
    nt.links.new(mix_bump_h.outputs["Result"], bump.inputs["Height"])
    nt.links.new(ao.outputs["AO"], mix_col.inputs["Factor"])
    nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])
    nt.links.new(map_rough.outputs["Result"], bsdf.inputs["Roughness"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    if preset == "wood_ear":
        # Authentic hydrated black wood-ear (Auricularia):
        # Deep espresso-black fleshy tissue, soft moist gelatinous sheen (NOT hard glossy lacquer/chocolate!),
        # subtle organic vein micro-relief, and glowing dark-mahogany/amber thin edges!
        noise_broad.inputs["Scale"].default_value = 14.0
        noise_broad.inputs["Detail"].default_value = 6.0
        noise_broad.inputs["Distortion"].default_value = 1.15
        noise_micro.inputs["Scale"].default_value = 88.0
        noise_micro.inputs["Detail"].default_value = 9.0
        ao.inputs["Distance"].default_value = 0.38

        # Deep hydrated espresso-black (very low linear albedo so thick flesh reads rich velvety black-umber)
        mix_col.inputs["A"].default_value = (0.0014, 0.0006, 0.0004, 1.0)
        mix_col.inputs["B"].default_value = (0.0085, 0.0030, 0.0014, 1.0)

        # Soft moist gelatinous roughness (eliminates blown-out silver/ceramic glare!)
        map_rough.inputs["To Min"].default_value = 0.28
        map_rough.inputs["To Max"].default_value = 0.46

        # Pronounced soft fleshy two-scale micro-relief (organic fungal veins + fine moist tissue)
        mix_bump_h.inputs["Factor"].default_value = 0.45
        bump.inputs["Distance"].default_value = 0.015
        bump.inputs["Strength"].default_value = 0.28

        # Moist water-film sheen with soft organic micro-breakup (wet & soft, NOT glassy mirror!)
        coat_bump = nt.nodes.new("ShaderNodeBump")
        coat_bump.location = (60, -440)
        coat_bump.inputs["Distance"].default_value = 0.012
        coat_bump.inputs["Strength"].default_value = 0.20
        nt.links.new(mix_bump_h.outputs["Result"], coat_bump.inputs["Height"])
        if bsdf.inputs.get("Coat Normal") is not None:
            nt.links.new(coat_bump.outputs["Normal"], bsdf.inputs["Coat Normal"])

        map_coat_r = nt.nodes.new("ShaderNodeMapRange")
        map_coat_r.location = (-40, -140)
        map_coat_r.inputs["From Min"].default_value = 0.25
        map_coat_r.inputs["From Max"].default_value = 0.75
        map_coat_r.inputs["To Min"].default_value = 0.14
        map_coat_r.inputs["To Max"].default_value = 0.26
        nt.links.new(noise_broad.outputs["Fac"], map_coat_r.inputs["Value"])
        if bsdf.inputs.get("Coat Roughness") is not None:
            nt.links.new(map_coat_r.outputs["Result"], bsdf.inputs["Coat Roughness"])

        set_bsdf_input(bsdf, "IOR", 1.35)
        set_bsdf_input(bsdf, "Specular IOR Level", 0.24)
        set_bsdf_input(bsdf, "Subsurface Weight", 0.90)
        set_bsdf_input(bsdf, "Subsurface Scale", 0.050)
        # Deep mahogany-amber scatter: thick core stays near-black, thin rims glow rich dark amber-mahogany!
        set_bsdf_input(bsdf, "Subsurface Radius", (1.0, 0.18, 0.020))
        set_bsdf_input(bsdf, "Subsurface Anisotropy", 0.62)
        set_bsdf_input(bsdf, "Transmission Weight", 0.12 if lighting == "studio" else 0.22)
        set_bsdf_input(bsdf, "Coat Weight", 0.44)
        set_bsdf_input(bsdf, "Coat IOR", 1.333)  # water film

        translucent = nt.nodes.new("ShaderNodeBsdfTranslucent")
        translucent.location = (350, -340)
        # Authentic deep golden-mahogany backlit wood-ear translucency (rich dark amber, not bright red)
        translucent.inputs["Color"].default_value = (0.38, 0.095, 0.012, 1.0)
        nt.links.new(bump.outputs["Normal"], translucent.inputs["Normal"])

        mix_shader = nt.nodes.new("ShaderNodeMixShader")
        mix_shader.location = (600, 80)
        mix_shader.inputs["Fac"].default_value = 0.12 if lighting == "studio" else 0.21
        nt.links.new(bsdf.outputs["BSDF"], mix_shader.inputs[1])
        nt.links.new(translucent.outputs["BSDF"], mix_shader.inputs[2])
        return mix_shader.outputs["Shader"]

    elif preset == "sparassis":
        # Delicate creamy ivory / pale champagne cauliflower mushroom ribbons
        noise_broad.inputs["Scale"].default_value = 6.5
        noise_broad.inputs["Distortion"].default_value = 0.25
        noise_micro.inputs["Scale"].default_value = 44.0
        ao.inputs["Distance"].default_value = 0.36

        mix_col.inputs["A"].default_value = (0.54, 0.40, 0.22, 1.0)
        mix_col.inputs["B"].default_value = (0.91, 0.84, 0.70, 1.0)

        # Soft velvety matte fungal tissue (not plastic/glossy)
        map_rough.inputs["To Min"].default_value = 0.45
        map_rough.inputs["To Max"].default_value = 0.65
        mix_bump_h.inputs["Factor"].default_value = 0.45
        bump.inputs["Distance"].default_value = 0.008
        bump.inputs["Strength"].default_value = 0.10

        set_bsdf_input(bsdf, "IOR", 1.40)
        set_bsdf_input(bsdf, "Specular IOR Level", 0.28)
        set_bsdf_input(bsdf, "Subsurface Weight", 0.94)
        set_bsdf_input(bsdf, "Subsurface Scale", 0.048)
        set_bsdf_input(bsdf, "Subsurface Radius", (1.0, 0.68, 0.32))
        set_bsdf_input(bsdf, "Subsurface Anisotropy", 0.35)
        set_bsdf_input(bsdf, "Coat Weight", 0.05)
        set_bsdf_input(bsdf, "Coat Roughness", 0.36)

        translucent = nt.nodes.new("ShaderNodeBsdfTranslucent")
        translucent.location = (350, -340)
        translucent.inputs["Color"].default_value = (0.96, 0.82, 0.54, 1.0)
        nt.links.new(bump.outputs["Normal"], translucent.inputs["Normal"])

        mix_shader = nt.nodes.new("ShaderNodeMixShader")
        mix_shader.location = (600, 80)
        mix_shader.inputs["Fac"].default_value = 0.13
        nt.links.new(bsdf.outputs["BSDF"], mix_shader.inputs[1])
        nt.links.new(translucent.outputs["BSDF"], mix_shader.inputs[2])
        return mix_shader.outputs["Shader"]

    elif preset == "walnut":
        noise_broad.inputs["Scale"].default_value = 7.0
        noise_micro.inputs["Scale"].default_value = 55.0
        ao.inputs["Distance"].default_value = 0.25
        mix_col.inputs["A"].default_value = (0.14, 0.065, 0.025, 1.0)
        mix_col.inputs["B"].default_value = (0.42, 0.23, 0.10, 1.0)
        map_rough.inputs["To Min"].default_value = 0.56
        map_rough.inputs["To Max"].default_value = 0.78
        bump.inputs["Strength"].default_value = 0.11
        set_bsdf_input(bsdf, "IOR", 1.46)
        set_bsdf_input(bsdf, "Specular IOR Level", 0.30)
        set_bsdf_input(bsdf, "Subsurface Weight", 0.22)
        set_bsdf_input(bsdf, "Subsurface Scale", 0.016)
        set_bsdf_input(bsdf, "Subsurface Radius", (0.95, 0.48, 0.18))
        return bsdf.outputs["BSDF"]

    else:  # brain
        noise_broad.inputs["Scale"].default_value = 5.0
        noise_micro.inputs["Scale"].default_value = 38.0
        ao.inputs["Distance"].default_value = 0.30
        mix_col.inputs["A"].default_value = (0.42, 0.17, 0.17, 1.0)
        mix_col.inputs["B"].default_value = (0.80, 0.52, 0.48, 1.0)
        map_rough.inputs["To Min"].default_value = 0.26
        map_rough.inputs["To Max"].default_value = 0.40
        bump.inputs["Strength"].default_value = 0.035
        set_bsdf_input(bsdf, "IOR", 1.40)
        set_bsdf_input(bsdf, "Specular IOR Level", 0.48)
        set_bsdf_input(bsdf, "Subsurface Weight", 0.86)
        set_bsdf_input(bsdf, "Subsurface Scale", 0.042)
        set_bsdf_input(bsdf, "Subsurface Radius", (1.0, 0.32, 0.26))
        set_bsdf_input(bsdf, "Coat Weight", 0.58)
        set_bsdf_input(bsdf, "Coat Roughness", 0.13)
        return bsdf.outputs["BSDF"]


def build_wireframe_shader_branch(nt):
    """Scientific dark-slate mesh with glowing triangle wireframe overlay."""
    base = nt.nodes.new("ShaderNodeBsdfPrincipled")
    base.location = (320, -640)
    set_bsdf_input(base, "Base Color", (0.04, 0.07, 0.11, 1.0))
    set_bsdf_input(base, "Roughness", 0.45)
    set_bsdf_input(base, "Specular IOR Level", 0.4)

    wire_em = nt.nodes.new("ShaderNodeEmission")
    wire_em.location = (320, -860)
    wire_em.inputs["Color"].default_value = (0.35, 0.85, 1.0, 1.0)
    wire_em.inputs["Strength"].default_value = 1.6

    wf = nt.nodes.new("ShaderNodeWireframe")
    wf.location = (80, -760)
    wf.use_pixel_size = True
    wf.inputs["Size"].default_value = 1.15

    mix_wf = nt.nodes.new("ShaderNodeMixShader")
    mix_wf.location = (600, -680)
    nt.links.new(wf.outputs["Fac"], mix_wf.inputs["Fac"])
    nt.links.new(base.outputs["BSDF"], mix_wf.inputs[1])
    nt.links.new(wire_em.outputs["Emission"], mix_wf.inputs[2])
    return mix_wf.outputs["Shader"]


def build_material(preset: str, lighting: str, style: str):
    mat = bpy.data.materials.new(name=f"Mat_{preset}_{style}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (920, 0)

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-950, 0)

    if style == "wireframe":
        wf_out = build_wireframe_shader_branch(nt)
        nt.links.new(wf_out, out.inputs["Surface"])
    elif style == "split":
        org_out = build_organic_shader_branch(nt, tex_coord, preset, lighting)
        wf_out = build_wireframe_shader_branch(nt)
        geom = nt.nodes.new("ShaderNodeNewGeometry")
        geom.location = (300, -1080)
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        sep.location = (480, -1080)
        gt = nt.nodes.new("ShaderNodeMath")
        gt.operation = "GREATER_THAN"
        gt.location = (640, -1080)
        gt.inputs[1].default_value = 0.0
        mix_split = nt.nodes.new("ShaderNodeMixShader")
        mix_split.location = (760, 0)
        nt.links.new(geom.outputs["Position"], sep.inputs["Vector"])
        nt.links.new(sep.outputs["X"], gt.inputs[0])
        nt.links.new(gt.outputs["Value"], mix_split.inputs["Fac"])
        nt.links.new(org_out, mix_split.inputs[1])
        nt.links.new(wf_out, mix_split.inputs[2])
        nt.links.new(mix_split.outputs["Shader"], out.inputs["Surface"])
    else:
        org_out = build_organic_shader_branch(nt, tex_coord, preset, lighting)
        nt.links.new(org_out, out.inputs["Surface"])

    return mat


def setup_world(preset: str, lighting: str):
    world = bpy.data.worlds.new("MuseumWorld")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")

    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[1].position = 0.55
    if lighting == "backlit":
        ramp.color_ramp.elements[0].color = (0.004, 0.004, 0.006, 1.0)
        ramp.color_ramp.elements[1].color = (0.012, 0.013, 0.018, 1.0)
        bg.inputs["Strength"].default_value = 0.18
    elif preset == "wood_ear":
        ramp.color_ramp.elements[0].color = (0.006, 0.007, 0.009, 1.0)
        ramp.color_ramp.elements[1].color = (0.018, 0.020, 0.025, 1.0)
        bg.inputs["Strength"].default_value = 0.28
    else:
        ramp.color_ramp.elements[0].color = (0.008, 0.009, 0.012, 1.0)
        ramp.color_ramp.elements[1].color = (0.022, 0.025, 0.032, 1.0)
        bg.inputs["Strength"].default_value = 0.32

    nt.links.new(tex_coord.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def create_studio_floor(radius: float):
    bpy.ops.mesh.primitive_plane_add(size=radius * 30.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"

    mat = bpy.data.materials.new("Mat_StudioFloor")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.8, 1.8, 1.0)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.0007, 0.0008, 0.0011, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.0022, 0.0025, 0.0033, 1.0)

    set_bsdf_input(bsdf, "Roughness", 0.96)
    set_bsdf_input(bsdf, "Specular IOR Level", 0.012)
    set_bsdf_input(bsdf, "Coat Weight", 0.0)

    nt.links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    floor.data.materials.append(mat)
    return floor


def aim_object_at(obj, target: Vector):
    direction = target - obj.location
    rot_quat = direction.to_track_quat("-Z", "Y")
    obj.rotation_euler = rot_quat.to_euler()


def add_area_light(name, location, target, energy, color, size, shape="DISK", spread_deg=70.0):
    light_data = bpy.data.lights.new(name=name, type="AREA")
    light_data.energy = energy
    light_data.color = color
    light_data.shape = shape
    light_data.size = size
    if hasattr(light_data, "spread"):
        light_data.spread = math.radians(spread_deg)
    light_obj = bpy.data.objects.new(name=name, object_data=light_data)
    bpy.context.collection.objects.link(light_obj)
    light_obj.location = Vector(location)
    aim_object_at(light_obj, target)
    light_obj.visible_camera = False
    return light_obj


def setup_studio_lights(center: Vector, radius: float, cam_az_deg: float, preset: str, lighting: str, spec_col=None):
    az = math.radians(cam_az_deg)
    scale2 = radius * radius

    def polar_pos(d_az_deg: float, elev_deg: float, dist_mult: float):
        a = az + math.radians(d_az_deg)
        e = math.radians(elev_deg)
        d = radius * dist_mult
        return center + Vector(
            (d * math.cos(e) * math.cos(a), d * math.cos(e) * math.sin(a), d * math.sin(e))
        )

    if preset == "wood_ear":
        if lighting == "backlit":
            # Dramatic rim + warm backlight shining through dark-amber thin gelatinous margins!
            key_energy = 11.0 * scale2
            key_color = (0.96, 0.92, 0.88)
            back_energy = 260.0 * scale2
            back_color = (1.0, 0.80, 0.46)
            rim_energy = 56.0 * scale2
            rim_color = (0.82, 0.91, 1.0)
            fill_energy = 5.0 * scale2
            fill_color = (0.76, 0.85, 1.0)
            back_elev = 12.0
            back_spread = 42.0
        else:
            # Museum studio: gentle grazing key (no harsh white glare!) + lush warm translucency
            key_energy = 18.0 * scale2
            key_color = (1.0, 0.94, 0.86)
            back_energy = 155.0 * scale2
            back_color = (1.0, 0.80, 0.48)
            rim_energy = 40.0 * scale2
            rim_color = (0.80, 0.90, 1.0)
            fill_energy = 7.0 * scale2
            fill_color = (0.78, 0.87, 1.0)
            back_elev = 16.0
            back_spread = 45.0
    elif preset == "sparassis":
        key_energy = 22.0 * scale2
        key_color = (1.0, 0.95, 0.88)
        back_energy = 52.0 * scale2
        back_color = (1.0, 0.90, 0.72)
        rim_energy = 30.0 * scale2
        rim_color = (0.78, 0.89, 1.0)
        fill_energy = 8.0 * scale2
        fill_color = (0.78, 0.86, 1.0)
        back_elev = 22.0
        back_spread = 55.0
    else:
        key_energy = 24.0 * scale2
        key_color = (1.0, 0.94, 0.88)
        back_energy = 45.0 * scale2
        back_color = (0.92, 0.95, 1.0)
        rim_energy = 28.0 * scale2
        rim_color = (0.80, 0.90, 1.0)
        fill_energy = 8.0 * scale2
        fill_color = (0.78, 0.86, 1.0)
        back_elev = 20.0
        back_spread = 55.0

    # 1. Grazing Key Light (soft size for lush wet specular bands without hard hotspots)
    add_area_light(
        "KeyLight",
        polar_pos(-64.0, 34.0, 3.6),
        center,
        energy=key_energy,
        color=key_color,
        size=radius * 1.45,
        shape="DISK",
        spread_deg=56.0,
    )

    # 2. Focused Back / Translucency Light (light-linked to specimen so it NEVER washes out the studio floor!)
    back_light = add_area_light(
        "BackTranslucencyLight",
        polar_pos(175.0, max(10.0, back_elev - 4.0), 2.7),
        center + Vector((0.0, 0.0, 0.14 * radius)),
        energy=back_energy,
        color=back_color,
        size=radius * 1.15,
        shape="DISK",
        spread_deg=back_spread,
    )
    if spec_col is not None and hasattr(back_light, "light_linking"):
        back_light.light_linking.receiver_collection = spec_col

    # 3. Cool High Rim Light (catches wet folded ridges and separates silhouette)
    add_area_light(
        "CoolRimLight",
        polar_pos(118.0, 46.0, 3.6),
        center,
        energy=rim_energy,
        color=rim_color,
        size=radius * 1.1,
        shape="DISK",
        spread_deg=52.0,
    )

    # 4. Soft Cool Fill
    add_area_light(
        "SoftFillLight",
        polar_pos(68.0, 24.0, 4.3),
        center,
        energy=fill_energy,
        color=fill_color,
        size=radius * 2.3,
        shape="DISK",
        spread_deg=85.0,
    )


def compute_camera_framing(
    verts, center: Vector, az_deg: float, elev_deg: float, lens_mm: float, res_x: int, res_y: int, fill_ratio: float
):
    sensor_width = 36.0
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    view_dir = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))).normalized()

    world_up = Vector((0.0, 0.0, 1.0))
    if abs(view_dir.dot(world_up)) > 0.995:
        world_up = Vector((0.0, 1.0, 0.0))
    right = world_up.cross(view_dir).normalized()
    up = view_dir.cross(right).normalized()

    aspect = res_x / float(res_y)
    if aspect >= 1.0:
        sensor_w = sensor_width
        sensor_h = sensor_w / aspect
    else:
        sensor_h = sensor_width
        sensor_w = sensor_h * aspect
    tan_hfov = (0.5 * sensor_w) / lens_mm
    tan_vfov = (0.5 * sensor_h) / lens_mm

    xs = [(v - center).dot(right) for v in verts]
    ys = [(v - center).dot(up) for v in verts]

    shift_x = 0.5 * (min(xs) + max(xs))
    shift_y = 0.5 * (min(ys) + max(ys))
    target = center + right * shift_x + up * shift_y

    req_d = 0.5
    for v in verts:
        rel = v - target
        px = abs(rel.dot(right))
        py = abs(rel.dot(up))
        pz = rel.dot(view_dir)
        dx = pz + px / (fill_ratio * tan_hfov)
        dy = pz + py / (fill_ratio * tan_vfov)
        if dx > req_d:
            req_d = dx
        if dy > req_d:
            req_d = dy

    return target, req_d


def create_camera(lens_mm: float):
    cam_data = bpy.data.cameras.new("SpecimenCamera")
    cam_data.lens = lens_mm
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.005
    cam_data.clip_end = 500.0
    cam_obj = bpy.data.objects.new("SpecimenCamera", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj
    return cam_obj


def place_camera(cam_obj, target: Vector, dist: float, az_deg: float, elev_deg: float):
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    view_dir = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))).normalized()
    cam_obj.location = target + view_dir * dist
    aim_object_at(cam_obj, target)


def configure_render_settings(res_x: int, res_y: int, samples: int, transparent: bool, exposure: float):
    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if transparent else "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.film_transparent = transparent

    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.max_bounces = 10
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 8
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.volume_bounces = 2
    scene.cycles.sample_clamp_indirect = 8.0

    try:
        scene.view_settings.view_transform = "AgX"
        try:
            scene.view_settings.look = "AgX - Medium High Contrast"
        except Exception:
            scene.view_settings.look = "None"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    scene.view_settings.exposure = exposure


def remove_object_and_mesh(obj):
    if obj is None:
        return
    mesh_data = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if mesh_data is not None and mesh_data.users == 0:
        bpy.data.meshes.remove(mesh_data)


def main():
    t0 = time.perf_counter()
    args = parse_args()
    res_x, res_y = [int(v) for v in args.res.lower().split("x")]

    is_sequence = bool(args.sequence_dir)
    if is_sequence:
        if not args.out_dir:
            raise ValueError("--out-dir is required when using --sequence-dir")
        os.makedirs(args.out_dir, exist_ok=True)
        frame_paths = sorted(glob.glob(os.path.join(args.sequence_dir, args.frame_pattern)))
        frame_paths = frame_paths[:: max(1, args.frame_step)]
        if not frame_paths:
            raise RuntimeError(f"No frames matching {args.frame_pattern} in {args.sequence_dir}")
        ref_path = args.ref_mesh or args.camera_ref or frame_paths[-1]
    else:
        if not args.mesh or not args.out:
            raise ValueError("--mesh and --out are required for single-frame rendering")
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        ref_path = args.camera_ref or args.ref_mesh or args.mesh

    clear_scene()
    backend, devices = configure_cycles_device(args.device, use_denoise=not args.no_denoise)

    # 1. Measure reference mesh to lock studio floor, lighting scale, and camera framing
    ref_obj = import_mesh_object(ref_path, args.up_axis, name="RefSpecimen")
    add_organic_modifiers(ref_obj, args.thickness, args.subsurf)
    ground_offset = compute_ground_offset(ref_obj)
    ref_verts, vmin, vmax, center, extent, radius = apply_offset_and_measure(ref_obj, ground_offset)
    print(
        f"[ref] path={os.path.basename(ref_path)} verts={len(ref_verts)} "
        f"extent=({extent.x:.3f}, {extent.y:.3f}, {extent.z:.3f}) radius={radius:.3f}",
        flush=True,
    )

    target, base_dist = compute_camera_framing(
        ref_verts,
        center,
        az_deg=args.azimuth,
        elev_deg=args.elevation,
        lens_mm=args.lens,
        res_x=res_x,
        res_y=res_y,
        fill_ratio=args.fill_ratio,
    )

    # 2. Build shared studio environment, material, lights, camera
    spec_col = bpy.data.collections.new("SpecimenReceivers")
    bpy.context.scene.collection.children.link(spec_col)

    mat = build_material(args.preset, args.lighting, args.style)
    setup_world(args.preset, args.lighting)
    if not args.no_floor and not args.transparent:
        create_studio_floor(radius)
    setup_studio_lights(center, radius, args.azimuth, args.preset, args.lighting, spec_col=spec_col)
    cam_obj = create_camera(args.lens)

    default_exp = -0.10 if args.preset == "sparassis" else -0.05
    exposure = args.exposure if args.exposure is not None else default_exp
    configure_render_settings(res_x, res_y, args.samples, args.transparent, exposure)

    if not is_sequence:
        if os.path.abspath(ref_path) == os.path.abspath(args.mesh):
            obj = ref_obj
        else:
            remove_object_and_mesh(ref_obj)
            obj = import_mesh_object(args.mesh, args.up_axis, name="Specimen")
            add_organic_modifiers(obj, args.thickness, args.subsurf)
            obj.location = ground_offset
            bpy.context.view_layer.update()

        if obj.name not in spec_col.objects:
            spec_col.objects.link(obj)
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        place_camera(cam_obj, target, base_dist, args.azimuth, args.elevation)
        bpy.context.scene.render.filepath = args.out

        t_rs = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        t_re = time.perf_counter()
        print(
            f"[done] preset={args.preset} lighting={args.lighting} style={args.style} "
            f"backend={backend} samples={args.samples} res={res_x}x{res_y} "
            f"render_time={t_re - t_rs:.2f}s total_time={t_re - t0:.2f}s out={args.out}",
            flush=True,
        )
    else:
        remove_object_and_mesh(ref_obj)
        n_frames = len(frame_paths)
        t_seq_start = time.perf_counter()
        for idx, fpath in enumerate(frame_paths):
            u = idx / float(max(1, n_frames - 1))
            # Smooth cubic ease-out for optional gentle dolly-out & orbit
            ease = 1.0 - (1.0 - u) ** 2.2
            cur_dist = base_dist * (args.zoom_start + (1.0 - args.zoom_start) * ease)
            cur_az = args.azimuth + args.orbit_deg * u
            place_camera(cam_obj, target, cur_dist, cur_az, args.elevation)

            obj = import_mesh_object(fpath, args.up_axis, name="Specimen")
            add_organic_modifiers(obj, args.thickness, args.subsurf)
            obj.location = ground_offset
            if obj.name not in spec_col.objects:
                spec_col.objects.link(obj)
            obj.data.materials.clear()
            obj.data.materials.append(mat)

            out_png = os.path.join(args.out_dir, f"frame_{idx:04d}.png")
            bpy.context.scene.render.filepath = out_png
            t_fs = time.perf_counter()
            bpy.ops.render.render(write_still=True)
            t_fe = time.perf_counter()
            remove_object_and_mesh(obj)

            if idx % 10 == 0 or idx == n_frames - 1:
                print(
                    f"[seq {idx + 1}/{n_frames}] {os.path.basename(fpath)} -> {os.path.basename(out_png)} "
                    f"({t_fe - t_fs:.2f}s, elapsed={t_fe - t_seq_start:.1f}s)",
                    flush=True,
                )

        print(
            f"[done-seq] preset={args.preset} frames={n_frames} backend={backend} "
            f"samples={args.samples} res={res_x}x{res_y} "
            f"total_time={time.perf_counter() - t0:.2f}s out_dir={args.out_dir}",
            flush=True,
        )


if __name__ == "__main__":
    main()
