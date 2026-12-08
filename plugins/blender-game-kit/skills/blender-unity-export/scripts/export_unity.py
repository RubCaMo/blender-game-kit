"""export_unity: turn a rigged, animated .blend into game-ready FBX files for Unity.

    blender -b scene.blend --python export_unity.py -- config.json

config.json (paths relative to the config file):
{
  "rig": "Rig",                      # armature that holds every character
  "out_dir": "unity",
  "height": 1.85,                    # final height in metres (model is scaled uniformly)
  "model_height": 1.0,               # optional: height of the model in Blender units (else measured)
  "remove_objects": ["Floor"],       # cameras and lights are always removed
  "keep_full_res_prefix": "FX_",     # meshes never decimated (effects)
  "save_blend": "unity/prepared.blend",
  "characters": [
    {"name": "Wizard", "rig_name": "Wizard_Rig", "bones_exclude_prefix": ["snake."],
     "meshes": "*", "tris": 45000, "clips": ["Idle", "Cast"], "join": true},
    {"name": "Snake", "rig_name": "Snake_Rig", "bones_include_prefix": ["snake."],
     "meshes": ["Snake"], "tris": 9000, "clips": ["Snake_Idle", "Snake_Attack"]}
  ]
}
"meshes": "*" = every mesh skinned to the rig not claimed by another character.
Several characters sharing one armature are split into one armature + FBX each.
A character with its own armature (a projectile, a prop) sets "rig": "Its_Rig" in its entry.
"""
import json, os, sys
import bpy
import tempfile

cfg_path = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
cfg = json.load(open(cfg_path))
BASE = os.path.dirname(cfg_path)
OUT = os.path.join(BASE, cfg.get("out_dir", "unity"))
os.makedirs(OUT, exist_ok=True)
HEIGHT = cfg.get("height")
KEEP = cfg.get("keep_full_res_prefix", "FX_")
sc = bpy.context.scene


def curves(act):
    if getattr(act, "layers", None):
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    yield from cb.fcurves
    else:
        yield from getattr(act, "fcurves", [])


def assign(arm, name):
    act = bpy.data.actions[name]
    ad = arm.animation_data or arm.animation_data_create()
    ad.action = act
    if hasattr(ad, "action_slot") and len(getattr(act, "slots", [])):
        ad.action_slot = act.slots[0]


def tris(o):
    return sum(len(p.vertices) - 2 for p in o.data.polygons)


def reduce(objs, target):
    objs = [o for o in objs if not o.name.startswith(KEEP)]
    total = sum(tris(o) for o in objs)
    if not total:
        return
    ratio = min(1.0, target / total)
    for o in objs:
        r = ratio if len(o.data.polygons) > 2000 else min(1.0, ratio * 3)   # small parts: cut less
        if r >= 0.999:
            continue
        md = o.modifiers.new("Decimate", "DECIMATE")
        md.ratio = r
        o.modifiers.move(len(o.modifiers) - 1, 0)        # before the Armature modifier
        with bpy.context.temp_override(object=o, active_object=o):
            bpy.ops.object.modifier_apply(modifier=md.name)
    print(f"  {sum(tris(o) for o in objs):7d} tris (was {total})")


def keep_bones(arm, ch):
    inc, exc = ch.get("bones_include_prefix"), ch.get("bones_exclude_prefix", [])
    def keep(n):
        if inc and not any(n.startswith(p) for p in inc):
            return False
        return not any(n.startswith(p) for p in exc)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for b in [b for b in arm.data.edit_bones if not keep(b.name)]:
        arm.data.edit_bones.remove(b)
    bpy.ops.object.mode_set(mode="OBJECT")


# ------------------------------------------------------------------ 1. clean & split
chars = cfg["characters"]
src = {n: bpy.data.objects[n] for n in {ch.get("rig", cfg["rig"]) for ch in chars}}
skinned = {n: [o for o in bpy.data.objects if o.type == "MESH" and any(
    m.type == "ARMATURE" and m.object == r for m in o.modifiers)] for n, r in src.items()}
for ob in list(bpy.data.objects):
    if ob.type in {"CAMERA", "LIGHT"} or ob.name in cfg.get("remove_objects", []):
        bpy.data.objects.remove(ob)
for r in src.values():
    if r.animation_data:
        for t in list(r.animation_data.nla_tracks):    # each clip is exported on its own
            r.animation_data.nla_tracks.remove(t)

