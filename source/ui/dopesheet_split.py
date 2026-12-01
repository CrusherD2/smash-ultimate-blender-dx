"""Split a Dope Sheet into stacked Bones / Visibility editors.

Bone keys live on the armature object's action; Visibility, Material, and the
IK/FK switch live on the armature data's action. The top editor is an Action
Editor (object action only) and the bottom one is a Dope Sheet with
object-level channels filtered out, so each shows exactly one of the two.
"""
import bpy
from bpy.types import Operator

from ..anim.fcurve_compat import focus_visibility_groups

BONES_LABEL = "Bones"
VISIBILITY_LABEL = "Visibility / Material"
# Share of the height given to the new (bottom, Visibility) editor.
SPLIT_FACTOR = 0.4

# Pixels between stacked areas (Blender 5 draws wider gaps than 4.x).
AREA_GAP = 8

# Mode the top editor had before splitting, keyed by area pointer.
_previous_modes = {}


def _is_dopesheet(area):
    if area is None or area.type != "DOPESHEET_EDITOR":
        return False
    if getattr(area, "ui_type", None) == "TIMELINE":
        return False
    space = area.spaces.active
    return getattr(space, "mode", None) in {"DOPESHEET", "ACTION"}


def is_visibility_space(space):
    dopesheet = getattr(space, "dopesheet", None)
    return (
        getattr(space, "mode", None) == "DOPESHEET"
        and dopesheet is not None
        and not dopesheet.show_transforms
        and dopesheet.show_armatures
    )


def configure_bones_space(space):
    space.mode = "ACTION"


def configure_visibility_space(space):
    space.mode = "DOPESHEET"
    dopesheet = space.dopesheet
    dopesheet.show_only_selected = True
    dopesheet.show_transforms = False
    dopesheet.show_armatures = True


def _stacked_partner(screen, area, below):
    """Return the Dope Sheet directly below (or above) area, sharing its width."""
    for other in screen.areas:
        if other == area or not _is_dopesheet(other):
            continue
        if other.x != area.x or other.width != area.width:
            continue
        gap = area.y - (other.y + other.height) if below else other.y - (area.y + area.height)
        if -AREA_GAP <= gap <= AREA_GAP:
            return other
    return None


def split_pair(screen, area):
    """Return (bones_area, visibility_area) if area belongs to a split, else None."""
    if screen is None or not _is_dopesheet(area):
        return None
    space = area.spaces.active
    if is_visibility_space(space):
        top = _stacked_partner(screen, area, below=False)
        if top is not None and top.spaces.active.mode == "ACTION":
            return top, area
    elif space.mode == "ACTION":
        bottom = _stacked_partner(screen, area, below=True)
        if bottom is not None and is_visibility_space(bottom.spaces.active):
            return area, bottom
    return None


def _window_region(area):
    return next((region for region in area.regions if region.type == "WINDOW"), None)


def frame_scene_range(context, area):
    region = _window_region(area)
    if region is None:
        return
    with context.temp_override(area=area, region=region):
        for operator in (
            getattr(bpy.ops.anim, "scene_range_frame", None),
            bpy.ops.action.view_all,
        ):
            if operator is None or not operator.poll():
                continue
            try:
                operator()
                return
            except RuntimeError:
                continue


def _frame_after_refresh(window, screen, areas):
    pointers = [area.as_pointer() for area in areas]

    def frame():
        try:
            for area in screen.areas:
                if area.as_pointer() in pointers:
                    with bpy.context.temp_override(window=window, screen=screen, area=area):
                        frame_scene_range(bpy.context, area)
                    area.tag_redraw()
        except (ReferenceError, TypeError, RuntimeError):
            pass
        return None

    bpy.app.timers.register(frame, first_interval=0.05)


def _focus_selected_visibility_groups(context):
    for obj in context.selected_objects or [context.object]:
        if obj is None or obj.type != "ARMATURE":
            continue
        animation_data = obj.data.animation_data
        if animation_data is not None:
            focus_visibility_groups(animation_data.action)


