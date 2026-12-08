"""castkit: a ready-made spell-caster on top of rigkit + vfxkit.

Give it a humanoid armature that follows the naming convention below and a few positions measured
on your model, and it builds every effect mesh plus a full set of game clips:

    idle, cast, float, vortex (charge + beam + lightning), command (point for a companion),
    throw (+ a separate projectile with its own rig), shield_up / shield_hold / shield_hit,
    vanish / appear (smoke), hit, die (cracks of light -> ash, embers, smoke)

Bone convention (missing optional bones are simply not keyed):
    required: root, spine, chest, neck, head, upper_arm.R, forearm.R, hand.R, upper_arm.L, hand.L,
              and a prop bone (wand/staff/hand) whose tail is the spell tip
    optional: forearm.L, sleeve.R, sleeve.L, cape.1, cape.2
The character faces -Y; its right side is -X (rigkit's world-axis convention).

    import castkit as ck
    spec = ck.Spec(tip=WAND_TIP, tip_dir=WAND_DIR, aim=(-0.12, -1, 0.03),
                   shield_center=(0, -0.1, 0.45), shield_radius=0.5,
                   cracks=[dict(origin=(0.1, -0.08, 0.64), parent="chest", targets=("Body",))],
                   dust_anchors=[("head", 0.4, (0, -0.02, 0)), ("chest", 0.5, (0, -0.05, 0))],
                   smoke_center=(0, 0, 0))
    spec.recolor((1.0, 0.35, 0.05))                    # optional: fire mage instead of green
    ck.add_fx_bones(BONES, spec)                       # before rk.build_armature
    fx_meshes, fx_weights = ck.build_effects(spec, body_meshes)
    arm = rk.build_armature("Rig", BONES); ck.setup_fx_bones(arm)
    ...skin body meshes + fx_meshes (fx_weights maps mesh -> its one bone)...
    c = ck.Caster(arm, spec, bones=[...body + fx bones...], grip=my_finger_fn)
    ck.all_clips(c)                                    # or call the clip functions one by one
    rig_p = ck.build_projectile(spec, head_object, p0); ck.projectile_clips(spec, rig_p, p0)
    ck.throw_preview(c, rig_p, p0); ck.add_lights(c); ck.glow(spec)

Every name is configurable: spec.clips (clip names), spec.names (objects/lights) and
spec.materials (name, colour, strength, options) default to English names and a green palette.
Pose layers (spec.poses) are degrees per world axis tuned on a ~1 m tall model: scale or edit
them per character. See references/caster-template.md.
"""
import math
import random
import bpy
from mathutils import Vector

import rigkit as rk
import vfxkit as vfx

TAU = 2 * math.pi
H = vfx.FX_HIDDEN
smooth, env = rk.smooth, rk.env

CLIPS = {"idle": "Idle", "cast": "Cast", "float": "Float", "vortex": "Vortex", "command": "Command",
         "throw": "Throw", "shield_up": "Shield_Up", "shield_hold": "Shield_Hold", "shield_hit": "Shield_Hit",
         "vanish": "Vanish", "appear": "Appear", "hit": "Hit", "die": "Die",
         "proj_fly": "Projectile_Fly", "proj_impact": "Projectile_Impact",
         "proj_hidden": "Projectile_Hidden", "proj_throw": "Projectile_Throw"}

NAMES = {"orb": "FX_Orb", "swirl": "FX_Swirl", "beam": "FX_Beam", "bolt": "FX_Bolt", "sparks": "FX_Sparks",
         "shield": "FX_Shield", "cracks": "FX_Cracks", "dust": "FX_Dust", "smoke": "FX_Smoke",
         "proj_aura": "FX_ProjectileAura", "trail": "FX_Trail", "burst": "FX_Burst", "proj_rig": "Projectile_Rig",
         "light_orb": "Light_Tip", "light_cracks": "Light_Cracks", "light_beam": "Light_Beam", "bloom": "Glow"}

# role: [material name, colour, emission strength, options]
MATERIALS = {
    "core": ["FX_Core", (0.8, 1.0, 0.86), 22.0, {}],
    "halo": ["FX_Halo", (0.12, 1.0, 0.38), 10.0, {"alpha": 0.75, "edge": 0.35}],
    "mist": ["FX_Mist", (0.05, 0.9, 0.3), 4.0, {"alpha": 0.22, "edge": 0.25}],
    "bolt": ["FX_Lightning", (0.35, 1.0, 0.55), 9.0, {}],
    "spark": ["FX_Spark", (0.4, 1.0, 0.58), 12.0, {"fade": False}],
    "swirl_smoke": ["FX_SwirlSmoke", (0.01, 0.06, 0.03), 0.4, {"alpha": 0.55, "edge": 0.3, "fade": False}],
    "shield": ["FX_ShieldGlow", (0.15, 1.0, 0.45), 2.5, {"alpha": 0.25, "edge": 0.75}],
    "shield_net": ["FX_ShieldNet", (0.25, 1.0, 0.5), 3.5, {"alpha": 0.45}],
    "smoke": ["FX_DarkSmoke", (0.008, 0.014, 0.01), 0.05, {"alpha": 0.85, "edge": 0.55, "fade": False}],
    "ash": ["FX_Ash", (0.2, 0.19, 0.17), 0.35, {"alpha": 0.8, "edge": 0.6, "fade": False}],
    "ghost": ["FX_Ghost", (0.2, 1.0, 0.5), 5.0, {"alpha": 0.85, "edge": 0.25, "fade": False}],
}
GLOWING = ("core", "halo", "mist", "bolt", "spark", "shield", "shield_net", "ghost")   # recolor() changes these

# pose layers {bone: [(world axis, degrees), ...]}, mixed with weights by pose()
POSES = {
    "shield": {"upper_arm.R": [("X", -26), ("Z", -6)], "forearm.R": [("X", -14)], "hand.R": [("X", -30)],
               "chest": [("X", -3), ("Z", 5)], "spine": [("X", -1)], "head": [("X", 2)],
               "upper_arm.L": [("X", -8), ("Z", 12)], "hand.L": [("X", -10)],
               "cape.1": [("X", 4)], "cape.2": [("X", 6)], "sleeve.R": [("X", 10)]},
    "hit": {"chest": [("X", -9)], "spine": [("X", -4)], "neck": [("X", -3)], "head": [("X", -12), ("Z", 6)],
            "upper_arm.R": [("X", 8), ("Z", 5)], "upper_arm.L": [("X", 6), ("Z", -6)],
            "cape.1": [("X", -8)], "cape.2": [("X", -10)], "sleeve.R": [("X", -6)], "sleeve.L": [("X", -6)]},
    "raise": {"upper_arm.R": [("X", -30)], "forearm.R": [("X", -6)], "hand.R": [("X", -25)], "head": [("X", -4)]},
    "ground": {"upper_arm.R": [("X", -12), ("Z", -4)], "forearm.R": [("X", 4)], "hand.R": [("X", 38)],
               "chest": [("X", 5)], "spine": [("X", 2)], "head": [("X", 8)], "upper_arm.L": [("Z", 8)]},
    "collapse": {"chest": [("X", 18)], "spine": [("X", 10)], "neck": [("X", 8)], "head": [("X", 22)],
                 "upper_arm.R": [("X", 10), ("Z", 4)], "forearm.R": [("X", 6)], "hand.R": [("X", 25)],
                 "upper_arm.L": [("X", 6), ("Z", -4)], "cape.1": [("X", -4)], "cape.2": [("X", -6)]},
    "windup": {"spine": [("X", 2), ("Z", 5)], "chest": [("X", 3), ("Z", 6)], "head": [("X", 6), ("Z", 4)],
               "upper_arm.R": [("X", 6), ("Z", 9)], "forearm.R": [("X", 10)], "hand.R": [("X", -22)],
               "sleeve.R": [("X", -4)]},
    "throw": {"upper_arm.R": [("X", -24), ("Z", -4)], "forearm.R": [("X", -4)], "hand.R": [("X", 6)],
              "chest": [("X", 5), ("Z", 6)], "spine": [("X", 3)], "neck": [("X", -2)], "head": [("X", -3), ("Z", -4)],
              "upper_arm.L": [("X", 8), ("Z", 10)], "sleeve.R": [("X", 8)], "cape.1": [("X", 6)], "cape.2": [("X", 9)]},
}