claimed = {n for ch in chars if ch.get("meshes", "*") != "*" for n in ch["meshes"]}
work, used = [], set()
for ch in chars:
    base = src[ch.get("rig", cfg["rig"])]
    if base.name not in used:                          # first character on an armature takes it
        arm = base
        used.add(base.name)
    else:                                              # the next ones get a copy
        arm = base.copy()
        arm.data = base.data.copy()
        sc.collection.objects.link(arm)
    work.append((ch, arm, ch.get("rig", cfg["rig"])))
for ch, arm, base_name in work:
    arm.name = arm.data.name = ch.get("rig_name", ch["name"] + "_Rig")
    keep_bones(arm, ch)
    names = ch.get("meshes", "*")
    meshes = [o for o in skinned[base_name] if (o.name not in claimed if names == "*" else o.name in names)]
    for o in meshes:
        o.parent = arm
        for m in o.modifiers:
            if m.type == "ARMATURE":
                m.object = arm
    ch["_meshes"] = meshes
    assign(arm, ch["clips"][0])

# ------------------------------------------------------------------ 2. reduce & join
for ch, arm, _ in work:
    print(ch["name"] + ":")
    reduce(ch["_meshes"], ch.get("tris", 50000))
    if ch.get("join", True) and len(ch["_meshes"]) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for o in ch["_meshes"]:
            o.select_set(True)
        bpy.context.view_layer.objects.active = ch["_meshes"][0]
        bpy.ops.object.join()
        body = bpy.context.view_layer.objects.active
        ch["_meshes"] = [body]
    if len(ch["_meshes"]) == 1:
        ch["_meshes"][0].name = ch["_meshes"][0].data.name = ch["name"]

# ------------------------------------------------------------------ 3. real-world scale
if HEIGHT:
    zs = [(o.matrix_world @ v.co).z for ch, _, _ in work for o in ch["_meshes"] for v in o.data.vertices]
    # scale factor: from a known model height, else from the measured bounds of the meshes
    k = HEIGHT / cfg["model_height"] if "model_height" in cfg else HEIGHT / (max(zs) - min(zs))
    for ch, arm, _ in work:
        bpy.ops.object.select_all(action="DESELECT")
        arm.select_set(True)
        for o in ch["_meshes"]:
            o.select_set(True)
        bpy.context.view_layer.objects.active = arm
        arm.scale = (k,) * 3
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    # rotations/scales are scale-free, but animated bone LOCATIONS are in model units: scale them too
    for ch, _, _ in work:
        for n in ch["clips"]:
            for fc in curves(bpy.data.actions[n]):
                if fc.data_path.endswith(".location"):
                    for kp in fc.keyframe_points:
                        for pt in (kp.co, kp.handle_left, kp.handle_right):
                            pt.y *= k
                    fc.update()

# ------------------------------------------------------------------ 4. export
bpy.ops.file.pack_all()
for ch, arm, _ in work:
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    for o in ch["_meshes"]:
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm
    assign(arm, ch["clips"][0])
    # bake_anim_use_all_actions exports EVERY action: hide the other characters' clips meanwhile
    # (park them in a temp .blend, not as copies: copies are actions too and would be exported)
    others = {a for a in bpy.data.actions if a.name not in ch["clips"]}
    stash = os.path.join(tempfile.gettempdir(), f"unity_export_{os.getpid()}.blend")
    if others:
        bpy.data.libraries.write(stash, others, fake_user=True)
    for a in others:
        bpy.data.actions.remove(a)
    path = os.path.join(OUT, ch["name"] + ".fbx")
    bpy.ops.export_scene.fbx(
        filepath=path, use_selection=True, object_types={"ARMATURE", "MESH"},
        apply_scale_options="FBX_SCALE_ALL", axis_forward="-Z", axis_up="Y", bake_space_transform=True,
        add_leaf_bones=False, primary_bone_axis="Y", secondary_bone_axis="X", use_armature_deform_only=True,
        bake_anim=True, bake_anim_use_all_actions=True, bake_anim_use_nla_strips=False,
        bake_anim_force_startend_keying=True, bake_anim_step=1.0, bake_anim_simplify_factor=0.0,
        path_mode="COPY", embed_textures=True, mesh_smooth_type="FACE")
    if others:
        with bpy.data.libraries.load(stash) as (src, dst):
            dst.actions = list(src.actions)
        for a in dst.actions:
            a.use_fake_user = True
        os.remove(stash)
    print("EXPORTED", path, f"{os.path.getsize(path) / 1e6:.1f} MB")

if cfg.get("save_blend"):
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(BASE, cfg["save_blend"]), compress=True)
