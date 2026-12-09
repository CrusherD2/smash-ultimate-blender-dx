"""Pair throw animations and attach the victim for preview in Blender."""
from contextlib import contextmanager
from pathlib import Path
import re

import bpy


CONSTRAINT_NAME = 'SUB Thrown Link'
_THROW_NAME = re.compile(r'(.*?)(thrown|throw)(hi|lw|f|b)', re.IGNORECASE)


def find_bone(armature, name):
    return next((bone for bone in armature.pose.bones if bone.name.casefold() == name), None)


def poll_attacker(victim, attacker):
    if victim.type != 'ARMATURE' or attacker is None or attacker.type != 'ARMATURE':
        return False
    if find_bone(attacker, 'throw') is None:
        return False
    seen = {victim.as_pointer()}
    while attacker is not None:
        pointer = attacker.as_pointer()
        if pointer in seen:
            return False
        seen.add(pointer)
        attacker = attacker.sub_thrown_attacker if attacker.sub_make_thrown else None
    return True


def is_preview_constraint(constraint):
    return constraint.name == CONSTRAINT_NAME and constraint.type == 'COPY_TRANSFORMS'


def _link_constraint(bone):
    constraint = bone.constraints.get(CONSTRAINT_NAME) if bone is not None else None
    return constraint if constraint is not None and is_preview_constraint(constraint) else None


def update_link(victim, _context):
    if victim.type != 'ARMATURE' or not hasattr(victim, 'sub_make_thrown'):
        return
    bone = find_bone(victim, 'rot')
    if bone is None:
        return
    link = _link_constraint(bone)
    attacker = victim.sub_thrown_attacker
    if not victim.sub_make_thrown or not poll_attacker(victim, attacker):
        if link is not None:
            bone.constraints.remove(link)
        return
    if link is None:
        if bone.constraints.get(CONSTRAINT_NAME) is not None:
            return
        link = bone.constraints.new('COPY_TRANSFORMS')
        link.name = CONSTRAINT_NAME
    link.target = attacker
    link.subtarget = find_bone(attacker, 'throw').name
    link.target_space = link.owner_space = 'WORLD'
    link.mix_mode = 'REPLACE'


@contextmanager
def without_link(context, armature):
    link = _link_constraint(find_bone(armature, 'rot'))
    if link is None or link.mute:
        yield
        return
    try:
        link.mute = True
        context.view_layer.update()
        yield
    finally:
        link.mute = False
        context.view_layer.update()


def import_with_pair(context, operator, armature, filepath, import_one):
    path = Path(filepath)
    match = _THROW_NAME.fullmatch(path.stem)
    if path.suffix.casefold() != '.nuanmb' or not match:
        return import_one(armature, filepath)

    prefix, role, direction = match.groups()
    if role.casefold() == 'throw' and find_bone(armature, 'throw') is not None:
        attacker = armature
        partners = [
            candidate for candidate in context.view_layer.objects
            if candidate.type == 'ARMATURE' and candidate.sub_make_thrown
            and not candidate.get('sub_anim_preview_managed')
            and candidate.sub_thrown_attacker == attacker and find_bone(candidate, 'rot') is not None
            and poll_attacker(candidate, attacker)
        ]
        folder = path.parent
    elif role.casefold() == 'thrown' and armature.sub_make_thrown and find_bone(armature, 'rot') is not None:
        attacker = armature.sub_thrown_attacker
        if not poll_attacker(armature, attacker):
            return import_one(armature, filepath)
        from .import_anim import anim_folder_for_armature
        attacker_folder = anim_folder_for_armature(attacker)
        if attacker.name not in context.view_layer.objects or not attacker_folder:
            operator.report({'WARNING'}, "Select an animation folder on an attacker in the current view layer to preview the pair.")
            return import_one(armature, filepath)
        partners = [attacker]
        folder = Path(bpy.path.abspath(attacker_folder))
    else:
        return import_one(armature, filepath)

    if not partners:
        return import_one(armature, filepath)
    try:
        files = {item.name.casefold(): item for item in sorted(folder.iterdir()) if item.is_file()}
    except OSError:
        files = {}
    throw = files.get(f'{prefix}throw{direction}.nuanmb'.casefold())
    thrown = files.get(f'{prefix}thrown{direction}.nuanmb'.casefold())
    if not throw or not thrown:
        operator.report({'WARNING'}, f"Paired animation for {path.name} was not found in the attacker's folder.")
        return import_one(armature, filepath)

    primary, secondary = (path, thrown) if attacker == armature else (thrown, throw)
    active = context.view_layer.objects.active
    selected = tuple(context.selected_objects)
    mode = active.mode if active else 'OBJECT'
    scene = context.scene
    targets = [(armature, primary)] + [(partner, secondary) for partner in partners]
    frame_end = None
    try:
        if mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        success = True
        for target, source in targets:
            for obj in context.selected_objects:
                obj.select_set(False)
            target.select_set(True)
            context.view_layer.objects.active = target
            if not import_one(target, str(source)):
                if target == armature:
                    return False
                success = False
            else:
                frame_end = scene.frame_end if frame_end is None else max(frame_end, scene.frame_end)
        return success
    finally:
        if context.object is not None and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        context.view_layer.objects.active = active
        if active is not None and mode != 'OBJECT':
            bpy.ops.object.mode_set(mode=mode)
        if frame_end is not None:
            scene.frame_end = frame_end


def draw(layout, armature):
    box = layout.box()
    box.prop(armature, 'sub_make_thrown')
    if armature.sub_make_thrown:
        box.prop(armature, 'sub_thrown_attacker')
        if find_bone(armature, 'rot') is None:
            box.label(text='The victim needs a Rot bone', icon='ERROR')
