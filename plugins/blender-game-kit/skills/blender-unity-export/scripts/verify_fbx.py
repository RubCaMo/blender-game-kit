"""verify_fbx: re-import exported FBX files into an empty scene and check what a game engine will get.

    blender -b --python verify_fbx.py -- A.fbx [B.fbx ...] [--sheet out.png --shots "Clip:frame" ...]

Prints every clip with its frame range, triangle count and height of each mesh, and the number
of textures. With --sheet, renders the given clip frames side by side (all FBX together, as they
would stand in the game) so you can eyeball that skinning and animation survived the trip.
Clip names in the FBX look like "Rig|Rig|Idle"; --shots matches by the last part.
"""
import os, sys, tempfile
import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
files = [a for a in argv if a.lower().endswith(".fbx")]
sheet = argv[argv.index("--sheet") + 1] if "--sheet" in argv else None
shots = argv[argv.index("--shots") + 1:] if "--shots" in argv else []
shots = [s for s in shots if ":" in s]

bpy.ops.wm.read_factory_settings(use_empty=True)
for f in files:
    bpy.ops.import_scene.fbx(filepath=os.path.abspath(f))
arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
for a in sorted(bpy.data.actions, key=lambda a: a.name):
    print("CLIP", a.name, tuple(a.frame_range))
zs = []
for a in arms:                       # measure in rest pose: a clip may start crouched or scaled to 0
    a.data.pose_position = "REST"
bpy.context.view_layer.update()
for o in bpy.data.objects:
    if o.type == "MESH":
        dg = bpy.context.evaluated_depsgraph_get()
        me = o.evaluated_get(dg).to_mesh()
        z = [(o.matrix_world @ v.co).z for v in me.vertices]
        zs += [min(z), max(z)]
        print("MESH", o.name, sum(len(p.vertices) - 2 for p in o.data.polygons), "tris",
              f"height {max(z) - min(z):.3f}", "materials", len(o.data.materials))
        o.evaluated_get(dg).to_mesh_clear()
for a in arms:
    a.data.pose_position = "POSE"
print("TEXTURES", len([i for i in bpy.data.images if i.size[0] > 0]))
print("ARMATURES", [(a.name, len(a.data.bones)) for a in arms])

if sheet and shots:
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light, sc.display.shading.color_type = "STUDIO", "TEXTURE"
    W = H = 400
    sc.render.resolution_x, sc.render.resolution_y = W, H
    h = max(zs) - min(zs) if zs else 2.0
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.location = Vector((h * 1.6, -h * 1.1, h * 0.55))       # 3/4 view; engine forward is +Y after import
    cam.rotation_euler = (Vector((0, 0, h * 0.5)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    tmp, out = tempfile.mkdtemp(), []
    for spec in shots:
        clip, fr = spec.rsplit(":", 1)
        for arm in arms:
            acts = [a for a in bpy.data.actions if a.name.split("|")[-1] == clip and a.name.split("|")[0] == arm.name]
            if acts:
                arm.animation_data.action = acts[0]
                if len(getattr(acts[0], "slots", [])):
                    arm.animation_data.action_slot = acts[0].slots[0]
        sc.frame_set(int(fr))
        p = os.path.join(tmp, f"{len(out)}.png")
        sc.render.filepath = p
        bpy.ops.render.render(write_still=True)
        out.append(p)
    grid = np.ones((H, W * len(out), 4), dtype=np.float32)
    for i, p in enumerate(out):
        img = bpy.data.images.load(p)
        grid[:, i * W:(i + 1) * W] = np.array(img.pixels[:], dtype=np.float32).reshape(H, W, 4)
    im = bpy.data.images.new("sheet", W * len(out), H, alpha=True)
    im.pixels[:] = grid.ravel()
    im.filepath_raw, im.file_format = os.path.abspath(sheet), "PNG"
    im.save()
    print("SHEET", im.filepath_raw)
