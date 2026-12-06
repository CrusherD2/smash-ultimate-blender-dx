import json
from math import radians
from types import MappingProxyType

import bpy
from bpy.types import Operator

from ...core.blender_compat import is_armature_bone_selected

# Rolls.blend: Mario, Falco, Pit; circular agreement within 0.01 degrees.
REFERENCE_ROLLS = MappingProxyType({
    "Bust": 90.0,
    "ClavicleC": 90.0,
    "ClavicleL": -180.0,
    "ClavicleR": -0.0,
    "FingerL10": -90.0,
    "FingerL20": -90.0,
    "FingerL21": -90.0,
    "FingerL22": -90.0,
    "FingerL23": -90.0,
    "FingerL30": -90.0,
    "FingerL40": -90.0,
    "FingerR10": -90.0,
    "FingerR20": -90.0,
    "FingerR21": -90.0,
    "FingerR22": -90.0,
    "FingerR23": -90.0,
    "FingerR30": -90.0,
    "FingerR40": -90.0,
    "FootL": 90.0,
    "FootR": 90.0,
    "HandL": -90.0,
    "HandR": -90.0,
    "HaveL": 90.0,
    "HaveR": -90.0,
    "Head": 90.0,
    "Hip": 90.0,
    "LegC": 90.0,
    "Neck": 90.0,
    "Rot": 90.0,
    "Throw": 90.0,
    "ToeL": -90.0,
    "ToeR": -90.0,
    "Trans": 90.0,
    "Waist": 90.0,
})
LIMB_ROLLS = MappingProxyType({
    "ArmL": 180.0,
    "ArmR": 0.0,
    "KneeL": 90.0,
    "KneeR": 90.0,
    "LegL": 90.0,
    "LegR": 90.0,
    "ShoulderL": 180.0,
    "ShoulderR": 0.0,
})
PENDING_KEY = "sub_unset_armature_rolls"


def automatic_roll(bone: bpy.types.EditBone) -> float | None:
    name = bone.name
    if (len(name) == 9 and name.startswith(("FingerL", "FingerR"))
            and name[7] in "1234" and name[8] in "0123456789"):
        return radians(-90)
    if bone.name.startswith("S_") or any(c.name == "Null Swing Bones" for c in bone.collections):
        return radians(-90)
    degrees = LIMB_ROLLS.get(bone.name, REFERENCE_ROLLS.get(bone.name))
    return radians(degrees) if degrees is not None else None


def pending_bones(armature: bpy.types.Armature) -> list[str]:
    bones = armature.edit_bones if armature.is_editmode else armature.bones
    try:
        names = json.loads(armature.get(PENDING_KEY, "[]"))
    except (TypeError, ValueError):
        return []
    if not isinstance(names, list):
        return []
    return sorted({name for name in names if isinstance(name, str) and name in bones})


def editable_armature(context: bpy.types.Context, cls=None) -> bool:
    obj = context.active_object
    if not (obj and obj.type == "ARMATURE"):
        return False
    if context.mode not in {"OBJECT", "POSE", "EDIT_ARMATURE"}:
        return False
    if not obj.data.is_editable:
        if cls is not None and hasattr(cls, "poll_message_set"):
            cls.poll_message_set("Active armature data is not editable (library-linked)")
        return False
    if obj.data.users != 1:
        if cls is not None and hasattr(cls, "poll_message_set"):
            cls.poll_message_set("Armature data is shared by multiple objects; make it single-user first")
        return False
    return True


def apply_rolls(context: bpy.types.Context, fallback: bool) -> int:
    obj = context.active_object
    mode = obj.mode
    pending = set(pending_bones(obj.data))
    selected_only = mode in {"EDIT", "POSE"} and context.scene.sub_scene_properties.armature_roll_selected_only
    bones = obj.data.edit_bones if mode == "EDIT" else obj.data.bones
    # Capture Pose Mode selection before switching to Edit Mode.
    selected = {bone.name for bone in bones if is_armature_bone_selected(obj, bone)} if selected_only else None
    count = 0
    unmatched = sorted(pending - selected) if fallback and selected is not None else []
    try:
        if mode != "EDIT":
            bpy.ops.object.mode_set(mode="EDIT")
        for bone in obj.data.edit_bones:
            if selected is not None and bone.name not in selected:
                continue
            if fallback:
                if bone.name not in pending:
                    continue
                roll = radians(-90)
            else:
                roll = automatic_roll(bone)
            if roll is None:
                unmatched.append(bone.name)
            else:
                bone.roll = roll
                count += 1
        obj.data[PENDING_KEY] = json.dumps(sorted(unmatched))
        obj.data.update_tag()
    finally:
        if mode != "EDIT":
            bpy.ops.object.mode_set(mode=mode)
    return count


class SUB_OT_set_armature_rolls(Operator):
    bl_idname = "sub.set_armature_rolls"
    bl_label = "Set Roll Values for Armature"
    bl_description = "Set roll values for compatible bones compared to vanilla fighters."
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return editable_armature(context, cls)

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            count = apply_rolls(context, False)
        except RuntimeError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Set {count} bone rolls; {len(pending_bones(context.active_object.data))} left unchanged")
        return {"FINISHED"}


class SUB_OT_set_unmatched_rolls(Operator):
    bl_idname = "sub.set_unmatched_rolls"
    bl_label = "Set Listed Bones to -90°"
    bl_description = "Set only the listed unmatched bones to -90 degrees"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        return editable_armature(context, cls) and bool(pending_bones(context.active_object.data))

    def execute(self, context: bpy.types.Context) -> set[str]:
        try:
            count = apply_rolls(context, True)
        except RuntimeError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"Set {count} listed bone rolls to -90 degrees")
        return {"FINISHED"}


class SUB_OT_clear_unmatched_rolls(Operator):
    bl_idname = "sub.clear_unmatched_rolls"
    bl_label = "Dismiss Unmatched Rolls List"
    bl_description = "Hide the unmatched bone roll notice without changing their rolls"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context: bpy.types.Context) -> bool:
        obj = context.active_object
        return bool(obj and obj.type == "ARMATURE" and pending_bones(obj.data))

    def execute(self, context: bpy.types.Context) -> set[str]:
        armature = context.active_object.data
        if PENDING_KEY in armature:
            del armature[PENDING_KEY]
        armature.update_tag()
        return {"FINISHED"}
