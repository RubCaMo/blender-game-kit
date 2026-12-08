---
name: blender-unity-export
description: Export rigged, animated Blender characters to Unity as game-ready FBX — one FBX per character with all its animation clips, real-world scale, Unity axes, embedded textures, a triangle budget, characters sharing one armature split apart, effect meshes kept intact — then re-import the FBX to verify clips, frame ranges, height and textures before anyone opens Unity. Includes the Unity-side setup (Generic rig, loop time, Animator Controller, emissive/additive effect materials, bloom). Use whenever someone wants to take a Blender character or animation into Unity (or another engine via FBX), asks why clips/textures/scale are wrong after import, or asks "can I use this in my game?".
---

# Blender → Unity FBX export

`scripts/export_unity.py` does the whole export from a JSON config; `scripts/verify_fbx.py`
re-imports the result and reports what the engine will see. Work on a copy: the export script
deletes cameras/lights, splits rigs and decimates, and only writes to `out_dir` / `save_blend`.

## 1. Write the config (next to the .blend)

```json
{
  "rig": "Rig", "out_dir": "unity", "height": 1.85,
  "remove_objects": ["Floor"], "keep_full_res_prefix": "FX_",
  "save_blend": "unity/prepared.blend",
  "characters": [
    {"name": "Wizard", "rig_name": "Wizard_Rig", "bones_exclude_prefix": ["snake."], "meshes": "*",
     "tris": 45000, "clips": ["Idle", "Cast", "Float"]},
    {"name": "Snake", "rig_name": "Snake_Rig", "bones_include_prefix": ["snake."], "meshes": ["Snake"],
     "tris": 9000, "clips": ["Snake_Idle", "Snake_Attack"]}
  ]
}
```
- `height`: final height in metres; add `"model_height"` if the model's own height is known
  (otherwise measured from the meshes — effect meshes sticking out would distort that).
- `tris`: per-character budget (hero 30–60k, NPC 10–20k, pet 5–10k). `FX_*` meshes are never decimated.
- `clips`: the first one is the default pose. Only listed actions go into that FBX.
- One armature shared by several characters is copied and pruned per character by bone prefix.
- A character with its own armature (projectile, prop, pickup) adds `"rig": "Its_Rig"` to its entry.
- Effect meshes count towards the budget even while hidden (scale ~0): keep smoke/particle meshes
  low-poly (8×6 spheres are plenty for soft shapes).

## 2. Export and verify

```bash
blender -b char.blend --python scripts/export_unity.py -- export.json
blender -b --python scripts/verify_fbx.py -- unity/Wizard.fbx unity/Snake.fbx --sheet check.png --shots Idle:30 Cast:40
```
Read the report: every clip present with the expected frame range (a longer range means a stray
key past the end), mesh height ≈ `height`, textures > 0, bone counts as expected. Look at the sheet:
the mesh should deform in every shot (if it stands in rest pose, the clip lost its slot or bones).

What the script takes care of, and why:
- **Scale**: armature and meshes are scaled and applied; animated bone *locations* (hovering,
  particles) are in model units, so their keys are scaled too — otherwise a float clip rises less in Unity.
- **Axes**: `axis_forward=-Z, axis_up=Y, bake_space_transform` → no 90° rotation on the root in Unity.
- **Clips**: `bake_anim_use_all_actions` exports every action in the file, so the other characters'
  actions are removed during each export and restored afterwards. NLA tracks are cleared.
- **Textures**: packed and embedded (`path_mode=COPY, embed_textures`) → Unity extracts them.
- **Decimation** goes before the Armature modifier so weights survive.

## 3. Unity side

Read `references/unity-setup.md` and give the user the steps that apply: import settings (Generic
rig unless the character has humanoid legs), Loop Time per clip, Animator Controller with parameters,
synced companion clips, and materials for effect meshes (transparent/additive + HDR emission + Bloom).
Say plainly that you haven't tested inside Unity when you haven't.
