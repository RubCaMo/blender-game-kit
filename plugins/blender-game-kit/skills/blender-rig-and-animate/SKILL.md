---
name: blender-rig-and-animate
description: Rig and animate an imported 3D character in Blender entirely by Python script — GLB/FBX/OBJ from AI generators (Tripo, Meshy, Rodin), Sketchfab or asset stores. Covers measuring the mesh, placing bones, proximity skin weights that work where automatic weights fail, game animation clips (idle, cast, float, attack, companion/pet clips), finger grips, verifying with rendered contact sheets, and a one-click "animation buttons" panel inside Blender. Use this whenever someone wants to rig, skin, pose or animate a model in Blender, add or tweak animation clips, make a character hold or swap a prop, or can't figure out how to switch animations in Blender — even if they don't say "rig" (e.g. "make my wizard move", "can it wave?", "add a walk").
---

# Rig and animate an imported model (Blender, by script)

Everything is done with a **build script** (`build_<character>.py`) that starts from the source file
and produces the rigged `.blend`. That makes the result reproducible, reviewable in git and easy to
change later ("raise the arm more" = edit a number and rebuild). Hand edits in the Blender UI are fine
for exploring but are lost on the next rebuild unless moved into the script.

Library: `scripts/rigkit.py` (import, decimate, armature, weights, keying helpers, clips).
For a spell-casting character, name the bones as in `blender-bone-vfx/references/caster-template.md`
and get the whole combat clip set from `castkit` instead of keying it by hand.
Copy `scripts/` next to the build script (or add it to `sys.path`) so the project doesn't depend on
where the skill is installed.

## Driving Blender

- **Background (preferred for building)**: `blender -b --python build.py -- args`. Deterministic, no UI.
  macOS binary: `/Applications/Blender.app/Contents/MacOS/Blender`.
- **Live session via MCP** (blender-mcp / mcp-for-blender): to show results in the user's Blender.
  It is someone else's open file, so before replacing it: check `bpy.data.is_dirty`; if dirty, save a
  copy (`save_as_mainfile(copy=True)`) and tell the user where. Open the rebuilt file from a
  `bpy.app.timers.register(...)` callback, never directly inside the executed code.

## Workflow

1. **Inspect** — `blender -b --python scripts/inspect_model.py -- model.glb`
   Prints each part (vertex count, bounds), total height and horizontal slices per part.
   glTF characters face **-Y**; their right side is **-X** (bones on that side get `.R`).
   AI generators split the model into parts (cape, body, hands, prop...): name them in a `rename` map.

2. **Import & optimise** — `rk.import_parts(path, rename)` bakes each part into world space.
   `rk.decimate(ob, ratio)` per part: keep hands/face dense (0.5–1.0), cut big cloth (0.15–0.25).
   Aim for ~250k verts total while authoring; the game budget is applied at export.

3. **Place bones** — write a `BONES = {name: (head, tail, parent, connected)}` dict in world coords.
   Use the slice table: shoulders where the torso widens, wrists where hand parts begin, neck at the
   narrowest band under the head. Arms hidden inside robes: follow the sleeve part's slices.
   For fingers, sample 4 points per finger on the hand mesh (base, two knuckles, tip) → 3 bones each.
   Props (wand, sword, staff) get their **own bone** parented to the hand: easy to re-grip or swap hands.
   To move a prop between hands, transform its mesh with one matrix (grip point → fist point,
   prop axis → new direction) and keep that matrix in the script.

4. **Skin** — `rk.proximity_weights(ob, arm, BONES, bone_names, sigma=SIG, top_k=3, extra_cost=...)`.
   Weight = exp(-(distance/sigma)²) to each bone segment, normalised, top-3 bones per vertex.
   Why not `ARMATURE_AUTO`: on AI meshes (many shells, non-manifold, millions of verts) heat
   weighting fails or bleeds. Proximity weights are predictable and per-part controllable:
   - list only the bones that may move each part (a hand part: forearm, hand, fingers);
   - one bone = rigid part (prop, buckle, feet);
   - sigma ≈ how far the bone's influence reaches: fingers 0.01, neck 0.03, limbs 0.05, spine/cape 0.08–0.12
     (model units; scale with model size);
   - `extra_cost(P, bone)` for masks, e.g. a coiled snake whose neck bones only affect verts above the coil.

5. **Animate clips** — one Action per clip, all on the same armature.
   ```python
   rk.new_clip(arm, "Idle", bones, last_frame=97)   # rest pose at both ends; fx.* bones hidden
   for f in range(1, 98, 8):
       rk.key(arm, "chest", f, ("X", 1.5 * rk.wave(f, 48)))   # degrees about a WORLD axis
   ```
   Read `references/animation-recipes.md` for: the standard game clip set, timing, loop rules,
   axis/sign conventions, finger grips, companion characters (NLA) and clip-length pitfalls.

6. **Verify by looking** — never report an animation as done without seeing it:
   `blender -b char.blend --python scripts/contact_sheet.py -- --out sheet.png --shots "Idle:1,24,48" "Cast:10,28,36" --hide-rig`
   Check: no stretched/torn mesh at extreme poses, prop stays in hand, loops return to the start pose,
   fingers close towards the palm (not backwards). Close-ups of hands: set `--cam/--target` near the hand.

7. **Clip buttons panel** — users who don't know the Action Editor get a sidebar tab:
   ```python
   import clip_panel
   clip_panel.install(rig="Rig", tab="Wizard", clips=[("Idle", "Idle", "PAUSE"), ("Cast", "Cast", "LIGHT_SUN")],
                      companion_track="Snake", companion={"Command": "Snake_Attack"}, companion_default="Snake_Idle")
   ```
   It is saved in the .blend as a text block (auto-registers when Python auto-run is allowed; otherwise
   Text Editor → Run Script). Tell the user: hover the 3D view, press **N**, open the tab.

8. **Hand-off** — call `rk.viewport_defaults()` before saving so the file opens in Material Preview
   with thin wire bones. Rendered mode looks grainy while playing (Eevee only cleans noise when the
   frame is still), which users read as "the model lost quality". Explain how to switch clips (panel, or Dope Sheet → Action Editor with the rig
   selected), how to view textures (Material Preview or Solid → Texture), and where the build script is.

For Blender version quirks (slotted actions in 4.4+/5.x, deprecated `use_nodes`, viewport capture
issues, actions assigned to the wrong object) read `references/blender-gotchas.md` when something
behaves unexpectedly. Effects (spells, beams, sparks) → skill `blender-bone-vfx`.
Export to a game engine → skill `blender-unity-export`.
