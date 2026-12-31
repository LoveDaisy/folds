#!/usr/bin/env python3
"""Headless Blender 4.5 Cycles renderer for Stage 2: Walnut Kernel (Juglans regia).

Supports:
  1. Single-frame renders of walnut kernel alone or inside matching translucent cutaway shell + septa
  2. Single-process batch sequence rendering with per-frame developmental Solidify thickness from meta.json
  3. Authentic golden-ochre papery testa skin shader (AO crevice darkening + fine veins + papery bump + matte-waxy SSS)
  4. Architectural frosted translucent shell & internal septa shaders
  5. Shared --camera-ref framing for apples-to-apples A/B comparisons (Cage OFF vs ON, Thin-then-Thicken vs Thick-from-Start)
"""

import argparse
import glob
import json
import math
import os
import sys
import time
import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []

    p = argparse.ArgumentParser(description="Render Stage 2 Walnut Kernel specimens and growth sequences.")
    p.add_argument("--mesh", help="Input single kernel mesh (.obj)")
    p.add_argument("--out", help="Output single PNG path")
    p.add_argument("--sequence-dir", help="Directory containing frame_*.obj for batch rendering")
    p.add_argument("--out-dir", help="Output directory for batch PNG frames")
    p.add_argument("--meta-json", help="Optional meta.json from walnut_growth for per-frame thickening")
    p.add_argument("--frame-pattern", default="frame_*.obj", help="Glob pattern inside --sequence-dir")
    p.add_argument("--frame-step", type=int, default=1, help="Render every Nth frame")

    p.add_argument("--shell-cradle", help="Optional lower cutaway outer shell OBJ")
    p.add_argument("--shell-upper", help="Optional upper ghost dome shell OBJ")
    p.add_argument("--shell-septa", help="Optional internal primary+secondary septa OBJ")
    p.add_argument("--shell-style", choices=("frosted", "frosted_amber", "wood", "glass"), default="frosted")

    p.add_argument("--ref-mesh", help="Reference mesh for grounding, lights, and camera framing")
    p.add_argument("--camera-ref", help="Alias for --ref-mesh")
    p.add_argument("--orbit-deg", type=float, default=0.0, help="Total azimuth orbit degrees across sequence")
    p.add_argument("--zoom-start", type=float, default=1.0, help="Initial camera distance multiplier")

    p.add_argument("--samples", type=int, default=96, help="Cycles samples")
    p.add_argument("--res", default="1600x1200", help="Resolution WxH")
    p.add_argument("--thickness", type=float, default=0.044, help="Fixed Solidify thickness (if --thickness-ratio not used)")
    p.add_argument("--thickness-ratio", type=float, default=0.0, help="If >0 and meta.json provided, Solidify = ratio * r_rep(frame)")
    p.add_argument("--subsurf", type=int, default=1, help="Catmull-Clark subsurf levels after Solidify")
    p.add_argument("--device", choices=("auto", "optix", "cuda", "cpu"), default="auto")

    p.add_argument("--azimuth", type=float, default=32.0, help="Camera azimuth in degrees (0=+X, 90=+Y)")
    p.add_argument("--elevation", type=float, default=38.0, help="Camera elevation in degrees")
    p.add_argument("--lens", type=float, default=58.0, help="Camera focal length (mm)")
    p.add_argument("--fill-ratio", type=float, default=0.80, help="Target fraction of viewport filled")
    p.add_argument("--exposure", type=float, default=0.05, help="AgX exposure")
    p.add_argument("--no-floor", action="store_true", help="Disable studio floor")
    p.add_argument("--no-denoise", action="store_true", help="Disable OIDN denoising")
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
    order = {"auto": ("OPTIX", "CUDA"), "optix": ("OPTIX",), "cuda": ("CUDA",), "cpu": ()}[requested]
    for backend in order:
        names = try_backend(backend)
        if names:
            active_backend = backend
            active_devices = names
            break
    else:
        if requested in ("optix", "cuda"):
            raise RuntimeError(f"Requested backend '{requested}' unavailable.")
        prefs.compute_device_type = "NONE"
        scene.cycles.device = "CPU"
        active_devices = [f"CPU ({os.cpu_count() or 1} threads)"]

    scene.cycles.use_denoising = use_denoise
    if use_denoise:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    print(f"[cycles] backend={active_backend} devices={active_devices} denoise={use_denoise}", flush=True)
    return active_backend


def import_obj(path: str, name: str):
    before = set(bpy.context.scene.objects)
    bpy.ops.wm.obj_import(filepath=path, forward_axis="Y", up_axis="Z")
    added = [o for o in bpy.context.scene.objects if o not in before and o.type == "MESH"]
    if not added:
        raise RuntimeError(f"No mesh imported from {path}")
    bpy.ops.object.select_all(action="DESELECT")
    for o in added:
        o.select_set(True)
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


def add_kernel_modifiers(obj, thickness: float, subsurf: int):
    if thickness > 0.0:
        mod_solid = obj.modifiers.new(name="Solidify", type="SOLIDIFY")
        mod_solid.thickness = thickness
        mod_solid.offset = 0.0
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


