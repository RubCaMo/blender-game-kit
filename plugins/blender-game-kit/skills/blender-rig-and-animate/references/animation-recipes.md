# Animation recipes for game clips

## Standard clip set

| Clip | Length @24fps | Loop | Notes |
|---|---|---|---|
| Idle | 3–4 s | yes | breathing (spine/chest 1–1.5°), head drift, cloth/cape sway, prop sway |
| Locomotion (walk/run/float) | 1–2 s | yes | **in place**: the engine moves the character (no root motion) |
| Attack / Cast | 1.5–3 s | no | anticipation → strike → hold → recover |
| Hit / Hurt | 0.5 s | no | quick recoil away from the hit |
| Death | 1.5–2 s | no | ends on the last pose (no return to rest) |
| Turn in place | 0.5–1 s | no | avoids snapping rotation when changing direction |
| Taunt / Victory | 2–3 s | no | end of a fight |
| Companion clips | — | — | pets/minions on the same armature get their own `Name_Idle`, `Name_Attack` |

Characters with no legs (robes, floating mages, snakes) cannot use Unity's Humanoid rig: export as
Generic and author locomotion as a hover/float.

## Timing (anticipation → action → follow-through)

Write each clip as envelopes over frames, then key every 2–8 frames:
```python
up   = {1: 0, 10: 1, 42: 1, 51: 0, L + 1: 0}     # rk.env(f, up) gives a smooth 0..1 weight
key(arm, "upper_arm.R", f, ("X", -34 * rk.env(f, up)))
```
- Anticipation 6–12 frames opposite to the action (pull back before thrusting).
- The strike itself 2–4 frames (fast = powerful). Overshoot a little, then settle.
- Secondary motion: cape/sleeves lag the body by 2–6 frames and keep moving after it stops.
- Use `rk.track(arm, bone, {frame: (degX, degZ)})` for sparse poses, envelopes for continuous motion.

## Loops

A loop of length L (frames 1..L+1, where L+1 duplicates frame 1) is seamless when every periodic
term uses a period that divides L: `rk.wave(f, 48)` and `rk.wave(f, 96)` in a 96-frame idle.
`new_clip` keys rest at frame 1 and `last_frame`, so pass `last_frame = L + 1`.

## Axes and signs (character facing -Y, Z up)

`rk.key` rotates about **world** axes, so poses read the same for every bone regardless of roll:
- **+X** tilts the top of a bone towards **-Y** (forward): spine +X = lean forward; head -X = look up.
  For a bone hanging down (cape), +X swings it backwards (+Y): "blown back".
- An arm hanging down-forward: **-X** raises it forwards/up (-25° ≈ horizontal).
- **Z** twists around the vertical: chest +Z brings the right (-X) shoulder forward.
Not sure? Key a test pose and render a contact sheet: checking takes seconds, guessing costs rebuilds.

## Fingers and grips

Curl every finger bone about `bone_dir × (fist_point - bone_head)` where `fist_point` is a point just
inside the palm (palm centre + palm normal × ~3 cm at character scale). That axis always closes the
finger towards the palm; a fixed axis curls some fingers backwards. Thumb ~55% of the curl, first
phalanx ~80%. A grip is a constant curl (~45°) keyed in every clip (do it inside your `new_clip`
wrapper) plus small variations (+4° when squeezing during a cast).

## Companion character on the same armature

A pet/minion skinned to the same armature (bones prefixed, e.g. `snake.*`) gets its own actions.
In Blender, play its loop underneath the main clip with `rk.add_nla_loop(arm, "Snake", action)`.
At export the armature is split per character (see `blender-unity-export`).
To sync an attack with a command gesture, make both clips the same length with the hit on the same
frame (e.g. both 48 frames, strike on 24) and trigger them together in the engine.

## Clip-length pitfalls

The exported clip length = last key of **any** curve in the action. A stray key after the end (e.g.
a particle that dies late) silently lengthens the clip in the engine. Check frame ranges with
`verify_fbx.py` after exporting.
