"""Build a small armature with a deliberately broken loop for Loop Lab tests.

Bones: Root (clean sine bob), Arm (quaternion, 0 -> 30 deg: broken),
Tail (Euler XYZ, 0 -> 20 deg: broken), Idle (no keys).
"""
import math

import bpy
from mathutils import Quaternion


def _assign(id_data, action):
    if id_data.animation_data is None:
        id_data.animation_data_create()
    id_data.animation_data.action = action


def build_broken_loop(name='LabRig', start=1, end=21, with_sap=True):
    if bpy.context.object is not None and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.armature_add(enter_editmode=True)
    arma = bpy.context.object
    arma.name = name
    edit = arma.data.edit_bones
    root = edit[0]
    root.name, root.head, root.tail = 'Root', (0, 0, 0), (0, 0, 1)
    arm = edit.new('Arm')
    arm.head, arm.tail, arm.parent = (0, 0, 1), (0, 1, 1), root
    tail = edit.new('Tail')
    tail.head, tail.tail, tail.parent = (0, 0, 0), (0, -1, 0), root
    idle = edit.new('Idle')
    idle.head, idle.tail, idle.parent = (0, 0, 1), (1, 0, 1), root
    bpy.ops.object.mode_set(mode='POSE')
    arma.pose.bones['Tail'].rotation_mode = 'XYZ'

    action = bpy.data.actions.new('a00wait1')
    _assign(arma, action)
    span = end - start
    for frame in range(start, end + 1):
        t = (frame - start) / span
        bones = arma.pose.bones
        bones['Arm'].rotation_quaternion = Quaternion((0, 0, 1), math.radians(30 * t))
        bones['Arm'].keyframe_insert('rotation_quaternion', frame=frame)
        bones['Root'].location = (0, 0, 0.1 * math.sin(2 * math.pi * t))
        bones['Root'].keyframe_insert('location', frame=frame)
        bones['Tail'].rotation_euler = (0, 0, math.radians(20 * t))
        bones['Tail'].keyframe_insert('rotation_euler', frame=frame)
    bpy.ops.object.mode_set(mode='OBJECT')

    sap_action = None
    if with_sap:
        entry = arma.data.sub_anim_properties.vis_track_entries.add()
        entry.name = 'EyeL'
        sap_action = bpy.data.actions.new(f'{arma.name} {action.name} SAP Data')
        _assign(arma.data, sap_action)
        path = 'sub_anim_properties.vis_track_entries[0].value'
        for frame in range(start, end + 1):
            entry.value = frame < end          # visible, then off on the seam frame
            arma.data.keyframe_insert(path, frame=frame, group='Visibility')
    return arma, action, sap_action


def build_second_action(arma, name='b00walkslow', start=1, end=11):
    """Arm held at 90 deg, everything else at rest."""
    previous = arma.animation_data.action
    action = bpy.data.actions.new(name)
    _assign(arma, action)
    bones = arma.pose.bones
    for frame in range(start, end + 1):
        bones['Arm'].rotation_quaternion = Quaternion((0, 0, 1), math.radians(90))
        bones['Arm'].keyframe_insert('rotation_quaternion', frame=frame)
        bones['Root'].location = (0, 0, 0)
        bones['Root'].keyframe_insert('location', frame=frame)
        bones['Tail'].rotation_euler = (0, 0, 0)
        bones['Tail'].keyframe_insert('rotation_euler', frame=frame)
    _assign(arma, previous)
    return action