def set_bsdf_input(bsdf, name: str, value):
    sock = bsdf.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def build_walnut_kernel_material():
    """Authentic Juglans regia walnut kernel papery testa skin shader.
    Rich toasted golden-ochre ridges, deep roasted chestnut crevices, subtle organic
    botanical micro-veins (distorted ridged noise, NO polygonal cracks), fine papery micro-wrinkles,
    and soft matte-waxy sheen with gentle edible SSS."""
    mat = bpy.data.materials.new(name="Mat_WalnutKernel")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1050, 100)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (660, 100)

    tex = nt.nodes.new("ShaderNodeTexCoord")
    tex.location = (-1200, 0)

    # 1. Ambient Occlusion: deepens tight walnut grooves into rich roasted dark chestnut!
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.location = (-720, 520)
    ao.samples = 16
    ao.only_local = True
    ao.inputs["Distance"].default_value = 0.26

    ao_ramp = nt.nodes.new("ShaderNodeValToRGB")
    ao_ramp.location = (-420, 520)
    ao_ramp.color_ramp.elements[0].position = 0.14
    ao_ramp.color_ramp.elements[0].color = (0.022, 0.0075, 0.0020, 1.0)   # deep dark chestnut crevice
    e_mid = ao_ramp.color_ramp.elements.new(0.54)
    e_mid.color = (0.145, 0.062, 0.017, 1.0)                               # warm toasted amber slope
    ao_ramp.color_ramp.elements[2].position = 0.92
    ao_ramp.color_ramp.elements[2].color = (0.335, 0.172, 0.052, 1.0)      # rich golden-ochre walnut ridge!

    # 2. Broad organic testa skin patchiness (warm honey vs slightly darker toasted blotches)
    noise_mottle = nt.nodes.new("ShaderNodeTexNoise")
    noise_mottle.location = (-900, 220)
    noise_mottle.inputs["Scale"].default_value = 5.5
    noise_mottle.inputs["Detail"].default_value = 7.0
    noise_mottle.inputs["Roughness"].default_value = 0.62
    noise_mottle.inputs["Distortion"].default_value = 0.45

    mottle_ramp = nt.nodes.new("ShaderNodeValToRGB")
    mottle_ramp.location = (-580, 220)
    mottle_ramp.color_ramp.elements[0].position = 0.26
    mottle_ramp.color_ramp.elements[0].color = (0.68, 0.58, 0.46, 1.0)
    mottle_ramp.color_ramp.elements[1].position = 0.78
    mottle_ramp.color_ramp.elements[1].color = (1.18, 1.08, 0.94, 1.0)

    # 3. Delicate organic botanical pellicle vasculature (distorted ridged noise, ZERO polygonal cells!)
    noise_vein = nt.nodes.new("ShaderNodeTexNoise")
    noise_vein.location = (-900, -40)
    noise_vein.inputs["Scale"].default_value = 8.5
    noise_vein.inputs["Detail"].default_value = 8.0
    noise_vein.inputs["Roughness"].default_value = 0.62
    noise_vein.inputs["Distortion"].default_value = 2.6

    math_sub = nt.nodes.new("ShaderNodeMath")
    math_sub.operation = "SUBTRACT"
    math_sub.location = (-660, -40)
    math_sub.inputs[1].default_value = 0.5

    math_abs = nt.nodes.new("ShaderNodeMath")
    math_abs.operation = "ABSOLUTE"
    math_abs.location = (-480, -40)

    vein_ramp = nt.nodes.new("ShaderNodeValToRGB")
    vein_ramp.location = (-280, -40)
    vein_ramp.color_ramp.elements[0].position = 0.00
    vein_ramp.color_ramp.elements[0].color = (0.48, 0.34, 0.22, 1.0)  # delicate dark brown testa filament
    vein_ramp.color_ramp.elements[1].position = 0.048
    vein_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

    # Combine AO color * mottle * delicate organic filaments
    mix_col1 = nt.nodes.new("ShaderNodeMix")
    mix_col1.data_type = "RGBA"
    mix_col1.blend_type = "MULTIPLY"
    mix_col1.location = (-60, 380)
    mix_col1.inputs["Factor"].default_value = 0.78

    mix_col2 = nt.nodes.new("ShaderNodeMix")
    mix_col2.data_type = "RGBA"
    mix_col2.blend_type = "MULTIPLY"
    mix_col2.location = (220, 340)
    mix_col2.inputs["Factor"].default_value = 0.52

    # 4. Crisp multi-scale papery pellicle micro-wrinkles (dry papery skin, NOT smooth plastic!)
    noise_paper = nt.nodes.new("ShaderNodeTexNoise")
    noise_paper.location = (-720, -320)
    noise_paper.inputs["Scale"].default_value = 26.0
    noise_paper.inputs["Detail"].default_value = 10.0
    noise_paper.inputs["Roughness"].default_value = 0.68
    noise_paper.inputs["Distortion"].default_value = 0.90

    noise_fine = nt.nodes.new("ShaderNodeTexNoise")
    noise_fine.location = (-720, -540)
    noise_fine.inputs["Scale"].default_value = 125.0
    noise_fine.inputs["Detail"].default_value = 10.0
    noise_fine.inputs["Roughness"].default_value = 0.74

    mix_h1 = nt.nodes.new("ShaderNodeMix")
    mix_h1.data_type = "FLOAT"
    mix_h1.location = (-360, -380)
    mix_h1.inputs["Factor"].default_value = 0.48

    vein_bump = nt.nodes.new("ShaderNodeValToRGB")
    vein_bump.location = (-280, -220)
    vein_bump.color_ramp.elements[0].position = 0.0
    vein_bump.color_ramp.elements[0].color = (0.28, 0.28, 0.28, 1.0)
    vein_bump.color_ramp.elements[1].position = 0.06
    vein_bump.color_ramp.elements[1].color = (0.58, 0.58, 0.58, 1.0)

    mix_h2 = nt.nodes.new("ShaderNodeMix")
    mix_h2.data_type = "FLOAT"
    mix_h2.location = (-80, -340)
    mix_h2.inputs["Factor"].default_value = 0.24

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (240, -300)
    bump.inputs["Distance"].default_value = 0.011
    bump.inputs["Strength"].default_value = 0.38

    # 5. Soft velvety matte-waxy roughness (0.44 - 0.66)
    map_rough = nt.nodes.new("ShaderNodeMapRange")
    map_rough.location = (240, 40)
    map_rough.inputs["From Min"].default_value = 0.24
    map_rough.inputs["From Max"].default_value = 0.78
    map_rough.inputs["To Min"].default_value = 0.44
    map_rough.inputs["To Max"].default_value = 0.66

    # Links
    nt.links.new(tex.outputs["Object"], noise_mottle.inputs["Vector"])
    nt.links.new(tex.outputs["Object"], noise_vein.inputs["Vector"])
    nt.links.new(noise_vein.outputs["Fac"], math_sub.inputs[0])
    nt.links.new(math_sub.outputs["Value"], math_abs.inputs[0])
    nt.links.new(math_abs.outputs["Value"], vein_ramp.inputs["Fac"])
    nt.links.new(math_abs.outputs["Value"], vein_bump.inputs["Fac"])

    nt.links.new(ao.outputs["AO"], ao_ramp.inputs["Fac"])
    nt.links.new(noise_mottle.outputs["Fac"], mottle_ramp.inputs["Fac"])
    nt.links.new(ao_ramp.outputs["Color"], mix_col1.inputs["A"])
    nt.links.new(mottle_ramp.outputs["Color"], mix_col1.inputs["B"])
    nt.links.new(mix_col1.outputs["Result"], mix_col2.inputs["A"])
    nt.links.new(vein_ramp.outputs["Color"], mix_col2.inputs["B"])
    nt.links.new(mix_col2.outputs["Result"], bsdf.inputs["Base Color"])

    nt.links.new(noise_mottle.outputs["Fac"], map_rough.inputs["Value"])
    nt.links.new(map_rough.outputs["Result"], bsdf.inputs["Roughness"])

    nt.links.new(tex.outputs["Object"], noise_paper.inputs["Vector"])
    nt.links.new(tex.outputs["Object"], noise_fine.inputs["Vector"])
    nt.links.new(noise_paper.outputs["Fac"], mix_h1.inputs["A"])
    nt.links.new(noise_fine.outputs["Fac"], mix_h1.inputs["B"])
    nt.links.new(mix_h1.outputs["Result"], mix_h2.inputs["A"])
    nt.links.new(vein_bump.outputs["Color"], mix_h2.inputs["B"])
    nt.links.new(mix_h2.outputs["Result"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # Subtle natural dry-waxy sheen + very gentle warm creamy SSS (never washed-out peach!)
    set_bsdf_input(bsdf, "IOR", 1.46)
    set_bsdf_input(bsdf, "Specular IOR Level", 0.34)
    set_bsdf_input(bsdf, "Subsurface Weight", 0.12)
    set_bsdf_input(bsdf, "Subsurface Scale", 0.009)
    set_bsdf_input(bsdf, "Subsurface Radius", (1.0, 0.56, 0.22))
    set_bsdf_input(bsdf, "Subsurface Anisotropy", 0.20)
    set_bsdf_input(bsdf, "Coat Weight", 0.05)
    set_bsdf_input(bsdf, "Coat Roughness", 0.38)

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def add_wood_shell_modifiers(obj, role: str):
    """Adds subtle organic wood-shell surface breakup (zero penetration into kernel)."""
    mod_sub = obj.modifiers.new(name="ShellSubsurf", type="SUBSURF")
    mod_sub.subdivision_type = "CATMULL_CLARK"
    mod_sub.levels = 1
    mod_sub.render_levels = 1

    if role == "cradle":
        # Subtle organic pitted shell displacement (±0.0055 -> well within 0.016 kernel clearance!)
        tex = bpy.data.textures.new(name="Tex_WalnutShellPits", type="DISTORTED_NOISE")
        tex.noise_scale = 0.24
        tex.distortion = 1.65
        tex.noise_basis = "VORONOI_F2_F1"
        tex.noise_distortion = "ORIGINAL_PERLIN"

        mod_disp = obj.modifiers.new(name="ShellPits", type="DISPLACE")
        mod_disp.texture = tex
        mod_disp.texture_coords = "OBJECT"
        mod_disp.strength = 0.011
        mod_disp.mid_level = 0.50


def build_wood_shell_material(role: str):
    """Realistic opaque dry woody pitted walnut shell (cradle) & papery fibrous internal septa (分心木)."""
    mat = bpy.data.materials.new(name=f"Mat_WoodShell_{role}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1080, 100)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (680, 100)

    tex = nt.nodes.new("ShaderNodeTexCoord")
    tex.location = (-1250, 0)

    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.location = (-780, 520)
    ao.samples = 16
    ao.only_local = True
    ao.inputs["Distance"].default_value = 0.22

    if role == "cradle":
        # Real Juglans regia woody endocarp: dry, matte, deeply pitted & furrowed tan-brown hardwood
        # Distinctly drier/paler/rougher driftwood-tan than the golden-ochre oiled walnut kernel inside!
        # 1. Warped Voronoi F1 pits (classic irregular walnut-shell dimples & grooves!)
        n_warp = nt.nodes.new("ShaderNodeTexNoise")
        n_warp.location = (-1020, 260)
        n_warp.inputs["Scale"].default_value = 4.2
        n_warp.inputs["Detail"].default_value = 5.0
        n_warp.inputs["Roughness"].default_value = 0.60

        mix_w = nt.nodes.new("ShaderNodeMix")
        mix_w.data_type = "VECTOR"
        mix_w.location = (-800, 220)
        mix_w.inputs["Factor"].default_value = 0.24

        vor_pits = nt.nodes.new("ShaderNodeTexVoronoi")
        vor_pits.location = (-580, 220)
        vor_pits.feature = "F1"
        vor_pits.inputs["Scale"].default_value = 9.5

        pit_ramp = nt.nodes.new("ShaderNodeValToRGB")
        pit_ramp.location = (-340, 220)
        pit_ramp.color_ramp.elements[0].position = 0.08
        pit_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)     # deep dark pit bottom
        pit_ramp.color_ramp.elements[1].position = 0.62
        pit_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)     # raised woody ridge

        # 2. Meandering woody ridges + fine fibrous lignified grain
        n_ridge = nt.nodes.new("ShaderNodeTexNoise")
        n_ridge.location = (-800, -40)
        n_ridge.inputs["Scale"].default_value = 7.5
        n_ridge.inputs["Detail"].default_value = 9.0
        n_ridge.inputs["Roughness"].default_value = 0.68
        n_ridge.inputs["Distortion"].default_value = 1.45

        n_fiber = nt.nodes.new("ShaderNodeTexNoise")
        n_fiber.location = (-800, -280)
        n_fiber.inputs["Scale"].default_value = 58.0
        n_fiber.inputs["Detail"].default_value = 12.0
        n_fiber.inputs["Roughness"].default_value = 0.76

        n_grit = nt.nodes.new("ShaderNodeTexNoise")
        n_grit.location = (-800, -500)
        n_grit.inputs["Scale"].default_value = 165.0
        n_grit.inputs["Detail"].default_value = 10.0
        n_grit.inputs["Roughness"].default_value = 0.80

        # Combine height field: 45% Voronoi pits + 30% meandering wood ridges + 17% fibers + 8% dry grit
        mix_h1 = nt.nodes.new("ShaderNodeMix")
        mix_h1.data_type = "FLOAT"
        mix_h1.location = (-120, 80)
        mix_h1.inputs["Factor"].default_value = 0.42

        mix_h2 = nt.nodes.new("ShaderNodeMix")
        mix_h2.data_type = "FLOAT"
        mix_h2.location = (80, -80)
        mix_h2.inputs["Factor"].default_value = 0.28

        mix_h3 = nt.nodes.new("ShaderNodeMix")
        mix_h3.data_type = "FLOAT"
        mix_h3.location = (260, -220)
        mix_h3.inputs["Factor"].default_value = 0.16

        bump = nt.nodes.new("ShaderNodeBump")
        bump.location = (460, -220)
        bump.inputs["Distance"].default_value = 0.024
        bump.inputs["Strength"].default_value = 0.88

        # Woody color ramp driven by pits/ridges * AO (dry natural walnut shell tan-brown!)
        wood_ramp = nt.nodes.new("ShaderNodeValToRGB")
        wood_ramp.location = (120, 380)
        wood_ramp.color_ramp.elements[0].position = 0.12
        wood_ramp.color_ramp.elements[0].color = (0.048, 0.027, 0.013, 1.0)  # deep pitted umber
        e_mid = wood_ramp.color_ramp.elements.new(0.52)
        e_mid.color = (0.165, 0.105, 0.056, 1.0)                              # weathered shell wood
        wood_ramp.color_ramp.elements[2].position = 0.90
        wood_ramp.color_ramp.elements[2].color = (0.295, 0.205, 0.118, 1.0)  # dry pale tan woody ridge

        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.location = (420, 380)
        mix_ao.inputs["Factor"].default_value = 0.72

        ao_col = nt.nodes.new("ShaderNodeValToRGB")
        ao_col.location = (-440, 520)
        ao_col.color_ramp.elements[0].position = 0.10
        ao_col.color_ramp.elements[0].color = (0.24, 0.18, 0.14, 1.0)
        ao_col.color_ramp.elements[1].position = 0.88
        ao_col.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

        # Dry matte woody roughness (0.76 - 0.94, zero gloss/jade!)
        map_r = nt.nodes.new("ShaderNodeMapRange")
        map_r.location = (420, 80)
        map_r.inputs["From Min"].default_value = 0.20
        map_r.inputs["From Max"].default_value = 0.82
        map_r.inputs["To Min"].default_value = 0.76
        map_r.inputs["To Max"].default_value = 0.94

        nt.links.new(tex.outputs["Object"], n_warp.inputs["Vector"])
        nt.links.new(tex.outputs["Object"], mix_w.inputs["A"])
        nt.links.new(n_warp.outputs["Color"], mix_w.inputs["B"])
        nt.links.new(mix_w.outputs["Result"], vor_pits.inputs["Vector"])
        nt.links.new(vor_pits.outputs["Distance"], pit_ramp.inputs["Fac"])

        nt.links.new(tex.outputs["Object"], n_ridge.inputs["Vector"])
        nt.links.new(tex.outputs["Object"], n_fiber.inputs["Vector"])
        nt.links.new(tex.outputs["Object"], n_grit.inputs["Vector"])

        nt.links.new(pit_ramp.outputs["Color"], mix_h1.inputs["A"])
        nt.links.new(n_ridge.outputs["Fac"], mix_h1.inputs["B"])
        nt.links.new(mix_h1.outputs["Result"], mix_h2.inputs["A"])
        nt.links.new(n_fiber.outputs["Fac"], mix_h2.inputs["B"])
        nt.links.new(mix_h2.outputs["Result"], mix_h3.inputs["A"])
        nt.links.new(n_grit.outputs["Fac"], mix_h3.inputs["B"])
        nt.links.new(mix_h3.outputs["Result"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        nt.links.new(mix_h2.outputs["Result"], wood_ramp.inputs["Fac"])
        nt.links.new(ao.outputs["AO"], ao_col.inputs["Fac"])
        nt.links.new(wood_ramp.outputs["Color"], mix_ao.inputs["A"])
        nt.links.new(ao_col.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])

        nt.links.new(n_fiber.outputs["Fac"], map_r.inputs["Value"])
        nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

        set_bsdf_input(bsdf, "Specular IOR Level", 0.16)
        set_bsdf_input(bsdf, "Coat Weight", 0.0)
        set_bsdf_input(bsdf, "Subsurface Weight", 0.0)
        set_bsdf_input(bsdf, "Transmission Weight", 0.0)
    else:
        # Internal papery-woody septa (分心木): thin dry fibrous cinnamon-tan parchment wood!
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.location = (-1020, 40)
        mapping.inputs["Scale"].default_value = (2.2, 2.2, 0.75)  # subtle vertical woody fiber grain

        n_fib1 = nt.nodes.new("ShaderNodeTexNoise")
        n_fib1.location = (-780, 120)
        n_fib1.inputs["Scale"].default_value = 22.0
        n_fib1.inputs["Detail"].default_value = 10.0
        n_fib1.inputs["Roughness"].default_value = 0.72
        n_fib1.inputs["Distortion"].default_value = 0.85

        n_fib2 = nt.nodes.new("ShaderNodeTexNoise")
        n_fib2.location = (-780, -180)
        n_fib2.inputs["Scale"].default_value = 120.0
        n_fib2.inputs["Detail"].default_value = 10.0
        n_fib2.inputs["Roughness"].default_value = 0.78

        mix_fh = nt.nodes.new("ShaderNodeMix")
        mix_fh.data_type = "FLOAT"
        mix_fh.location = (-360, -80)
        mix_fh.inputs["Factor"].default_value = 0.36

        bump = nt.nodes.new("ShaderNodeBump")
        bump.location = (360, -160)
        bump.inputs["Distance"].default_value = 0.012
        bump.inputs["Strength"].default_value = 0.56

        sep_ramp = nt.nodes.new("ShaderNodeValToRGB")
        sep_ramp.location = (-60, 260)
        sep_ramp.color_ramp.elements[0].position = 0.18
        sep_ramp.color_ramp.elements[0].color = (0.068, 0.036, 0.016, 1.0)
        sep_ramp.color_ramp.elements[1].position = 0.82
        sep_ramp.color_ramp.elements[1].color = (0.195, 0.118, 0.056, 1.0)

        ao_col = nt.nodes.new("ShaderNodeValToRGB")
        ao_col.location = (-440, 520)
        ao_col.color_ramp.elements[0].position = 0.10
        ao_col.color_ramp.elements[0].color = (0.30, 0.22, 0.16, 1.0)
        ao_col.color_ramp.elements[1].position = 0.86
        ao_col.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

        mix_ao = nt.nodes.new("ShaderNodeMix")
        mix_ao.data_type = "RGBA"
        mix_ao.blend_type = "MULTIPLY"
        mix_ao.location = (360, 320)
        mix_ao.inputs["Factor"].default_value = 0.72

        map_r = nt.nodes.new("ShaderNodeMapRange")
        map_r.location = (360, 60)
        map_r.inputs["From Min"].default_value = 0.20
        map_r.inputs["From Max"].default_value = 0.80
        map_r.inputs["To Min"].default_value = 0.80
        map_r.inputs["To Max"].default_value = 0.95

        nt.links.new(tex.outputs["Object"], mapping.inputs["Vector"])
        nt.links.new(mapping.outputs["Vector"], n_fib1.inputs["Vector"])
        nt.links.new(mapping.outputs["Vector"], n_fib2.inputs["Vector"])
        nt.links.new(n_fib1.outputs["Fac"], mix_fh.inputs["A"])
        nt.links.new(n_fib2.outputs["Fac"], mix_fh.inputs["B"])
        nt.links.new(mix_fh.outputs["Result"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        nt.links.new(mix_fh.outputs["Result"], sep_ramp.inputs["Fac"])
        nt.links.new(ao.outputs["AO"], ao_col.inputs["Fac"])
        nt.links.new(sep_ramp.outputs["Color"], mix_ao.inputs["A"])
        nt.links.new(ao_col.outputs["Color"], mix_ao.inputs["B"])
        nt.links.new(mix_ao.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(n_fib1.outputs["Fac"], map_r.inputs["Value"])
        nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

        set_bsdf_input(bsdf, "Specular IOR Level", 0.14)
        set_bsdf_input(bsdf, "Coat Weight", 0.0)
        set_bsdf_input(bsdf, "Subsurface Weight", 0.0)
        set_bsdf_input(bsdf, "Transmission Weight", 0.0)

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def build_optical_glass_material(role: str):
    """Crisp crystal-clear laboratory borosilicate optical glass (ZERO milky frost or jade haze!).
    High transmission (0.96), ultra-low roughness (0.025), IOR 1.48, surgical Fresnel rim reflections,
    and shadow-ray transparency so the walnut kernel receives crisp unobstructed lighting."""
    mat = bpy.data.materials.new(name=f"Mat_OpticalGlass_{role}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (960, 40)

    # Physical Fresnel drives crisp glass reflection on rims/edges while keeping straight-through view crystal clear
    fresnel = nt.nodes.new("ShaderNodeFresnel")
    fresnel.location = (-360, 260)
    fresnel.inputs["IOR"].default_value = 1.48

    # Optical borosilicate glass BSDF (ultra-clean, crisp specular, faint optical borosilicate tint)
    glass = nt.nodes.new("ShaderNodeBsdfPrincipled")
    glass.location = (120, -140)
    set_bsdf_input(glass, "IOR", 1.48)
    set_bsdf_input(glass, "Transmission Weight", 0.96)
    set_bsdf_input(glass, "Specular IOR Level", 0.65)
    set_bsdf_input(glass, "Coat Weight", 0.45)
    set_bsdf_input(glass, "Coat Roughness", 0.015)

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (120, 140)

    # Blend pure Transparent + physical optical Glass via Fresnel ramp so curved glass never
    # develops murky dark TIR bands while every cutaway bevel & rim sparkles like real laboratory glass!
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-120, 260)

    if role == "cradle":
        set_bsdf_input(glass, "Base Color", (0.94, 0.985, 0.995, 1.0))
        set_bsdf_input(glass, "Roughness", 0.025)
        transp.inputs["Color"].default_value = (0.955, 0.982, 0.992, 1.0)
        ramp.color_ramp.elements[0].position = 0.02
        ramp.color_ramp.elements[0].color = (0.28, 0.28, 0.28, 1.0)   # crisp optical clarity straight-through
        ramp.color_ramp.elements[1].position = 0.55
        ramp.color_ramp.elements[1].color = (0.96, 0.96, 0.96, 1.0)   # razor-sharp glass rim & grazing reflection
    elif role == "septa":
        # Thin optical borosilicate internal partition plates: crystal clear face + razor-crisp glass edge!
        set_bsdf_input(glass, "Base Color", (0.90, 0.965, 1.0, 1.0))
        set_bsdf_input(glass, "Roughness", 0.028)
        transp.inputs["Color"].default_value = (0.96, 0.985, 0.998, 1.0)
        ramp.color_ramp.elements[0].position = 0.02
        ramp.color_ramp.elements[0].color = (0.22, 0.22, 0.22, 1.0)
        ramp.color_ramp.elements[1].position = 0.48
        ramp.color_ramp.elements[1].color = (0.98, 0.98, 0.98, 1.0)
    else:  # upper_ghost
        set_bsdf_input(glass, "Base Color", (0.95, 0.98, 1.0, 1.0))
        set_bsdf_input(glass, "Roughness", 0.020)
        transp.inputs["Color"].default_value = (0.985, 0.992, 0.998, 1.0)
        ramp.color_ramp.elements[0].position = 0.05
        ramp.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)
        ramp.color_ramp.elements[1].position = 0.72
        ramp.color_ramp.elements[1].color = (0.85, 0.85, 0.85, 1.0)

    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.location = (520, 40)

    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (220, 380)

    transp_shadow = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp_shadow.location = (520, 260)
    transp_shadow.inputs["Color"].default_value = (0.97, 0.985, 0.995, 1.0)

    mix_shadow = nt.nodes.new("ShaderNodeMixShader")
    mix_shadow.location = (760, 40)

    nt.links.new(fresnel.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(glass.outputs["BSDF"], mix_sh.inputs[2])

    nt.links.new(lp.outputs["Is Shadow Ray"], mix_shadow.inputs["Fac"])
    nt.links.new(mix_sh.outputs["Shader"], mix_shadow.inputs[1])
    nt.links.new(transp_shadow.outputs["BSDF"], mix_shadow.inputs[2])
    nt.links.new(mix_shadow.outputs["Shader"], out.inputs["Surface"])
    return mat


def build_shell_material(role: str, style: str):
    """Dispatcher for cutaway shell & internal septa materials: wood | glass | frosted."""
    if style == "wood":
        return build_wood_shell_material(role)
    if style == "glass":
        return build_optical_glass_material(role)

    # Default: frosted smoked-amber architectural shell (frosted / frosted_amber)
    mat = bpy.data.materials.new(name=f"Mat_Shell_{role}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (820, 0)

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-360, 260)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-120, 260)

    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp.location = (200, 140)

    glass = nt.nodes.new("ShaderNodeBsdfPrincipled")
    glass.location = (200, -140)

    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.location = (560, 0)

    lp = nt.nodes.new("ShaderNodeLightPath")
    lp.location = (200, 380)

    mix_shadow = nt.nodes.new("ShaderNodeMixShader")
    mix_shadow.location = (700, 80)

    if role == "cradle":
        lw.inputs["Blend"].default_value = 0.38
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (0.34, 0.34, 0.34, 1.0)
        ramp.color_ramp.elements[1].position = 0.84
        ramp.color_ramp.elements[1].color = (0.88, 0.88, 0.88, 1.0)
        transp.inputs["Color"].default_value = (0.82, 0.74, 0.64, 1.0)
        set_bsdf_input(glass, "Base Color", (0.20, 0.12, 0.06, 1.0))
        set_bsdf_input(glass, "Roughness", 0.24)
        set_bsdf_input(glass, "Transmission Weight", 0.35)
        set_bsdf_input(glass, "IOR", 1.46)
        set_bsdf_input(glass, "Specular IOR Level", 0.55)
        set_bsdf_input(glass, "Coat Weight", 0.30)
        set_bsdf_input(glass, "Coat Roughness", 0.12)
    elif role == "septa":
        lw.inputs["Blend"].default_value = 0.42
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (0.18, 0.18, 0.18, 1.0)
        ramp.color_ramp.elements[1].position = 0.84
        ramp.color_ramp.elements[1].color = (0.78, 0.78, 0.78, 1.0)
        transp.inputs["Color"].default_value = (0.94, 0.88, 0.80, 1.0)
        set_bsdf_input(glass, "Base Color", (0.54, 0.39, 0.24, 1.0))
        set_bsdf_input(glass, "Roughness", 0.24)
        set_bsdf_input(glass, "Transmission Weight", 0.28)
        set_bsdf_input(glass, "IOR", 1.46)
        set_bsdf_input(glass, "Specular IOR Level", 0.55)
        set_bsdf_input(glass, "Coat Weight", 0.20)
        set_bsdf_input(glass, "Coat Roughness", 0.14)
        set_bsdf_input(glass, "Emission Color", (0.65, 0.48, 0.30, 1.0))
        set_bsdf_input(glass, "Emission Strength", 0.025)
    else:  # upper_ghost
        lw.inputs["Blend"].default_value = 0.22
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (0.015, 0.015, 0.015, 1.0)
        ramp.color_ramp.elements[1].position = 0.88
        ramp.color_ramp.elements[1].color = (0.48, 0.48, 0.48, 1.0)
        transp.inputs["Color"].default_value = (0.98, 0.98, 0.99, 1.0)
        set_bsdf_input(glass, "Base Color", (0.78, 0.76, 0.74, 1.0))
        set_bsdf_input(glass, "Roughness", 0.14)
        set_bsdf_input(glass, "Transmission Weight", 0.0)
        set_bsdf_input(glass, "IOR", 1.46)
        set_bsdf_input(glass, "Specular IOR Level", 0.65)
        set_bsdf_input(glass, "Coat Weight", 0.40)
        set_bsdf_input(glass, "Coat Roughness", 0.08)

    nt.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix_sh.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(glass.outputs["BSDF"], mix_sh.inputs[2])

    transp_shadow = nt.nodes.new("ShaderNodeBsdfTransparent")
    transp_shadow.location = (440, 260)
    transp_shadow.inputs["Color"].default_value = (0.95, 0.95, 0.95, 1.0)

    nt.links.new(lp.outputs["Is Shadow Ray"], mix_shadow.inputs["Fac"])
    nt.links.new(mix_sh.outputs["Shader"], mix_shadow.inputs[1])
    nt.links.new(transp_shadow.outputs["BSDF"], mix_shadow.inputs[2])
    nt.links.new(mix_shadow.outputs["Shader"], out.inputs["Surface"])
    return mat


def setup_world():
    world = bpy.data.worlds.new("WalnutMuseumWorld")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")

    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.006, 0.007, 0.009, 1.0)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = (0.018, 0.020, 0.026, 1.0)
    bg.inputs["Strength"].default_value = 0.30

    nt.links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def create_studio_floor(radius: float):
    bpy.ops.mesh.primitive_plane_add(size=radius * 28.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"

    mat = bpy.data.materials.new("Mat_StudioFloor")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexCoord")
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.7, 1.7, 1.0)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.0008, 0.0009, 0.0012, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.0024, 0.0026, 0.0034, 1.0)

    set_bsdf_input(bsdf, "Roughness", 0.94)
    set_bsdf_input(bsdf, "Specular IOR Level", 0.015)

    nt.links.new(tex.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    floor.data.materials.append(mat)
    return floor


def aim_at(obj, target: Vector):
    direction = target - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def add_area_light(name, location, target, energy, color, size, spread_deg=60.0):
    ld = bpy.data.lights.new(name=name, type="AREA")
    ld.energy = energy
    ld.color = color
    ld.shape = "DISK"
    ld.size = size
    if hasattr(ld, "spread"):
        ld.spread = math.radians(spread_deg)
    lo = bpy.data.objects.new(name=name, object_data=ld)
    bpy.context.collection.objects.link(lo)
    lo.location = Vector(location)
    aim_at(lo, target)
    lo.visible_camera = False
    return lo


def setup_walnut_lights(center: Vector, radius: float, cam_az_deg: float):
    az = math.radians(cam_az_deg)
    s2 = radius * radius

    def polar(d_az: float, elev: float, dist_m: float):
        a = az + math.radians(d_az)
        e = math.radians(elev)
        d = radius * dist_m
        return center + Vector((d * math.cos(e) * math.cos(a), d * math.cos(e) * math.sin(a), d * math.sin(e)))

    # 1. Warm Sculpted Key Light (rakes across plump rounded walnut ridges, deepens crevices!)
    add_area_light("KeyLight", polar(-56.0, 38.0, 3.6), center, 34.0 * s2, (1.0, 0.93, 0.84), radius * 1.35, 52.0)
    # 2. Crisp Cool Rim Light (outlines bilateral butterfly contour & frosted shell edge!)
    add_area_light("RimLight", polar(132.0, 44.0, 3.4), center, 44.0 * s2, (0.84, 0.92, 1.0), radius * 1.15, 48.0)
    # 3. Gentle Top-Back Accent (lifts dorsal bilateral cleft definition)
    add_area_light("BackAccent", polar(-155.0, 52.0, 3.5), center, 22.0 * s2, (1.0, 0.90, 0.76), radius * 1.25, 56.0)
    # 4. Soft Warm-Neutral Fill (keeps narrow grooves rich dark chestnut, not crushed black)
    add_area_light("SoftFill", polar(62.0, 26.0, 4.2), center, 11.0 * s2, (0.88, 0.91, 0.98), radius * 2.2, 80.0)


def compute_camera_framing(verts, center: Vector, az_deg: float, elev_deg: float, lens_mm: float, res_x: int, res_y: int, fill_ratio: float):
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
        sw, sh = sensor_width, sensor_width / aspect
    else:
        sh, sw = sensor_width, sensor_width * aspect
    tan_hfov = (0.5 * sw) / lens_mm
    tan_vfov = (0.5 * sh) / lens_mm

    xs = [(v - center).dot(right) for v in verts]
    ys = [(v - center).dot(up) for v in verts]
    target = center + right * (0.5 * (min(xs) + max(xs))) + up * (0.5 * (min(ys) + max(ys)))

    req_d = 0.5
    for v in verts:
        rel = v - target
        px = abs(rel.dot(right))
        py = abs(rel.dot(up))
        pz = rel.dot(view_dir)
        dx = pz + px / (fill_ratio * tan_hfov)
        dy = pz + py / (fill_ratio * tan_vfov)
        req_d = max(req_d, dx, dy)
    return target, req_d


def create_camera(lens_mm: float):
    cd = bpy.data.cameras.new("WalnutCamera")
    cd.lens = lens_mm
    cd.sensor_width = 36.0
    cd.clip_start = 0.005
    cd.clip_end = 500.0
    co = bpy.data.objects.new("WalnutCamera", cd)
    bpy.context.collection.objects.link(co)
    bpy.context.scene.camera = co
    return co


def place_camera(cam_obj, target: Vector, dist: float, az_deg: float, elev_deg: float):
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    view_dir = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))).normalized()
    cam_obj.location = target + view_dir * dist
    aim_at(cam_obj, target)