# death: when each crack set lights up {frame: scale}
CRACK_STAGES = [{26: H, 32: 0.5, 42: 1.0}, {38: H, 46: 0.6, 56: 1.0}, {48: H, 54: 0.6, 62: 1.0}]


class Spec:
    """Everything character-specific: positions measured on the model, names and colours."""

    def __init__(self, tip, tip_dir, prop_bone="wand", aim=(0, -1, 0), beam_len=2.2, n_bolts=4, n_sparks=10,
                 shield_center=(0, -0.1, 0.45), shield_radius=0.5, cracks=(), dust_anchors=(),
                 smoke_center=(0, 0, 0), smoke_radius=0.2, n_smoke=8, ember_center=None,
                 vanish_burst=None, throw_frame=16, ray_from=-0.6):
        self.tip, self.tip_dir = Vector(tip), Vector(tip_dir).normalized()
        self.prop_bone = prop_bone
        self.aim = Vector(aim).normalized()
        self.beam_len, self.n_bolts, self.n_sparks = beam_len, n_bolts, n_sparks
        self.shield_center, self.shield_radius = Vector(shield_center), shield_radius
        # cracks: dicts with origin, parent bone, targets (mesh names it sticks to) and optional
        # n (branches), length (min, max), angles (radians), z (min, max), thickness, bone_len
        self.cracks = [dict(c) for c in cracks]
        self.dust_anchors = list(dust_anchors)         # (bone, 0..1 along it, offset): ash puff spots
        self.smoke_center, self.smoke_radius, self.n_smoke = Vector(smoke_center), smoke_radius, n_smoke
        self.ember_center = ember_center               # default: root bone head
        self.vanish_burst = vanish_burst               # default: the tip while it points at the floor
        self.throw_frame = throw_frame
        self.ray_from = ray_from                       # y where crack rays start (in front of the body)
        self.light_color = (0.25, 1.0, 0.45)           # Blender-only lights that follow the effects
        self.clips = dict(CLIPS)
        self.names = dict(NAMES)
        self.materials = {k: [v[0], v[1], v[2], dict(v[3])] for k, v in MATERIALS.items()}
        self.poses = {k: {b: list(r) for b, r in p.items()} for k, p in POSES.items()}
        self.crack_stages = [dict(s) for s in CRACK_STAGES]
        self.bolts = [f"fx.bolt.{k + 1}" for k in range(n_bolts)]
        self.sparks = [f"fx.spark.{k + 1:02d}" for k in range(n_sparks)]
        self.crack_bones = [f"fx.cracks{'' if i == 0 else f'.{i + 1}'}" for i in range(len(self.cracks))]
        self.dust_pos, self.smoke_pos = [], []

    def recolor(self, hue, core=None):
        """Same effects in another colour: hue = glow colour, core = the bright centre (default: whitened hue)."""
        hue = Vector(hue)
        core = Vector(core) if core else hue.lerp(Vector((1, 1, 1)), 0.75)
        for k in GLOWING:
            self.materials[k][1] = tuple(core if k == "core" else hue.lerp(Vector((1, 1, 1)), 0.15 if k != "mist" else 0.0))
        self.light_color = tuple(hue.lerp(Vector((1, 1, 1)), 0.2))
        return self

    def scale_poses(self, k):
        """Bigger or subtler gestures for the pose-layer clips (shield, hit, vanish, die, throw...)."""
        for p in self.poses.values():
            for b in p:
                p[b] = [(ax, deg * k) for ax, deg in p[b]]
        return self


# ------------------------------------------------------------------ bones and meshes
def add_fx_bones(bones, s):
    """Add every effect bone to the BONES dict (call before rk.build_armature)."""
    fx = lambda *a: vfx.fx_bone(bones, *a)
    fx("fx.orb", s.tip, s.tip_dir, 0.03, s.prop_bone)               # light at the tip
    fx("fx.swirl", s.tip, s.tip_dir, 0.05, s.prop_bone)             # charging vortex
    fx("fx.beam", s.tip, (0, -1, 0), 0.1, s.prop_bone)              # beam (aimed per frame)
    for b in s.bolts:                                               # lightning around the beam
        fx(b, s.tip, (0, -1, 0), 0.08, "fx.beam")
    for b in s.sparks:                                              # free spark clouds
        fx(b, s.tip, (0, 0, 1), 0.03, None)
    fx("fx.shield", s.shield_center, (0, -1, 0), 0.1, "root")
    for b, c in zip(s.crack_bones, s.cracks):
        fx(b, c["origin"], (0, -1, 0), c.get("bone_len", 0.04), c["parent"])
    s.dust_pos = [Vector(bones[b][0]).lerp(Vector(bones[b][1]), t) + Vector(o) for b, t, o in s.dust_anchors]
    for k, p in enumerate(s.dust_pos):
        fx(f"fx.dust.{k + 1}", p, (0, 0, 1), 0.04, None)
    n, r, c = s.n_smoke, s.smoke_radius, s.smoke_center
    s.smoke_pos = [c + Vector((r * math.cos(TAU * k / n + 0.3), r * math.sin(TAU * k / n + 0.3), 0.07)) for k in range(n)]
    for k, p in enumerate(s.smoke_pos):
        fx(f"fx.smoke.{k + 1}", p, (0, 0, 1), 0.05, None)
    if s.ember_center is None:
        s.ember_center = Vector(bones["root"][0])
    return bones


def setup_fx_bones(arm):
    """Bones that spin about their own axis use Euler XYZ."""
    for pb in arm.pose.bones:
        if pb.name in ("fx.swirl", "fx.shield") or pb.name.startswith("fx.bolt"):
            pb.rotation_mode = "XYZ"


def materials(s):
    M = {}
    for k, (name, color, strength, o) in s.materials.items():
        M[k] = bpy.data.materials.get(name) or vfx.emissive_material(
            name, color, strength, alpha=o.get("alpha", 1.0), edge_fade=o.get("edge", 0.0), length_fade=o.get("fade", True))
    return M


