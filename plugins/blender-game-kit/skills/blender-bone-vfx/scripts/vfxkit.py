"""vfxkit: game-ready magic effects (beams, lightning, vortices, sparks, glowing orbs) for rigged
characters, built as meshes moved by armature bones so they export inside the FBX.

Idea: each effect mesh is rigidly skinned to its own "fx.*" bone. Scale ~0 hides it, scale 1 shows
it, rotation spins/aims it, location moves it. Every clip keys the fx bones hidden at start/end,
so effects only appear in the clips that show them.

    import sys; sys.path.insert(0, "<path>/scripts"); import vfxkit as vfx
    M = vfx.palette()                                   # emissive materials (core, halo, mist...)
    m = vfx.MeshBuilder(); m.tube(path, radii, 8, M["core"]); ob = m.build("FX_Beam", list(M.values()))
    vfx.aim_bone(arm, "fx.beam", direction, frames)    # keep a beam pointing at a target
    vfx.bloom(); vfx.driven_light(arm, "Spell_Light", "fx.orb", expr="10*o", vars={"o": "fx.orb"})
"""
import math
import random
import bpy
from mathutils import Vector, Matrix

TAU = 2 * math.pi
FX_HIDDEN = 0.001


def fx_bone(bones, name, head, direction, length, parent):
    """Add an effect bone to a bones dict {name: (head, tail, parent, connected)}."""
    head = Vector(head)
    bones[name] = (tuple(head), tuple(head + Vector(direction).normalized() * length), parent, False)


# ------------------------------------------------------------------ materials
def emissive_material(name, color, strength, alpha=1.0, edge_fade=0.0, length_fade=True):
    """Principled material that glows. edge_fade > 0 fades towards silhouettes (soft halo);
    length_fade fades out along the mesh's V coordinate (end of a beam). Uses BLENDED render
    method (Eevee). FBX keeps colour + emission; transparency must be redone in the engine."""
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True          # deprecated in 5.x but still needed on older versions
    except Exception:
        pass
    nt = mat.node_tree
    b = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    col = (*color, 1.0)
    b.inputs["Base Color"].default_value = col
    b.inputs["Emission Color"].default_value = col
    b.inputs["Emission Strength"].default_value = strength
    b.inputs["Roughness"].default_value = 1.0
    if "Specular IOR Level" in b.inputs:
        b.inputs["Specular IOR Level"].default_value = 0.0
    b.inputs["Alpha"].default_value = alpha
    mat.diffuse_color = col
    mat.surface_render_method = "BLENDED"

    def mul(x, y):
        m = nt.nodes.new("ShaderNodeMath")
        m.operation = "MULTIPLY"
        for i, v in enumerate((x, y)):
            if isinstance(v, float):
                m.inputs[i].default_value = v
            else:
                nt.links.new(v, m.inputs[i])
        return m.outputs[0]

    fac = None
    if edge_fade:
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = edge_fade
        inv = nt.nodes.new("ShaderNodeMath")
        inv.operation = "SUBTRACT"
        inv.inputs[0].default_value = 1.0
        nt.links.new(lw.outputs["Facing"], inv.inputs[1])
        fac = mul(inv.outputs[0], inv.outputs[0])
    if length_fade:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sp = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["UV"], sp.inputs[0])
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.interpolation_type = "SMOOTHSTEP"
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.55, 1.0
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 1.0, 0.0
        nt.links.new(sp.outputs["Y"], mr.inputs["Value"])
        fac = mr.outputs["Result"] if fac is None else mul(fac, mr.outputs["Result"])
    if fac is not None:
        nt.links.new(mul(fac, float(alpha)), b.inputs["Alpha"])
    return mat


def palette(hue=(0.12, 1.0, 0.38), core=(0.8, 1.0, 0.86), prefix="FX_"):
    """A coherent set of effect materials around one colour (default: dark-magic green)."""
    h = Vector(hue)
    light = tuple(min(1.0, 0.35 + c) for c in h)
    return {
        "core": emissive_material(prefix + "Core", core, 22.0),
        "halo": emissive_material(prefix + "Halo", tuple(h), 10.0, alpha=0.75, edge_fade=0.35),
        "mist": emissive_material(prefix + "Mist", tuple(h * 0.9), 4.0, alpha=0.22, edge_fade=0.25),
        "bolt": emissive_material(prefix + "Bolt", light, 9.0),
        "spark": emissive_material(prefix + "Spark", light, 12.0, length_fade=False),
        "smoke": emissive_material(prefix + "Smoke", tuple(h * 0.06), 0.4, alpha=0.55, edge_fade=0.3, length_fade=False),
    }