def configure_render_settings(res_x: int, res_y: int, samples: int, exposure: float):
    scene = bpy.context.scene
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"

    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015
    scene.cycles.max_bounces = 14
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 6
    scene.cycles.transmission_bounces = 12
    scene.cycles.transparent_max_bounces = 12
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


def remove_obj(obj):
    if obj is None:
        return
    md = obj.data
    bpy.data.objects.remove(obj, do_unlink=True)
    if md is not None and md.users == 0:
        bpy.data.meshes.remove(md)


def main():
    t0 = time.perf_counter()
    args = parse_args()
    res_x, res_y = [int(v) for v in args.res.lower().split("x")]

    meta = None
    if args.meta_json and os.path.exists(args.meta_json):
        with open(args.meta_json, "r") as f:
            meta = json.load(f)

    is_seq = bool(args.sequence_dir)
    if is_seq:
        if not args.out_dir:
            raise ValueError("--out-dir is required with --sequence-dir")
        os.makedirs(args.out_dir, exist_ok=True)
        all_paths = sorted(glob.glob(os.path.join(args.sequence_dir, args.frame_pattern)))
        indices = list(range(0, len(all_paths), max(1, args.frame_step)))
        frame_paths = [all_paths[i] for i in indices]
        if not frame_paths:
            raise RuntimeError(f"No frames matching {args.frame_pattern} in {args.sequence_dir}")
        ref_path = args.camera_ref or args.ref_mesh or frame_paths[-1]
    else:
        if not args.mesh or not args.out:
            raise ValueError("--mesh and --out are required for single-frame mode")
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        ref_path = args.camera_ref or args.ref_mesh or args.mesh

    clear_scene()
    backend = configure_cycles_device(args.device, use_denoise=not args.no_denoise)

    # Determine final thickness for reference framing
    ref_thick = args.thickness
    if args.thickness_ratio > 0.0 and meta and "r_rep_end" in meta:
        ref_thick = args.thickness_ratio * float(meta["r_rep_end"])

    # Load reference kernel + optional shells to compute shared grounding & framing bbox
    ref_obj = import_obj(ref_path, "RefKernel")
    add_kernel_modifiers(ref_obj, ref_thick, args.subsurf)
    all_ref_verts = get_evaluated_world_verts(ref_obj)

    shell_objs = []
    def load_shell(path, name, role):
        if path and os.path.exists(path):
            so = import_obj(path, name)
            if args.shell_style == "wood":
                add_wood_shell_modifiers(so, role)
            so.data.materials.clear()
            so.data.materials.append(build_shell_material(role, args.shell_style))
            shell_objs.append((so, role))
            return get_evaluated_world_verts(so)
        return []

    v_cradle = load_shell(args.shell_cradle, "ShellCradle", "cradle")
    v_septa = load_shell(args.shell_septa, "ShellSepta", "septa")
    v_upper = load_shell(args.shell_upper, "ShellUpperGhost", "upper_ghost")
    bbox_verts = all_ref_verts + v_cradle + v_septa + v_upper

    xs = [v.x for v in bbox_verts]
    ys = [v.y for v in bbox_verts]
    zs = [v.z for v in bbox_verts]
    ground_offset = Vector((-0.5 * (min(xs) + max(xs)), -0.5 * (min(ys) + max(ys)), -min(zs)))

    # Apply shared ground offset to shells & ref
    for so, _ in shell_objs:
        so.location = ground_offset
    ref_obj.location = ground_offset
    bpy.context.view_layer.update()

    shifted_verts = [v + ground_offset for v in bbox_verts]
    vmin = Vector((min(v.x for v in shifted_verts), min(v.y for v in shifted_verts), min(v.z for v in shifted_verts)))
    vmax = Vector((max(v.x for v in shifted_verts), max(v.y for v in shifted_verts), max(v.z for v in shifted_verts)))
    center = 0.5 * (vmin + vmax)
    extent = vmax - vmin
    radius = max(0.5 * extent.length, 1e-4)

    print(
        f"[ref] mesh={os.path.basename(ref_path)} shells={len(shell_objs)} "
        f"extent=({extent.x:.3f}, {extent.y:.3f}, {extent.z:.3f}) radius={radius:.3f} thick={ref_thick:.4f}",
        flush=True,
    )

    target, base_dist = compute_camera_framing(
        shifted_verts, center, args.azimuth, args.elevation, args.lens, res_x, res_y, args.fill_ratio
    )

    kernel_mat = build_walnut_kernel_material()
    setup_world()
    if not args.no_floor:
        create_studio_floor(radius)
    setup_walnut_lights(center, radius, args.azimuth)
    cam_obj = create_camera(args.lens)
    configure_render_settings(res_x, res_y, args.samples, args.exposure)

    if not is_seq:
        if os.path.abspath(ref_path) == os.path.abspath(args.mesh):
            obj = ref_obj
        else:
            remove_obj(ref_obj)
            obj = import_obj(args.mesh, "WalnutKernel")
            add_kernel_modifiers(obj, ref_thick, args.subsurf)
            obj.location = ground_offset
            bpy.context.view_layer.update()

        obj.data.materials.clear()
        obj.data.materials.append(kernel_mat)
        place_camera(cam_obj, target, base_dist, args.azimuth, args.elevation)
        bpy.context.scene.render.filepath = args.out

        t_rs = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        t_re = time.perf_counter()
        print(
            f"[done] backend={backend} samples={args.samples} res={res_x}x{res_y} "
            f"render={t_re - t_rs:.2f}s total={t_re - t0:.2f}s out={args.out}",
            flush=True,
        )
    else:
        remove_obj(ref_obj)
        n_frames = len(frame_paths)
        frame_r_rep = meta.get("frame_r_rep", []) if meta else []
        t_seq0 = time.perf_counter()

        for k, (orig_idx, fpath) in enumerate(zip(indices, frame_paths)):
            u = k / float(max(1, n_frames - 1))
            ease = 1.0 - (1.0 - u) ** 2.0
            cur_dist = base_dist * (args.zoom_start + (1.0 - args.zoom_start) * ease)
            cur_az = args.azimuth + args.orbit_deg * u
            place_camera(cam_obj, target, cur_dist, cur_az, args.elevation)

            # Match per-frame developmental thickness from Nast 1941 schedule
            if args.thickness_ratio > 0.0 and orig_idx < len(frame_r_rep):
                # Start thin (e.g. 0.28 * r_rep early) and smoothly plump to thickness_ratio * r_rep!
                r_cur = float(frame_r_rep[orig_idx])
                plump = 0.65 + 0.35 * (u * u * (3.0 - 2.0 * u))
                cur_thick = max(0.012, args.thickness_ratio * plump * r_cur)
            else:
                cur_thick = ref_thick

            obj = import_obj(fpath, "WalnutKernel")
            add_kernel_modifiers(obj, cur_thick, args.subsurf)
            obj.location = ground_offset
            obj.data.materials.clear()
            obj.data.materials.append(kernel_mat)

            out_png = os.path.join(args.out_dir, f"frame_{k:04d}.png")
            bpy.context.scene.render.filepath = out_png
            t_fs = time.perf_counter()
            bpy.ops.render.render(write_still=True)
            t_fe = time.perf_counter()
            remove_obj(obj)

            if k % 10 == 0 or k == n_frames - 1:
                print(
                    f"[seq {k+1}/{n_frames}] {os.path.basename(fpath)} thick={cur_thick:.4f} "
                    f"({t_fe - t_fs:.2f}s, elapsed={t_fe - t_seq0:.1f}s)",
                    flush=True,
                )

        print(
            f"[done-seq] frames={n_frames} backend={backend} samples={args.samples} "
            f"res={res_x}x{res_y} total={time.perf_counter() - t0:.2f}s out_dir={args.out_dir}",
            flush=True,
        )


if __name__ == "__main__":
    main()
