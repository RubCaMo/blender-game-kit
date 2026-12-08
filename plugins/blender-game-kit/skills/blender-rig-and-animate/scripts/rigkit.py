"""rigkit: rig and animate imported models (GLB/FBX from Tripo, Meshy, Sketchfab...) by script.

Runs inside Blender (background `blender -b --python build.py` or a live session via MCP).
Tested on Blender 5.1; uses the slotted-action API added in 4.4 when present.

    import sys; sys.path.insert(0, "<path>/scripts"); import rigkit as rk

Pipeline:
    parts = rk.import_parts("model.glb", rename={"tripo_part_0": "Cape"})
    rk.decimate(parts["Cape"], 0.15)
    arm = rk.build_armature("Rig", BONES)          # BONES: name -> (head, tail, parent, connected)
    rk.proximity_weights(parts["Cape"], arm, BONES, ["spine", "chest"], sigma={"spine": .08, ...})
    rk.new_clip(arm, "Idle", bones, last_frame=97); rk.key(arm, "head", 1, ("X", 3)) ...
"""
import math
import bpy
import numpy as np
from mathutils import Vector, Matrix, Quaternion

TAU = 2 * math.pi
FX_PREFIX = "fx."          # bones driving effect meshes (see the blender-bone-vfx skill)
FX_HIDDEN = 0.001          # scale that hides an effect mesh (0 breaks matrices)