# ------------------------------------------------------------------ geometry
class MeshBuilder:
    """Accumulates tubes, spheres and sparks (with UVs and per-face materials) into one mesh."""

    def __init__(self):
        self.v, self.f, self.uv, self.m = [], [], [], []

    def tube(self, path, radii, sides, mat, v0=0.0, v1=1.0):
        """Tube along points; U wraps around, V runs v0->v1 along the path (for length_fade)."""
        n, base = len(path), len(self.v)
        for i, p in enumerate(path):
            d = (path[min(i + 1, n - 1)] - path[max(i - 1, 0)]).normalized()
            ref = Vector((0, 0, 1)) if abs(d.z) < 0.9 else Vector((1, 0, 0))
            a = d.cross(ref).normalized()
            c = d.cross(a)
            for j in range(sides):
                t = TAU * j / sides
                self.v.append(p + (a * math.cos(t) + c * math.sin(t)) * radii[i])
                self.uv.append((j / sides, v0 + (v1 - v0) * i / (n - 1)))
        for i in range(n - 1):
            for j in range(sides):
                a0, a1 = base + i * sides + j, base + i * sides + (j + 1) % sides
                self.f.append((a0, a1, a1 + sides, a0 + sides))
                self.m.append(mat)

    def sphere(self, centre, r, mat, seg=14, rings=9):
        base = len(self.v)
        for i in range(rings + 1):
            th = math.pi * i / rings
            for j in range(seg):
                ph = TAU * j / seg
                self.v.append(centre + Vector((math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph), math.cos(th))) * r)
                self.uv.append((j / seg, 0.0))
        for i in range(rings):
            for j in range(seg):
                a0, a1 = base + i * seg + j, base + i * seg + (j + 1) % seg
                self.f.append((a0, a1, a1 + seg, a0 + seg))
                self.m.append(mat)

    def spark(self, centre, size, direction, mat, v=0.0):
        """Elongated octahedron: a spark with a short streak along `direction`."""
        d = Vector(direction).normalized()
        a = d.orthogonal().normalized()
        b = d.cross(a)
        base = len(self.v)
        for p in (centre + d * size * 2.5, centre - d * size * 1.2, centre + a * size, centre - a * size,
                  centre + b * size, centre - b * size):
            self.v.append(p)
            self.uv.append((0.5, v))
        for x, y in ((2, 4), (4, 3), (3, 5), (5, 2)):
            self.f += [(base, base + x, base + y), (base + 1, base + y, base + x)]
            self.m += [mat, mat]

    def spark_cloud(self, centre, mat, count=26, spread=0.022, size=(0.0018, 0.0045), rng=None):
        rng = rng or random.Random(1)
        for _ in range(count):
            off = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))) * spread
            d = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)))
            self.spark(Vector(centre) + off, rng.uniform(*size), d, mat)

    def build(self, name, mats, cast_shadow=False):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(p) for p in self.v], [], self.f)
        uvl = me.uv_layers.new(name="UVMap")
        for poly in me.polygons:
            for li in poly.loop_indices:
                uvl.data[li].uv = self.uv[me.loops[li].vertex_index]
        for m in mats:
            me.materials.append(m)
        idx = {m.name: i for i, m in enumerate(mats)}
        me.polygons.foreach_set("material_index", [idx[m.name] for m in self.m])
        me.shade_smooth()
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        ob.visible_shadow = cast_shadow
        return ob


def lightning_path(rng, a, b, levels, amp, axis, max_offset=None):
    """Jagged bolt from a to b by midpoint displacement perpendicular to `axis`.
    amp ~0.15 reads as electricity; max_offset(t along 0..1) -> clamp so arcs hug a beam."""
    a, b, axis = Vector(a), Vector(b), Vector(axis).normalized()
    pts = [a, b]
    for _ in range(levels):
        new = [pts[0]]
        for p, q in zip(pts, pts[1:]):
            off = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)))
            off -= axis * off.dot(axis)
            new += [(p + q) / 2 + off * (q - p).length * amp, q]
        pts = new
    if max_offset:
        L = max((b - a).dot(axis), 1e-6)
        out = []
        for p in pts:
            along = (p - a).dot(axis)
            lat = p - a - axis * along
            lim = max_offset(along / L)
            if lat.length > lim:
                lat *= lim / lat.length
            out.append(a + axis * along + lat)
        pts = out
    return pts


def spiral_arms(centre, axis, arms, turns, r_max, depth, thickness, samples=61, phase=0.0, wobble=0.18):
    """Paths + radii for vortex arms converging on `centre` (energy gathering at a wand tip)."""
    axis = Vector(axis).normalized()
    u = axis.orthogonal().normalized()
    w = axis.cross(u)
    out = []
    for j in range(arms):
        path, rad = [], []
        for i in range(samples):
            t = i / (samples - 1)
            r = (0.012 + r_max * (1 - t) ** 1.3) * (1 + wobble * math.sin(7 * t + j * 1.7 + phase))
            a = j * TAU / arms + turns * TAU * t + phase
            path.append(Vector(centre) + (u * math.cos(a) + w * math.sin(a)) * r - axis * (depth * (1 - t) ** 1.5))
            rad.append(thickness * math.sin(math.pi * min(1.0, t * 1.02 + 0.01)) + 0.0008)
        out.append((path, rad))
    return out


# ------------------------------------------------------------------ animation helpers
def key_scale(arm, bone, frame, s):
    pb = arm.pose.bones[bone]
    pb.scale = s if isinstance(s, (tuple, list)) else (s, s, s)
    pb.keyframe_insert("scale", frame=frame)


