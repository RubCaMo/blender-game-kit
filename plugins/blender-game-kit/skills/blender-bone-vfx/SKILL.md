---
name: blender-bone-vfx
description: Build game-ready magic and energy effects for an animated Blender character — spell beams, lightning arcs, swirling vortices, glowing orbs, spark particles, smoke, energy shields, death cracks and ash, projectiles — as meshes driven by armature bones so they live inside the character's animation clips and export to Unity/Unreal in the FBX. Also adds Blender-only polish (emissive materials, bloom, green/coloured lights that follow the spell). Use this whenever someone wants a character to cast a spell, shoot a beam or lightning, show an aura/swirl/charge-up, add particles or glow to an animation, or make an effect "more realistic / like the movie", even if they only show a reference image. Also use it to give a new mage/caster character the full ready-made combat clip set (idle, cast, beam, throw + projectile, shield, vanish/appear, hit, die) with the caster template.
---

# Bone-driven VFX for character animations

Effects are ordinary meshes, each rigidly skinned to its own `fx.*` bone:

| Bone channel | Effect |
|---|---|
| scale ~0.001 → 1 | hidden → visible (grow, burst, fade by shrinking) |
| scale Y only | a beam shooting out along its bone |
| rotation about its own Y | spin a vortex; randomise a lightning bolt's angle each flash |
| rotation (aimed) | keep a beam pointing at the target while the hand moves |
| location | move a spark cloud (fake particle) |

Why this design: bone animation is the one thing every engine imports from FBX inside the same clip.
Blender particle systems, geometry nodes and shader animation do **not** export, so a spell built
with them would only exist in Blender. Here the spell plays wherever the clip plays, synced to the
body for free.

**New caster character? Start from the template.** `scripts/castkit.py` builds every effect plus
13 game clips (idle, cast, float, vortex+beam, command, throw + projectile rig, shield up/hold/hit,
vanish, appear, hit, die) from one `Spec` of measurements, names and colour — the same clip set for
every character, so one Unity Animator Controller fits all. Read `references/caster-template.md`
and only hand-write what is unique to the character. The rest of this file explains the building
blocks, for custom effects.

Library: `scripts/vfxkit.py` (materials, MeshBuilder, lightning paths, vortex arms, aiming,
flicker, particle bursts, driven lights, bloom). Works with `rigkit` from `blender-rig-and-animate`
(its `new_clip` hides every `fx.*` bone at the start/end of every clip, so effects only show in
the clips that animate them — keep that convention).

## Build steps

1. **Bones** (before building the armature): add effect bones to the BONES dict with `vfx.fx_bone`.
   - Things that follow the prop (orb, vortex, beam) → parent to the prop/hand bone, head at the tip.
   - Beam: rest direction = the character's forward (-Y); bolts are children of the beam (same head
     and direction) so they inherit its aim and length.
   - Free particles → **parentless** bones (they must not follow the hand after being emitted).
   Set `rotation_mode = "XYZ"` on bones that spin about their axis (vortex, bolts).
2. **Meshes** in rest position with `vfx.MeshBuilder` (`tube`, `sphere`, `spark`, `spark_cloud`) and
   `vfx.palette()` materials; name them `FX_*` (the exporter keeps them full-res). Skin each to its
   bone with one-bone weights (`rk.proximity_weights(ob, arm, BONES, ["fx.beam"])`).
   Layer every element: bright thin **core** + soft **halo** (edge fade) + faint wide **mist**.
   Realism comes from that layering, flicker and particles — not from one bright tube.
3. **Animate** inside the body clip, *after* keying the body (effects read the evaluated hand
   position with `scene.frame_set`). Use `references/spell-recipe.md` for a charge → release → fade
   timeline with numbers that read well.
4. **Blender polish** (not exported): `vfx.driven_light(...)` — coloured point lights whose power is a
   driver on fx bone scales (works in every clip, no keyframes); `vfx.bloom()` — compositor glare,
   also in the viewport with `space.shading.use_compositor = "ALWAYS"` in Rendered mode; a dark floor
   so the glow reads (a white floor + bloom washes the whole frame out).
5. **Verify with EEVEE** — Workbench doesn't show glow:
   `contact_sheet.py -- --engine EEVEE --shots "Cast:20,36,46,52,62,74" --hide-rig ...`
   Look for: lightning wandering far from the beam (clamp with `max_offset`), everything blown to
   white (lower emission strengths, raise bloom threshold), effects visible in other clips (missing
   hide keys), clip longer than planned (keys past the end — pass `clip_end`).

## In the game engine

FBX carries geometry, UVs, base/emission colour and the bone animation; it does **not** carry
transparency, edge fades or bloom. In Unity give `FX_*` materials an additive/unlit transparent
shader with HDR emission and enable Bloom in the post-processing volume (details in
`blender-unity-export`). Spawned engine particles can complement the baked ones, but the baked
version guarantees the effect is synced with the animation.
