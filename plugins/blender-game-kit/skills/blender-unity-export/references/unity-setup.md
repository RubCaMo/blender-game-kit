# Unity setup for exported characters

## Import settings (select the FBX in the Project window)

- **Model**: Scale Factor 1, Convert Units on. Read/Write off unless scripts need the mesh.
- **Rig**: *Generic* (Avatar: Create From This Model). *Humanoid* only for characters with two legs
  and a standard skeleton — robes, snakes, creatures and floating mages are Generic.
- **Animation**: each clip appears by name (`Rig|Rig|Idle` → rename to `Idle`).
  - Loop Time on for loops (Idle, Walk/Float, companion idle); off for one-shots (Attack, Cast, Hit, Death).
  - Root Transform: bake into pose (the clips are authored in place; movement comes from code).
- **Materials**: Extract Textures… then Extract Materials… to edit them.

## Animator Controller

1. Create → Animator Controller, drag it onto the character's Animator.
2. Drag the clips in; `Idle` as default state.
3. Parameters: `moving` (bool) for locomotion, triggers for one-shots (`cast`, `attack`, `hit`).
4. Transitions: Idle ↔ Float on `moving`; Any State → Cast on `cast`, Cast → Idle with Exit Time 1.
   One-shots: transition duration 0.1–0.2 s.
5. From code: `animator.SetBool("moving", speed > 0.1f); animator.SetTrigger("cast");`

Companion (pet) on its own FBX/Animator: trigger its attack in the same frame as the master's
command clip; clips authored with the same length and hit frame stay in sync.

## Effect meshes (FX_*)

FBX keeps colour and emission but not transparency, edge fades or bloom.
- Material per effect element: URP → *Universal Render Pipeline/Particles/Unlit*, Surface Type
  Transparent, Blending Mode **Additive**, Color = effect colour with HDR intensity 2–8.
  (Built-in RP: *Legacy Shaders/Particles/Additive*.)
- Cast Shadows off on the mesh renderer.
- Post-processing: add a Global Volume with **Bloom** (threshold ~1, intensity 0.5–1.5) and enable
  Post Processing on the camera — this is what makes the beam glow like in Blender.
- Optional: add a Light component (green, intensity animated from script while the cast plays).

## Common problems

| Symptom | Cause / fix |
|---|---|
| Character lies on its back or faces away | exported without `bake_space_transform`/axes; re-export with the script |
| Tiny or giant | Scale Factor ≠ 1 or Convert Units off |
| Clip plays but mesh doesn't move | rig type mismatch (Humanoid on a non-humanoid) → Generic |
| Effect visible in every clip | effect bones not keyed hidden in those clips (use rigkit `new_clip`) |
| Effects are opaque green blobs | expected from FBX: apply the additive materials above |
| Clip longer than authored | a key beyond the clip end in Blender; check with verify_fbx |