def build_effects(s, body_meshes):
    """Every effect mesh in its rest position. Returns (objects, {mesh name: [its bone]})."""
    from mathutils.bvhtree import BVHTree
    M = materials(s)
    N = s.names
    rng = random.Random(7)
    T = s.tip
    fwd = Vector((0, -1, 0))                       # beam rest direction
    objs, weights = [], {}

    def add(ob, bone):
        objs.append(ob)
        weights[ob.name] = [bone]

    # orb at the tip
    m = vfx.MeshBuilder()
    c = T + s.tip_dir * 0.004
    m.sphere(c, 0.010, M["core"])
    m.sphere(c, 0.030, M["halo"])
    m.sphere(c, 0.050, M["mist"])
    add(m.build(N["orb"], [M["core"], M["halo"], M["mist"]]), "fx.orb")

    # vortex: energy and dark smoke arms spiralling into the tip
    m = vfx.MeshBuilder()
    ax = s.tip_dir
    u = ax.orthogonal().normalized()
    w = ax.cross(u)
    for k, (mat, n, rmax, th) in enumerate([("halo", 5, 0.22, 0.0045), ("swirl_smoke", 3, 0.25, 0.014)]):
        for j in range(n):
            path, rad = [], []
            for i in range(61):
                t = i / 60
                r = (0.012 + rmax * (1 - t) ** 1.3) * (1 + 0.18 * math.sin(7 * t + j * 1.7 + k))
                a = j * TAU / n + 1.6 * TAU * t + k * 0.5
                path.append(T + (u * math.cos(a) + w * math.sin(a)) * r - ax * (0.16 * (1 - t) ** 1.5 - 0.02 * j / n))
                rad.append(th * math.sin(math.pi * min(1.0, t * 1.02 + 0.01)) + 0.0008)
            m.tube(path, rad, 6, M[mat], v0=0.0, v1=0.5)
    for i in range(60):                            # bright motes inside the vortex
        t = rng.random()
        r = 0.02 + 0.2 * (1 - t) ** 1.3
        a = rng.random() * TAU
        p = T + (u * math.cos(a) + w * math.sin(a)) * r - ax * 0.16 * (1 - t) ** 1.5
        tang = (u * -math.sin(a) + w * math.cos(a))
        m.spark(p, rng.uniform(0.002, 0.004), tang, M["spark"])
    add(m.build(N["swirl"], [M["halo"], M["swirl_smoke"], M["spark"]]), "fx.swirl")

    # beam: core + halo + mist along its bone
    m = vfx.MeshBuilder()
    n = 49
    path = [T + fwd * s.beam_len * (i / (n - 1)) for i in range(n)]
    taper = [min(1.0, 0.35 + 12 * i / (n - 1)) for i in range(n)]
    m.tube(path, [0.0045 * tp for tp in taper], 8, M["core"])
    m.tube(path, [0.020 * tp * (1 - 0.3 * i / n) for i, tp in enumerate(taper)], 12, M["halo"])
    m.tube(path, [0.055 * tp for tp in taper], 12, M["mist"])
    add(m.build(N["beam"], [M["core"], M["halo"], M["mist"]]), "fx.beam")

    # lightning: jagged variants with branches, kept close to the beam
    for k, b in enumerate(s.bolts):
        m = vfx.MeshBuilder()
        L = s.beam_len * rng.uniform(0.75, 0.95)
        main = vfx.lightning_path(rng, T + fwd * 0.02, T + fwd * L, 6, 0.16, fwd)
        for i, p in enumerate(main):
            along = (p - T).dot(fwd)
            lat = p - T - fwd * along
            lim = 0.012 + 0.11 * along / s.beam_len
            if lat.length > lim:
                lat *= lim / lat.length
            main[i] = T + fwd * along + lat * min(1.0, i / 6)
        m.tube(main, [0.0022] * len(main), 4, M["bolt"])
        for _ in range(rng.randint(3, 5)):
            i0 = rng.randint(8, len(main) - 12)
            p0 = main[i0]
            dirb = (fwd + Vector((rng.gauss(0, 0.5), 0, rng.gauss(0, 0.5)))).normalized()
            branch = vfx.lightning_path(rng, p0, p0 + dirb * rng.uniform(0.06, 0.16), 4, 0.22, dirb)
            v = (p0 - T).dot(fwd) / s.beam_len
            m.tube(branch, [0.0013] * len(branch), 4, M["bolt"], v0=v, v1=min(1.0, v + 0.1))
        add(m.build(f"{N['bolt']}.{k + 1}", [M["bolt"]]), b)

    # spark clouds: each moves and fades with its own bone
    for k, b in enumerate(s.sparks):
        m = vfx.MeshBuilder()
        for _ in range(26):
            off = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))) * 0.022
            d = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1)))
            m.spark(T + off, rng.uniform(0.0018, 0.0045), d, M["spark"])
        add(m.build(f"{N['sparks']}.{k + 1:02d}", [M["spark"]]), b)

    rng = random.Random(23)
    # shield: forward spherical cap + energy net
    C, R = s.shield_center, s.shield_radius

    def point(th, ph, r):
        d = Vector((math.cos(ph) * math.sin(th), -math.cos(th), math.sin(ph) * math.sin(th)))
        return C + d * r
    TH = math.radians(100)
    m = vfx.MeshBuilder()
    nth, nph = 18, 40
    base = len(m.v)
    for i in range(nth + 1):
        th = TH * i / nth
        for j in range(nph):
            m.v.append(point(th, TAU * j / nph, R))
            m.uv.append((j / nph, 0.55 * i / nth + 0.45 * (i / nth) ** 3))   # V: the rim fades out
    for i in range(nth):
        for j in range(nph):
            a0, a1 = base + i * nph + j, base + i * nph + (j + 1) % nph
            m.f.append((a0, a1, a1 + nph, a0 + nph))
            m.m.append(M["shield"])
    for th_deg in (18, 38, 58, 78):                     # net rings
        th = math.radians(th_deg)
        path = [point(th, TAU * j / 72, R * 1.003) for j in range(73)]
        m.tube(path, [0.0012] * len(path), 4, M["shield_net"], v0=th / TH * 0.8, v1=th / TH * 0.8)
    for j in range(12):                                 # wavy meridians
        ph = TAU * j / 12
        path = [point(math.radians(18) + (TH - math.radians(18)) * i / 40, ph + 0.04 * math.sin(i * 0.6), R * 1.003)
                for i in range(41)]
        m.tube(path, [0.0010] * len(path), 4, M["shield_net"], v0=0.0, v1=0.95)
    add(m.build(N["shield"], [M["shield"], M["shield_net"]]), "fx.shield")

    # cracks: lightning paths projected onto the body seen from the front
    dg = bpy.context.evaluated_depsgraph_get()
    by_name = {o.name: o for o in body_meshes}
    trees = {}

    def surface(p, targets):
        best = None
        for n in targets:
            if n not in trees:
                trees[n] = BVHTree.FromObject(by_name[n], dg)
            hit = trees[n].ray_cast(Vector((p.x, s.ray_from, p.z)), Vector((0, 1, 0)))
            if hit[0] is not None and (best is None or hit[0].y < best.y):
                best = hit[0]
        return None if best is None else Vector((p.x, best.y - 0.004, p.z))

    for i, (b, c) in enumerate(zip(s.crack_bones, s.cracks)):
        m = vfx.MeshBuilder()
        origin, n, th = Vector(c["origin"]), c.get("n", 7), c.get("thickness", 1.0)
        angles, zr, length = c.get("angles", (0, TAU)), c.get("z", (-9, 9)), c.get("length", (0.12, 0.24))
        for k in range(n):
            a = angles[0] + (angles[1] - angles[0]) * (k + 0.5) / n + rng.uniform(-0.25, 0.25)
            d = Vector((math.cos(a), 0, math.sin(a) * 1.3))
            end = origin + d * rng.uniform(*length)
            end.z = min(max(end.z, zr[0]), zr[1])
            pts = vfx.lightning_path(rng, origin, end, 4, 0.25, d)
            pts = [q for q in (surface(p, c["targets"]) for p in pts) if q is not None]
            if len(pts) > 3:
                m.tube(pts, [0.0024 * th * (1 - 0.6 * j / len(pts)) for j in range(len(pts))], 4, M["bolt"])
                m.tube(pts, [0.007 * th * (1 - 0.6 * j / len(pts)) for j in range(len(pts))], 6, M["halo"])
        add(m.build(N["cracks"] + ("" if i == 0 else f".{i + 1}"), [M["bolt"], M["halo"]]), b)

    # ash puffs: low-poly grey clusters with a hint of glow inside
    for k, c in enumerate(s.dust_pos):
        m = vfx.MeshBuilder()
        for _ in range(7):
            off = Vector((rng.gauss(0, 1), rng.gauss(0, 0.6), rng.gauss(0, 1))) * 0.035
            m.sphere(c + off, rng.uniform(0.03, 0.06), M["ash"], seg=8, rings=6)
        m.sphere(c, 0.018, M["mist"], seg=8, rings=6)
        add(m.build(f"{N['dust']}.{k + 1}", [M["ash"], M["mist"]]), f"fx.dust.{k + 1}")

    # smoke puffs in a ring round the feet
    for k, c in enumerate(s.smoke_pos):
        m = vfx.MeshBuilder()
        for _ in range(9):                  # few faces: smoke is soft, it doesn't show
            off = Vector((rng.gauss(0, 1), rng.gauss(0, 1), abs(rng.gauss(0, 0.8)))) * 0.05
            m.sphere(c + off, rng.uniform(0.045, 0.085), M["smoke"], seg=8, rings=6)
        m.sphere(c + Vector((rng.gauss(0, 0.02), rng.gauss(0, 0.02), 0.03)), 0.022, M["mist"], seg=8, rings=6)
        add(m.build(f"{N['smoke']}.{k + 1}", [M["smoke"], M["mist"]]), f"fx.smoke.{k + 1}")
    return objs, weights


