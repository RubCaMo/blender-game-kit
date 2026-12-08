"""contact_sheet: render frames of one or more clips into a single PNG grid to *look* at animation.

    blender -b scene.blend --python contact_sheet.py -- --out sheet.png \
        --shots "Idle:1,24,48" "Cast:10,30" [--rig Rig] [--engine WORKBENCH|EEVEE] \
        [--cam -1.3,-2.3,0.95] [--target 0,0,0.45] [--lens 40] [--size 420x440] [--cols 6] [--hide-rig]

Each shot "Action:f1,f2" assigns the action to the rig (slot-aware) and renders those frames.
WORKBENCH (default) is fast and shows textures; use EEVEE for emissive effects, lights and bloom.
"""
import argparse, os, sys, tempfile
import bpy
import numpy as np
from mathutils import Vector


def vec(s):
    return Vector(float(x) for x in s.split(","))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--shots", nargs="+", required=True)
    ap.add_argument("--rig", default=None)
    ap.add_argument("--engine", default="WORKBENCH")
    ap.add_argument("--cam", default=None)
    ap.add_argument("--target", default=None)
    ap.add_argument("--lens", type=float, default=40)
    ap.add_argument("--size", default="420x440")
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--hide-rig", action="store_true")
    a = ap.parse_args(argv)
    sc = bpy.context.scene
    W, H = (int(x) for x in a.size.split("x"))
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 100
    if a.engine.upper() == "WORKBENCH":
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.display.shading.light = "STUDIO"
        sc.display.shading.color_type = "TEXTURE"
    else:
        sc.render.engine = "BLENDER_EEVEE"
        try:
            sc.eevee.taa_render_samples = 16
        except Exception:
            pass
    # default: the armature with most bones (props/projectiles have their own small rigs)
    rig = bpy.data.objects.get(a.rig) if a.rig else max(
        (o for o in bpy.data.objects if o.type == "ARMATURE"), key=lambda o: len(o.data.bones))
    if a.hide_rig:
        rig.hide_render = True
    cam = sc.camera
    if cam is None:
        cam = bpy.data.objects.new("SheetCam", bpy.data.cameras.new("SheetCam"))
        sc.collection.objects.link(cam)
        sc.camera = cam
    cam.data.lens = a.lens
    if a.cam:
        cam.location = vec(a.cam)
    if a.target:
        cam.rotation_euler = (vec(a.target) - cam.location).to_track_quat("-Z", "Y").to_euler()
    tmp = tempfile.mkdtemp()
    shots = []
    for spec in a.shots:
        name, frames = spec.split(":")
        act = bpy.data.actions[name]
        rig.animation_data.action = act
        if len(getattr(act, "slots", [])):
            rig.animation_data.action_slot = act.slots[0]
        for f in (int(x) for x in frames.split(",")):
            sc.frame_set(f)
            p = os.path.join(tmp, f"{name}_{f:04d}.png")
            sc.render.filepath = p
            bpy.ops.render.render(write_still=True)
            shots.append(p)
    cols = min(a.cols, len(shots))
    rows = (len(shots) + cols - 1) // cols
    sheet = np.zeros((rows * H, cols * W, 4), dtype=np.float32)
    for i, p in enumerate(shots):
        r, c = divmod(i, cols)
        img = bpy.data.images.load(p)
        sheet[(rows - 1 - r) * H:(rows - r) * H, c * W:(c + 1) * W] = np.array(img.pixels[:], dtype=np.float32).reshape(H, W, 4)
        bpy.data.images.remove(img)
    out = bpy.data.images.new("sheet", cols * W, rows * H, alpha=True)
    out.pixels[:] = sheet.ravel()
    out.filepath_raw = os.path.abspath(a.out)
    out.file_format = "PNG"
    out.save()
    print("SHEET", out.filepath_raw, f"{len(shots)} frames")


main()
