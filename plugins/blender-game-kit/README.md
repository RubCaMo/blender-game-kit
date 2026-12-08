# blender-game-kit

Claude skills (plus the Python libraries they use) for turning an imported 3D model into a game
character with Blender scripts — no manual rigging or keyframing.

| Skill | What it does |
|---|---|
| `blender-rig-and-animate` | Measure the mesh, place bones, proximity skin weights (work on AI-generated meshes where auto-weights fail), game animation clips, finger grips, contact-sheet verification, and a one-click animation panel inside Blender. |
| `blender-bone-vfx` | Spell beams, lightning, vortices, glowing orbs, sparks, smoke, shields, death cracks and ash as bone-driven meshes, so the effect lives in the animation clip and exports to the game engine. Emissive materials, bloom and driven lights for Blender renders. Includes **castkit**, a caster template: one config → effects + 13 game clips + a projectile, recolourable per character. |
| `blender-unity-export` | Config-driven FBX export for Unity (one FBX per character, real scale, Unity axes, embedded textures, triangle budget) and a verifier that re-imports the FBX and renders it. |

Claude picks the right skill from what you ask ("rig this GLB", "make him cast a green lightning
spell", "export it to Unity").

## Install

In Claude Code:
```
/plugin marketplace add RubCaMo/blender-game-kit
/plugin install blender-game-kit@blender-game-kit
```
Or copy a skill folder from `skills/` into `~/.claude/skills/` (all projects) or `<project>/.claude/skills/`.

## Requirements

- Blender 4.2+ (developed and tested on 5.1; uses the slotted-action API when available).
- To drive a live Blender session, an MCP server for Blender (e.g. blender-mcp); without it the
  skills work through `blender -b --python ...` in the background.

## Libraries (usable without Claude)

```python
import sys; sys.path.insert(0, "skills/blender-rig-and-animate/scripts"); import rigkit as rk
sys.path.insert(0, "skills/blender-bone-vfx/scripts"); import vfxkit as vfx; import castkit as ck
```
Command-line tools:
- `inspect_model.py`
- `contact_sheet.py`
- `export_unity.py` (with a JSON config)
- `verify_fbx.py`

Each tool's docstring explains its usage.

The kit was developed on a wizard character with a snake companion: 13 clips (idle, spells,
lightning vortex, shield, vanish/appear, hit, death that cracks into ash) plus a separate
projectile with its own rig, all exported to Unity and verified with these tools.

## License

MIT — see [LICENSE](LICENSE). Covers the skills and scripts in this folder only, not the example models.