# ------------------------------------------------------------------ clip helpers
class Caster:
    """Clip-time context. bones: the bones this character's clips key (body + fx, not a companion's).
    grip(frame, extra=0, relax=0): optional hook that keys the hand holding the prop
    (e.g. curl fingers to grip*(1-relax)+extra); it is called wherever the hand tightens or opens."""

    def __init__(self, arm, spec, bones, grip=None):
        self.arm, self.s, self.bones = arm, spec, list(bones)
        self.grip = grip or (lambda f, extra=0.0, relax=0.0: None)


def _has(c, b):
    return b in c.arm.pose.bones


def key(c, b, f, *rots):
    if _has(c, b):
        rk.key(c.arm, b, f, *rots)


def track(c, b, keys, axes=("X", "Z")):
    if _has(c, b):
        rk.track(c.arm, b, keys, axes=axes)


def sk(arm, b, f, s):
    vfx.key_scale(arm, b, f, s)


def pose(c, f, *layers):
    """Sum (pose, weight) layers and key every bone any layer touches."""
    tot = {}
    for P, w in layers:
        for b, rots in P.items():
            d = tot.setdefault(b, {})
            for ax, deg in rots:
                d[ax] = d.get(ax, 0.0) + deg * w
    for b, d in tot.items():
        key(c, b, f, *d.items())


def new_clip(c, role, last):
    act = rk.new_clip(c.arm, c.s.clips[role], c.bones, last)
    for f in (1, last):
        c.grip(f)
    return act


def tip_at(c, f):
    bpy.context.scene.frame_set(f)
    return c.arm.matrix_world @ c.arm.pose.bones[c.s.prop_bone].tail


def smoke(c, f0, dur, rise=0.35, grow=1.6, spread=0.12):
    """Puffs are born in a ring, grow, rise, spread and dissolve (shrink) at the end."""
    arm, s = c.arm, c.s
    for k in range(s.n_smoke):
        b = f"fx.smoke.{k + 1}"
        s0 = f0 + k % 3
        out = (s.smoke_pos[k] - s.smoke_center)
        out = Vector((out.x, out.y, 0)).normalized()
        sk(arm, b, s0 - 1, H)
        rk.key_loc(arm, b, s0 - 1, (0, 0, 0))
        for i in range(0, dur + 1, 2):
            t = i / dur
            g = grow * (0.35 + 0.65 * smooth(t * 2.2)) * (1 - smooth((t - 0.6) / 0.4))
            sk(arm, b, s0 + i, max(g, H))
            rk.key_loc(arm, b, s0 + i, out * spread * t + Vector((0, 0, rise * t)))
        sk(arm, b, s0 + dur + 1, H)


def spark_burst(c, f0, centre, direction, rng, clip_end, vel=(0.005, 0.013), grav=0.0007, life=(9, 14), s0=1.0):
    """One burst: every spark cloud leaves 'centre' on the same frame."""
    p = Vector(centre)

    def spawn(k, f):
        if f != f0:
            return None
        v = direction(rng) * rng.uniform(*vel)
        return rng.randint(*life), (lambda i, v=v: p + v * i + Vector((0, 0, -grav * i * i))), s0, 0.15

    vfx.particle_bursts(c.arm, c.s.sparks, spawn, f0, f0 + 1, rk.key_loc, rng, clip_end=clip_end, stagger=0)


def ash(c, f0, dur, wind=Vector((0.12, 0.03, 0.0))):
    """Each ash puff is born on the (collapsed) body, head first, swells, rises, drifts and dissolves."""
    arm, s = c.arm, c.s
    for k, p in enumerate(s.dust_pos):
        b, s0 = f"fx.dust.{k + 1}", f0 + 2 * k
        bn = s.dust_anchors[k][0]
        bpy.context.scene.frame_set(s0)
        bone = arm.data.bones[bn]
        where = arm.matrix_world @ (arm.pose.bones[bn].matrix @ (bone.matrix_local.inverted() @ p))
        base = where - p
        sk(arm, b, s0 - 1, H)
        rk.key_loc(arm, b, s0 - 1, base)
        for i in range(0, dur + 1, 2):
            t = i / dur
            g = (0.5 + 1.3 * smooth(t * 2.5)) * (1 - smooth((t - 0.45) / 0.55))
            sk(arm, b, s0 + i, max(g, H))
            rk.key_loc(arm, b, s0 + i, base + wind * t * (1 + 0.3 * k % 3) + Vector((0, 0, 0.3 * t)))
        sk(arm, b, s0 + dur + 1, H)


# ------------------------------------------------------------------ clips
def idle(c, L=96):
    """Idle loop (4 s): breathing, head drift, cape and sleeves sway, the prop rocks."""
    new_clip(c, "idle", L + 1)
    S = lambda f, per, ph=0.0: math.sin(TAU * (f - 1) / per + ph)   # periods divide L -> seamless loop
    for f in range(1, L + 2, 8):
        key(c, "spine", f, ("X", 1.0 * S(f, 48)))
        key(c, "chest", f, ("X", 1.5 * S(f, 48, 0.6)))
        key(c, "neck", f, ("X", 0.6 * S(f, 96, 1.0)), ("Z", 1.2 * S(f, 96)))
        key(c, "head", f, ("X", 2.0 * S(f, 96, 1.3) + 1.0 * S(f, 48, 0.5)), ("Z", 3.0 * S(f, 96)))
        key(c, "cape.1", f, ("X", -2.5 * S(f, 48, 1.4)), ("Y", 1.5 * S(f, 96)))
        key(c, "cape.2", f, ("X", -4.0 * S(f, 48, 2.2)), ("Y", 2.5 * S(f, 96, 0.8)))
        key(c, "sleeve.L", f, ("X", -3.0 * S(f, 48, 1.8)))
        key(c, "sleeve.R", f, ("X", 2.5 * S(f, 48, 2.0)))
        key(c, "upper_arm.R", f, ("X", 1.5 * S(f, 48, 0.9)))
        key(c, "upper_arm.L", f, ("X", 1.0 * S(f, 48, 1.2)))
        key(c, "hand.R", f, ("X", 3.0 * S(f, 96, 0.3)), ("Z", 2.0 * S(f, 96, 1.1)))
        key(c, "hand.L", f, ("X", 1.5 * S(f, 96, 2.0)))
        c.grip(f, 2.0 * S(f, 96, 0.5))


def cast(c, L=60):
    """Cast (2.5 s, once): pulls the prop back and whips it forward."""
    new_clip(c, "cast", L + 1)
    #                      wind-up        tension       release        hold
    track(c, "spine",       {12: (2, 5),   22: (3, 6),   28: (-4, -6),  36: (-3, -5)})
    track(c, "chest",       {12: (3, 6),   22: (4, 7),   28: (-5, -8),  36: (-4, -6)})
    track(c, "neck",        {12: (2, 1.5), 22: (3, 1.5), 28: (-2, -1),  36: (-2, -1)})
    track(c, "head",        {12: (6, 4),   22: (7, 4),   28: (-6, -3),  36: (-5, -2)})
    track(c, "upper_arm.R", {12: (6, 9),   22: (7, 10),  28: (-8, -6),  36: (-7, -5)})
    track(c, "forearm.R",   {12: 10,       22: 12,       28: -5,        36: -4}, axes=("X",))
    track(c, "hand.R",      {12: -22,      22: -26,      27: 14, 30: 10, 40: 6}, axes=("X",))
    track(c, "sleeve.R",    {12: (-4, -2), 22: (-5, -2), 28: (4, 2), 32: (9, 4), 40: (5, 2)}, axes=("X", "Y"))
    track(c, "cape.1",      {12: -2, 28: 3, 34: 6, 45: 2}, axes=("X",))
    track(c, "cape.2",      {14: -3, 30: 4, 37: 9, 48: 3}, axes=("X",))
    track(c, "sleeve.L",    {14: -2, 30: 3, 38: 5, 48: 1}, axes=("X",))
    track(c, "upper_arm.L", {12: 3, 22: 4, 28: -2, 36: -1}, axes=("X",))
    for f, extra in ((12, 4), (22, 6), (28, 0), (40, 0)):
        c.grip(f, extra)