class SUB_OT_dopesheet_split(Operator):
    bl_idname = "sub.dopesheet_split"
    bl_label = "Split Bones / Visibility"
    bl_description = (
        "Split this Dope Sheet into a Bones editor on top and a "
        "Visibility / Material editor below"
    )

    @classmethod
    def poll(cls, context):
        return _is_dopesheet(context.area) and split_pair(context.screen, context.area) is None

    def execute(self, context):
        screen = context.screen
        area = context.area
        before = {other.as_pointer() for other in screen.areas}
        previous_mode = area.spaces.active.mode
        with context.temp_override(area=area, region=_window_region(area)):
            bpy.ops.screen.area_split(direction="HORIZONTAL", factor=SPLIT_FACTOR)
        new_area = next((other for other in screen.areas if other.as_pointer() not in before), None)
        if new_area is None:
            self.report({"ERROR"}, "Could not split the Dope Sheet")
            return {"CANCELLED"}
        # Blender puts the new area below the original one, but only fills in
        # its geometry on the next screen refresh, so y can't be compared yet.
        top, bottom = area, new_area
        configure_bones_space(top.spaces.active)
        configure_visibility_space(bottom.spaces.active)
        _previous_modes[top.as_pointer()] = previous_mode
        _focus_selected_visibility_groups(context)
        _frame_after_refresh(context.window, screen, (top, bottom))
        return {"FINISHED"}


class SUB_OT_dopesheet_merge(Operator):
    bl_idname = "sub.dopesheet_merge"
    bl_label = "Merge"
    bl_description = "Close the Visibility / Material editor and restore a single Dope Sheet"

    @classmethod
    def poll(cls, context):
        return split_pair(context.screen, context.area) is not None

    def execute(self, context):
        top, bottom = split_pair(context.screen, context.area)
        mode = _previous_modes.pop(top.as_pointer(), "DOPESHEET")
        # Restore the top editor while every area and the window context are
        # still valid. Changing a space's mode re-initialises its area through
        # the context window, and after area_close that lookup can come back
        # empty and crash Blender (seen on 5.2 when merging from the top header).
        space = top.spaces.active
        space.dopesheet.show_transforms = True
        space.mode = mode
        top.tag_redraw()
        # Closing the other area is the last thing this operator does.
        with context.temp_override(window=context.window, screen=context.screen,
                                   area=bottom, region=_window_region(bottom)):
            bpy.ops.screen.area_close()
        return {"FINISHED"}


class SUB_OT_dopesheet_align(Operator):
    bl_idname = "sub.dopesheet_align"
    bl_label = "Align"
    bl_description = "Frame the scene range in both the Bones and Visibility / Material editors"

    @classmethod
    def poll(cls, context):
        return split_pair(context.screen, context.area) is not None

    def execute(self, context):
        for part in split_pair(context.screen, context.area):
            frame_scene_range(context, part)
            part.tag_redraw()
        return {"FINISHED"}


def draw_dopesheet_split(self, context):
    if not _is_dopesheet(context.area):
        return
    pair = split_pair(context.screen, context.area)
    layout = self.layout
    if pair is None:
        layout.operator(SUB_OT_dopesheet_split.bl_idname, text="Split Bones / Vis", icon="SPLIT_HORIZONTAL")
        return
    row = layout.row(align=True)
    label = BONES_LABEL if context.area == pair[0] else VISIBILITY_LABEL
    icon = "BONE_DATA" if context.area == pair[0] else "HIDE_OFF"
    row.label(text=label, icon=icon)
    row.operator(SUB_OT_dopesheet_align.bl_idname, text="", icon="CENTER_ONLY")
    row.operator(SUB_OT_dopesheet_merge.bl_idname, text="", icon="PANEL_CLOSE")


classes = (SUB_OT_dopesheet_split, SUB_OT_dopesheet_merge, SUB_OT_dopesheet_align)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.DOPESHEET_HT_header.append(draw_dopesheet_split)


def unregister():
    bpy.types.DOPESHEET_HT_header.remove(draw_dopesheet_split)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
