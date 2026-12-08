# Caster template (`scripts/castkit.py`)

A whole spell-caster in one module: effect bones and meshes, 13 game clips, a projectile with its
own rig, Blender lights and bloom. Use it for any new mage/witch/shaman/necromancer so every
character shares the same clip set (and the same Animator Controller in Unity); write custom
clips only for what is unique to the character.

## What you get

| Role (`spec.clips` key) | Default name | Length | Notes |
|---|---|---|---|
| `idle` | Idle | 97 f, loop | breathing, cape/sleeves sway |
| `cast` | Cast | 61 f | wind-up and whip forward |
| `float` | Float | 49 f, loop | hovering move in place (engine moves the character) |
| `vortex` | Vortex | 97 f | charging vortex → beam + lightning + sparks |
| `command` | Command | 49 f | point forward; a companion's attack lands on ~24 |
| `throw` | Throw | 37 f | projectile leaves on `throw_frame` (16) → Animation Event |
| `shield_up` / `shield_hold` / `shield_hit` | Shield_Up / _Hold / _Hit | 25 / 49 loop / 19 f | energy dome |
| `vanish` / `appear` | Vanish / Appear | 38 / 37 f | smoke ring; vanish ends invisible |
| `hit` | Hit | 15 f | jolt back |
| `die` | Die | 121 f | collapse, cracks spread, flash, ash + embers + smoke; ends invisible |
| `proj_fly` / `proj_impact` | Projectile_Fly / _Impact | 25 loop / 17 f | separate rig → own FBX |
| `proj_hidden` / `proj_throw` | Projectile_Hidden / _Throw | – | Blender-only previews for the panel |

## Requirements on the character

- Faces -Y, right side is -X, roughly 1 m tall in Blender (the exporter scales to real height).
- Bone names: `root, spine, chest, neck, head, upper_arm.R, forearm.R, hand.R, upper_arm.L, hand.L`
  plus the prop bone (wand/staff, or the hand itself) whose **tail is the spell tip**.
  Optional (keyed only if present): `forearm.L, sleeve.R, sleeve.L, cape.1, cape.2`.
- Effects come out of the right hand. For a left-handed caster mirror the poses (`spec.poses`).

## Measure, then fill the Spec

| Spec field | How to get it |
|---|---|
| `tip`, `tip_dir` | prop tip position and direction in rest pose (the prop bone's tail / axis) |
| `aim` | where beams and projectiles go; slightly towards the casting side reads well: `(-0.12, -1, 0.03)` |
| `shield_center`, `shield_radius` | in front of the chest; radius ≈ half the height to cover body (and pet) |
| `cracks` | 1–3 dicts, in the order they light up when dying: `origin` on the front surface, `parent` bone, `targets` = mesh names the cracks stick to (seen from the front), optional `n`, `length`, `angles`, `z` range, `thickness` |
| `dust_anchors` | 5–8 `(bone, 0..1 along it, offset)` spread head → feet: where ash puffs are born |
| `smoke_center`, `smoke_radius` | centre of the feet; ring of puffs around them |
| `vanish_burst` | optional; default = below the tip while it points at the floor |

Then customise without touching the kit:
- `spec.recolor((1.0, 0.35, 0.05))` — fire; `(0.3, 0.6, 1.0)` — ice; `(0.7, 0.2, 1.0)` — arcane.
- `spec.clips.update(cast="Hechizo", ...)`, `spec.names.update(...)`, `spec.materials[role][0] = "..."`
  to use your own names (the wizard example uses Spanish names).
- `spec.scale_poses(1.3)` for bigger gestures, or edit `spec.poses["throw"]` etc. per character.
- Fingers / hand grip: pass `grip=fn(frame, extra=0, relax=0)` to `Caster`; it is called wherever
  the hand tightens (extra degrees) or loosens (relax 0..1). Without it the hand isn't keyed.

## Build order

```python
ck.add_fx_bones(BONES, spec)                     # 1. before building the armature
fx, fx_w = ck.build_effects(spec, body_meshes)   # 2. meshes in rest pose (cracks ray-cast onto the body)
arm = rk.build_armature("Rig", BONES); ck.setup_fx_bones(arm)
WEIGHTS.update(fx_w)                             # 3. skin body + fx meshes (fx: one bone each)
c = ck.Caster(arm, spec, body_and_fx_bones, grip=...)
ck.all_clips(c)                                  # 4. idle is built last and stays active
rig_p = ck.build_projectile(spec, head_obj, p0)  # 5. head_obj: any mesh centred on p0 facing -Y
ck.projectile_clips(spec, rig_p, p0); ck.throw_preview(c, rig_p, p0)
ck.add_lights(c); ck.glow(spec)                  # 6. Blender-only polish
clip_panel.install(rig="Rig", clips=ck.panel_clips(spec),
                   extra_rigs={spec.names["proj_rig"]: ({spec.clips["throw"]: spec.clips["proj_throw"]},
                                                        spec.clips["proj_hidden"])})
```

Exclude companion bones from `body_and_fx_bones` (a pet gets its own clips on an NLA track).
Export: the character and the projectile are two entries in the export JSON, the projectile with
`"rig": spec.names["proj_rig"]` and only `proj_fly` / `proj_impact` in its clips.

## Checking a new character

Render a contact sheet with EEVEE of the key frames: `vortex:60`, `shield_hold:20`, `throw:17`,
`vanish:18`, `die:40,62,84`. Typical fixes: shield clipping the body (move/enlarge it), cracks
floating (wrong `targets` or origin behind the surface), ash spawning off the body (anchors),
gestures too small/large for the proportions (`scale_poses`).

The kit was developed on a wizard with a snake companion: its build script is one `ck.Spec(...)`
with its measurements and Spanish names, the finger grip, and two snake clips of its own — the rest
(about 700 lines of effects and clips) comes from this module.