def float_(c, L=48):
    """Floating move (2 s, loop, in place: the engine moves the character)."""
    new_clip(c, "float", L + 1)
    S = lambda f, per, ph=0.0: math.sin(TAU * (f - 1) / per + ph)
    for f in range(1, L + 2, 4):
        rk.key_loc(c.arm, "root", f, (0, 0, 0.05 + 0.015 * S(f, 48)))
        key(c, "root", f, ("X", 6 + 1.0 * S(f, 48, 0.8)), ("Y", 1.0 * S(f, 48, 1.6)))
        key(c, "spine", f, ("X", -1 + 1.0 * S(f, 48, 0.4)))
        key(c, "chest", f, ("X", -1 + 0.8 * S(f, 48, 0.9)))
        key(c, "head", f, ("X", -4 + 1.0 * S(f, 48, 1.2)), ("Z", 1.5 * S(f, 48, 2.0)))
        key(c, "cape.1", f, ("X", 12 + 3 * S(f, 24, 0.5)), ("Y", 2 * S(f, 48)))
        key(c, "cape.2", f, ("X", 10 + 5 * S(f, 24, 1.3)), ("Y", 3 * S(f, 48, 0.7)))
        key(c, "sleeve.R", f, ("X", 14 + 4 * S(f, 24, 1.0)))
        key(c, "sleeve.L", f, ("X", 12 + 4 * S(f, 24, 1.6)))
        key(c, "upper_arm.R", f, ("X", 10), ("Z", 8 + 1.5 * S(f, 48)))
        key(c, "forearm.R", f, ("X", 6))
        key(c, "hand.R", f, ("X", 4 + 2 * S(f, 48, 1.0)))
        key(c, "upper_arm.L", f, ("X", 4 + 1.0 * S(f, 48, 0.6)))
        key(c, "forearm.L", f, ("X", -4))
        c.grip(f, 2 * S(f, 48, 0.4))


def vortex(c, L=96):
    """Vortex (4 s, once): circles the prop charging a vortex, gathers it at the tip and fires a
    beam with lightning and sparks."""
    arm, s = c.arm, c.s
    new_clip(c, "vortex", L + 1)
    rng = random.Random(11)
    high = {1: 0, 10: 1, 42: 1, 47: 1.1, 51: 0, L + 1: 0}
    point_ = {1: 0, 47: 0, 51: 1, 84: 1, 93: 0, L + 1: 0}
    circ = {1: 0, 12: 0, 18: 1, 38: 1, 44: 0, L + 1: 0}
    power = {1: 0, 48: 0, 50: 1, 80: 1, 86: 0, L + 1: 0}
    wind = {1: 0, 16: 0, 26: 0.5, 46: 0.6, 50: 1, 82: 1, 92: 0, L + 1: 0}

    for f in range(1, L + 2):
        if f % 2 and not (47 <= f <= 86):
            continue                                   # every 2 frames except while firing
        al, ap, ci, po, vi = (env(f, k) for k in (high, point_, circ, power, wind))
        th = TAU * (f - 14) / 12                        # one circle every 0.5 s
        shake = po * (math.sin(f * 2.7) + 0.6 * math.sin(f * 5.3 + 1.0))   # beam recoil
        key(c, "upper_arm.R", f, ("X", -34 * al - 24 * ap + 7 * ci * math.cos(th) + 0.6 * shake),
            ("Z", -8 * al - 4 * ap + 7 * ci * math.sin(th)))
        key(c, "forearm.R", f, ("X", -10 * al - 4 * ap + 3 * ci * math.sin(th) + 1.2 * shake))
        key(c, "hand.R", f, ("X", -30 * al + 4 * ap + 6 * ci * math.cos(th + 0.8) + 2.0 * shake))
        key(c, "spine", f, ("X", 3 * ap - 1.5 * al))
        key(c, "chest", f, ("X", -2 * al + 5 * ap + 0.5 * shake), ("Z", 3 * ci * math.sin(th + 0.4) + 6 * ap))
        key(c, "neck", f, ("X", -2 * al - 2 * ap))
        key(c, "head", f, ("X", -6 * al - 3 * ap), ("Z", -5 * al - 4 * ap))
        key(c, "upper_arm.L", f, ("X", 8 * ap), ("Z", 10 * ap))
        key(c, "hand.L", f, ("X", -6 * ap))
        key(c, "cape.1", f, ("X", 10 * vi + 4 * vi * math.sin(f * 0.9)), ("Y", -3 * vi * math.sin(f * 0.55 + 0.6)))
        key(c, "cape.2", f, ("X", 14 * vi + 7 * vi * math.sin(f * 0.9 + 1.2)), ("Y", -5 * vi * math.sin(f * 0.55 + 1.4)))
        key(c, "sleeve.R", f, ("X", 8 * al + 10 * vi + 6 * vi * math.sin(f * 1.3 + 0.3)))
        key(c, "sleeve.L", f, ("X", 10 * vi + 6 * vi * math.sin(f * 1.3 + 1.1)))
        c.grip(f, 4 * al + 4 * ap)

    # effects read the evaluated tip on every frame
    sc = bpy.context.scene
    tips = {}
    for f in range(1, L + 2):
        sc.frame_set(f)
        tips[f] = arm.matrix_world @ arm.pose.bones[s.prop_bone].tail
    pbs = arm.pose.bones

    def skl(b, f, v):
        pbs[b].scale = v if isinstance(v, tuple) else (v, v, v)
        pbs[b].keyframe_insert("scale", frame=f)

    for f in range(1, L + 2):                          # orb: charge, flare on release, flicker
        o = env(f, {1: H, 14: H, 24: 0.7, 42: 1.0, 47: 1.6, 50: 1.3, 80: 1.2, 88: H})
        o *= 1 + 0.18 * env(f, power) * math.sin(f * 3.1)
        skl("fx.orb", f, max(o, H))

    ang = 0.0                                          # vortex: grows, spins faster, closes on the tip
    for f in range(1, L + 2):
        v = env(f, {1: H, 14: H, 26: 1.0, 40: 1.12, 46: 0.45, 49: H})
        ang += math.radians(18 + 30 * env(f, {1: 0, 30: 0, 47: 1}))
        skl("fx.swirl", f, max(v, H))
        pbs["fx.swirl"].rotation_euler = (0.0, -ang, 0.0)
        pbs["fx.swirl"].keyframe_insert("rotation_euler", frame=f)

    vfx.aim_bone(arm, "fx.beam", s.aim, range(44, 91))  # beam: aimed forward, shoots out, vibrates
    for f in range(44, 91):
        length = env(f, {48: H, 49: 0.12, 52: 1.0})
        thick = env(f, {48: H, 50: 1.5, 53: 1.0, 80: 1.0, 86: H})
        g = thick * (1 + 0.22 * rng.uniform(-1, 1)) if 50 <= f <= 82 else thick
        skl("fx.beam", f, (max(g, H), max(length, H), max(g, H)))

    for b in s.bolts:                                  # lightning flickers at random angles
        skl(b, 49, H)
    vfx.flicker(arm, s.bolts, range(50, 84, 2), rng, p_on=0.6)
    for b in s.bolts:
        skl(b, 84, H)

    def spawn(k, f):                                   # sparks: spiral in while charging, fly off the beam
        if 16 <= f <= 40:
            life = rng.randint(8, 11)
            a0, r0 = rng.uniform(0, TAU), rng.uniform(0.14, 0.22)
            pos = lambda i: tips[min(f + i, L + 1)] + Vector(
                (math.cos(a0 + i * 0.35), 0.4 * math.sin(a0 * 2), math.sin(a0 + i * 0.35))) * r0 * (1 - i / life)
            return life, pos, 0.6, 0.2
        if 50 <= f < 84:
            life = rng.randint(12, 18)
            t = rng.uniform(0.04, 0.75)
            v = Vector((rng.gauss(0, 1), rng.gauss(0, 0.3), rng.gauss(0, 1))).normalized() * rng.uniform(0.004, 0.011)
            p0 = tips[f] + s.aim * s.beam_len * t
            return life, (lambda i: p0 + v * i + Vector((0, 0, -0.0007 * i * i))), rng.uniform(0.8, 1.3), 0.15
        return None

    vfx.particle_bursts(arm, s.sparks, spawn, 16, 84, rk.key_loc, rng, gap=(2, 5), clip_end=L + 1)
    for fc in rk.fcurves_of(arm.animation_data.action):
        if 'pose.bones["fx.' not in fc.data_path:
            continue
        mode = "CONSTANT" if "fx.bolt" in fc.data_path else "LINEAR"
        for kp in fc.keyframe_points:
            kp.interpolation = mode


