from collections.abc import Iterable

import bpy


def armature_meshes(armature: bpy.types.Object) -> list[bpy.types.Object]:
    """Return all mesh objects bound to this armature (parented recursively or via Armature modifier)."""
    if armature is None:
        return []
    found: dict[str, bpy.types.Object] = {}
    for obj in armature.children_recursive:
        if obj.type != 'MESH':
            continue
        parent = obj.parent
        while parent and parent.type != 'ARMATURE':
            parent = parent.parent
        if parent == armature:
            found[obj.name] = obj
    for obj in bpy.data.objects:
        if obj.type != 'MESH' or obj.name in found:
            continue
        if any(mod.type == 'ARMATURE' and mod.object == armature for mod in obj.modifiers):
            found[obj.name] = obj
    return [found[name] for name in sorted(found)]


def snapshot_weights(obj: bpy.types.Object, names: Iterable[str]) -> dict[str, list[tuple[int, float]]]:
    requested = set(names)
    weights = {}
    by_index = {}
    for group in obj.vertex_groups:
        if group.name in requested:
            values = []
            weights[group.name] = values
            by_index[group.index] = values
    if not by_index:
        return weights
    # Names remain stable when later group removals renumber Blender's group indices.
    for vertex in obj.data.vertices:
        for group in vertex.groups:
            values = by_index.get(group.group)
            if values is not None and group.weight > 0:
                values.append((vertex.index, group.weight))
    return weights
