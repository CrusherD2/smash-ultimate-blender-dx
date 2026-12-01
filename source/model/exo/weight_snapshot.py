from collections.abc import Iterable

import bpy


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