def command(c, L=48):
    """Command (2 s, once): raises the prop and points forward so a companion attacks (hit on ~24)."""
    new_clip(c, "command", L + 1)
    track(c, "upper_arm.R", {8: (-12, 2), 14: (-14, 3), 19: (-4, -10), 30: (-5, -9)})
    track(c, "forearm.R",   {8: -6, 14: -8, 19: -6, 30: -5}, axes=("X",))
    track(c, "hand.R",      {8: -30, 14: -34, 18: 22, 22: 16, 30: 14}, axes=("X",))
    track(c, "chest",       {8: (-2, 3), 14: (-3, 4), 19: (3, -6), 30: (2, -5)})
    track(c, "spine",       {8: (-1, 1), 14: (-1, 2), 19: (3, -3), 30: (2, -2)})
    track(c, "head",        {8: (-5, 2), 14: (-6, 2), 19: (8, -4), 30: (7, -3)})
    track(c, "neck",        {14: (-2, 1), 19: (3, -2), 30: (3, -1)})
    track(c, "sleeve.R",    {14: (-5, -2), 20: (6, 3), 24: (9, 4), 34: (3, 1)}, axes=("X", "Y"))
    track(c, "cape.1",      {14: -2, 22: 4, 30: 2}, axes=("X",))
    track(c, "cape.2",      {16: -3, 25: 6, 34: 2}, axes=("X",))
    track(c, "upper_arm.L", {14: 2, 19: -3, 30: -2}, axes=("X",))
    for f, extra in ((14, 6), (19, 2), (30, 0)):
        c.grip(f, extra)


def shield(c):
    """Three clips: shield_up (1 s) -> shield_hold (2 s loop) -> shield_hit (0.75 s)."""
    arm, s, P = c.arm, c.s, c.s.poses
    rng = random.Random(31)
    L = 24                                             # up: raise the prop, the dome unfolds with a bounce
    new_clip(c, "shield_up", L + 1)
    for f in range(1, L + 2):
        w = env(f, {1: 0, 9: 1.12, 13: 0.97, 17: 1.0})
        pose(c, f, (P["shield"], w))
        c.grip(f, 6 * w)
        sk(arm, "fx.shield", f, max(env(f, {6: H, 10: 1.15, 13: 0.95, 16: 1.0}), H))
        sk(arm, "fx.orb", f, max(env(f, {5: H, 9: 1.1, 14: 0.6}), H))
        arm.pose.bones["fx.shield"].rotation_euler = (0, -math.pi / 2 * (1 - smooth((f - 6) / 19)), 0)
        arm.pose.bones["fx.shield"].keyframe_insert("rotation_euler", frame=f)
    L = 48                                             # hold: breathes, the dome spins and hums (exact loop)
    new_clip(c, "shield_hold", L + 1)
    for f in range(1, L + 2):
        pose(c, f, (P["shield"], 1.0), ({"chest": [("X", 0.8 * rk.wave(f, 48))], "head": [("Z", 1.5 * rk.wave(f, 48, 1))],
                                         "cape.2": [("X", 2 * rk.wave(f, 24, 0.5))]}, 1.0))
        c.grip(f, 6)
        sk(arm, "fx.shield", f, (1 + 0.02 * rk.wave(f, 24), 1 + 0.015 * rk.wave(f, 16), 1 + 0.02 * rk.wave(f, 24, 1.5)))
        sk(arm, "fx.orb", f, 0.6 + 0.06 * rk.wave(f, 12))
        arm.pose.bones["fx.shield"].rotation_euler = (0, -TAU * (f - 1) / L, 0)
        arm.pose.bones["fx.shield"].keyframe_insert("rotation_euler", frame=f)
    L = 18                                             # hit: recoil, the dome dents, sparks fly
    new_clip(c, "shield_hit", L + 1)
    for f in range(1, L + 2):
        r = env(f, {1: 0, 3: 1, 10: 0.3, 19: 0})
        pose(c, f, (P["shield"], 1.0), (P["hit"], 0.6 * r), ({"upper_arm.R": [("X", 6)]}, r))
        c.grip(f, 6 + 4 * r)
        v = env(f, {1: 1, 3: 1.12, 6: 0.93, 10: 1.04, 14: 1, 19: 1})
        sk(arm, "fx.shield", f, (v * (1 + 0.04 * r * math.sin(f * 2.1)), v, v))
        sk(arm, "fx.orb", f, 0.6 + 0.8 * r)
        arm.pose.bones["fx.shield"].rotation_euler = (0, 0.15 * r * math.sin(f * 1.7), 0)
        arm.pose.bones["fx.shield"].keyframe_insert("rotation_euler", frame=f)
    front = s.shield_center + Vector((0.05, -s.shield_radius, 0.08))
    spark_burst(c, 3, front, lambda g: Vector((g.gauss(0, 0.7), -1, g.gauss(0, 0.7) + 0.3)).normalized(), rng, L + 1)
    rk.set_interpolation(arm.animation_data.action, "LINEAR", 'fx.')


def vanish(c):
    """Vanish (1.5 s): points the prop at the floor, smoke bursts and the body shrinks inside it.
    Ends invisible (scale ~0): in the game, move the character and play appear."""
    arm, s, P = c.arm, c.s, c.s.poses
    rng = random.Random(41)
    L = 36
    new_clip(c, "vanish", L + 1)
    for f in range(1, L + 2):
        a = env(f, {1: 0, 7: 1, 10: 0})
        g = env(f, {1: 0, 7: 0, 11: 1})
        pose(c, f, (P["raise"], a), (P["ground"], g), ({"cape.1": [("X", 8)], "cape.2": [("X", 12)]}, env(f, {10: 0, 16: 1})))
        c.grip(f, 5 * g)
        sk(arm, "root", f, max(env(f, {1: 1, 14: 1, 17: 1.04, 24: H}), H))
        sk(arm, "fx.orb", f, max(env(f, {6: H, 9: 1.2, 13: H}), H))
    smoke(c, 11, 24, rise=0.4, grow=2.6)
    at = Vector(s.vanish_burst) if s.vanish_burst is not None else tip_at(c, 11) * Vector((1, 1, 0)) + Vector((0, 0, 0.03))
    spark_burst(c, 11, at, lambda g: Vector((g.gauss(0, 1), g.gauss(0, 1), 0.8 + g.random())).normalized(),
                rng, L + 1, vel=(0.006, 0.014), grav=0.0009)
    rk.set_interpolation(arm.animation_data.action, "LINEAR", 'fx.')


