#!/usr/bin/env python3
"""Headless Blender 4.5 Cycles museum-grade renderer for Stage 3 Cerebral Cortex (folds Nature Showcase).

Modes:
  --mode single   : Render a single brain or ellipsoid .obj (hero, top, preview)
  --mode cutaway  : Render surgical cutaway pair (--outer cutaway_outer.ply --cap cutaway_cap.ply)
  --mode matrix   : Render 3-specimen side-by-side thickness matrix (--meshes thick.obj,med.obj,thin.obj)
  --mode sequence : Single-process batch render of growth frames (--sequence-dir ... --out-dir ...)
"""

import argparse
import glob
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

    p = argparse.ArgumentParser(description="Render 3D cerebral cortex FEM specimens with Blender Cycles.")
    p.add_argument("--mode", choices=("single", "cutaway", "matrix", "sequence"), default="single")
    p.add_argument("--mesh", help="Input .obj/.ply for single mode")
    p.add_argument("--outer", help="Cutaway outer surface .ply")
    p.add_argument("--cap", help="Cutaway interior cap .ply")
    p.add_argument("--meshes", help="Comma-separated list of 3 meshes for matrix mode")
    p.add_argument("--sequence-dir", help="Directory with frame_*.obj for sequence mode")
    p.add_argument("--frame-pattern", default="frame_*.obj")
    p.add_argument("--frame-step", type=int, default=1)
    p.add_argument("--out", help="Output PNG path (single, cutaway, matrix)")
    p.add_argument("--out-dir", help="Output directory for sequence PNGs")
    p.add_argument("--ref-mesh", help="Reference mesh to lock camera/grounding")

    p.add_argument("--res", default="1280x960", help="Resolution WxH")
    p.add_argument("--samples", type=int, default=64)
    p.add_argument("--subsurf", type=int, default=1, help="Subsurf level for single/matrix/sequence (0 for cutaway)")
    p.add_argument("--device", choices=("auto", "cuda", "optix", "cpu"), default="cuda")
    p.add_argument("--azimuth", type=float, default=42.0)
    p.add_argument("--elevation", type=float, default=32.0)
    p.add_argument("--orbit-deg", type=float, default=0.0)
    p.add_argument("--zoom-start", type=float, default=1.0)
    p.add_argument("--lens", type=float, default=58.0)
    p.add_argument("--fill-ratio", type=float, default=0.80)
    p.add_argument("--exposure", type=float, default=-0.14)
    p.add_argument("--ao-dist", type=float, default=0.18, help="AO crevice darkening distance")
    p.add_argument("--matrix-gap", type=float, default=0.42, help="Gap multiplier between matrix specimens")
    p.add_argument("--no-floor", action="store_true")
    p.add_argument("--no-denoise", action="store_true")
    return p.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def configure_cycles_device(requested: str, use_denoise: bool):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences

    def try_backend(btype: str):
        try:
            prefs.compute_device_type = btype
            prefs.refresh_devices()
        except Exception:
            return None
        matching = [d for d in prefs.devices if d.type == btype]
        if not matching:
            return None
        for d in prefs.devices:
            d.use = d.type == btype
        scene.cycles.device = "GPU"
        return [d.name for d in matching]

    order = ("CUDA",) if requested == "cuda" else (("OPTIX", "CUDA") if requested == "auto" else (requested.upper(),))
    active_backend = "CPU"
    active_devices = ["CPU"]
    if requested != "cpu":
        for b in order:
            names = try_backend(b)
            if names:
                active_backend = b
                active_devices = names
                break
        else:
            prefs.compute_device_type = "NONE"
            scene.cycles.device = "CPU"

    scene.cycles.use_denoising = use_denoise
    if use_denoise:
        scene.cycles.denoiser = "OPENIMAGEDENOISE"

    print(f"[cycles] backend={active_backend} devices={active_devices} denoise={use_denoise}", flush=True)
    return active_backend


