# Blender gotchas (4.x–5.x) met while rigging by script

- **Slotted / layered actions (4.4+, default in 5.x).** `action.fcurves` is gone for new actions:
  curves live in `action.layers[].strips[].channelbags[].fcurves` (`rk.fcurves_of`). Assigning an
  action also needs a slot: `ob.animation_data.action_slot = action.slots[0]` (`rk.assign_action`).
  NLA strips have `strip.action_slot` too.
- **An action on the wrong object.** If the user picks a clip in the Action Editor while another object
  (floor, mesh) is active, the action gets assigned to it and gains a slot for it; the rig doesn't move.
  Fix: clear that object's `animation_data`, remove the extra slot, assign to the rig with its slot,
  select the rig. The clip panel avoids this entirely.
- **`use_nodes` deprecated** on materials/worlds in 5.x (nodes always on). Wrap in `try/except`.
- **Shader nodes by type, not name** (names are localised): `next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")`.
- **Enum values change between versions**: read them from `bl_rna` instead of hard-coding
  (`bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items`). In 5.x Eevee is `BLENDER_EEVEE`.
- **Compositor in 5.x**: `scene.compositing_node_group` (a `CompositorNodeTree` with a Group Output);
  Glare options are node *inputs* (`gl.inputs["Type"].default_value = "Bloom"`).
- **Bone scale 0 breaks matrices** — hide things with 0.001.
- **`pose_bone.matrix` setter** needs the parent's evaluated pose: call `scene.frame_set(f)` first.
- **Edit bones** only exist in EDIT mode; switch back to OBJECT before touching pose bones.
- **Decimate before the Armature modifier** (move it to index 0) or apply it before skinning;
  UVs and textures survive collapse decimation.
- **Viewport captures** of Material Preview may come out blank from automation; Solid shading with
  `color_type = "TEXTURE"` shows textures reliably. Rendered mode needs the scene lights.
- **Truncated downloads**: a `.glb.download` / partially downloaded file imports with missing parts.
  Compare the file size with the source before debugging the mesh.
- **Big files**: an AI model can be 1M+ verts; decimate early and never print per-vertex data.
- **Auto-run scripts**: text blocks with `use_module = True` only register on load if the user allows
  Python auto-execution; tell them about Text Editor → Run Script.