def appear(c):
    """Appear (1.5 s): smoke bursts and the character rises out of it with a flourish."""
    arm, s, P = c.arm, c.s, c.s.poses
    rng = random.Random(43)
    L = 36
    new_clip(c, "appear", L + 1)
    for f in range(1, L + 2):
        k = env(f, {1: 1, 12: 1, 26: 0})
        a = env(f, {14: 0, 22: 1, 32: 0})
        pose(c, f, (P["collapse"], 0.5 * k), (P["raise"], a), ({"cape.1": [("X", 10)], "cape.2": [("X", 14)]}, env(f, {1: 1, 20: 1, 34: 0})))
        c.grip(f)
        sk(arm, "root", f, max(env(f, {1: H, 6: H, 16: 1.05, 21: 1.0}), H))
        sk(arm, "fx.orb", f, max(env(f, {18: H, 22: 1.0, 28: H}), H))
    sk(arm, "root", L + 1, 1.0)
    smoke(c, 2, 26, rise=0.45, grow=2.7)
    spark_burst(c, 6, s.smoke_center + Vector((0, 0, 0.3)), lambda g: Vector((g.gauss(0, 1), g.gauss(0, 1), g.gauss(0, 0.6) + 0.3)).normalized(),
                rng, L + 1, vel=(0.006, 0.012), grav=0.0006)
    rk.set_interpolation(arm.animation_data.action, "LINEAR", 'fx.')


def hit(c):
    """Hit reaction (0.6 s): jolt back and settle to rest."""
    L = 14
    new_clip(c, "hit", L + 1)
    for f in range(1, L + 2):
        r = env(f, {1: 0, 3: 1, 7: 0.55, 15: 0})
        pose(c, f, (c.s.poses["hit"], r))
        rk.key_loc(c.arm, "root", f, (0, 0.025 * r, 0))
        c.grip(f, 6 * r)


def die(c):
    """Die (5 s): hit, collapse, cracks of light spread over the body (in crack order), a flash,
    then the body crumbles into ash, embers and smoke. Ends invisible."""
    arm, s, P = c.arm, c.s, c.s.poses
    rng = random.Random(53)
    L = 120
    new_clip(c, "die", L + 1)
    scale = {1: 1, 72: 1, 76: 1.03, 98: H}
    cracks = dict(zip(s.crack_bones, s.crack_stages))
    for f in range(1, L + 2):
        g = env(f, {1: 0, 3: 1.3, 10: 0.4, 18: 0})
        k = env(f, {6: 0, 24: 1})
        shake = env(f, {26: 0, 34: 0.6, 70: 1.5, 92: 0}) * (math.sin(f * 3.1) + 0.5 * math.sin(f * 7.3))
        pose(c, f, (P["hit"], g), (P["collapse"], k), ({"chest": [("X", 1.0), ("Z", 1.2)], "head": [("Z", 2.0)]}, shake))
        rk.key_loc(arm, "root", f, (0, 0.03 * g, -0.08 * k))
        c.grip(f, relax=0.4 * k)
        sk(arm, "root", f, max(env(f, scale), H))
        glow_ = (1 + 0.08 * math.sin(f * 2.3)) * (1 + 0.25 * env(f, {62: 0, 70: 1, 76: 0}))   # flash before crumbling
        for b, e in cracks.items():
            f0 = min(e)
            sk(arm, b, f, max(env(f, e) * glow_, H) if f > f0 else H)
    for b in cracks:
        sk(arm, b, L + 1, H)
    ash(c, 72, 36)
    smoke(c, 80, 30, rise=0.3, grow=1.8, spread=0.15)
    s_at = lambda f: max(env(f, scale), 0.05)
    centre = Vector(s.ember_center)

    def spawn(k, f):                                   # embers rising from the body as it crumbles
        if not 50 <= f <= 104:
            return None
        v_ = s_at(f)
        p = centre + Vector((rng.gauss(0.0, 0.07), rng.gauss(0.0, 0.05), rng.uniform(0.15, 0.8))) * v_
        v = Vector((rng.gauss(0, 0.002), rng.gauss(0, 0.002), rng.uniform(0.006, 0.012)))
        return rng.randint(10, 16), (lambda i, p=p, v=v: p + v * i), rng.uniform(0.6, 1.0), 0.15

    vfx.particle_bursts(arm, s.sparks, spawn, 50, 106, rk.key_loc, rng, gap=(1, 3), clip_end=L + 1)
    rk.set_interpolation(arm.animation_data.action, "LINEAR", 'fx.')


def throw(c):
    """Throw (1.5 s): winds up and flings the prop forward. The projectile leaves on throw_frame
    (16 = 0.63 s): in Unity an Animation Event on that frame spawns the projectile FBX."""
    arm, s, P = c.arm, c.s, c.s.poses
    rng = random.Random(61)
    L = 36
    new_clip(c, "throw", L + 1)
    for f in range(1, L + 2):
        r = env(f, {1: 0, 10: 1, 13: 1, 16: 0})
        t = env(f, {12: 0, 16: 1, 22: 1, 34: 0})
        pose(c, f, (P["windup"], r), (P["throw"], t))
        c.grip(f, 4 * r)
        sk(arm, "fx.orb", f, max(env(f, {8: H, 13: 0.8, 16: 1.7, 20: 0.3, 24: H}), H))
    tip = tip_at(c, s.throw_frame)
    spark_burst(c, s.throw_frame, tip, lambda g: Vector((g.gauss(0, 0.4), -1, g.gauss(0, 0.4))).normalized(), rng, L + 1,
                vel=(0.008, 0.02), grav=0.0004, life=(8, 12))
    rk.set_interpolation(arm.animation_data.action, "LINEAR", 'fx.')


def all_clips(c, roles=("cast", "float", "vortex", "command", "shield", "vanish", "appear", "hit", "die", "throw", "idle")):
    """Build the whole set (idle last so it ends up as the active clip)."""
    fns = {"idle": idle, "cast": cast, "float": float_, "vortex": vortex, "command": command, "shield": shield,
           "vanish": vanish, "appear": appear, "hit": hit, "die": die, "throw": throw}
    for r in roles:
        fns[r](c)


# ------------------------------------------------------------------ projectile (own rig, own FBX)
def projectile_bones(p0):
    p0 = Vector(p0)
    return {"root": (tuple(p0), tuple(p0 + Vector((0, 0, 0.1))), None, False),
            "proj.head": (tuple(p0), tuple(p0 + Vector((0, -0.12, 0))), "root", False),
            "fx.trail": (tuple(p0 + Vector((0, 0.06, 0))), tuple(p0 + Vector((0, 0.16, 0))), "root", False),
            "fx.burst": (tuple(p0), tuple(p0 + Vector((0, 0, 0.05))), "root", False)}