def import_mesh(path: str, name: str, smooth: bool = True, subsurf: int = 0):
    before = set(bpy.context.scene.objects)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".obj":
        # Preserve raw scientific X, Y, Z axes (Z-up)
        bpy.ops.wm.obj_import(filepath=path, forward_axis="Y", up_axis="Z")
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=path)
    else:
        raise ValueError(f"Unsupported extension: {ext}")

    added = [o for o in bpy.context.scene.objects if o not in before and o.type == "MESH"]
    if not added:
        raise RuntimeError(f"Failed to import mesh from {path}")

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
    mesh.polygons.foreach_set("use_smooth", [smooth] * len(mesh.polygons))
    mesh.update()

    if subsurf > 0:
        mod = obj.modifiers.new("Subsurf", "SUBSURF")
        mod.subdivision_type = "CATMULL_CLARK"
        mod.levels = subsurf
        mod.render_levels = subsurf

    return obj


def get_eval_verts(objs):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    verts = []
    for obj in objs:
        eo = obj.evaluated_get(depsgraph)
        em = eo.to_mesh()
        mw = eo.matrix_world
        verts.extend(mw @ v.co for v in em.vertices)
        eo.to_mesh_clear()
    return verts


def measure_objects(objs):
    verts = get_eval_verts(objs)
    vmin = Vector((min(v.x for v in verts), min(v.y for v in verts), min(v.z for v in verts)))
    vmax = Vector((max(v.x for v in verts), max(v.y for v in verts), max(v.z for v in verts)))
    center = 0.5 * (vmin + vmax)
    extent = vmax - vmin
    radius = max(0.5 * extent.length, 1e-4)
    return verts, vmin, vmax, center, extent, radius


def set_bsdf(bsdf, name: str, val):
    s = bsdf.inputs.get(name)
    if s is not None:
        s.default_value = val