def aim_bone(arm, bone, direction, frames, up=(0, 0, 1)):
    """Key `bone` so its Y axis points along a WORLD direction on each frame while its head stays
    attached to the parent (e.g. a beam that leaves the wand tip but always shoots forward).
    Requires the parent motion to be keyed already (uses frame_set to evaluate it)."""
    sc = bpy.context.scene
    pb = arm.pose.bones[bone]
    y = (arm.matrix_world.inverted().to_3x3() @ Vector(direction)).normalized()
    x = y.cross(Vector(up)).normalized()
    R = Matrix((x, y, x.cross(y))).transposed().to_4x4()
    for f in frames:
        sc.frame_set(f)
        R.translation = pb.matrix.translation
        pb.matrix = R
        pb.location = (0, 0, 0)
        pb.keyframe_insert("rotation_quaternion" if pb.rotation_mode == "QUATERNION" else "rotation_euler", frame=f)


def flicker(arm, bones, frames, rng, p_on=0.6, spin=True):
    """Random on/off (and random spin around the bone axis) per frame: crackling lightning.
    Set CONSTANT interpolation on these bones afterwards."""
    for b in bones:
        for f in frames:
            key_scale(arm, b, f, 1.0 if rng.random() < p_on else FX_HIDDEN)
            if spin:
                arm.pose.bones[b].rotation_euler = (0.0, rng.uniform(0, TAU), 0.0)
                arm.pose.bones[b].keyframe_insert("rotation_euler", frame=f)


def particle_bursts(arm, bones, spawn, first, last, key_loc, rng, gap=(2, 5), clip_end=None, stagger=1):
    """Fake particles: each parentless bone carries a spark cloud and is reborn again and again.
    spawn(k, frame) -> None (nothing can be born now) or (life, pos_fn, s0, s1) where pos_fn(i)
    is the world position i frames after birth and s0->s1 the scale over its life.
    key_loc(arm, bone, frame, world_offset) comes from rigkit.
    clip_end: last frame of the clip; lives are shortened so no key lands after it (a key past the
    end would silently lengthen the clip in the game engine).
    stagger: frames between the first births of consecutive bones (0 = one simultaneous burst)."""
    for k, b in enumerate(bones):
        rest = arm.data.bones[b].head_local
        f = first + k * stagger
        while f < last:
            spec = spawn(k, f)
            if spec is None:
                f += 1
                continue
            life, pos, s0, s1 = spec
            if clip_end is not None:
                life = min(life, clip_end - f - 2)
                if life < 4:
                    break
            key_loc(arm, b, f - 1, pos(0) - rest)          # move there while still hidden
            key_scale(arm, b, f - 1, FX_HIDDEN)
            for i in range(0, life + 1, 2):
                key_loc(arm, b, f + i, pos(i) - rest)
                key_scale(arm, b, f + i, s0 + (s1 - s0) * i / life)
            key_scale(arm, b, f + life + 1, FX_HIDDEN)
            f += life + rng.randint(*gap)


# ------------------------------------------------------------------ Blender-only polish
def driven_light(arm, name, bone, offset=(0, 0, 0), expr="10*o", vars=None, color=(0.25, 1.0, 0.45), radius=0.1):
    """Point light parented to a bone whose power follows fx bone scales through a driver
    (vars: {"o": "fx.orb"} -> o = that bone's X scale). Drivers keep working in every clip."""
    sc = bpy.context.scene
    L = bpy.data.objects.new(name, bpy.data.lights.new(name, "POINT"))
    sc.collection.objects.link(L)
    L.data.color = color
    L.data.shadow_soft_size = radius
    L.parent, L.parent_type, L.parent_bone = arm, "BONE", bone
    L.location = offset
    d = L.data.driver_add("energy").driver
    d.type = "SCRIPTED"
    for var, b in (vars or {"o": bone}).items():
        v = d.variables.new()
        v.name, v.type = var, "TRANSFORMS"
        t = v.targets[0]
        t.id, t.bone_target = arm, b
        t.transform_type, t.transform_space = "SCALE_X", "LOCAL_SPACE"
    d.expression = expr                  # keep it a simple expression: no Python auto-run needed
    return L


def bloom(threshold=1.6, strength=0.7, size=0.6, name="Bloom"):
    """Compositor glare (Bloom) so emissive effects radiate. Blender 5.x API (compositing_node_group,
    glare options as node inputs); also visible in the viewport with shading.use_compositor."""
    sc = bpy.context.scene
    ng = bpy.data.node_groups.new(name, "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = ng.nodes.new("CompositorNodeRLayers")
    gl = ng.nodes.new("CompositorNodeGlare")
    out = ng.nodes.new("NodeGroupOutput")
    for k, v in (("Type", "Bloom"), ("Quality", "High"), ("Threshold", threshold), ("Strength", strength), ("Size", size)):
        try:
            gl.inputs[k].default_value = v
        except Exception as e:
            print("bloom:", k, e)
    ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
    ng.links.new(gl.outputs["Image"], out.inputs[0])
    sc.compositing_node_group = ng
    return ng