def build_projectile(s, head, p0):
    """head: a mesh object centred on p0 and facing -Y (the projectile's look: a skull, a snake head,
    a fireball...). Adds a ghost material, aura, trail and impact burst and rigs it all."""
    M = materials(s)
    N = s.names
    p0 = Vector(p0)
    rng = random.Random(5)
    head.data.materials.clear()
    head.data.materials.append(M["ghost"])
    head.visible_shadow = False
    halo, mist, spark = M["halo"], M["mist"], M["spark"]
    m = vfx.MeshBuilder()
    m.sphere(p0 + Vector((0, 0.02, 0)), 0.16, mist)
    aura = m.build(N["proj_aura"], [mist])
    m = vfx.MeshBuilder()                              # trail behind (+Y): tapering tube with sparks
    path = [p0 + Vector((0, 0.06 + 0.75 * i / 30, 0.02 * math.sin(i * 0.5))) for i in range(31)]
    m.tube(path, [0.075 * (1 - i / 31) ** 0.8 + 0.002 for i in range(31)], 12, halo)
    m.tube(path, [0.13 * (1 - i / 31) ** 0.7 + 0.004 for i in range(31)], 12, mist)
    for _ in range(40):
        t = rng.random() ** 0.7
        c = p0 + Vector((rng.gauss(0, 0.05 * (1 - t)), 0.08 + 0.7 * t, rng.gauss(0, 0.05 * (1 - t))))
        m.spark(c, rng.uniform(0.003, 0.007), Vector((0, 1, 0)), spark, v=t)
    trail = m.build(N["trail"], [halo, mist, spark])
    m = vfx.MeshBuilder()
    m.sphere(p0, 0.12, halo)
    m.sphere(p0, 0.22, mist)
    m.spark_cloud(p0, spark, count=40, spread=0.12, size=(0.004, 0.008), rng=rng)
    burst = m.build(N["burst"], [halo, mist, spark])
    bones = projectile_bones(p0)
    rig = rk.build_armature(N["proj_rig"], bones)
    for ob, b in ((head, "proj.head"), (aura, "proj.head"), (trail, "fx.trail"), (burst, "fx.burst")):
        rk.proximity_weights(ob, rig, bones, [b])
    return rig


def projectile_clips(s, rig, p0):
    """proj_fly (1 s loop), proj_impact (0.7 s) and proj_hidden (Blender preview: nothing visible)."""
    rng = random.Random(71)
    bones = list(projectile_bones(p0))
    L = 24
    rk.new_clip(rig, s.clips["proj_fly"], bones, L + 1)
    for f in range(1, L + 2):
        rk.key(rig, "proj.head", f, ("Z", 12 * rk.wave(f, 24)), ("X", 5 * rk.wave(f, 12)))
        sk(rig, "proj.head", f, 1 + 0.06 * rk.wave(f, 12))
        j = 0.0 if f in (1, L + 1) else rng.uniform(-1, 1)
        sk(rig, "fx.trail", f, (1 + 0.15 * j, 1 + 0.1 * rk.wave(f, 12), 1 + 0.15 * j))
        rig.pose.bones["fx.trail"].rotation_quaternion = rk.rot_world(rig, "fx.trail", "Z", -12 * rk.wave(f, 24))
        rig.pose.bones["fx.trail"].keyframe_insert("rotation_quaternion", frame=f)
    rk.set_interpolation(rig.animation_data.action, "LINEAR", "")
    L = 16
    rk.new_clip(rig, s.clips["proj_impact"], bones, L + 1)
    for f in range(1, L + 2):
        sk(rig, "proj.head", f, max(env(f, {1: 1, 4: 1.5, 9: H}), H))
        sk(rig, "fx.trail", f, max(env(f, {1: 1, 5: H}), H))
        sk(rig, "fx.burst", f, max(env(f, {1: H, 3: 1.0, 9: 1.8, 15: H}), H))
    rk.set_interpolation(rig.animation_data.action, "LINEAR", "")
    rk.new_clip(rig, s.clips["proj_hidden"], bones, 2)
    for f in (1, 2):
        sk(rig, "root", f, H)


def projectile_flight(rig, p0, name, L, launch, start, direction, speed, impact):
    """Blender-only preview: hidden until 'launch', flies from 'start' and bursts on 'impact'.
    (In the engine, code spawns the projectile on an Animation Event and moves it.)"""
    p0 = Vector(p0)
    rk.new_clip(rig, name, list(projectile_bones(p0)), L + 1)
    d = Vector(direction).normalized()
    for f in range(1, L + 2):
        t = min(max(f - launch, 0), impact - launch)
        rk.key_loc(rig, "root", f, Vector(start) + d * speed * t - p0)
        vis = env(f, {launch - 1: H, launch: 0.3, launch + 4: 1.0}) if f >= launch else H
        if f > impact + 9:
            vis = H
        sk(rig, "root", f, max(vis, H))
        rk.key(rig, "proj.head", f, ("Z", 12 * rk.wave(f, 24)), ("X", 5 * rk.wave(f, 12)))
        sk(rig, "proj.head", f, max(env(f, {impact: 1, impact + 3: 1.5, impact + 8: H}), H) if f > impact else 1 + 0.06 * rk.wave(f, 12))
        sk(rig, "fx.trail", f, max(env(f, {impact: 1, impact + 4: H}), H) if f > impact else 1 + 0.1 * rk.wave(f, 6))
        sk(rig, "fx.burst", f, max(env(f, {impact: H, impact + 2: 1.0, impact + 7: 1.8, impact + 11: H}), H) if f > impact else H)
    rk.set_interpolation(rig.animation_data.action, "LINEAR", "")


def throw_preview(c, rig, p0):
    """Preview of the projectile leaving the tip during the throw clip (for clip_panel extra_rigs)."""
    s = c.s
    rk.assign_action(c.arm, bpy.data.actions[s.clips["throw"]])
    tip = tip_at(c, s.throw_frame)
    projectile_flight(rig, p0, s.clips["proj_throw"], 36, s.throw_frame, tip + s.aim * 0.12, s.aim, 0.2, s.throw_frame + 8)
    rk.assign_action(rig, bpy.data.actions[s.clips["proj_hidden"]])   # hidden unless a clip shows it
    if s.clips["idle"] in bpy.data.actions:
        rk.assign_action(c.arm, bpy.data.actions[s.clips["idle"]])


# ------------------------------------------------------------------ Blender polish (not exported)
def add_lights(c):
    """Coloured lights on the tip, the cracks and the beam; drivers on fx bone scales set their power."""
    arm, s, N = c.arm, c.s, c.s.names
    col = s.light_color
    vfx.driven_light(arm, N["light_orb"], "fx.orb", expr="10*o + 15*r", vars={"o": "fx.orb", "r": "fx.beam"},
                     radius=0.05, color=col)
    if s.crack_bones:
        names = "abc"[:min(3, len(s.crack_bones))]
        w = (5, 4, 2)
        vfx.driven_light(arm, N["light_cracks"], s.crack_bones[0], offset=(0, 0.02, 0),
                         expr=" + ".join(f"{w[i]}*{v}" for i, v in enumerate(names)),
                         vars={v: s.crack_bones[i] for i, v in enumerate(names)}, radius=0.15, color=col)
    vfx.driven_light(arm, N["light_beam"], "fx.beam", offset=(0, s.beam_len * 0.35, 0), expr="35*r",
                     vars={"r": "fx.beam"}, radius=0.4, color=col)


def glow(s):
    """Compositor bloom + a contrasty view look so emissive effects read."""
    vfx.bloom(threshold=1.6, strength=0.7, size=0.6, name=s.names["bloom"])
    sc = bpy.context.scene
    sc.view_settings.look = next((e.identifier for e in sc.view_settings.bl_rna.properties["look"].enum_items
                                  if "Medium High Contrast" in e.identifier), sc.view_settings.look)


PANEL = [("idle", "Idle", "PAUSE"), ("float", "Float", "FORCE_WIND"), ("cast", "Cast", "LIGHT_SUN"),
         ("vortex", "Vortex + beam", "FORCE_VORTEX"), ("command", "Command companion", "FORCE_MAGNETIC"),
         ("throw", "Throw projectile", "FORCE_FORCE"), ("shield_up", "Shield: up", "MOD_PHYSICS"),
         ("shield_hold", "Shield: hold", "MESH_UVSPHERE"), ("shield_hit", "Shield: hit", "FORCE_CHARGE"),
         ("vanish", "Vanish", "GHOST_DISABLED"), ("appear", "Appear", "GHOST_ENABLED"),
         ("hit", "Hit", "ERROR"), ("die", "Die", "MOD_EXPLODE")]


def panel_clips(s, labels=None):
    """Buttons for clip_panel.install(clips=...): (action name, label, icon); labels: {role: text}."""
    labels = labels or {}
    return [(s.clips[r], labels.get(r, lab), icon) for r, lab, icon in PANEL]