def build_cortex_outer_material(ao_dist: float = 0.22):
    """Translucent warm rose-ivory hydrogel cortex with deep terracotta-rose sulcal AO."""
    mat = bpy.data.materials.new("Mat_BrainOuterCortex")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (860, 0)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (520, 60)

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-900, 0)

    # Multi-scale organic tissue micro-variation
    noise_broad = nt.nodes.new("ShaderNodeTexNoise")
    noise_broad.location = (-620, 120)
    noise_broad.inputs["Scale"].default_value = 5.5
    noise_broad.inputs["Detail"].default_value = 5.0
    noise_broad.inputs["Roughness"].default_value = 0.55

    noise_micro = nt.nodes.new("ShaderNodeTexNoise")
    noise_micro.location = (-620, -240)
    noise_micro.inputs["Scale"].default_value = 42.0
    noise_micro.inputs["Detail"].default_value = 7.0
    noise_micro.inputs["Roughness"].default_value = 0.62

    # Cycles Ambient Occlusion -> makes tightly pinched sulci pop with unmistakable anatomical clarity!
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.location = (-560, 420)
    ao.samples = 16
    ao.only_local = True
    ao.inputs["Distance"].default_value = ao_dist

    # Remap AO through an artist-tuned ColorRamp:
    # deep sulcal crevices -> rich warm terracotta-rose; gyral crowns -> translucent warm blush-ivory hydrogel
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-220, 420)
    elts = ramp.color_ramp.elements
    elts[0].position = 0.16
    elts[0].color = (0.065, 0.014, 0.013, 1.0)   # deep pinched sulcus crease
    elts[1].position = 0.90
    elts[1].color = (0.78, 0.50, 0.44, 1.0)      # plump warm blush-ivory gyral crown
    e_mid = ramp.color_ramp.elements.new(0.54)
    e_mid.color = (0.44, 0.17, 0.15, 1.0)        # warm dusty-rose sulcal walls

    # Subtle organic tint modulation on top of AO ramp
    mix_var = nt.nodes.new("ShaderNodeMix")
    mix_var.data_type = "RGBA"
    mix_var.blend_type = "MULTIPLY"
    mix_var.location = (180, 320)
    mix_var.inputs["Factor"].default_value = 0.16

    ramp_var = nt.nodes.new("ShaderNodeValToRGB")
    ramp_var.location = (-220, 140)
    ramp_var.color_ramp.elements[0].position = 0.25
    ramp_var.color_ramp.elements[0].color = (0.82, 0.74, 0.73, 1.0)
    ramp_var.color_ramp.elements[1].position = 0.78
    ramp_var.color_ramp.elements[1].color = (1.0, 0.96, 0.94, 1.0)

    # Satin-moist hydrogel roughness variation (eliminates blown-out plastic glare!)
    map_r = nt.nodes.new("ShaderNodeMapRange")
    map_r.location = (140, 20)
    map_r.inputs["From Min"].default_value = 0.25
    map_r.inputs["From Max"].default_value = 0.75
    map_r.inputs["To Min"].default_value = 0.32
    map_r.inputs["To Max"].default_value = 0.44

    # Delicate fine biological surface bump (never smooth plastic, never rough rock)
    mix_bump = nt.nodes.new("ShaderNodeMix")
    mix_bump.data_type = "FLOAT"
    mix_bump.location = (-240, -220)
    mix_bump.inputs["Factor"].default_value = 0.45

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (180, -220)
    bump.inputs["Strength"].default_value = 0.048
    bump.inputs["Distance"].default_value = 0.008

    nt.links.new(tex_coord.outputs["Object"], noise_broad.inputs["Vector"])
    nt.links.new(tex_coord.outputs["Object"], noise_micro.inputs["Vector"])
    nt.links.new(ao.outputs["AO"], ramp.inputs["Fac"])
    nt.links.new(noise_broad.outputs["Fac"], ramp_var.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], mix_var.inputs["A"])
    nt.links.new(ramp_var.outputs["Color"], mix_var.inputs["B"])
    nt.links.new(mix_var.outputs["Result"], bsdf.inputs["Base Color"])

    nt.links.new(noise_broad.outputs["Fac"], map_r.inputs["Value"])
    nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

    nt.links.new(noise_broad.outputs["Fac"], mix_bump.inputs["A"])
    nt.links.new(noise_micro.outputs["Fac"], mix_bump.inputs["B"])
    nt.links.new(mix_bump.outputs["Result"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    set_bsdf(bsdf, "IOR", 1.38)
    set_bsdf(bsdf, "Specular IOR Level", 0.34)
    set_bsdf(bsdf, "Subsurface Weight", 0.72)
    set_bsdf(bsdf, "Subsurface Scale", 0.038)
    set_bsdf(bsdf, "Subsurface Radius", (1.0, 0.34, 0.26))
    set_bsdf(bsdf, "Subsurface Anisotropy", 0.35)
    set_bsdf(bsdf, "Coat Weight", 0.24)
    set_bsdf(bsdf, "Coat Roughness", 0.22)
    set_bsdf(bsdf, "Coat IOR", 1.34)

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def build_cutaway_cap_material(color_attr_name: str):
    """Surgical cross-section shader clearly distinguishing thin folded gray-matter cortex
    ribbon (warm rose-coral) from creamy pearl-ivory soft white-matter core (+ subtle strain).
    """
    mat = bpy.data.materials.new("Mat_BrainCutCap")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (960, 0)

    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (640, 40)

    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.location = (-840, 260)
    attr.attribute_name = color_attr_name

    sep = nt.nodes.new("ShaderNodeSeparateColor")
    sep.location = (-600, 260)

    # Note: Blender imports PLY uchar RGB as sRGB -> linear in Color attribute!
    # Our PLY stored:
    #   R = d_surf / (2.5 * h)  (sRGB 0.40 -> linear ~0.133 is exact d == h!)
    #   G = strain / 1.2
    #   B = cortex_weight       (sRGB 0.50 -> linear ~0.214 is exact d == h!)
    # Using B (cortex_weight) through a sharp ColorRamp around 0.214 gives a crisp anatomical
    # gray-matter vs white-matter boundary!
    ramp_cw = nt.nodes.new("ShaderNodeValToRGB")
    ramp_cw.location = (-280, 380)
    elts = ramp_cw.color_ramp.elements
    elts[0].position = 0.13   # white matter side
    elts[0].color = (0.0, 0.0, 0.0, 1.0)
    elts[1].position = 0.30   # gray matter cortex side
    elts[1].color = (1.0, 1.0, 1.0, 1.0)

    # Subtle strain tint inside the soft white-matter core (creamy pearl-ivory -> warm apricot under sulcal strain)
    # Note: PLY uchar G is sRGB-decoded to linear, so typical core strain 0.15..0.55 maps to linear 0.02..0.26!
    ramp_core = nt.nodes.new("ShaderNodeValToRGB")
    ramp_core.location = (-280, 100)
    ce = ramp_core.color_ramp.elements
    ce[0].position = 0.015
    ce[0].color = (0.94, 0.90, 0.83, 1.0)   # luminous pearl-ivory white matter
    ce[1].position = 0.22
    ce[1].color = (0.85, 0.67, 0.50, 1.0)   # subtly warmed amber-peach beneath strained sulcal roots

    # Cortex ribbon color: distinct warm rose-terracotta (immediately contrasts with pearl white matter!)
    cortex_col = (0.52, 0.19, 0.17, 1.0)

    mix_tissue = nt.nodes.new("ShaderNodeMix")
    mix_tissue.data_type = "RGBA"
    mix_tissue.location = (120, 260)
    mix_tissue.inputs["B"].default_value = cortex_col

    # Delicate anatomical micro-texture on the cut face
    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-840, -220)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.location = (-560, -220)
    noise.inputs["Scale"].default_value = 26.0
    noise.inputs["Detail"].default_value = 6.0

    bump = nt.nodes.new("ShaderNodeBump")
    bump.location = (220, -220)
    bump.inputs["Strength"].default_value = 0.025
    bump.inputs["Distance"].default_value = 0.005

    # Slight roughness contrast: cortex slightly moister/deeper, white matter satin-creamy
    map_r = nt.nodes.new("ShaderNodeMapRange")
    map_r.location = (220, -20)
    map_r.inputs["From Min"].default_value = 0.0
    map_r.inputs["From Max"].default_value = 1.0
    map_r.inputs["To Min"].default_value = 0.34   # white matter satin
    map_r.inputs["To Max"].default_value = 0.24   # cortex ribbon slightly glossier

    nt.links.new(attr.outputs["Color"], sep.inputs["Color"])
    nt.links.new(sep.outputs["Blue"], ramp_cw.inputs["Fac"])
    nt.links.new(sep.outputs["Green"], ramp_core.inputs["Fac"])
    nt.links.new(ramp_cw.outputs["Color"], mix_tissue.inputs["Factor"])
    nt.links.new(ramp_core.outputs["Color"], mix_tissue.inputs["A"])
    nt.links.new(mix_tissue.outputs["Result"], bsdf.inputs["Base Color"])

    nt.links.new(ramp_cw.outputs["Color"], map_r.inputs["Value"])
    nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    set_bsdf(bsdf, "IOR", 1.38)
    set_bsdf(bsdf, "Specular IOR Level", 0.38)
    set_bsdf(bsdf, "Subsurface Weight", 0.35)
    set_bsdf(bsdf, "Subsurface Scale", 0.025)
    set_bsdf(bsdf, "Subsurface Radius", (1.0, 0.55, 0.42))
    set_bsdf(bsdf, "Coat Weight", 0.28)
    set_bsdf(bsdf, "Coat Roughness", 0.16)

    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def setup_world():
    world = bpy.data.worlds.new("MuseumWorld")
    bpy.context.scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.007, 0.008, 0.011, 1.0)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = (0.020, 0.023, 0.030, 1.0)
    bg.inputs["Strength"].default_value = 0.30

    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def create_studio_floor(radius: float):
    bpy.ops.mesh.primitive_plane_add(size=radius * 32.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"

    mat = bpy.data.materials.new("Mat_StudioFloor")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")

    tc = nt.nodes.new("ShaderNodeTexCoord")
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.8, 1.8, 1.0)
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.0007, 0.0008, 0.0011, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.0024, 0.0027, 0.0036, 1.0)

    set_bsdf(bsdf, "Roughness", 0.94)
    set_bsdf(bsdf, "Specular IOR Level", 0.015)

    nt.links.new(tc.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    floor.data.materials.append(mat)
    return floor


def aim_at(obj, target: Vector):
    d = target - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def add_area_light(name, loc, target, energy, color, size, spread_deg=60.0):
    ld = bpy.data.lights.new(name=name, type="AREA")
    ld.energy = energy
    ld.color = color
    ld.shape = "DISK"
    ld.size = size
    if hasattr(ld, "spread"):
        ld.spread = math.radians(spread_deg)
    lo = bpy.data.objects.new(name=name, object_data=ld)
    bpy.context.collection.objects.link(lo)
    lo.location = Vector(loc)
    aim_at(lo, target)
    lo.visible_camera = False
    return lo


def setup_studio_lights(center: Vector, radius: float, cam_az_deg: float, spec_col, is_top: bool = False):
    az = math.radians(cam_az_deg)
    s2 = radius * radius

    def polar(d_az, elev, dist_m):
        a = az + math.radians(d_az)
        e = math.radians(elev)
        d = radius * dist_m
        return center + Vector((d * math.cos(e) * math.cos(a),
                                d * math.cos(e) * math.sin(a),
                                d * math.sin(e)))

    # Sculptural museum 4-point rig tailored to hydrogel brain folds:
    # grazing key carves deep sulcal shadows; cool rim traces glossy gyral crests!
    key_elev = 40.0 if not is_top else 34.0
    add_area_light("KeyLight", polar(-56.0, key_elev, 3.6), center,
                   energy=22.0 * s2, color=(1.0, 0.95, 0.90), size=radius * 1.55, spread_deg=54.0)

    back = add_area_light("BackTranslucency", polar(172.0, 22.0, 2.8), center + Vector((0, 0, 0.1 * radius)),
                          energy=38.0 * s2, color=(1.0, 0.86, 0.78), size=radius * 1.25, spread_deg=54.0)
    if spec_col is not None and hasattr(back, "light_linking"):
        back.light_linking.receiver_collection = spec_col

    add_area_light("CoolRim", polar(120.0, 46.0, 3.5), center,
                   energy=26.0 * s2, color=(0.82, 0.90, 1.0), size=radius * 1.20, spread_deg=52.0)

    add_area_light("SoftFill", polar(68.0, 24.0, 4.2), center,
                   energy=8.5 * s2, color=(0.82, 0.89, 1.0), size=radius * 2.4, spread_deg=85.0)


def compute_framing(verts, center: Vector, az_deg: float, elev_deg: float, lens_mm: float,
                    res_x: int, res_y: int, fill_ratio: float):
    sensor_w_base = 36.0
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    vdir = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))).normalized()
    wup = Vector((0.0, 0.0, 1.0))
    if abs(vdir.dot(wup)) > 0.995:
        wup = Vector((0.0, 1.0, 0.0))
    right = wup.cross(vdir).normalized()
    up = vdir.cross(right).normalized()

    aspect = res_x / float(res_y)
    if aspect >= 1.0:
        sw = sensor_w_base
        sh = sw / aspect
    else:
        sh = sensor_w_base
        sw = sh * aspect
    tan_h = (0.5 * sw) / lens_mm
    tan_v = (0.5 * sh) / lens_mm

    xs = [(v - center).dot(right) for v in verts]
    ys = [(v - center).dot(up) for v in verts]
    target = center + right * (0.5 * (min(xs) + max(xs))) + up * (0.5 * (min(ys) + max(ys)))

    req_d = 0.5
    for v in verts:
        rel = v - target
        px = abs(rel.dot(right))
        py = abs(rel.dot(up))
        pz = rel.dot(vdir)
        req_d = max(req_d, pz + px / (fill_ratio * tan_h), pz + py / (fill_ratio * tan_v))
    return target, req_d


