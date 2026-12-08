# Spell recipe: charge → release → fade (96 frames @ 24 fps)

Numbers are for a ~1-unit-tall character (scale lengths with the model). Tested on a wizard whose
wand points forward; adapt the colours with `vfx.palette(hue=...)`.

## Timeline

| Frames | Body | Effects |
|---|---|---|
| 1–10 | raise the prop overhead | — |
| 12–42 | circles with the prop (one turn per 12 frames) | orb grows (0→1), vortex grows (0→1) and spins 18–48°/frame, sparks spiral **into** the tip |
| 42–47 | wind-up, slightly further back | vortex collapses into the tip (→0 by 49), orb flares to 1.6 |
| 47–51 | thrust: arm forward, chest twists the casting shoulder forward, cape blown back | beam length 0→1 in 3 frames (49–52), thickness overshoots 1.5 then 1.0 |
| 52–80 | hold with recoil tremble (hand ±2°, forearm ±1°, `sin(f*2.7)+0.6*sin(f*5.3)`) | beam thickness jitters ±22% per frame, bolts flicker every 2 frames (p_on 0.6, random spin), sparks shed along the beam and fall |
| 80–86 | — | beam thickness → 0, orb → 0 |
| 86–97 | back to rest | all hidden |

## Element sizes (character height = 1)

| Element | Geometry | Material |
|---|---|---|
| Orb | spheres r 0.010 / 0.030 / 0.050 | core / halo / mist |
| Vortex | 5 energy arms (tube r ≤0.0045) + 3 smoke arms (r ≤0.014), r_max 0.22, 1.6 turns, depth 0.16 | halo, smoke; + 60 sparks |
| Beam | length 2.2: core r 0.0045, halo r 0.020, mist r 0.055, tapered at the start | core / halo / mist, length fade from V 0.55 |
| Bolt (×4 variants) | `lightning_path(levels=6, amp=0.16)`, clamp `max_offset = 0.012 + 0.11·t`, 3–5 branches 0.06–0.16 long, tube r 0.0022 | bolt (emission ~9) |
| Sparks (×10 bones) | `spark_cloud(26 sparks, spread 0.022)` | spark (emission ~12) |

Emission strengths that read well with bloom threshold 1.6: core 22, halo 10, mist 4, bolt 9,
spark 12. Higher values turn everything white; colour survives only below the clipping point.

## Code skeleton

```python
vfx.aim_bone(arm, "fx.beam", forward, range(44, 91))               # after body keys
for f in range(44, 91):
    length = rk.env(f, {48: H, 49: 0.12, 52: 1.0})
    thick = rk.env(f, {48: H, 50: 1.5, 53: 1.0, 80: 1.0, 86: H}) * (1 + 0.22 * rng.uniform(-1, 1))
    vfx.key_scale(arm, "fx.beam", f, (thick, length, thick))
vfx.flicker(arm, bolts, range(50, 84, 2), rng, p_on=0.6)
rk.set_interpolation(action, "CONSTANT", "fx.bolt")                 # crackle, no fading in between
rk.set_interpolation(action, "LINEAR", "fx.spark")

def spawn(k, f):                                                    # fake particles
    if 50 <= f < 84:
        p0 = tip[f] + forward * 2.2 * rng.uniform(0.04, 0.75)
        v = random_perpendicular() * rng.uniform(0.004, 0.011)
        return rng.randint(12, 18), (lambda i: p0 + v * i + Vector((0, 0, -0.0007 * i * i))), 1.0, 0.15
vfx.particle_bursts(arm, spark_bones, spawn, 16, 84, rk.key_loc, rng, clip_end=97)
```
`tip[f]` = `arm.matrix_world @ arm.pose.bones["wand"].tail` after `scene.frame_set(f)`, collected once.