# ------------------------------------------------------------------ import & cleanup
def import_parts(path, rename=None):
    """Import a GLB/GLTF/FBX/OBJ, bake every mesh into world space, drop empties.
    Returns {name: object}. `rename` maps imported names to readable ones."""
    rename = rename or {}
    ext = path.lower().rsplit(".", 1)[-1]
    before = set(bpy.data.objects)
    if ext in ("glb", "gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == "fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == "obj":
        bpy.ops.wm.obj_import(filepath=path)
    else:
        raise ValueError(f"unsupported format: {ext}")
    new = [o for o in bpy.data.objects if o not in before]
    parts = {}
    for ob in new:
        if ob.type != "MESH":
            continue
        mw = ob.matrix_world.copy()
        ob.parent = None
        ob.matrix_world = Matrix.Identity(4)
        ob.data.transform(mw)
        ob.name = ob.data.name = rename.get(ob.name, ob.name)
        parts[ob.name] = ob
    for ob in new:
        if ob.type == "EMPTY":
            bpy.data.objects.remove(ob)
    return parts


def decimate(ob, ratio):
    """Collapse-decimate in place (keeps UVs and textures). ratio 0..1."""
    if ratio < 1.0:
        md = ob.modifiers.new("Decimate", "DECIMATE")
        md.ratio = ratio
        with bpy.context.temp_override(object=ob, active_object=ob):
            bpy.ops.object.modifier_apply(modifier=md.name)
    ob.data.shade_smooth()
    return len(ob.data.polygons)


# ------------------------------------------------------------------ armature & weights
def build_armature(name, bones, rotation_mode="QUATERNION", display="WIRE"):
    """bones: {name: (head, tail, parent_or_None, connected)} in world coordinates, roll 0.
    display WIRE = thin lines that don't hide the character (OCTAHEDRAL/STICK cover it)."""
    arm = bpy.data.objects.new(name, bpy.data.armatures.new(name))
    bpy.context.scene.collection.objects.link(arm)
    arm.show_in_front = True
    arm.data.display_type = display
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.data.edit_bones
    for n, (h, t, _p, _c) in bones.items():
        b = eb.new(n)
        b.head, b.tail, b.roll = h, t, 0.0
    for n, (_h, _t, p, c) in bones.items():
        if p:
            eb[n].parent = eb[p]
            eb[n].use_connect = c
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in arm.pose.bones:
        pb.rotation_mode = rotation_mode
        if pb.name.startswith(FX_PREFIX):
            pb.scale = (FX_HIDDEN,) * 3
    return arm


def viewport_defaults(shading="MATERIAL"):
    """Shading the .blend opens with. Material Preview plays smoothly with textures; Rendered
    (Eevee) can't clean its noise while playing, so it looks grainy and drops to ~10 fps."""
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                for sp in area.spaces:
                    if sp.type == "VIEW_3D":
                        sp.shading.type = shading


def seg_dist(P, a, b):
    """Distance from each point of P (N,3) to the segment a-b."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    ab = b - a
    t = np.clip(((P - a) @ ab) / max(ab @ ab, 1e-12), 0.0, 1.0)
    return np.linalg.norm(P - (a + t[:, None] * ab), axis=1)


def proximity_weights(ob, arm, bones, names, sigma=None, top_k=3, extra_cost=None, parent=True):
    """Skin `ob` to `names` with w = exp(-(d/sigma)^2), normalised, at most top_k bones per vertex.

    Works where Blender's automatic weights fail (AI-generated, non-manifold or multi-shell meshes).
    One bone in `names` = rigid attachment (weight 1).
    sigma: {bone: reach in metres}; tighter for fingers/neck, wider for spine/cape.
    extra_cost(P, bone) -> array of extra cost per vertex (e.g. to forbid a bone below some Z;
    add 50 to exclude, -log(mask) for a soft mask).
    """
    sigma = sigma or {}
    n = len(ob.data.vertices)
    P = np.empty(n * 3)
    ob.data.vertices.foreach_get("co", P)
    P = P.reshape(n, 3)
    if len(names) == 1:
        W = np.ones((n, 1))
    else:
        E = np.stack([(seg_dist(P, bones[b][0], bones[b][1]) / sigma.get(b, 0.06)) ** 2 for b in names], axis=1)
        if extra_cost:
            for j, b in enumerate(names):
                c = extra_cost(P, b)
                if c is not None:
                    E[:, j] += c
        E -= E.min(axis=1, keepdims=True)
        W = np.exp(-E)
        if W.shape[1] > top_k:
            cut = -np.sort(-W, axis=1)[:, top_k - 1:top_k]
            W = np.where(W >= cut, W, 0.0)
        W /= W.sum(axis=1, keepdims=True)
    for j, b in enumerate(names):
        vg = ob.vertex_groups.new(name=b)
        col = np.round(W[:, j], 3)
        for val in np.unique(col):                    # batch by value: much faster than per vertex
            if val > 0.001:
                vg.add(np.nonzero(col == val)[0].tolist(), float(val), "REPLACE")
    md = ob.modifiers.new("Armature", "ARMATURE")
    md.object = arm
    if parent:
        ob.parent = arm
    return W


# ------------------------------------------------------------------ keying helpers
def rot_world(arm, bone, axis, deg):
    """Local quaternion that rotates `bone` by `deg` around a WORLD axis ('X','Y','Z' or Vector).
    Lets you author poses as 'lean forward 5 deg' regardless of each bone's roll."""
    R = arm.data.bones[bone].matrix_local.to_3x3()
    Rw = Matrix.Rotation(math.radians(deg), 3, axis)
    return (R.inverted() @ Rw @ R).to_quaternion()


def key(arm, bone, frame, *rots):
    """key(arm, "head", 12, ("X", 5), ("Z", -3)) -> rotations about world axes, applied in order."""
    q = Quaternion()
    for axis, deg in rots:
        q = rot_world(arm, bone, axis, deg) @ q
    pb = arm.pose.bones[bone]
    pb.rotation_quaternion = q
    pb.keyframe_insert("rotation_quaternion", frame=frame)


def key_loc(arm, bone, frame, world_offset):
    """Offset a bone by a world-space vector (stored in its local rest space)."""
    R = arm.data.bones[bone].matrix_local.to_3x3()
    pb = arm.pose.bones[bone]
    pb.location = R.inverted() @ Vector(world_offset)
    pb.keyframe_insert("location", frame=frame)


def track(arm, bone, keys, axes=("X", "Z")):
    """keys: {frame: (deg_axis1, deg_axis2, ...)} or {frame: deg} with one axis."""
    for f, vals in keys.items():
        vals = vals if isinstance(vals, (tuple, list)) else (vals,)
        key(arm, bone, f, *zip(axes, vals))


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def env(f, keys):
    """Smoothstep envelope through {frame: value} (constant before the first / after the last key)."""
    ks = sorted(keys)
    if f <= ks[0]:
        return keys[ks[0]]
    for a, b in zip(ks, ks[1:]):
        if a <= f <= b:
            return keys[a] + (keys[b] - keys[a]) * smooth((f - a) / (b - a))
    return keys[ks[-1]]


def wave(f, period, phase=0.0):
    """sin wave in frames. For a seamless loop of length L use periods that divide L."""
    return math.sin(TAU * (f - 1) / period + phase)


def curl_fingers(arm, frame, finger_bones, fist_point, curl, thumb_factor=0.55, base_factor=0.8):
    """Curl each finger bone towards `fist_point` (a point just inside the palm) by `curl` degrees.
    finger_bones: list of chains [[f.01, f.02, f.03], ...]; the chain whose name has 'thumb'
    curls less. Axis = bone_dir x (fist - head), so it always closes towards the palm."""
    fist = Vector(fist_point)
    for chain in finger_bones:
        k = thumb_factor if "thumb" in chain[0] else 1.0
        for i, b in enumerate(chain):
            bone = arm.data.bones[b]
            d = (bone.tail_local - bone.head_local).normalized()
            ax = d.cross(fist - bone.head_local)
            if ax.length < 1e-6:
                continue
            key(arm, b, frame, (ax.normalized(), curl * k * (base_factor if i == 0 else 1.0)))


# ------------------------------------------------------------------ actions (clips)
def fcurves_of(action):
    """All F-curves of an action, for both legacy and layered/slotted actions (Blender 4.4+)."""
    if getattr(action, "layers", None):
        out = []
        for layer in action.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    out += list(cb.fcurves)
        return out
    return list(getattr(action, "fcurves", []))


def assign_action(ob, action):
    """Make `action` the active clip of `ob` (also selects its slot on Blender 4.4+)."""
    ad = ob.animation_data or ob.animation_data_create()
    ad.action = action
    slots = getattr(action, "slots", None)
    if slots is not None and len(slots) and hasattr(ad, "action_slot"):
        ad.action_slot = slots[0]
    return action


def new_clip(arm, name, bones, last_frame, loc_bones=("root",), scale_bones=("root",)):
    """Create a clip, make it active and key every bone at rest on frame 1 and `last_frame`
    (so the clip starts/ends in rest pose and bones you don't animate stay still).
    Effect bones (fx.*) are keyed hidden, so effects only appear in clips that show them.
    scale_bones get scale 1 keyed too: a clip that shrinks the root (vanish, death) would otherwise
    leave the character invisible in Blender when switching to a clip that never keys its scale."""
    act = bpy.data.actions.new(name)
    act.use_fake_user = True              # keep it even when no object uses it
    assign_action(arm, act)
    for b in bones:
        pb = arm.pose.bones[b]
        if b.startswith(FX_PREFIX):
            pb.scale = (FX_HIDDEN,) * 3
            pb.location = (0, 0, 0)
            rot = "rotation_quaternion" if pb.rotation_mode == "QUATERNION" else "rotation_euler"
            setattr(pb, rot, Quaternion() if rot == "rotation_quaternion" else (0, 0, 0))
            for f in (1, last_frame):
                for path in ("scale", "location", rot):
                    pb.keyframe_insert(path, frame=f)
            continue
        pb.rotation_quaternion = Quaternion()
        pb.location = (0, 0, 0)
        for f in (1, last_frame):
            pb.keyframe_insert("rotation_quaternion", frame=f)
            if b in loc_bones:
                pb.keyframe_insert("location", frame=f)
            if b in scale_bones:
                pb.scale = (1, 1, 1)
                pb.keyframe_insert("scale", frame=f)
    return act


def set_interpolation(action, mode="LINEAR", path_contains=""):
    for fc in fcurves_of(action):
        if path_contains in fc.data_path:
            for kp in fc.keyframe_points:
                kp.interpolation = mode


def add_nla_loop(ob, track_name, action, start=1, repeat=40):
    """Play `action` underneath the active clip (e.g. a pet/companion sharing the armature)."""
    ad = ob.animation_data or ob.animation_data_create()
    trk = ad.nla_tracks.new()
    trk.name = track_name
    strip = trk.strips.new(action.name, start, action)
    if hasattr(strip, "action_slot") and len(getattr(action, "slots", [])):
        strip.action_slot = action.slots[0]
    strip.repeat = repeat
    return strip
