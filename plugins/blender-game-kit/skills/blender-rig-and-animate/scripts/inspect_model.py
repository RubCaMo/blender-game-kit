"""inspect_model: measure an imported model before rigging it.

    blender -b --python inspect_model.py -- model.glb [--slices 24] [--part NAME]

Prints every mesh part (vertices, bounds, centre), the overall height and which way it faces,
then horizontal slices (min/max X and Y of each part per height band). Use the slices to place
joints: shoulders where the torso widens, elbows/wrists from where a sleeve or hand part starts,
the neck at the narrowest band under the head, etc.
"""
import sys
import bpy
import numpy as np


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    path = argv[0]
    n_slices = int(argv[argv.index("--slices") + 1]) if "--slices" in argv else 24
    only = argv[argv.index("--part") + 1] if "--part" in argv else None
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = path.lower().rsplit(".", 1)[-1]
    {"glb": bpy.ops.import_scene.gltf, "gltf": bpy.ops.import_scene.gltf,
     "fbx": bpy.ops.import_scene.fbx}.get(ext, lambda filepath: bpy.ops.wm.obj_import(filepath=filepath))(filepath=path)
    parts = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        n = len(ob.data.vertices)
        P = np.empty(n * 3)
        ob.data.vertices.foreach_get("co", P)
        P = P.reshape(n, 3)
        M = np.array(ob.matrix_world)
        P = P @ M[:3, :3].T + M[:3, 3]
        parts[ob.name] = P
        mats = [m.name for m in ob.data.materials if m]
        print(f"PART {ob.name:24s} verts={n:8d} min={np.round(P.min(0), 3)} max={np.round(P.max(0), 3)} "
              f"centre={np.round(P.mean(0), 3)} materials={mats}")
    allP = np.concatenate(list(parts.values()))
    lo, hi = allP.min(0), allP.max(0)
    print(f"\nMODEL bounds min={np.round(lo, 3)} max={np.round(hi, 3)} height={hi[2] - lo[2]:.3f}")
    print("Facing: glTF imports face -Y in Blender (front = -Y, character's right = -X) unless rotated.")
    edges = np.linspace(lo[2], hi[2], n_slices + 1)
    print("\nSLICES  z-band          part: x[min,max] y[min,max]")
    for z0, z1 in zip(edges[:-1][::-1], edges[1:][::-1]):
        row = []
        for name, P in parts.items():
            if only and name != only:
                continue
            m = (P[:, 2] >= z0) & (P[:, 2] < z1)
            if m.sum() < 5:
                continue
            Q = P[m]
            row.append(f"{name}: x[{Q[:, 0].min():.3f},{Q[:, 0].max():.3f}] y[{Q[:, 1].min():.3f},{Q[:, 1].max():.3f}]")
        print(f"z {z0:6.3f}-{z1:6.3f}  " + " | ".join(row))


main()