def create_camera(lens_mm: float):
    cd = bpy.data.cameras.new("BrainCam")
    cd.lens = lens_mm
    cd.sensor_width = 36.0
    cd.clip_start = 0.005
    cd.clip_end = 500.0
    co = bpy.data.objects.new("BrainCam", cd)
    bpy.context.collection.objects.link(co)
    bpy.context.scene.camera = co
    return co


def place_camera(cam, target: Vector, dist: float, az_deg: float, elev_deg: float):
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    vdir = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))).normalized()
    cam.location = target + vdir * dist
    # Handle near-zenith top-down view cleanly (anterior +Y pointing UP when az=-90 or LEFT/RIGHT as chosen)
    aim_at(cam, target)


def configure_render(res_x: int, res_y: int, samples: int, exposure: float):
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
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 4
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.sample_clamp_indirect = 8.0

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        scene.view_settings.look = "None"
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

    clear_scene()
    backend = configure_cycles_device(args.device, use_denoise=not args.no_denoise)
    setup_world()
    configure_render(res_x, res_y, args.samples, args.exposure)

    spec_col = bpy.data.collections.new("SpecimenReceivers")
    bpy.context.scene.collection.children.link(spec_col)

    mat_outer = build_cortex_outer_material(args.ao_dist)
    cam = create_camera(args.lens)

    if args.mode == "single":
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        obj = import_mesh(args.mesh, "Brain", smooth=True, subsurf=args.subsurf)
        verts, vmin, vmax, center, extent, radius = measure_objects([obj])
        offset = Vector((-center.x, -center.y, -vmin.z))
        obj.location = offset
        bpy.context.view_layer.update()
        verts, vmin, vmax, center, extent, radius = measure_objects([obj])

        obj.data.materials.clear()
        obj.data.materials.append(mat_outer)
        spec_col.objects.link(obj)

        if not args.no_floor:
            create_studio_floor(radius)
        setup_studio_lights(center, radius, args.azimuth, spec_col, is_top=(args.elevation > 70.0))
        target, dist = compute_framing(verts, center, args.azimuth, args.elevation, args.lens,
                                       res_x, res_y, args.fill_ratio)
        place_camera(cam, target, dist, args.azimuth, args.elevation)

        bpy.context.scene.render.filepath = args.out
        tr0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        print(f"[done-single] backend={backend} samples={args.samples} res={res_x}x{res_y} "
              f"render={time.perf_counter()-tr0:.2f}s total={time.perf_counter()-t0:.2f}s out={args.out}",
              flush=True)

    elif args.mode == "cutaway":
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        # No Subsurf on cutaway so outer surface & surgical cap meet with ZERO seam gap!
        obj_outer = import_mesh(args.outer, "BrainOuter", smooth=True, subsurf=0)
        obj_cap   = import_mesh(args.cap,   "BrainCap",   smooth=False, subsurf=0)

        col_attr = "Col"
        if len(obj_cap.data.color_attributes) > 0:
            col_attr = obj_cap.data.color_attributes[0].name
        print(f"[cutaway] cap color_attributes={[a.name for a in obj_cap.data.color_attributes]} using={col_attr}",
              flush=True)
        mat_cap = build_cutaway_cap_material(col_attr)

        verts, vmin, vmax, center, extent, radius = measure_objects([obj_outer, obj_cap])
        offset = Vector((-center.x, -center.y, -vmin.z))
        obj_outer.location = offset
        obj_cap.location = offset
        bpy.context.view_layer.update()
        verts, vmin, vmax, center, extent, radius = measure_objects([obj_outer, obj_cap])

        obj_outer.data.materials.clear()
        obj_outer.data.materials.append(mat_outer)
        obj_cap.data.materials.clear()
        obj_cap.data.materials.append(mat_cap)
        spec_col.objects.link(obj_outer)
        spec_col.objects.link(obj_cap)

        if not args.no_floor:
            create_studio_floor(radius)
        setup_studio_lights(center, radius, args.azimuth, spec_col)
        # Add a gentle frontal fill onto the cut plane so the cortex ribbon & white matter read crystal-clear
        az = math.radians(args.azimuth)
        el = math.radians(max(12.0, args.elevation - 10.0))
        cut_fill_pos = center + Vector((radius * 3.2 * math.cos(el) * math.cos(az + 0.35),
                                        radius * 3.2 * math.cos(el) * math.sin(az + 0.35),
                                        radius * 3.2 * math.sin(el)))
        add_area_light("CutPlaneFill", cut_fill_pos, center,
                       energy=16.0 * radius * radius, color=(1.0, 0.98, 0.95),
                       size=radius * 1.8, spread_deg=65.0)

        target, dist = compute_framing(verts, center, args.azimuth, args.elevation, args.lens,
                                       res_x, res_y, args.fill_ratio)
        place_camera(cam, target, dist, args.azimuth, args.elevation)

        bpy.context.scene.render.filepath = args.out
        tr0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        print(f"[done-cutaway] backend={backend} samples={args.samples} res={res_x}x{res_y} "
              f"render={time.perf_counter()-tr0:.2f}s total={time.perf_counter()-t0:.2f}s out={args.out}",
              flush=True)

    elif args.mode == "matrix":
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        mesh_list = [m.strip() for m in args.meshes.split(",") if m.strip()]
        objs = []
        max_w = 0.0
        for idx, mp in enumerate(mesh_list):
            o = import_mesh(mp, f"Spec_{idx}", smooth=True, subsurf=args.subsurf)
            # Gentle 32-deg yaw so each triaxial ellipsoid displays its plump 3D elongation cleanly
            o.rotation_euler = (0.0, 0.0, math.radians(32.0))
            bpy.context.view_layer.update()
            _, vmin, vmax, c, ext, _ = measure_objects([o])
            o.location = Vector((-c.x, -c.y, -vmin.z))
            bpy.context.view_layer.update()
            max_w = max(max_w, ext.x)
            objs.append(o)

        # Arrange cleanly along X axis (with camera looking from -Y, left-to-right = Thick -> Medium -> Thin!)
        pitch = max_w * (1.0 + args.matrix_gap)
        n = len(objs)
        for idx, o in enumerate(objs):
            shift_x = (idx - 0.5 * (n - 1)) * pitch
            o.location.x += shift_x
            o.data.materials.clear()
            o.data.materials.append(mat_outer)
            spec_col.objects.link(o)
        bpy.context.view_layer.update()

        verts, vmin, vmax, center, extent, radius = measure_objects(objs)
        if not args.no_floor:
            create_studio_floor(radius * 1.4)
        setup_studio_lights(center, radius * 0.72, args.azimuth, spec_col)
        target, dist = compute_framing(verts, center, args.azimuth, args.elevation, args.lens,
                                       res_x, res_y, args.fill_ratio)
        place_camera(cam, target, dist, args.azimuth, args.elevation)

        bpy.context.scene.render.filepath = args.out
        tr0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        print(f"[done-matrix] count={n} backend={backend} samples={args.samples} res={res_x}x{res_y} "
              f"render={time.perf_counter()-tr0:.2f}s total={time.perf_counter()-t0:.2f}s out={args.out}",
              flush=True)

    elif args.mode == "sequence":
        os.makedirs(args.out_dir, exist_ok=True)
        frames = sorted(glob.glob(os.path.join(args.sequence_dir, args.frame_pattern)))
        frames = frames[:: max(1, args.frame_step)]
        if not frames:
            raise RuntimeError(f"No frames in {args.sequence_dir}")
        ref_path = args.ref_mesh or frames[-1]

        ref_obj = import_mesh(ref_path, "RefBrain", smooth=True, subsurf=args.subsurf)
        verts, vmin, vmax, center, extent, radius = measure_objects([ref_obj])
        ground_offset = Vector((-center.x, -center.y, -vmin.z))
        ref_obj.location = ground_offset
        bpy.context.view_layer.update()
        verts, vmin, vmax, center, extent, radius = measure_objects([ref_obj])
        remove_obj(ref_obj)

        if not args.no_floor:
            create_studio_floor(radius)
        setup_studio_lights(center, radius, args.azimuth, spec_col)
        target, base_dist = compute_framing(verts, center, args.azimuth, args.elevation, args.lens,
                                            res_x, res_y, args.fill_ratio)

        n_frames = len(frames)
        t_seq = time.perf_counter()
        for idx, fp in enumerate(frames):
            u = idx / float(max(1, n_frames - 1))
            ease = 1.0 - (1.0 - u) ** 2.0
            cur_dist = base_dist * (args.zoom_start + (1.0 - args.zoom_start) * ease)
            cur_az = args.azimuth + args.orbit_deg * u
            place_camera(cam, target, cur_dist, cur_az, args.elevation)

            obj = import_mesh(fp, "Brain", smooth=True, subsurf=args.subsurf)
            obj.location = ground_offset
            obj.data.materials.clear()
            obj.data.materials.append(mat_outer)
            spec_col.objects.link(obj)

            out_png = os.path.join(args.out_dir, f"frame_{idx:04d}.png")
            bpy.context.scene.render.filepath = out_png
            t_fs = time.perf_counter()
            bpy.ops.render.render(write_still=True)
            t_fe = time.perf_counter()
            remove_obj(obj)

            if idx % 10 == 0 or idx == n_frames - 1:
                print(f"[seq {idx+1}/{n_frames}] {os.path.basename(fp)} ({t_fe-t_fs:.2f}s, "
                      f"elapsed={t_fe-t_seq:.1f}s)", flush=True)

        print(f"[done-seq] frames={n_frames} backend={backend} samples={args.samples} "
              f"total={time.perf_counter()-t0:.2f}s out_dir={args.out_dir}", flush=True)


if __name__ == "__main__":
    main()
